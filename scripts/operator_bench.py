"""Matched OpenBeast regression-test benchmark. Model output is data only."""

import argparse
import asyncio
import hashlib
import inspect
import json
import os
import random
import secrets
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agents import beast_operator as base
from agents import op_client
from scripts import bop_tui

# Each tuple specifies a plausible change to a production function. Hidden
# witnesses in tests prove the mutant is distinguishable before using it.
TASKS = [
    ("safe", "allow ASCII DEL unchanged"),
    ("seconds", "show 60 seconds as 60.0s"),
    ("fits", "count characters instead of UTF-8 bytes"),
    ("trend", "use floor instead of rounding to the nearest bar"),
    ("safe", "replace a newline by a space"),
    ("seconds", "show 3600 seconds as 60m00s"),
    ("fits", "forget the 512 byte safety margin"),
    (
        "trend",
        "use the last value instead of the maximum as scale, clamping indices to 7",
    ),
    ("safe", "replace non-ASCII characters with spaces instead of ?"),
    (
        "seconds",
        "round the seconds field half up instead of truncating in the minute display",
    ),
    ("fits", "use strict less-than rather than inclusive comparison"),
    ("trend", "normalize with max(values)+1 instead of max(values) on positive peaks"),
    ("safe", "treat ASCII space as invalid and remove it"),
    ("seconds", "show leftover seconds too in the hour display"),
    ("fits", "forget the requested output tokens"),
    ("trend", "use half-up rounding instead of Python tie-to-even rounding"),
]
FUNCTIONS = {
    "safe": bop_tui.safe,
    "seconds": bop_tui.seconds,
    "trend": bop_tui.trend,
    "fits": base.fits,
}
DOMAIN = {
    "safe": "string up to 20 characters",
    "seconds": "finite number from 0 through 7200",
    "trend": "nonempty list of up to 12 integers from 0 to 20",
    "fits": "[text of up to 20 characters, positive output tokens <=128, positive budget <=1024]. Use one message with text as content.",
}


FITS_SHAPE = 'Use a flat JSON array for x, never a request object. Shape only: {"x":["abc",4,800],"expected":true}. Choose your own distinguishing values.'


def briefs():
    rows = []
    for i, (name, bug) in enumerate(TASKS):
        rows.append(
            {
                "id": f"case{i}",
                "question": f"Write a regression case that catches this proposed change to {name}: {bug}. Input x is a {DOMAIN[name]}.",
                "context": inspect.getsource(FUNCTIONS[name]),
                **({"example": FITS_SHAPE} if name == "fits" else {}),
                "work_kind": "debugging",
                "effort": "review",
                "check": 'Return only JSON {"x":input,"expected":original_return_value}. Your test must distinguish the change. No code, imports, tools or Markdown.',
            }
        )
    return rows


def fingerprint():
    return hashlib.sha256(
        (json.dumps(briefs(), sort_keys=True) + inspect.getsource(judge)).encode()
    ).hexdigest()


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON field")
    return result


def judge(index, raw):
    """Return a bounded diagnostic. Never reflect candidate data into instructions."""
    try:
        if not isinstance(raw, str) or len(raw) > 4000:
            return "Invalid answer length."
        obj = json.loads(raw, object_pairs_hook=unique_object)
        if not isinstance(obj, dict) or set(obj) != {"x", "expected"}:
            return "Use only x and expected keys."
        x = obj["x"]
        name = TASKS[index][0]
        if name == "safe":
            if type(x) != str or len(x) > 20:
                return "Use a short string."
            x.encode()
            correct = bop_tui.safe(x)
            mutant = {
                0: "".join(c if " " <= c <= "\x7f" else "?" for c in x),
                4: bop_tui.safe(x.replace("\n", " ")),
                8: "".join(" " if ord(c) > 127 else bop_tui.safe(c) for c in x),
                12: bop_tui.safe(x.replace(" ", "")),
            }[index]
        elif name == "seconds":
            if type(x) not in (float, int) or not 0 <= x <= 7200:
                return "Supply a finite duration in range."
            correct = bop_tui.seconds(x)
            mutant = {
                1: "60.0s" if x == 60 else correct,
                5: "60m00s" if x == 3600 else correct,
                9: f"{int(x // 60)}m{int(x % 60 + 0.5):02}s"
                if 60 <= x < 3600
                else correct,
                13: correct + f"{int(x % 60):02}s" if x >= 3600 else correct,
            }[index]
        elif name == "fits":
            if type(x) != list or len(x) != 3:
                return FITS_SHAPE
            text, n, b = x
            if (
                type(text) != str
                or len(text) > 20
                or type(n) != int
                or type(b) != int
                or not 1 <= n <= 128
                or not 1 <= b <= 1024
            ):
                return "Check input bounds."
            correct = base.fits({"messages": [{"content": text}], "max_tokens": n}, b)
            length = len(text.encode())
            mutant = {
                2: len(text) + n + 512 <= b,
                6: length + n <= b,
                10: length + n + 512 < b,
                14: length + 512 <= b,
            }[index]
        else:
            if (
                type(x) != list
                or not 1 <= len(x) <= 12
                or any(type(v) != int or not 0 <= v <= 20 for v in x)
            ):
                return "Check the integer list bounds."
            correct = bop_tui.trend(x)
            scale = (x[-1] if index == 7 else max(x) + (index == 11)) or 1
            rounding = {3: int, 15: lambda v: int(v + 0.5)}.get(index, round)
            mutant = "".join("▁▂▃▄▅▆▇█"[min(7, rounding(v * 7 / scale))] for v in x)
        if type(correct) != type(obj["expected"]) or correct != obj["expected"]:
            return "The expected field disagrees with the original function. Recalculate it."
        return (
            ""
            if correct != mutant
            else "That input passes both versions. Choose a distinguishing boundary case."
        )
    except (TypeError, ValueError, KeyError, RecursionError, OverflowError):
        return "Invalid JSON or input. Return the required JSON object."


def solo(data):
    if data["fingerprint"] != fingerprint() or set(data["answers"]) != {
        r["id"] for r in briefs()
    }:
        raise ValueError("Need exactly the same source and all sixteen answers")
    return sum(
        not judge(i, json.dumps(data["answers"][r["id"]]))
        for i, r in enumerate(briefs())
    )


async def run(rpc, rig, mode, width, seed, repair, permit=None):
    peak = 0
    start = time.monotonic()
    original = await rpc("local")

    def enabled(s):
        p = s["pools"].get(rig, {})
        return (
            s["enabled"]
            and p.get("enabled")
            and p["mode"] == "on"
            and s["generation"] == original["generation"]
        )

    if not enabled(original):
        raise ValueError("Requested pool is unavailable")
    work = briefs()
    random.Random(seed).shuffle(work)
    groups = (
        [work]
        if mode == "rolling"
        else [work[i : i + width] for i in range(0, len(work), width)]
    )
    first = set()
    passed = set()
    repaired = set()
    tokens = 0
    review = 0
    incomplete = 0
    first_errors = {}
    final_errors = {}
    single = 0
    extra = 0
    for group in groups:
        if not enabled(await rpc("local")):
            raise ValueError("Policy changed")
        capacity = await rpc("capacity", tasks=width)
        pool = capacity["rigs"].get(rig, {})
        if (
            min(capacity["available"], pool.get("available", 0))
            < (min(width, 8) if permit else width)
            or (permit and (pool.get("total", 0) < width or pool.get("shared")))
            or pool.get("busy")
            or pool.get("queued")
        ):
            raise ValueError("Insufficient quiet capacity. Repeat this arm later.")
        receipt = await rpc(
            "submit",
            tasks=[dict(t, rig=rig) for t in group],
            rolling=mode == "rolling",
            benchmark=True,
            request_id=secrets.token_hex(16),
            **(
                {"sweep_width": width, "permit": permit, "ephemeral": True}
                if permit
                else {}
            ),
        )
        batch = receipt["batch"]
        try:
            done = set()
            elapsed = 0.0
            while True:
                s = await rpc("status", batch=batch, wait=2)
                if not enabled(await rpc("local")):
                    raise ValueError("Policy changed")
                sent = False
                for row in s["results"]:
                    key = row["id"]
                    if key in done or row["state"] != "review":
                        continue
                    t = time.monotonic()
                    error = (
                        "Truncated response."
                        if row["truncated"]
                        else judge(int(key[4:]), row["untrusted_text"])
                    )
                    if key not in repaired and error:
                        first_errors[key] = error
                    if key not in repaired and not error and row.get("turns") == 1:
                        single += 1
                    decision = "accepted" if not error else "rejected"
                    if (
                        error
                        and repair
                        and key not in repaired
                        and s["deadline"] - time.time() > 10
                    ):
                        decision = "repair"
                        repaired.add(key)
                        sent = True
                    else:
                        done.add(key)
                        if error:
                            final_errors[key] = error
                        if not error:
                            passed.add(key)
                            if key not in repaired:
                                first.add(key)
                    elapsed += time.monotonic() - t
                    await rpc(
                        "assess",
                        batch=batch,
                        id=key,
                        revision=row["revision"],
                        decision=decision,
                        feedback=error if decision == "repair" else "",
                    )
                if s["done"] and not sent:
                    break
            extra += sum(
                max(0, r.get("turns", 0) - 1 - int(r["id"] in repaired))
                for r in s["results"]
            )
            peak = max(peak, s.get("peak", 0))
            for row in s["results"]:
                if row["id"] not in done:
                    final_errors[row["id"]] = row["state"]
            incomplete += len(group) - len(done)
            tokens += sum(r["completion_tokens"] for r in s["results"])
            review += elapsed
            if any(t["state"] == "review" for t in s["results"]):
                await rpc(
                    "outcome",
                    batch=batch,
                    decision="accepted"
                    if all(t["id"] in passed for t in group)
                    else "rejected",
                    seconds=round(elapsed),
                )
        except BaseException:
            await rpc("cancel", batch=batch)
            raise
    return {
        "fingerprint": fingerprint(),
        "mode": mode,
        "width": width,
        "peak_leases": peak if permit else None,
        "seed": seed,
        "first": len(first),
        "single_turn": single,
        "extra_turns": extra,
        "initial_errors": first_errors,
        "final_errors": final_errors,
        "verified": len(passed),
        "tasks": len(work),
        "repairs": len(repaired),
        "incomplete": incomplete,
        "worker_tokens": tokens,
        "check_seconds": round(review, 4),
        "elapsed": round(time.monotonic() - start, 2),
    }


async def sweep(rpc, rig, seed, repair):
    local = await rpc("local")
    pool = local["pools"].get(rig, {})
    if not (local["enabled"] and pool.get("enabled") and pool["mode"] == "on"):
        raise ValueError("Pool is not enabled")
    info = await rpc("capacity", tasks=16)
    row = info["rigs"].get(rig, {})
    if (
        info["available"] < 8
        or row.get("busy")
        or row.get("queued")
        or row.get("total", 0) < 16
        or row.get("shared")
    ):
        raise ValueError("Need a quiet sixteen-slot pool")
    permit = (await rpc("authorize_sweep", pool=rig))["permit"]
    results = []
    # Retain standard review receipts for audit. Permit never leaves this process.
    for i, width in enumerate((8, 12, 16, 16, 12, 8)):
        if (await rpc("local"))["generation"] != local["generation"]:
            raise ValueError("Policy changed")
        started = time.monotonic()
        result = await run(rpc, rig, "rolling", width, seed + i // 3, repair, permit)
        results.append(result)
        print(json.dumps(result), file=sys.stderr, flush=True)
        if result["peak_leases"] != width or result["incomplete"]:
            raise ValueError("Requested width not reached or incomplete results")
        if i < 5:
            await asyncio.sleep(max(3, 62 - (time.monotonic() - started)))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["briefs", "solo", "fixed", "rolling", "sweep"])
    parser.add_argument("--rig")
    parser.add_argument("--width", type=int, choices=(4, 6, 8), default=8)
    parser.add_argument("--seed", type=int, default=1001)
    parser.add_argument("--repair", action="store_true")
    args = parser.parse_args()
    if args.mode == "briefs":
        return {"fingerprint": fingerprint(), "tasks": briefs()}
    if args.mode == "solo":
        data = json.loads(sys.stdin.buffer.read(131072))
        return {
            "fingerprint": fingerprint(),
            "verified": solo(data),
            "tasks": len(TASKS),
        }
    if (
        not args.rig
        or os.environ.get("BEAST_OPERATOR") != "true"
        or (args.mode == "rolling" and args.width != 8)
    ):
        parser.error(
            "Live arms need --rig and BEAST_OPERATOR=true. Rolling requires width eight."
        )
    root = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        / "openbeast/v2"
    )

    async def rpc(verb, **args):
        return await op_client.call(root, "cli", verb, **args)

    if args.mode == "sweep":
        return asyncio.run(sweep(rpc, args.rig, args.seed, args.repair))
    return asyncio.run(
        run(rpc, args.rig, args.mode, args.width, args.seed, args.repair)
    )


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
