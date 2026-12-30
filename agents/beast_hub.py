"""Read-only fleet observer. One local writer, no control socket or remote actions."""

import argparse
import concurrent.futures
import fcntl
import json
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


def probe(c):
    try:
        if "url" in c:
            u = urlsplit(c["url"])
            if (
                u.scheme != "https"
                or not u.hostname
                or u.username is not None
                or u.path != "/api/slot"
                or u.query
                or u.fragment
            ):
                return "invalid endpoint", ""
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), Direct()
            )
            req = urllib.request.Request(
                c["url"], headers={"Cache-Control": "no-cache"}
            )
            with opener.open(req, timeout=5) as r:
                if r.status != 200 or int(r.headers.get("Age", "0")) > 60:
                    return "stale response", ""
                return slot(json.loads(r.read(131073)), c["expected"])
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
        results = dict(zip(checks, pool.map(check, checks.values())))
    with db:
        db.execute(
            "create table if not exists current(name text primary key, at integer, state text, detail text)"
        )
        db.execute(
            "create table if not exists events(id integer primary key autoincrement, at integer, name text, state text, acknowledged integer default 0)"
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
    rows = list(db.execute("select name,at,state,detail from current order by name"))
    good = {r[0] for r in rows} == set(checks)
    for name, at, state, detail in rows:
        if not 0 <= now - at <= 150:
            state, detail = "stale", ""
        print(f"{name:18} {state:16} {now - at:4}s  {detail}")
        good &= state == "ok"
    for row in db.execute(
        "select id,datetime(at,'unixepoch'),name,state from events where acknowledged=0 order by id desc limit 20"
    ):
        print("event UTC", *row)
    return 0 if good else 1


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["tick", "status", "ack"])
    parser.add_argument("event", nargs="?", type=int)
    parser.add_argument(
        "--home", type=Path, default=Path.home() / ".local/state/beast-hub"
    )
    a = parser.parse_args()
    checks = json.loads((a.home / "checks.json").read_text())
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
