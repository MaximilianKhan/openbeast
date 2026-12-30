#!/usr/bin/env python3
"""Owner shortcut for a configured beast-operator v2 broker. Never starts a broker."""

import json
import subprocess
import sys
from pathlib import Path

OP = Path(__file__).resolve().with_name("beast-operator.sh")


def run(*args):
    result = subprocess.run(
        [str(OP), *args], capture_output=True, timeout=65, check=True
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


def main(args):
    if args not in ([], ["status"], ["on"], ["off"]):
        print("Usage: bop [on|off|status]", file=sys.stderr)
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
        final = state()
        show(final)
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
