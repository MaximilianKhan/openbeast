"""Read-only fleet observer. One local writer, no control socket or remote actions."""

import argparse
import concurrent.futures
import fcntl
import json
import sys

if __package__:
    from . import hub_fleet as fleet
else:
    import hub_fleet as fleet
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import time
import urllib.request
from urllib.parse import urlsplit


class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("redirect refused")


def slot(data, expected):
    version = data["beast_slot"]
    model = data["model"]["id"]
    busy, total = (data["slots"][key] for key in ("busy", "total"))
    if (
        type(version) is not int
        or version not in (2, 3)
        or not all(type(i) is int for i in (busy, total))
        or not 0 <= busy <= total
        or total < 1
    ):
        raise ValueError("unknown slot contract")
    if data["healthy"] is not True:
        return "unhealthy", ""
    if model != expected or not expected:
        return "model mismatch", ""
    return "ok", f"v{version}  {busy}/{total} busy  {model}"


def fetch(url):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username is not None
        or u.path not in ("/api/slot", "/api/cluster")
        or u.query
        or u.fragment
    ):
        raise ValueError("invalid endpoint")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Direct())
    with opener.open(
        urllib.request.Request(url, headers={"Cache-Control": "no-cache"}), timeout=5
    ) as r:
        if r.status != 200 or int(r.headers.get("Age", "0")) > 60:
            raise ValueError("stale response")
        return json.loads(r.read(2097152))


def probe(c):
    try:
        if "url" in c:
            if (
                not c["url"].startswith("https://")
                or urlsplit(c["url"]).path != "/api/slot"
            ):
                return "invalid endpoint", ""
            return slot(fetch(c["url"]), c["expected"])
        if "smb" in c:
            session = subprocess.run(
                ["/usr/bin/smbutil", "statshares", "-m", c["smb"]],
                capture_output=True,
                timeout=5,
                check=True,
            )
            if b"SMB_VERSION" not in session.stdout:
                return "unknown", "session missing"
            return "ok", "SMB session"
        if "mount" in c:
            return ("ok", "mounted") if os.path.ismount(c["mount"]) else ("absent", "")
        with socket.create_connection((c["host"], c["port"]), 4):
            return "ok", "TCP reachable"
    except Exception as exc:
        return "unknown", type(exc).__name__


def tick(db, checks, now, check=probe):
    if not checks:
        raise ValueError("no checks")
    with concurrent.futures.ThreadPoolExecutor(8) as pool:

        def sample(item):
            name, c = item
            if "kind" in c:
                return {
                    k: (state, json.dumps(dict(kind=c["kind"], **fields)))
                    for k, (state, fields) in fleet.collect(name, c, fetch, now).items()
                }
            state, info = check(c)
            return {name: (state, info)}

        results = {}
        for batch in pool.map(sample, checks.items()):
            if results.keys() & batch.keys():
                raise ValueError("duplicate label")
            results.update(batch)
    with db:
        db.execute(
            "create table if not exists current(name text primary key, at integer, state text, detail text)"
        )
        db.execute(
            "create table if not exists events(id integer primary key autoincrement, at integer, name text, state text, acknowledged integer default 0)"
        )
        db.execute(
            "create table if not exists samples(at integer,name text,body text,primary key(at,name))"
        )
        db.execute("delete from samples where at<?", (now - 86400 * 7,))
        for name, (state, detail) in results.items():
            values = json.loads(detail) if detail.startswith("{") else {}
            metrics = {
                k: v
                for k, v in values.items()
                if k
                in ("cpu", "gpu", "ram", "disk", "mem", "free", "temp", "watts", "swap")
            }
            if state == "ok" and detail.startswith("v") and " busy " in detail:
                metrics["busy"] = int(detail.split()[1].split("/")[0])
            if metrics:
                db.execute(
                    "insert or replace into samples values(?,?,?)",
                    (now, name, json.dumps(metrics)),
                )
        previous = dict(db.execute("select name,state from current"))
        db.execute("delete from current")
        for name, (state, detail) in results.items():
            if previous.get(name, "ok") != state:
                db.execute(
                    "insert into events(at,name,state) values(?,?,?)",
                    (now, name, state),
                )
            db.execute(
                "insert into current values(?,?,?,?)", (name, now, state, detail)
            )
        db.execute(
            "delete from events where acknowledged=1 and at < ?", (now - 30 * 86400,)
        )


def report(db, checks, now):
    data = fleet.read(db, now, 0)
    rows = data["rows"]
    expected = set()
    for name, c in checks.items():
        if c.get("kind") == "cluster":
            expected.update(c["nodes"])
            expected.update(a + " / " + b for a, b in c.get("links", []))
        else:
            expected.add(name)
    good = {r["name"] for r in rows} == expected
    bad = sum(r["state"] != "ok" for r in rows)
    print(
        f"BEAST-HUB   {len(rows) - bad}/{len(rows)} checks OK   ·   sampled {now - min((r['at'] for r in rows), default=now)}s ago"
    )
    if not good:
        print("Waiting for updated inventory")
    for r in sorted(
        rows, key=lambda r: (r["state"] == "ok", r.get("kind", ""), r["name"])
    ):
        info = r.get("info", "")
        for k, unit in [
            ("cpu", "%"),
            ("ram", "%"),
            ("gpu", "%"),
            ("mem", "%"),
            ("disk", "%"),
            ("free", "GB"),
            ("temp", "°C"),
            ("watts", "W"),
            ("swap", "GiB"),
        ]:
            if k in r:
                info += f" {k} {r[k]}{unit}"
        if "lanes" in r:
            info = f"{r['lanes']}/2 lanes"
        if r.get("success"):
            info = f"last success {(now - r['success']) // 60}m ago"
        if r.get("reason"):
            info += " " + r["reason"]
        color = (
            ("\033[92m" if r["state"] == "ok" else "\033[93m")
            if sys.stdout.isatty()
            else ""
        )
        reset = "\033[0m" if color else ""
        print(f"{r['name']:23} {color}{r['state']:11}{reset} {info.strip()}")
    return int(not good or bad > 0)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["tick", "status", "ack", "history", "watch", "serve"]
    )
    parser.add_argument("event", nargs="?", type=int)
    parser.add_argument(
        "--home", type=Path, default=Path.home() / ".local/state/beast-hub"
    )
    a = parser.parse_args()
    checks = json.loads((a.home / "checks.json").read_text())
    if a.command == "serve":
        return fleet.serve(a.home)
    if a.command == "watch":
        return fleet.watch(a.home)
    if a.command == "history":
        for e in fleet.snapshot(a.home, 0)["events"]:
            print(
                e["id"],
                time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(e["at"])),
                e["name"],
                e["state"],
                "ack" if e["ack"] else "",
            )
        return 0
    now = int(time.time())
    with sqlite3.connect(a.home / "hub.db") as db:
        if a.command == "tick":
            with (a.home / "lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                tick(db, checks, now)
            return 0
        if a.command == "ack":
            return int(
                not db.execute(
                    "update events set acknowledged=1 where id=?", (a.event,)
                ).rowcount
            )
        return report(db, checks, now)


if __name__ == "__main__":
    raise SystemExit(main())
