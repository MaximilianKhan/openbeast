"""Offline operator acceptance tests. No device or inference key required."""

import pytest

from agents import op_broker as ob

TASK = {
    "id": "parent",
    "question": "plan the change",
    "check": "return evidence",
    "interactive": True,
}
POLICY = {"rigs": {"pool": {"model": "demo"}}, "timeout": 180, "parallel": 3}


def make(root):
    store = ob.Ledger(root)
    core = ob.Broker(store, POLICY)
    core.control("on", "pool", owner=True)
    core.control("on", None, owner=True)
    return core


def test_off_and_private(tmp_path):
    b = make(tmp_path)
    token = b.submit([TASK])
    b.control("off")
    assert b.status(token)["results"][0]["state"] == "parked"
    assert not b.enabled("pool")
    with pytest.raises(ValueError):
        b.control("on", "pool")
    with pytest.raises(ValueError):
        b.submit([TASK])
    b.control("private", "pool")
    assert b.summary()["pools"]["pool"]["mode"] == "unconfirmed"
    b2 = ob.Broker(ob.Ledger(tmp_path), POLICY)
    assert not b2.enabled("pool")
    with pytest.raises(ValueError):
        b2.control("on", "pool", owner=True)
    b2.control("release", "pool", owner=True)
    assert not b2.enabled("pool")


def test_parent_yields_and_questions(tmp_path):
    b = make(tmp_path)
    t = b.submit([TASK])
    job = b.job(t)
    b.action(
        job,
        job["tasks"][0],
        {
            "op": "children",
            "reason": "independent",
            "tasks": [
                {"question": "inspect", "check": "cite"},
                {"question": "test", "check": "supply examples"},
            ],
        },
    )
    parent, a, c = job["tasks"]
    assert parent["state"] == "waiting"
    b.action(job, a, {"op": "ask", "text": "Which mode?"})
    b.action(job, c, {"op": "finish", "text": "tested"})
    q = b.events(t, 0)[-2]
    assert q["kind"] == "question"
    b.reply(t, q["seq"], "offline")
    with pytest.raises(ValueError):
        b.reply(t, q["seq"], "stale")
    b.action(job, a, {"op": "finish", "text": "inspected"})
    assert parent["state"] == "pending"
    assert "inspected" in str(parent) and "tested" in str(parent)
    b.cancel(t)
    assert b.status(t)["done"]


import asyncio
import json

import httpx

from agents import op_guest as guest
from agents import op_service as service
from agents import op_workspace as ws


def test_durable(tmp_path):
    b = make(tmp_path)
    r = "b" * 32
    token = b.submit([TASK], "codex", r)
    assert b.submit([TASK], "codex", r) == token
    with pytest.raises(ValueError):
        b.submit([{**TASK, "question": "another"}], "codex", r)
    assert token.encode() not in (tmp_path / "ledger").read_bytes()
    b = ob.Broker(ob.Ledger(tmp_path), POLICY)
    assert b.status(token)["results"][0]["state"] == "parked"
    assert "plan the change" not in json.dumps(b.summary())
    (tmp_path / "ledger.key").chmod(0o644)
    with pytest.raises(ValueError):
        ob.Ledger(tmp_path)


@pytest.mark.parametrize(
    "path",
    [
        "../s.py",
        "/tmp/z.py",
        "a/./b.py",
        ".git/config.py",
        "ok.py\n",
        "a//z.py",
        "-arg.py",
        "a\\b.py",
        "x.sh",
        "x.plist",
        "a\x00.py",
        "X:foo.py",
    ],
)
def test_paths(path):
    with pytest.raises(ValueError):
        guest.check({path: "body"})


def test_guest():
    for files in [
        {"A.py": "a", "a.py": "b"},
        {"a.py": "z" * 64001},
        {"a.py": "\x00"},
        {},
    ]:
        with pytest.raises(ValueError):
            guest.check(files)
    with pytest.raises(ValueError):
        ws.command("-oProxyCommand=whoami")
    assert "--net-fd" in guest.launch_args("foo", 8)
    assert "--dir" not in guest.launch_args("foo", 8)
    assert "-oForwardAgent=no" in ws.command("executor")
    assert ws.diff({"a.py": "abc"}, {"a.py": "xyz"}).count("No newline") == 2


def test_nested_bounds(tmp_path):
    b = make(tmp_path)
    token = b.submit([TASK])
    job = b.job(token)
    t = job["tasks"][0]
    child = {"question": "test", "check": "pass"}
    op = {"op": "children", "tasks": [child], "reason": "independent"}
    for change in [
        {"tasks": [child] * 3},
        {"tasks": [{**child, "level": 1}]},
        {"tasks": [{**child, "rig": "pool"}]},
    ]:
        with pytest.raises(ValueError):
            b.action(job, t, {**op, **change})
    b.action(job, t, op)
    with pytest.raises(ValueError):
        b.action(job, job["tasks"][1], op)
    b.cancel(token)
    assert {x["state"] for x in job["tasks"]} == {"cancelled"}


@pytest.mark.parametrize(
    "mode", ["off", "private", "drain", "cancel", "steer", "timeout"]
)
def test_last_stream(tmp_path, monkeypatch, mode):
    async def run():
        b = make(tmp_path)
        started = asyncio.Event()
        release = asyncio.Event()

        async def probe(*_):
            return {
                "available": 1,
                "per_minute": 20,
                "model": "demo",
                "context_budget": 64000,
            }

        async def worker(*_):
            started.set()
            await release.wait()
            return {"state": "review", "untrusted_text": "old", "truncated": False}

        monkeypatch.setattr(ob.v1, "probe", probe)
        monkeypatch.setattr(ob.v1, "worker", worker)
        monkeypatch.setattr(ob.v1.eval_lock, "live_reason", lambda: None)
        token = b.submit([TASK], "codex")
        b.submit([TASK], "claude")
        rigs = {"pool": None}
        await b.tick(None, rigs, None)
        await asyncio.wait_for(started.wait(), 1)
        await b.tick(None, rigs, None)
        assert len(b.active) == 1
        if mode == "cancel":
            b.cancel(token)
        elif mode == "steer":
            b.steer(token, "parent", 0, "different approach")
        elif mode == "timeout":
            b.mono[token] = 0
            b.expire()
        else:
            b.control(mode)
        release.set()
        await asyncio.gather(*b.active.values(), return_exceptions=True)
        b.reap()
        task = b.status(token)["results"][0]
        assert task["state"] == {
            "cancel": "cancelled",
            "steer": "pending",
            "timeout": "timeout",
            "drain": "review",
        }.get(mode, "parked")
        assert ("untrusted_text" in task) == (mode == "drain")
        if mode in ("off", "private", "drain"):
            assert not b.enabled("pool")
            assert (await b.capacity(None, rigs))["available"] == 0

    asyncio.run(run())


def test_access(tmp_path):
    async def run():
        b = make(tmp_path)
        decision = asyncio.Event()

        async def auth(_):
            await decision.wait()
            return True

        s = service.Service(b, None, {"pool": None}, auth)
        token = b.submit([TASK], "codex")
        with pytest.raises(ValueError):
            await s.rpc({"op": "status", "batch": token, "client": "claude"})
        late = asyncio.create_task(s.control("on", None))
        await asyncio.sleep(0)
        origin = "https://watch.example"
        web = service.app(s, {"login": "owner", "origin": origin})
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=web), base_url=origin
        ) as c:
            assert (await c.get("/")).status_code == 403
            assert (await c.get("/favicon.svg")).status_code == 403
            c.headers["tailscale-user-login"] = "owner"
            assert (await c.get("/favicon.svg")).status_code == 200
            assert (await c.get("/fonts/geist.woff2")).content[:4] == b"wOF2"
            assert (await c.get("/fonts/../op_service.py")).status_code == 404
            assert (await c.get("/")).status_code == 200
            assert (
                await c.get("/summary", headers={"host": "other"})
            ).status_code == 403
            stop = {"op": "control", "action": "off"}
            assert (await c.post("/rpc", json=stop)).status_code == 403
            c.headers.update({"origin": origin, "x-operator": "1"})
            assert (
                await c.post("/rpc", json={"op": "submit", "tasks": [TASK]})
            ).status_code == 400
            assert (await c.post("/rpc", json=stop)).status_code == 200
        decision.set()
        with pytest.raises(ValueError):
            await late
        assert not b.enabled("pool")

    asyncio.run(run())


def test_build_snapshot(tmp_path):
    b = make(tmp_path)
    files = {"file.py": "a = 1\n"}
    b.projects["demo"] = ws.Project("a" * 40, files, 3, "python-tests")
    token = b.submit([{**TASK, "level": 3, "project": "demo", "review": True}])
    job = b.job(token)
    t = job["tasks"][0]
    op = {"op": "edit", "path": "file.py", "old": "1", "new": "2"}
    with pytest.raises(ValueError):
        ws.apply(files, {}, op, 1)
    b.action(job, t, op)
    assert files["file.py"] == "a = 1\n"
    end = {"op": "finish", "text": "done"}
    b.action(job, t, end)
    assert t["state"] == "build_queue"

    async def build(snapshot, recipe, valid):
        assert recipe == "python-tests" and valid()
        assert snapshot["file.py"] == "a = 2\n"
        return {"exit": 0, "output": "ok"}

    async def run():
        await b.tick(None, {"pool": None}, build)
        await asyncio.gather(*b.active.values())
        assert t["last_exit"] == 0
        b.action(job, t, end)
        reviewer = job["tasks"][1]
        assert reviewer["brief"]["level"] == 1 and b.files(reviewer) == b.files(t)
        b.action(job, reviewer, end)
        b.action(job, t, end)
        result = await service.Service(b, None, {}).rpc(
            {"op": "patch", "batch": token, "id": "parent"}
        )
        assert "+a = 2" in result["untrusted_patch"]

    asyncio.run(run())


def test_no_probe(tmp_path, monkeypatch):
    b = make(tmp_path)

    async def fail(*_):
        pytest.fail("contacted disabled pool")

    monkeypatch.setattr(ob.v1, "probe", fail)
    b.control("off")
    assert asyncio.run(b.capacity(None, {"pool": None}))["available"] == 0


def test_fail_closed(tmp_path, monkeypatch):
    b = make(tmp_path)

    def broken():
        raise OSError("no space")

    monkeypatch.setattr(b.store, "save", broken)
    with pytest.raises(OSError):
        b.submit([TASK])
    assert not b.enabled("pool")


def test_policy_and_scope(tmp_path):
    b = make(tmp_path)
    token = b.submit([TASK], "codex")
    job = b.job(token)
    t = job["tasks"][0]
    for action in [
        {"op": "bash", "text": "echo"},
        {"op": "build"},
        {"op": "read", "path": "x.py"},
        {"op": "control", "action": "on"},
    ]:
        with pytest.raises(ValueError):
            b.action(job, t, action)
    with pytest.raises(ValueError):
        b.record(token, "accepted", 30)
    b.action(job, t, {"op": "finish", "text": "evidence"})
    b.expire()
    b.record(token, "accepted", 15)
    assert b.summary()["history"][-1]["outcome"]["decision"] == "accepted"
    b.record(token, "regression", 25)
    with pytest.raises(ValueError):
        b.record(token, "accepted", 0)
    assert b.summary()["history"][-1]["outcome"]["decision"] == "regression"
    (tmp_path / "STOP").touch()
    assert not b.enabled("pool")
    assert not b.summary()["enabled"]


def test_search():
    assert (
        ws.apply({"ok.py": "alpha\nbeta"}, {}, {"op": "search", "text": "beta"}, 1)
        == "ok.py:2 beta"
    )
    with pytest.raises(ValueError):
        ws.apply({}, {}, {"op": "search", "text": ""}, 1)


def test_watch_proxy(tmp_path):
    async def run():
        b = make(tmp_path)
        s = service.Service(b, None, {"pool": None})
        opts = {
            "login": "owner",
            "origin": "https://dashboard.example",
            "loopback_port": 18450,
        }
        with pytest.raises(ValueError):
            service.app(s, opts)
        opts["proxy_path"] = "a" * 48
        app = service.app(s, opts)
        prefix = "/" + opts["proxy_path"]
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=opts["origin"]
        ) as c:
            assert (await c.get(prefix + "/summary")).status_code == 403
            c.headers["tailscale-user-login"] = "owner"
            assert (await c.get("/summary")).status_code == 404
            assert (await c.get(prefix + "/summary")).status_code == 200
            c.headers.update({"origin": opts["origin"], "x-operator": "1"})
            assert (
                await c.post(prefix + "/rpc", json={"op": "control", "action": "off"})
            ).status_code == 200
            assert not b.enabled("pool")

    asyncio.run(run())


def test_export_limit(tmp_path):
    b = make(tmp_path)
    b.projects["demo"] = ws.Project("a" * 40, {"a.py": "x"}, 2, "python-tests")
    token = b.submit([{**TASK, "level": 2, "project": "demo"}])
    job = b.job(token)
    t = job["tasks"][0]
    b.action(job, t, {"op": "finish", "text": "review"})
    with pytest.raises(ValueError):
        asyncio.run(
            service.Service(b, None, {}).rpc(
                {"op": "patch", "batch": token, "id": "parent"}
            )
        )


def test_request_budget(tmp_path):
    b = make(tmp_path)
    token = b.submit([TASK])
    job = b.job(token)
    job["turns_left"] = 1
    b.action(
        job,
        job["tasks"][0],
        {
            "op": "children",
            "tasks": [{"question": "subtask", "check": "evidence"}],
            "reason": "test",
        },
    )
    assert len(job["tasks"]) == 1
    assert "serially" in str(job["tasks"][0]["notes"])


def test_off_during_probe(tmp_path, monkeypatch):
    async def run():
        b = make(tmp_path)
        started = asyncio.Event()

        async def probe(*_):
            started.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(ob.v1, "probe", probe)
        monkeypatch.setattr(ob.v1.eval_lock, "live_reason", lambda: None)
        b.submit([TASK])
        tick = asyncio.create_task(b.tick(None, {"pool": None}, None))
        await asyncio.wait_for(started.wait(), 2)
        b.control("off")
        await asyncio.wait_for(tick, 2)
        assert not b.active and not b.enabled("pool")

    asyncio.run(run())


def test_guest_recipe_drops_login_environment(tmp_path):
    """Even a disposable Mac may have an SSH agent in its login environment."""
    import os
    import subprocess
    import sys

    probe = """
import subprocess, types
def capture(args, **options):
    assert set(options["env"]) == {"HOME", "TMPDIR", "LANG", "PATH"}
    return types.SimpleNamespace(returncode=0)
subprocess.run = capture
"""
    for recipe in guest.RECIPES:
        subprocess.run(
            [sys.executable, "-I", "-c", probe + guest.GUEST],
            env={**os.environ, "SSH_AUTH_SOCK": "dummy", "TMPDIR": str(tmp_path)},
            input=json.dumps({"files": {"Math.swift": ""}, "recipe": recipe}),
            text=True,
            check=True,
            timeout=10,
        )
