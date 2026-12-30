#!/usr/bin/env python3
"""Owner shortcut for a configured beast-operator v2 broker. Never starts a broker."""

import argparse
import http.client
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

if __package__:
    from . import bop_tui
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import bop_tui

OP = Path(__file__).resolve().with_name("beast-operator.sh")


def run(*args, payload=None):
    result = subprocess.run(
        [str(OP), *args],
        capture_output=True,
        input=payload,
        timeout=2 if args == ("status", "--local") else 65,
        check=True,
    )
    return json.loads(result.stdout)


def state():
    return run("status", "--local")


def show(snapshot):
    print("beast-operator  ·  global " + ("ON" if snapshot["enabled"] else "OFF"))
    for name, pool in snapshot["pools"].items():
        mode = pool["mode"]
        if pool["enabled"]:
            mode = "enabled"
        elif mode == "on":
            mode = "selected, inactive"
        print(f"  {name}  ·  {mode}  ·  {pool['active']} active")


def enable():
    current = state()
    if len(current["pools"]) != 1:
        raise ValueError("Use explicit beast-operator controls for multiple pools.")
    name, pool = next(iter(current["pools"].items()))
    if pool["mode"] not in ("off", "on"):
        raise ValueError(f"Pool is {pool['mode']}. No override attempted.")
    if pool["mode"] == "off":
        print(f"Approve selection of {name} on the controller.", flush=True)
        run("on", "--pool", name)
        current = state()
    if set(current["pools"]) != {name} or current["pools"][name]["mode"] != "on":
        raise ValueError("Pool selection changed. Stopping.")
    if not current["enabled"]:
        print("Approve global delegation on the controller.", flush=True)
        run("on")
    return name


ERRORS = (
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    OSError,
    subprocess.SubprocessError,
)


class LocalConnection(http.client.HTTPConnection):
    """A dashboard refresh can only read from the broker's local socket."""

    def connect(self):
        root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(1)
        self.sock.connect(str(root / "openbeast/v2/broker.sock"))


def snapshot(*, probe=False):
    conn = LocalConnection("localhost")
    try:
        if probe:
            conn.connect()
            conn.sock.settimeout(5)
        conn.request(
            "POST",
            "/rpc",
            json.dumps({"op": "capacity" if probe else "local", "client": "cli"}),
            {"Content-Type": "application/json"},
        )
        res = conn.getresponse()
        if res.status != 200:
            raise RuntimeError("Broker refused status")
        return json.loads(res.read(1024 * 1024))
    except http.client.HTTPException as e:
        raise RuntimeError("Broker unavailable") from e
    finally:
        conn.close()


def needs_probe(data):
    now = time.time()
    return data.get("enabled") and any(
        p.get("enabled")
        and p.get("mode") == "on"
        and not p.get("cooldown")
        and not 0 <= now - (p.get("last_sample") or {}).get("at", 0) < 3
        for p in data["pools"].values()
    )


def refresh_capacity():
    # The broker rechecks policy, holds, cooldown and evaluation before discovery.
    try:
        snapshot(probe=True)
    except (*ERRORS, RuntimeError):
        pass  # The cached reading ages out. Never substitute zero busy.


class LiveStatus:
    def __init__(self):
        self.pending = None
        self.due = 0

    def __call__(self):
        data = snapshot()
        if (
            time.monotonic() >= self.due
            and needs_probe(data)
            and (self.pending is None or not self.pending.is_alive())
        ):
            self.due = time.monotonic() + 3
            self.pending = threading.Thread(target=refresh_capacity, daemon=True)
            self.pending.start()
        return with_trial(data)


def report():
    data = state()
    if needs_probe(data):
        refresh_capacity()
        data = state()
    return with_trial(data)


def with_trial(data):
    """Read a local optional trial without contacting the server or exposing task text."""
    root = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        / "openbeast/v2/trial"
    )

    def read(name, lines=False):
        path = root / name
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o022
            or info.st_size > 262144
        ):
            raise ValueError("invalid trial file")
        raw = path.read_text()
        if lines:
            return [json.loads(line) for line in raw.splitlines() if line.strip()]
        return json.loads(raw)

    def number(value):
        if type(value) is not int or not 0 <= value < 2**34:
            raise ValueError("invalid count")
        return value

    try:
        if not root.is_dir():
            return data
        schedule = read("schedule.json")
        progress = read("progress.json")
        start, end = number(progress["start"]), number(progress["end"])
        now = time.time()
        if now > end + 3600 or now < start or schedule["start"] != start:
            return data
        rows = progress["batches"]
        phase = progress["phase"]
        if phase not in ("running", "stopped", "finished"):
            raise ValueError("invalid phase")
        completed = {number(b["index"]) for b in rows}
        windows = [(number(w["at"]), number(w["workers"])) for w in schedule["windows"]]
        last = rows[-1] if rows else None
        next_window = next(
            (
                (at, n)
                for i, (at, n) in enumerate(windows)
                if i not in completed and at > now
            ),
            None,
        )
        if (root / "STOP").exists():
            phase = "stopped"
        result = {
            "start": start,
            "end": end,
            "heartbeat": number(progress["heartbeat"]),
            "phase": phase,
            "rounds": len(rows),
            "correct": sum(number(b["correct"]) for b in rows),
            "tasks": sum(number(b["size"]) for b in rows),
            "next": next_window,
            "last": None,
        }
        if (root / "run.log").exists():
            sent = next(
                (
                    item
                    for item in reversed(read("run.log", lines=True))
                    if item["kind"] == "sent"
                ),
                None,
            )
            if sent:
                result["batch_active"] = any(
                    j["ref"] == sent.get("ref")
                    and any(s not in bop_tui.DONE for s in j["states"])
                    for j in data.get("jobs", [])
                )
        if last:
            duration = float(last["seconds"])
            if not 0 <= duration < 86400:
                raise ValueError("invalid duration")
            result["last"] = {
                "correct": number(last["correct"]),
                "size": number(last["size"]),
                "seconds": duration,
                "retries": number(last["retries"]),
            }
        if (root / "health.json").exists():
            health = read("health.json")
            result["checked"] = number(health["checked"])
            result["healthy"] = health["state"] == "healthy"
        data["trial"] = result
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        OverflowError,
        RecursionError,
    ):
        data["trial"] = {"phase": "unknown"}
    return data


def experiment(args):
    compare = args[0] == "compare"
    parser = argparse.ArgumentParser(
        prog="bop " + args[0],
        description=(
            "Use identical briefs, inputs and acceptance checks in two fresh sessions. Alternate which runs first. Count all frontier tokens and wall seconds including review, retries and integration. Rate assisted quality against solo. Saves only numbers and the verdict."
            if compare
            else "Estimate cost for independent tasks using enabled pools. Requires BEAST_OPERATOR=true. No jobs submitted."
        ),
    )
    parser.add_argument("--solo-seconds", type=int, required=True)
    if compare:
        parser.add_argument("--assisted-seconds", type=int, required=True)
        parser.add_argument("--solo-tokens", type=int, required=True)
        parser.add_argument("--assisted-tokens", type=int, required=True)
        parser.add_argument(
            "--quality", choices=["equal", "better", "worse"], required=True
        )
    else:
        parser.add_argument("--tasks", type=int, default=1)
        parser.add_argument("--overhead-seconds", type=int, required=True)
    values = vars(parser.parse_args(args[1:]))
    if compare:
        result = run("compare", payload=json.dumps(values).encode())
    else:
        result = run(
            "capacity",
            *(
                a
                for k, v in values.items()
                for a in ("--" + k.replace("_", "-"), str(v))
            ),
        )
        result = result.get(
            "plan",
            {"recommendation": "local", "disabled": result.get("disabled", False)},
        )
    print(json.dumps(result, indent=2))


def main(args):
    try:
        if args == ["diagnostics"]:
            print(json.dumps(run("diagnostics"), indent=2))
            return 0
        if args[:1] in (["compare"], ["plan"]):
            experiment(args)
            return 0
        if args in (["status", "--once"], ["status", "--json"]):
            data = report()
            print(
                json.dumps(data, indent=2)
                if args[-1] == "--json"
                else bop_tui.render(
                    data,
                    *shutil.get_terminal_size(),
                    color=sys.stdout.isatty() and "NO_COLOR" not in os.environ,
                    live=False,
                )
            )
            return 0
        if (
            args == ["status"]
            and sys.stdin.isatty()
            and sys.stdout.isatty()
            and os.getenv("TERM") != "dumb"
        ):
            bop_tui.dashboard(LiveStatus())
            return 0
    except ERRORS:
        print(
            "Operator unavailable or request denied. Check the broker, client flag and arguments.",
            file=sys.stderr,
        )
        return 1
    if args not in ([], ["status"], ["on"], ["off"]):
        print(
            "Usage: bop [on|off|status [--once|--json]|plan|compare|diagnostics]",
            file=sys.stderr,
        )
        return 2
    failed = False
    name = None
    try:
        if args == ["off"]:
            # The broker can request a stop even when its socket is unavailable.
            run("off")
        elif args == ["on"]:
            name = enable()
    except ERRORS as exc:
        failed = True
        print("Change unconfirmed.", exc, file=sys.stderr)
    try:
        final = report() if args == ["status"] else state()
        show(final)
        if args == ["status"]:
            for label, pool in final["pools"].items():
                print(f"  {label}  ·  {bop_tui.stream_line(pool, time.time(), 100)}")
        if name and not (final["enabled"] and final["pools"][name]["enabled"]):
            failed = True
        if args == ["off"] and (
            final["enabled"]
            or any(p["enabled"] or p["active"] for p in final["pools"].values())
        ):
            failed = True
        return int(failed)
    except ERRORS:
        print("Broker unavailable. State unknown.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
