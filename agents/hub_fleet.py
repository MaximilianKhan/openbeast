"""Optional read-only collectors. Persist only normalized telemetry."""

import json
import math
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path


def pct(n):
    if type(n) not in (int, float) or not math.isfinite(n) or not 0 <= n <= 100:
        raise ValueError("invalid percentage")
    return round(n, 1)


def cluster(doc, c, now):
    if not -5 <= now - doc["generated_at"] <= 90:
        raise ValueError("expired")
    rows = {}
    for name in c["nodes"]:
        hits = [n for n in doc["nodes"] if n["name"] == name]
        try:
            (n,) = hits
            if n["state"] != "up" or not 0 <= n["last_ok_age_s"] <= 90:
                raise ValueError("expired")
            g = n["gpu"]
            metrics = dict(
                cpu=pct(n["cpu"]["util_pct"]),
                ram=pct(n["ram"]["pct"]),
                gpu=pct(g["util_pct"]),
                disk=pct(n["disk"]["pct"]),
                free=round(n["disk"]["free_b"] / 1e9, 1),
                mem=pct(g["mem_pct"]),
                temp=int(g["temp_c"]),
                watts=round(g["power_w"]),
                unified=bool(g["unified"]),
            )
            rows[name] = ("ok", metrics)
        except (TypeError, KeyError, ValueError, OverflowError):
            rows[name] = ("unknown", {})
    for a, b in c.get("links", []):
        edges = [e for e in doc["ring"]["edges"] if {e["a"], e["b"]} == {a, b}]
        lanes = edges[0]["lanes"] if len(edges) == 1 else []
        up = sum(l["state"] == "up" and l.get("reply") is True for l in lanes)
        verified = up == len(lanes) == 2 and rows[a][0] == rows[b][0] == "ok"
        rows[a + " / " + b] = ("ok" if verified else "unverified", {"lanes": up})
    return rows


def cmd(*args):
    return subprocess.check_output(
        args, timeout=7, text=True, stderr=subprocess.DEVNULL
    )


def volume(path):
    if path != "/System/Volumes/Data" and not os.path.ismount(path):
        return "absent", {}
    # Darwin statvfs can wrap SMB counts at 2**32 blocks.
    fields = cmd("/bin/df", "-Pk", path).splitlines()[-1].split()
    if fields[-1] != path:
        raise ValueError("unexpected mount")
    total, used, free = map(int, fields[-5:-2])
    if not 0 <= free <= total or used < 0:
        raise ValueError("invalid size")
    return "ok", dict(
        disk=pct(100 * used / (used + free)),
        free=round(free * 1024 / 1e9, 1),
        total=round(total * 1024 / 1e9, 1),
    )


def mini():
    top = cmd("/usr/bin/top", "-l", "2", "-s", "1", "-n", "0")
    idle = float(re.findall(r"([\d.]+)% idle", top)[-1])
    unused, unit = re.findall(r"([\d.]+)([KMG]) unused", top)[-1]
    total = int(cmd("/usr/sbin/sysctl", "-n", "hw.memsize"))
    pressure = int(cmd("/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"))
    swap = float(
        re.search(r"used = ([\d.]+)M", cmd("/usr/sbin/sysctl", "-n", "vm.swapusage"))[1]
    )
    return ("ok" if pressure == 1 else "pressure"), dict(
        cpu=pct(100 - idle),
        ram=pct(100 * (1 - float(unused) * 1024 ** (" KMG".index(unit)) / total)),
        swap=round(swap / 1024, 1),
    )


def backup(c, now):
    ok = Path(c["ok"])
    fail = Path(c["failed"]) if c.get("failed") else None
    ts = int(ok.stat().st_mtime) if ok.exists() else 0
    data = {"success": ts}
    if fail and fail.exists() and fail.stat().st_mtime > ts:
        data["failure"] = int(fail.stat().st_mtime)
        if fail.read_text()[:128].strip().endswith("NAS reserve"):
            data["reason"] = "NAS reserve"
        return "failed", data
    return ("ok" if 0 <= now - ts <= c["hours"] * 3600 else "overdue"), data


def collect(name, c, get, now):
    k = c.get("kind")
    expected = [name]
    if k == "cluster":
        expected = c["nodes"] + [a + " / " + b for a, b in c.get("links", [])]
    try:
        if k == "cluster":
            return cluster(get(c["cluster"]), c, now)
        if k == "volume":
            return {name: volume(c["path"])}
        if k == "mini":
            return {name: mini()}
        if k == "backup":
            return {name: backup(c, now)}
        if k == "service":
            listing = cmd("/bin/launchctl", "list", c["label"])
            return {
                name: ("ok" if re.search(r'"PID" = \d+;', listing) else "stopped", {})
            }
        raise ValueError("unknown collector")
    except Exception as exc:
        return {n: ("unknown", {"reason": type(exc).__name__}) for n in expected}


def read(db, now, minutes=60):
    rows = []
    for name, at, state, detail in db.execute(
        "select name,at,state,detail from current order by name"
    ):
        if not 0 <= now - at <= 150:
            state, detail = "stale", ""
        payload = json.loads(detail) if detail.startswith("{") else {"info": detail}
        rows.append(dict(name=name, at=at, state=state, **payload))
    events = [
        dict(id=i, at=t, name=n, state=s, ack=ack)
        for i, t, n, s, ack in db.execute(
            "select id,at,name,state,acknowledged from events order by id desc limit 50"
        )
    ]
    history = {}
    for name, t, body in db.execute(
        "select name,at,body from samples where at>=? order by at",
        (now - 60 * minutes,),
    ):
        history.setdefault(name, []).append([t, json.loads(body)])
    return dict(now=now, rows=rows, events=events, history=history)


def snapshot(home, minutes):
    with sqlite3.connect((home / "hub.db").as_uri() + "?mode=ro", uri=True) as db:
        db.execute("begin")
        data = read(db, int(time.time()), minutes)
    checks = json.loads((home / "checks.json").read_text())
    kinds = {}
    for name, c in checks.items():
        if c.get("kind") == "cluster":
            kinds.update({n: "cluster" for n in c["nodes"]})
            kinds.update({a + " / " + b: "link" for a, b in c.get("links", [])})
        else:
            kinds[name] = "slot" if "url" in c else c.get("kind", "transport")
    keep = []
    for row in data["rows"]:
        if row["name"] in kinds:
            row["kind"] = kinds.pop(row["name"])
            keep.append(row)
    keep.extend(
        dict(name=n, kind=k, state="missing", at=data["now"]) for n, k in kinds.items()
    )
    data["rows"] = keep
    return data


def serve(home):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    cfg = json.loads((home / "web.json").read_text())
    host = cfg["host"]
    owner = cfg["login"]
    if not owner or not host:
        raise ValueError("owner and host required")
    root = Path(__file__).parent

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get_all("Host") != [host] or self.headers.get_all(
                "Tailscale-User-Login"
            ) != [owner]:
                self.send_error(403)
                return
            if self.path in ("/", "/hub.js", "/hub.css"):
                file, mime = {
                    "/": ("hub.html", "text/html"),
                    "/hub.js": ("hub.js", "text/javascript"),
                    "/hub.css": ("hub.css", "text/css"),
                }[self.path]
                body = (root / file).read_bytes()
            elif self.path in ("/api/60", "/api/360", "/api/1440"):
                mime = "application/json"
                body = json.dumps(
                    snapshot(home, int(self.path.split("/")[-1])), allow_nan=False
                ).encode()
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    ThreadingHTTPServer(("127.0.0.1", cfg["port"]), Handler).serve_forever()


def watch(home):
    import curses
    import textwrap

    def screen(win):
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        win.timeout(3000)
        if curses.has_colors():
            for index, color in enumerate(
                (curses.COLOR_GREEN, curses.COLOR_YELLOW, curses.COLOR_CYAN), 1
            ):
                curses.init_pair(index, color, curses.COLOR_BLACK)
        tab = offset = 0
        while True:
            data = snapshot(home, 0)
            rows = data["rows"]
            faults = [r for r in rows if r["state"] != "ok"]
            height, width = win.getmaxyx()
            win.erase()

            def write(y, msg, color):
                if 0 <= y < height and width > 2:
                    win.addnstr(
                        y,
                        0,
                        msg,
                        width - 1,
                        curses.color_pair(color) if curses.has_colors() else 0,
                    )

            write(
                0,
                f"BEAST-HUB   {len(rows) - len(faults)}/{len(rows)} OK   {time.strftime('%H:%M:%S')}   {data['now'] - min((r['at'] for r in rows), default=data['now'])}s old",
                2 if faults else 1,
            )
            write(
                1,
                [
                    "01  COMPUTE + ACTIVE ISSUES",
                    "02  STORAGE + SERVICES",
                    "03  EVENT HISTORY",
                ][tab],
                3,
            )
            lines = []

            def add(text, color):
                for line in textwrap.wrap(
                    text, width=max(width - 2, 5), subsequent_indent="  "
                ):
                    lines.append((line, color))

            if tab == 2:
                for e in data["events"]:
                    add(
                        time.strftime("%m/%d %H:%M", time.localtime(e["at"]))
                        + "  "
                        + e["name"]
                        + "  "
                        + e["state"],
                        1 if e["state"] == "ok" else 2,
                    )
            else:
                for r in sorted(
                    rows,
                    key=lambda r: (r["state"] == "ok", r.get("kind", ""), r["name"]),
                ):
                    compute = r.get("kind") in ("mini", "cluster", "slot", "link") or r[
                        "name"
                    ] in (
                        "spark-hydra",
                        "RTX inference",
                    )
                    if tab == 0 and not compute and r["state"] == "ok":
                        continue
                    if tab == 1 and compute:
                        continue
                    info = r.get("info", r.get("reason", ""))
                    for k, u in (
                        ("cpu", "%"),
                        ("gpu", "%"),
                        ("ram", "%"),
                        ("temp", "C"),
                        ("watts", "W"),
                        ("free", "GB"),
                        ("swap", "GiB"),
                        ("lanes", "/2"),
                    ):
                        if k in r:
                            info += f" {k} {r[k]}{u}"
                    if r.get("success"):
                        info += f" last good {(data['now'] - r['success']) // 60}m ago"
                    add(
                        f"{r['name']:<20} {r['state']:<8} {info.strip()}",
                        1 if r["state"] == "ok" else 2,
                    )
            page = max(1, height - 5)
            offset = min(max(offset, 0), max(len(lines) - page, 0))
            for i, (msg, color) in enumerate(lines[offset : offset + page]):
                write(i + 3, msg, color)
            write(height - 1, "1 Fleet  2 Services  3 History  ↑↓ Scroll  q Quit", 3)
            key = win.getch()
            if key in (ord("q"), 27):
                return
            if key in (49, 50, 51):
                tab, offset = key - 49, 0
            if key in (curses.KEY_UP, ord("k")):
                offset -= 1
            if key in (curses.KEY_DOWN, ord("j")):
                offset += 1

    try:
        curses.wrapper(screen)
    except KeyboardInterrupt:
        pass
