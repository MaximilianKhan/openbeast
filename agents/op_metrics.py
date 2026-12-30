"""Bounded operator telemetry. Public summaries never contain briefs, output or task IDs."""

import math
import re
import statistics
import time
from collections import deque

TIERS = {"simple": 1024, "routine": 2048, "review": 4096, "deep": 8192}


def classify(brief):
    if brief.get("effort", "auto") != "auto":
        return brief["effort"]
    text = brief.get("question", "").lower()
    size = sum(
        len(brief.get(k, "").encode())
        for k in ("context", "question", "check", "example", "skill")
    )
    if size >= 16000 or re.search(
        r"\b(architectur\w*|adversarial|deep review)\b", text
    ):
        return "deep"
    if (
        brief.get("level")
        or size >= 4000
        or re.search(r"\b(review|audit|debug|inspect|refactor)\b", text)
    ):
        return "review"
    if size < 1000 and re.search(r"\b(classify|label|extract)\b", text):
        return "simple"
    return "routine"


class Diagnostics:
    """In-memory, single-window samples. No question, output, credentials or task identifiers."""

    def __init__(self, until=0):
        self.until = min(until, int(time.time()) + 72 * 3600)
        self.rows = deque(maxlen=4096)

    def enabled(self):
        if time.time() < self.until:
            return True
        self.rows.clear()
        return False

    def report(self):
        return {
            "active": self.enabled(),
            "expires": self.until,
            "turns": list(self.rows),
        }

    def record(self, token, job, t, seconds, output):
        if not self.enabled():
            return
        self.rows.append(
            {
                "batch": token[:8],
                "worker": next(i for i, x in enumerate(job["tasks"], 1) if x is t),
                "turn": t["turns"],
                "at": int(time.time()),
                "elapsed": round(seconds, 3),
                "start_offset": round(
                    t.get("last", job["created"]) - job["created"], 3
                ),
                "tier": t.get("forecast", {}).get("tier") or classify(t["brief"]),
                "cap": t.get("limit"),
                "retry": bool(t.get("retry_turn")),
                "state": t["state"],
                "stop": output.get("reason", output.get("state", "interrupted")),
                "input": output.get("prompt_tokens"),
                "generated": output.get("completion_tokens"),
                "reasoning": output.get("reasoning_tokens"),
            }
        )


def budget(task, cap):
    """Reserve headroom on small first turns. Never exceed the configured ceiling."""
    brief = task["brief"]
    if (
        task.get("forecast")
        or task.get("repair")
        or cap > 2048
        or brief.get("effort", "auto") != "auto"
    ):
        return min(
            cap,
            TIERS[task.get("forecast", {}).get("tier") or classify(brief)]
            * (2 if task.get("retry_pending") or task.get("repair") else 1),
        )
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
        "peak": job.get("peak", 0),
        "elapsed": round(elapsed, 2),
        "queue_seconds": queue,
        "turn_seconds": round(seconds, 2),
        "retries": sum(t.get("retries", 0) for t in tasks),
        "failed": sum(t["state"] == "failed" for t in tasks),
        "reasoning_tokens": sum(t.get("reasoning_tokens", 0) for t in tasks)
        if any("reasoning_tokens" in t for t in tasks)
        else None,
        "reasoning_reports": sum(t.get("reasoning_reports", 0) for t in tasks),
        "length_stops": sum(t.get("length_stops", 0) for t in tasks),
        "missing_usage": sum(
            t.get(
                "missing_usage",
                int(
                    t["turns"] > 0
                    and t["state"] != "running"
                    and not t["completion_tokens"]
                    and "last_completion" not in t
                ),
            )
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
    if type(tasks) is not int or not 1 <= tasks <= 16:
        raise ValueError("1–16 independent tasks required")
    for seconds in (solo_seconds, overhead_seconds):
        if seconds is not None and (
            type(seconds) is not int or not 0 <= seconds <= 86400
        ):
            raise ValueError("invalid timing estimate")
    history = [r for r in history if not r.get("benchmark")]
    waves = math.ceil(tasks / available) if available else None
    result = {
        "recommendation": "measure",
        "samples": 0,
        "unsuccessful": 0,
        "waves": waves,
        "basis": "Sum of median batch wall times for each wave size, including retries and queue time. Estimate only.",
    }
    if not available:
        result["recommendation"] = "local"
        return result
    full, tail = divmod(tasks, available)
    wall = 0.0
    sparse = False
    for width, count in ((available, full), (tail, int(bool(tail)))):
        if not count:
            continue
        recent = [
            r
            for r in history[-50:]
            if r["tasks"] == width
            and (r.get("outcome") or {}).get("decision")
            and not r["builds"]
            and r["turns"] == r["tasks"] + r.get("retries", 0)
        ]
        samples = [
            r
            for r in recent
            if r["review"] == r["tasks"]
            and (r.get("outcome") or {}).get("decision") == "accepted"
        ]
        result["samples"] += len(samples)
        result["unsuccessful"] += len(recent) - len(samples)
        if len(recent) >= 3 and len(samples) < 0.8 * len(recent):
            result["recommendation"] = "local"
        if len(samples) < 3:
            sparse = True
        else:
            wall += statistics.median(r["duration"] for r in samples) * count
    if not sparse and result["recommendation"] != "local":
        wall = round(wall, 1)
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


def forecast(brief, history, pool, cap, model=None):
    """Use same-pool, same-kind successful reviews. Never learn from a benchmark."""
    kind = brief.get("work_kind", "general")
    family = brief.get("family", "general")
    samples = [
        (s["seconds"], s["generated"])
        for row in [r for r in history if not r.get("benchmark")][-100:]
        if (row.get("outcome") or {}).get("decision") == "accepted"
        for s in row.get("verified_samples", [])
        if s.get("model") == model and s.get("family", "general") == family
        if s["pool"] == pool and s["kind"] == kind
    ][-24:]
    tier = classify(brief)
    if brief.get("effort", "auto") == "auto" and kind in (
        "implementation",
        "debugging",
    ):
        tier = "deep"
    # For named coding families only, promote long tasks first. Keep the
    # tighter tier only while two consecutive verified examples fit comfortably.
    coding = family != "general" and kind == "implementation"
    learned = len(samples) >= (2 if coding else 5) and kind != "general"
    if learned and brief.get("effort", "auto") == "auto":
        # Leave headroom above recent completions. A repair gets a separate escalation.
        need = max(v for _, v in samples) * 1.25
        floor = list(TIERS)[max(0, list(TIERS).index(tier) - 1)]
        tier = next(
            (k for k, v in TIERS.items() if v >= max(need, TIERS[floor])), "deep"
        )
        if coding:
            tier = "review" if all(v < 2900 for _, v in samples[-2:]) else "deep"
    limit = min(cap, TIERS[tier])
    weight = statistics.median(t for t, _ in samples) if learned else limit / 32
    return {
        "tier": tier,
        "estimate": round(weight, 2),
        "samples": len(samples) if learned else 0,
    }
