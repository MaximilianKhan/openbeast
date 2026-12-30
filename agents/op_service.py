"""Private v2 broker. Local RPC socket and a separate optional dashboard."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import signal
import sys
import time
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Route

if __package__:
    from . import op_broker as ob
    from . import op_workspace as ws
else:
    import op_broker as ob
    import op_workspace as ws

v1 = ob.v1
require = ob.require


async def owner_auth(reason):
    """Prompt on the Mac itself, without accepting a password via stdio."""
    if sys.platform != "darwin":
        return False
    helper = Path(__file__).with_name("operator-owner")
    if not helper.is_file():
        return False
    process = await asyncio.create_subprocess_exec(
        str(helper),
        reason,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        env={"PATH": "/usr/bin:/bin"},
    )
    try:
        return await asyncio.wait_for(process.wait(), 45) == 0
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


class Service:
    def __init__(self, broker, client, rigs, auth=owner_auth):
        self.b = broker
        self.client = client
        self.rigs = rigs
        self.auth = auth
        self.auth_lock = asyncio.Lock()
        self.sweep = None

    async def control(self, op, pool):
        require(pool is None or pool in self.rigs)
        require(op in ("on", "off", "private", "drain", "release"))
        owner = False
        if op in ("on", "release"):
            require(not self.auth_lock.locked())
            async with self.auth_lock:
                epoch = self.b.data["epoch"]
                reason = (
                    "beast-operator: "
                    + ("enable delegation" if op == "on" else "release private hold")
                    + " for "
                    + (pool or "selected pools")
                )
                owner = await self.auth(reason)
                require(
                    owner and epoch == self.b.data["epoch"],
                    "owner authorization failed or policy changed",
                )
        result = self.b.control(op, pool, owner=owner)
        if op in ("off", "private"):
            # Allow supervised processes to terminate. Keep unconfirmed status
            # until externally verified. Never imply upstream generation has stopped.
            waiting = [v for k, v in self.b.active.items() if not pool or k[2] == pool]
            if waiting:
                await asyncio.wait(waiting, timeout=4)
            result = self.b.summary()
        return result

    async def rpc(self, d):
        require(isinstance(d, dict))
        op = d["op"]
        if op == "control":
            return await self.control(d["action"], d.get("pool"))
        if op == "local":
            return self.b.summary()
        if op == "policy":
            s = self.b.summary()
            return {
                "enabled": s["enabled"],
                "generation": s["generation"],
                "pools": s["pools"],
                "projects": {
                    k: {"level": v.level, "recipe": v.recipe, "revision": v.revision}
                    for k, v in self.b.projects.items()
                },
            }
        owner = d.get("client", "cli")
        require(owner in ("codex", "claude", "cli", "other"))
        if op == "authorize_sweep":
            # Owner-presence grant for a bounded local experiment. Never persisted.
            name = d["pool"]
            require(
                owner == "cli"
                and name in self.rigs
                and len(self.rigs) == 1
                and self.b.ready(name)
            )
            policy = self.b.policy
            require(
                policy.parallel == 8
                and policy.rigs[name].limit == 8
                and policy.rigs[name].reserve == 1
            )
            require(
                not self.auth_lock.locked()
                and not self.b.active
                and all(ob.finished(j) for j in self.b.data["jobs"].values())
            )
            epoch = self.b.data["epoch"]
            async with self.auth_lock:
                ok = await self.auth(
                    f"beast-operator: allow six text benchmark batches on {name} for 15 minutes, up to 16 concurrent workers including the reserved stream"
                )
                require(ok and self.b.ready(name) and epoch == self.b.data["epoch"])
            key = secrets.token_hex(32)
            self.sweep = (
                key,
                name,
                epoch,
                time.monotonic() + 900,
                [8, 12, 16, 16, 12, 8],
            )
            return {"permit": key}
        if op == "capacity":
            if not self.b.data["on"] or self.b.closed:
                return {"available": 0, "disabled": True}
            estimates = (
                d.get("tasks", 1),
                d.get("solo_seconds"),
                d.get("overhead_seconds"),
            )
            ob.metrics.plan([], 0, *estimates)
            result = await self.b.capacity(self.client, self.rigs)
            result["plan"] = ob.metrics.plan(
                self.b.data["history"], result["available"], *estimates
            )
            return result
        if op == "diagnostics":
            require(owner == "cli")
            return self.b.diagnostics.report()
        if op == "compare":
            require(owner == "cli")
            row = ob.metrics.comparison(d["values"])
            self.b.data["comparisons"] = (self.b.data.get("comparisons", []) + [row])[
                -50:
            ]
            self.b.save()
            return row
        if op == "submit":
            req = d.get("request_id")
            if req is not None:
                require(isinstance(req, str) and re.fullmatch("[a-f0-9]{32}", req))
            width = d.get("sweep_width")
            if width is not None:
                require(
                    owner == "cli"
                    and self.sweep
                    and d.get("benchmark") is True
                    and d.get("rolling") is True
                    and d.get("ephemeral") is True
                )
                key, name, epoch, until, order = self.sweep
                require(
                    order
                    and type(width) is int
                    and width == order[0]
                    and secrets.compare_digest(d.get("permit", ""), key)
                )
                require(
                    isinstance(d["tasks"], list)
                    and len(d["tasks"]) == 16
                    and all(t.get("rig") == name for t in d["tasks"])
                )
                require(
                    req
                    and not any(
                        j["request_id"] == req for j in self.b.data["jobs"].values()
                    )
                )
                require(
                    time.monotonic() < until
                    and self.b.data["epoch"] == epoch
                    and self.b.ready(name)
                )
                require(
                    all(ob.finished(j) for j in self.b.data["jobs"].values())
                    and not any(not f.done() for f in self.b.active.values())
                )
            token = self.b.submit(
                d["tasks"],
                owner,
                req,
                benchmark=d.get("benchmark", False),
                rolling=d.get("rolling"),
                ephemeral=d.get("ephemeral", False),
            )
            if width is not None:
                order.pop(0)
                self.b.sweep_batch = (token, width, until, epoch)
            return {"batch": token, "tasks": len(d["tasks"])}
        token = d["batch"]
        job = self.b.job(token)
        # A capability plus the controller identity is required after reconnect.
        require(job["owner"] == owner)
        if op == "retire":
            require(owner == "cli")
            return self.b.retire(token)
        if op == "assess":
            return self.b.assess(
                token, d["id"], d["revision"], d["decision"], d.get("feedback", "")
            )
        if op == "outcome":
            return self.b.record(token, d["decision"], d["seconds"])
        if op == "cancel":
            return self.b.cancel(token)
        if op == "reply":
            return self.b.reply(token, d["question_id"], d["answer"])
        if op == "steer":
            return self.b.steer(token, d["id"], d["revision"], d["change"])
        if op == "patch":
            task = next((t for t in job["tasks"] if t["id"] == d["id"]), None)
            require(task and task["state"] == "review" and task["brief"]["level"] == 3)
            patch = task["proposal"]
            require(len(patch.encode()) <= 32000, "patch exceeds export limit")
            return {
                "untrusted_patch": patch,
                "base": task["base"],
                "parent": task["parent"],
            }
        require(op in ("status", "events"))
        wait = d.get("wait", 0)
        require(type(wait) is int and 0 <= wait <= 30)
        until = time.monotonic() + wait
        while time.monotonic() < until and not ob.finished(job):
            if op == "events" and self.b.events(token, d.get("after", 0)):
                break
            if any(x["state"] == "question" for x in job["tasks"]):
                break
            await asyncio.sleep(0.2)
        if op == "events":
            after = d.get("after", 0)
            rows = self.b.events(token, after)
            return {
                "events": rows[:32],
                "cursor": rows[min(31, len(rows) - 1)]["seq"] if rows else after,
                "gap": bool(rows and rows[0]["seq"] > after + 1),
                "done": ob.finished(job),
            }
        return self.b.status(token)


def permitted(h, config, write):
    return (
        bool(config.get("login"))
        and h.get("tailscale-user-login") == config["login"]
        and "https://" + h.get("host", "") == config["origin"]
        and (
            not write
            or (h.get("origin") == config["origin"] and h.get("x-operator") == "1")
        )
    )


def app(service, web=None):
    prefix = ""
    if web and "loopback_port" in web:
        require(
            type(web["loopback_port"]) is int and 1024 <= web["loopback_port"] <= 65535
        )
        require(re.fullmatch("[0-9a-f]{48}", web.get("proxy_path", "")))
        prefix = "/" + web["proxy_path"]

    assets = {
        prefix + "/" + f: Path(__file__).with_name("brand") / f
        for f in ("favicon.svg", "fonts/geist.woff2", "fonts/geist-mono.woff2")
    }

    async def route(req: Request):
        write = req.method == "POST"
        if web is not None and not permitted(req.headers, web, write):
            return JSONResponse({}, status_code=403)
        if not write:
            if web is None:
                return JSONResponse({}, status_code=404)
            if req.url.path in assets:
                return FileResponse(
                    assets[req.url.path],
                    headers={
                        "Cache-Control": "private, max-age=604800",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
            if req.url.path == prefix + "/":
                nonce = secrets.token_hex(16)
                text = (
                    Path(__file__)
                    .with_name("operator_watch.html")
                    .read_text()
                    .replace("NONCE", nonce)
                )
                return HTMLResponse(
                    text,
                    headers={
                        "Cache-Control": "no-store",
                        "Content-Security-Policy": f"default-src 'none'; connect-src 'self'; font-src 'self'; img-src 'self'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                        "Referrer-Policy": "no-referrer",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
            return JSONResponse(
                service.b.summary(), headers={"Cache-Control": "no-store"}
            )
        try:
            require(req.headers.get("content-type") == "application/json")
            size = int(req.headers.get("content-length", "0"))
            require(0 < size < 160000 and "transfer-encoding" not in req.headers)
            data = await asyncio.wait_for(req.json(), 5)
            if web is not None:
                require(isinstance(data, dict) and data.get("op") == "control")
            result = await service.rpc(data)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        except (
            KeyError,
            TypeError,
            ValueError,
            AttributeError,
            LookupError,
            RecursionError,
            TimeoutError,
        ):
            return JSONResponse(
                {
                    "error": "request denied: check policy, scope, task fields and revision"
                },
                status_code=400,
            )

    routes = [Route(prefix + "/rpc", route, methods=["POST"])]
    if web is not None:
        routes.extend([Route(prefix + "/", route), Route(prefix + "/summary", route)])
    if web is not None:
        routes.extend(Route(path, route) for path in assets)
    return Starlette(routes=routes)


class Server(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):
        yield


async def main(root):
    os.umask(0o077)
    require(os.environ.get("BEAST_OPERATOR") == "true")
    lock = open(root / "broker.lock", "a")  # noqa: ASYNC230, SIM115 - lifetime lock before loading state
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    store = ob.Ledger(root)
    policy, rigs = v1.settings(root)
    options = json.loads(v1.private(root / "host.json"))
    projects = ws.load(options.get("projects", {}))
    broker = ob.Broker(store, policy.model_dump(), projects)

    def configured():
        try:
            return (
                v1.settings(root) == (policy, rigs)
                and json.loads(v1.private(root / "host.json")) == options
            )
        except (OSError, ValueError, RuntimeError, TypeError):
            return False

    broker.guard = configured
    stamp = hashlib.sha256(
        json.dumps([policy.model_dump(), options, str(rigs)], sort_keys=True).encode()
    ).hexdigest()
    emergency = root / "STOP"
    if store.data.get("config") != stamp or emergency.exists():
        store.data["config"] = stamp
        broker.control("off")
        emergency.unlink(missing_ok=True)

    async def execute(files, recipe, valid):
        return await ws.execute(files, recipe, valid, options.get("executor"))

    async with v1.Operator(root).client(read_timeout=policy.timeout + 5) as client:
        service = Service(broker, client, rigs)
        servers = []
        for name, web in [("broker.sock", None), ("watch.sock", options.get("watch"))]:
            if name == "watch.sock" and not web:
                continue
            path = root / name
            path.unlink(missing_ok=True)
            port = web.get("loopback_port") if web else None
            config = uvicorn.Config(
                app(service, web),
                uds=None if port else str(path),
                host="127.0.0.1",
                port=port or 0,
                proxy_headers=False,
                ws="none",
                access_log=False,
                log_level="warning",
                lifespan="off",
                timeout_keep_alive=2,
                limit_concurrency=32,
            )
            servers.append(Server(config))
        stop = asyncio.Event()
        for sig in [signal.SIGTERM, signal.SIGINT]:
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)

        async def guard():
            while True:
                for name in ("broker.sock", "watch.sock"):
                    if (root / name).is_socket() and (
                        root / name
                    ).stat().st_mode & 0o077:
                        (root / name).chmod(0o600)
                unchanged = configured()
                if emergency.exists():
                    broker.control("off")
                    emergency.unlink(missing_ok=True)
                if not unchanged:
                    broker.control("off")
                    raise ValueError("operator configuration changed")
                await asyncio.sleep(1)

        tasks = [asyncio.create_task(server.serve()) for server in servers]
        tasks.extend(
            [
                asyncio.create_task(
                    broker.scheduler(
                        client, rigs, execute if options.get("builds") else None
                    )
                ),
                asyncio.create_task(stop.wait()),
                asyncio.create_task(guard()),
            ]
        )
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            broker.closed = True
            for j in broker.data["jobs"].values():
                broker.stop(j, "parked")
            broker.save()
            for task in tasks:
                task.cancel()
            await asyncio.gather(
                *tasks, *broker.active.values(), return_exceptions=True
            )
            lock.close()
