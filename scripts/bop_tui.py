"""Read-only operator console. All rendering works offline from a local snapshot."""

import os
import select
import shutil
import signal
import sys
import termios
import time
import tty
from datetime import datetime

GREEN = "114;255;141"
CYAN = "70;217;255"
DIM = "153;175;163"
GOLD = "230;200;110"
WHITE = "230;242;235"
DONE = {"review", "failed", "cancelled", "timeout", "parked", "deferred"}


def safe(value):
    return "".join(c if " " <= c <= "~" else "?" for c in str(value))


def seconds(s):
    if s is None:
        return "—"
    if s < 60:
        return f"{s:.1f}s"
    if s < 3600:
        return f"{int(s // 60)}m{int(s % 60):02}s"
    return f"{int(s // 3600)}h{int(s % 3600 // 60):02}m"


def trend(values):
    peak = max(values, default=0) or 1
    return "".join("▁▂▃▄▅▆▇█"[round(v * 7 / peak)] for v in values)


def render(
    data,
    width,
    height,
    tab=0,
    offset=0,
    paused=False,
    color=False,
    now=None,
    live=True,
    with_offset=False,
):
    now = now or time.time()
    width = max(1, min(148, width - 1))
    pad = 2 if width >= 60 else 1
    room = max(1, width - pad * 2)
    wide = room >= 72
    rows = []

    def line(text="", ink=WHITE):
        left = " " * pad
        if len(text) > room:
            text = text[: room - 1] + "…"
        plain = (left + text).ljust(width)[:width]
        return (
            f"\033[48;2;5;8;6m\033[38;2;{ink}m{plain}\033[0m"
            if color
            else plain.rstrip()
        )

    def add(text="", ink=WHITE):
        rows.append(line(text, ink))

    def bar(title):
        add("─ " + title + " " + "─" * max(0, room - len(title) - 3), GREEN)

    def stat(items):
        cols = min(len(items), max(1, room // 15))
        size = room // cols
        for i in range(0, len(items), cols):
            for j in (0, 1):
                add(
                    "".join(
                        str(pair[j])[: size - 1].ljust(size)
                        for pair in items[i : i + cols]
                    ),
                    DIM if j == 0 else WHITE,
                )

    mode = "UNKNOWN" if data is None else "ON" if data["enabled"] else "OFF"
    title = "◆ OPENBEAST" + ("  /  OPERATOR" if wide else "") + "   " + mode
    clock = (
        ("PAUSED" if paused else "LOCAL")
        + "  "
        + datetime.fromtimestamp(now).strftime("%H:%M:%S")
    )
    if room < len(title) + len(clock) + 1:
        clock = "Ⅱ" if paused else ""
        if room < len(title) + len(clock) + 1:
            title = "OB · " + mode
    head = [
        line(
            title + " " * max(1, room - len(title) - len(clock)) + clock,
            GREEN if mode == "ON" else GOLD,
        )
    ]
    if live:
        head.append(
            line(
                "  ".join(
                    f"[{i + 1} {s}]" if i == tab else f" {i + 1} {s} "
                    for i, s in enumerate(("Live", "History", "A/B"))
                ),
                CYAN,
            )
        )
    if data is None:
        add("Broker unavailable · state unknown", GOLD)
    else:
        history = data.get("history", [])
        jobs = data.get("jobs", [])
        active = [j for j in jobs if any(s not in DONE for s in j["states"])]

        def total(key):
            return sum(h.get(key, 0) for h in history)

        if tab == 0:
            bar("01  STREAMS")
            if data.get("diagnostics_until"):
                add(
                    f"Diagnostics  {seconds(max(0, data['diagnostics_until'] - now))} left  ·  {data['parallel']} workers max",
                    CYAN,
                )
            for name, p in data["pools"].items():
                sample = p.get("last_sample") or {}
                age = max(0, now - sample.get("at", 0))
                state = (
                    "enabled"
                    if p["enabled"]
                    else "selected, inactive"
                    if p["mode"] == "on"
                    else p["mode"]
                )
                add(f"{safe(name)}  ·  {safe(state)}  ·  {p['active']} active", WHITE)
                if p.get("cooldown"):
                    add(f"Pool backoff  {p['cooldown']}s", GOLD)
                if not sample.get("total"):
                    add("No stream sample", DIM)
                    continue
                count = sample["total"]
                reserve = min(count, sample.get("reserve", 0))
                busy = min(count, sample.get("busy", 0))
                held = min(count - busy, reserve)
                size = min(24, max(1, (room - 1) // count - 1))
                lanes = (
                    ["█" * size] * min(room, busy)
                    + ["░" * size] * (min(count, room) - held - busy)
                    + ["▒" * size] * min(held, room)
                )
                stale = age > 15
                add(" ".join(lanes), DIM if stale else CYAN)
                add(
                    f"Last sample  {seconds(age)} ago"
                    + ("  ·  STALE" if stale else ""),
                    GOLD if stale else DIM,
                )
                add(
                    f"{sample.get('busy', 0)}/{count} busy  ·  {reserve} reserved  ·  {sample.get('available', 0)} available",
                    DIM,
                )
                if wide:
                    add(safe(sample.get("model", "")), DIM)
            bar(f"02  WORKERS   /   {len(active)} open batches")
            if not active:
                add("Idle  ·  watching the local broker", DIM)
            for j in active:
                add(
                    f"{safe(j['ref'])}   {seconds(j.get('elapsed'))} elapsed   {seconds(j.get('queue_seconds'))} initial wait",
                    CYAN,
                )
                for i, w in enumerate(j.get("workers", []), 1):
                    duration = (
                        now - w["since"]
                        if w["state"] == "running" and w.get("since")
                        else w["seconds"]
                    )
                    add(
                        f" {i:02}  {safe(w['state']):10} {seconds(duration):>6}   {w['generated']} tok"
                        + (
                            f"   cap {w['cap'] or '—'}   retries {w['retries']}   {safe(w.get('effort', ''))}   {safe(w['pool'])}"
                            if wide
                            else ""
                        ),
                        GOLD if w["state"] in ("failed", "question") else WHITE,
                    )
        if tab in (0, 1):
            bar(f"03  PERFORMANCE   /   {len(history)} batches")
            timed = [
                h
                for h in history
                if "missing_usage" in h
                and h.get("turn_seconds")
                and not h.get("missing_usage")
            ]
            rate = (
                sum(h["generated"] for h in timed)
                / sum(h["turn_seconds"] for h in timed)
                if timed
                else None
            )
            new = [h for h in history if "retries" in h]
            stat(
                [
                    ("RETURNED", f"{total('review')}/{total('tasks')}"),
                    ("GENERATED", f"{total('generated'):,}"),
                    ("TOK/S · WORKER", f"{rate:.1f}" if rate is not None else "—"),
                    ("RETRIES", total("retries") if new else "—"),
                    ("FAILED", total("failed") if new else "—"),
                ]
            )
            if new:
                voted = [
                    h
                    for h in new
                    if (h.get("outcome") or {}).get("decision") == "accepted"
                ]
                add(
                    f"{total('review_tokens'):,} final turn tokens  ·  {sum(h['review_tokens'] for h in voted):,} in accepted batches",
                    DIM,
                )
            if history:
                add(
                    "Wall time  "
                    + trend([h["duration"] for h in history[-max(1, room - 11) :]]),
                    CYAN,
                )
                if len(new) != len(history):
                    add(
                        f"Detailed counters cover {len(new)}/{len(history)} batches",
                        DIM,
                    )
            if tab == 1 or not live:
                bar("BATCHES   /   newest first")
                for h in reversed(history):
                    add(
                        f"{safe(h['ref'][:8])}   {h['review']}/{h['tasks']} returned   {seconds(h['duration'])}",
                        WHITE,
                    )
                    add(
                        f"Wait {seconds(h.get('queue_seconds'))} · {h['generated']} tok · {safe((h.get('outcome') or {}).get('decision', 'unrated'))}",
                        DIM,
                    )
                    if "retries" in h:
                        add(
                            f"{h['length_stops']} length stops · {h['retries']} retries · {h['failed']} failed",
                            GOLD if h["failed"] else DIM,
                        )
        if tab == 2 or not live:
            bar("04  ASTRA SOLO  /  ASSISTED")
            trials = data.get("comparisons", [])
            valid = [x for x in trials if x["quality"] != "worse"]
            if valid:
                stat(
                    [
                        ("PAIRS", len(valid)),
                        ("SECONDS SAVED", sum(x["seconds_saved"] for x in valid)),
                        ("FRONTIER Δ", sum(x["frontier_delta"] for x in valid)),
                    ]
                )
                add("Solo minus assisted · excludes quality regressions", DIM)
            else:
                add("No equal or better paired trials yet.", GOLD)
            add("Record a matched run with bop compare --help", DIM)
            for x in reversed(trials):
                add(
                    f"{x['speedup']}×   {x['quality']}   {x['frontier_delta']:+,} frontier tokens",
                    CYAN if x["quality"] != "worse" else GOLD,
                )
                add(
                    f"Solo {seconds(x['solo_seconds'])}  →  assisted {seconds(x['assisted_seconds'])}",
                    DIM,
                )
    if not live:
        return "\n".join(head + rows)
    space = max(0, height - len(head) - 1)
    offset = min(offset, max(0, len(rows) - space))
    footer = (
        "q quit  p pause  r refresh  j/k scroll  1–3 views"
        if wide
        else "q quit  p pause  j/k scroll"
    )
    if len(rows) > space:
        footer = f"{offset + 1}/{len(rows)}  " + footer
    screen = "\r\n".join(
        (
            head
            + rows[offset : offset + space]
            + [line()] * max(0, space - len(rows))
            + [line(footer, GREEN)]
        )[:height]
    )

    return (screen, offset) if with_offset else screen


def dashboard(read):
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    old = signal.getsignal(signal.SIGTERM)

    def stop(*_):
        raise KeyboardInterrupt

    data = None
    data_time = time.time()
    tab = offset = 0
    paused = False
    due = 0
    last = None
    try:
        signal.signal(signal.SIGTERM, stop)
        tty.setcbreak(fd)
        sys.stdout.write("\033[?1049h\033[?25l")
        while True:
            if not paused and time.monotonic() >= due:
                try:
                    data = read()
                except (ValueError, OSError, RuntimeError):
                    data = None
                due = time.monotonic() + 2
            frame, offset = render(
                data,
                *shutil.get_terminal_size(),
                tab,
                offset,
                paused,
                "NO_COLOR" not in os.environ,
                now=data_time if paused else None,
                with_offset=True,
            )
            if last != frame:
                sys.stdout.write(
                    "\033[H" + frame.replace("\r\n", "\033[K\r\n") + "\033[J"
                )
                sys.stdout.flush()
                last = frame
            if not select.select([fd], [], [], 0.25)[0]:
                continue
            key = os.read(fd, 32)
            if not key or b"q" in key or b"\x03" in key:
                break
            if key in (b"1", b"2", b"3"):
                tab = int(key) - 1
                offset = 0
            elif key == b"p":
                paused = not paused
                data_time = time.time()
                due = 0
            elif key == b"r":
                paused = False
                due = 0
            elif key in (b"j", b"\033[B"):
                offset += 1
            elif key in (b"k", b"\033[A"):
                offset = max(0, offset - 1)
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSAFLUSH, saved)
        signal.signal(signal.SIGTERM, old)
        sys.stdout.write("\033[0m\033[?25h\033[?1049l")
        sys.stdout.flush()
