"""Bounded operator telemetry. Public summaries never contain briefs, output or task IDs."""

import math
import statistics
import time


def budget(task, cap):
    """Reserve headroom on small first turns. Never exceed the configured ceiling."""
    brief = task["brief"]
    size = sum(
        len(brief.get(k, "").encode())
        for k in ("context", "skill", "example", "question", "check")
    )
    if task.get("retry_pending") or task["turns"] or brief.get("level") or size >= 2000:
        return cap
    return min(cap, max(1024, 3 * cap // 4))


def metrics(job):
    tasks = job["tasks"]
    starts = [e["at"] for e in job["events"] if e["kind"] == "turn"]
    queue = job.get("first_wait")
    if queue is None and starts and job["events"][0]["seq"] == 1:
        queue = max(0, min(starts) - int(job["created"]))
    elapsed = max(0, job.get("ended", time.time()) - job["created"])
    seconds = job.get("active_seconds", 0)
    generated = sum(t["completion_tokens"] for t in tasks)
    return {
        "elapsed": round(elapsed, 2),
        "queue_seconds": queue,
        "turn_seconds": round(seconds, 2),
        "retries": sum(t.get("retries", 0) for t in tasks),
        "failed": sum(t["state"] == "failed" for t in tasks),
        "length_stops": sum(t.get("length_stops", 0) for t in tasks),
        "missing_usage": sum(
            t.get("missing_usage", int(t["turns"] > 0 and not t["completion_tokens"]))
            for t in tasks
        ),
        "review_tokens": sum(
            t.get("last_completion", t["completion_tokens"] if t["turns"] == 1 else 0)
            for t in tasks
            if t["state"] == "review"
        ),
        "tokens_per_second": round(generated / seconds, 1) if seconds else None,
    }


def plan(history, available, tasks=1, solo_seconds=None, overhead_seconds=None):
    """Use observed batch wall time, including waits. No dispatch or inferred dollar savings."""
    if type(tasks) is not int or not 1 <= tasks <= 8:
        raise ValueError("1–8 independent tasks required")
    for seconds in (solo_seconds, overhead_seconds):
        if seconds is not None and (
            type(seconds) is not int or not 0 <= seconds <= 86400
        ):
            raise ValueError("invalid timing estimate")
    recent = [
        r
        for r in history[-50:]
        if r["tasks"] == min(available, tasks)
        and not r["builds"]
        and r["turns"] == r["tasks"] + r.get("retries", 0)
    ]
    samples = [
        r
        for r in recent
        if r["review"] == r["tasks"]
        and (r.get("outcome") or {}).get("decision", "accepted") == "accepted"
    ]
    waves = math.ceil(tasks / available) if available else None
    result = {
        "recommendation": "measure",
        "samples": len(samples),
        "waves": waves,
        "basis": "Median wall time of fully returned batches including retries of the same wave size, including queue time. Estimate only.",
    }
    result["unsuccessful"] = len(recent) - len(samples)
    if not available or (len(recent) >= 3 and len(samples) < 0.8 * len(recent)):
        result["recommendation"] = "local"
    elif len(samples) >= 3:
        wall = round(statistics.median(r["duration"] for r in samples) * waves, 1)
        result["worker_seconds"] = wall
        if overhead_seconds is not None and solo_seconds is not None:
            total = round(wall + overhead_seconds, 1)
            result.update(
                estimated_seconds=total,
                margin_seconds=round(solo_seconds - total, 1),
                recommendation="delegate" if total < solo_seconds else "local",
            )
    return result


def comparison(values):
    """Record one human-measured, paired experiment without retaining task text."""
    keys = {
        "solo_seconds",
        "assisted_seconds",
        "solo_tokens",
        "assisted_tokens",
        "quality",
    }
    if (
        not isinstance(values, dict)
        or set(values) != keys
        or values["quality"] not in ("equal", "better", "worse")
    ):
        raise ValueError("invalid trial")
    for key in keys - {"quality"}:
        if type(values[key]) is not int or not 0 <= values[key] <= 100000000:
            raise ValueError("invalid trial")
    if not min(values["solo_seconds"], values["assisted_seconds"]):
        raise ValueError("positive durations required")
    return {
        **values,
        "at": int(time.time()),
        "frontier_delta": values["solo_tokens"] - values["assisted_tokens"],
        "seconds_saved": values["solo_seconds"] - values["assisted_seconds"],
        "speedup": round(values["solo_seconds"] / values["assisted_seconds"], 2),
    }
