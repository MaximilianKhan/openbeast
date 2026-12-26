#!/usr/bin/env python3
"""Turn an OpenBeast agent log into the run files skill-creator reads.

Added for OpenBeast (not in upstream). Upstream captured timing from a
Claude task notification carrying total_tokens and duration_ms; OpenBeast's
start_agent / start_skill_agent emit no such notification. Each agent writes
a JSONL log instead (agents/logs/agent-<id>.jsonl, the Log: path start_agent
prints), and every event in it carries a timestamp, while the final event
(done / max_iterations / a stop) carries the run's token totals.

Usage:
    python -m scripts.jsonl_to_run <agent-<id>.jsonl> <run-dir> [--prompt TEXT]

Writes, inside <run-dir> (e.g. <workspace>/iteration-1/<eval>/with_skill):
    transcript.md         "## Eval Prompt" first (the viewer and grader read it),
                          then each assistant turn and tool call in order
    timing.json           total_duration_seconds from the first and last
                          timestamps; total_tokens from the log's tokens_total,
                          or null when the server reported no usage
    outputs/metrics.json  tool-call counts and errors, for the grader

No dependencies beyond the Python stdlib.
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

# Event types that end a run and carry the token totals.
FINAL_TYPES = {"done", "max_iterations", "stopped", "failed"}
RESULT_CHARS = 2000


def read_events(path: Path) -> list[dict]:
    events = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict):
                events.append(event)
    return events


def _parse_ts(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def duration_seconds(events: list[dict]):
    stamps = [t for t in (_parse_ts(e.get("timestamp")) for e in events) if t]
    if len(stamps) < 2:
        return None
    return round((max(stamps) - min(stamps)).total_seconds(), 1)


def total_tokens(events: list[dict]):
    """tokens_total from the last event that reports it; None when 0/absent.

    A server that returns no `usage` leaves the runner's counters at 0, and
    0 tokens is not a measurement, so it is recorded as null.
    """
    for event in reversed(events):
        value = event.get("tokens_total")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return int(value) if value > 0 else None
    return None


def build_transcript(events: list[dict], prompt: str | None) -> str:
    start = next((e for e in events if e.get("type") == "start"), {})
    task = prompt if prompt is not None else start.get("task", "")
    lines = ["# Transcript", "", "## Eval Prompt", "", str(task).strip() or "(none)", ""]
    if start.get("model"):
        lines += [f"Model: {start['model']}", ""]
    lines += ["## Steps", ""]
    for event in events:
        kind = event.get("type")
        if kind == "iteration":
            lines += [f"### Iteration {event.get('number')}", ""]
        elif kind == "assistant" and event.get("content"):
            lines += [str(event["content"]).strip(), ""]
        elif kind == "tool_call":
            args = json.dumps(event.get("args"), ensure_ascii=False, default=str)
            result = str(event.get("result", ""))[:RESULT_CHARS]
            lines += [f"**Tool:** `{event.get('name')}` {args}", "", "```", result, "```", ""]
        elif kind == "error":
            lines += [f"**Error:** {event.get('error')}", ""]
        elif kind in FINAL_TYPES:
            lines += ["## Result", "", f"{kind}: {event.get('summary', '')}".strip(), ""]
    return "\n".join(lines).rstrip() + "\n"


def build_metrics(events: list[dict], outputs_dir: Path) -> dict:
    counts: dict[str, int] = {}
    for event in events:
        if event.get("type") == "tool_call":
            name = str(event.get("name"))
            counts[name] = counts.get(name, 0) + 1
    errors = sum(
        1 for e in events
        if e.get("type") in {"error", "tool_call_parse_error", "context_overflow_unrecoverable"}
    )
    files = []
    output_chars = 0
    if outputs_dir.is_dir():
        for f in sorted(outputs_dir.iterdir()):
            if f.is_file() and f.name != "metrics.json":
                files.append(f.name)
                try:
                    output_chars += f.stat().st_size
                except OSError:
                    pass
    return {
        "tool_calls": counts,
        "total_tool_calls": sum(counts.values()),
        "total_steps": sum(1 for e in events if e.get("type") == "iteration"),
        "files_created": files,
        "errors_encountered": errors,
        "output_chars": output_chars,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent JSONL log -> transcript.md + timing.json")
    parser.add_argument("log", type=Path, help="agent-<id>.jsonl (the Log: path start_agent prints)")
    parser.add_argument("run_dir", type=Path, help="the run directory, e.g. <eval>/with_skill")
    parser.add_argument("--prompt", default=None, help="eval prompt (default: the log's task)")
    args = parser.parse_args()

    if not args.log.is_file():
        print(f"Log not found: {args.log}", file=sys.stderr)
        return 1
    events = read_events(args.log)
    if not events:
        print(f"No events in {args.log}", file=sys.stderr)
        return 1

    run_dir = args.run_dir
    outputs_dir = run_dir / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)

    transcript = build_transcript(events, args.prompt)
    (run_dir / "transcript.md").write_text(transcript, encoding="utf-8")

    seconds = duration_seconds(events)
    timing = {
        "total_tokens": total_tokens(events),
        "duration_ms": int(seconds * 1000) if seconds is not None else None,
        "total_duration_seconds": seconds,
        "source": str(args.log),
    }
    (run_dir / "timing.json").write_text(json.dumps(timing, indent=2) + "\n", encoding="utf-8")

    metrics = build_metrics(events, outputs_dir)
    (outputs_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {run_dir / 'transcript.md'}, {run_dir / 'timing.json'}, {outputs_dir / 'metrics.json'}")
    print(f"  duration: {seconds if seconds is not None else '—'} s, tokens: {timing['total_tokens'] if timing['total_tokens'] is not None else '—'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
