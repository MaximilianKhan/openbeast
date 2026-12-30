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


def stream_reading(pool, now):
    sample = pool.get("last_sample") or {}
    age = now - sample.get("at", 0)
    total, busy = sample.get("total"), sample.get("busy")
    if not pool.get("enabled") or pool.get("mode") != "on":
        return None, "Server · monitoring off"
    if (
        type(total) is not int
        or type(busy) is not int
        or not 0 <= busy <= total
        or not total
    ):
        return None, "Server · unavailable"
    if not 0 <= age <= 15:
        return None, "Server · stale" + (f" · {seconds(age)} ago" if age > 0 else "")
    return sample, ""


def stream_line(pool, now, room):
    sample, status = stream_reading(pool, now)
    if not sample:
        return status
    busy, total, age = sample["busy"], sample["total"], now - sample["at"]
    summary = f"{busy}/{total} busy · {total - busy} free"
    if room < 34:
        return summary
    label = "All clients" if room >= 40 else "Server"
    return f"{label}  {summary}" + (f"  ·  {seconds(age)} ago" if room >= 55 else "")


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
    sort="state",
):
    now = now or time.time()
    width = max(1, min(240, width - 1))
    pad = 4 if width >= 118 else 2 if width >= 60 else 1
    spacious = height >= 30 and width >= 76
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
        if rows and spacious:
            add()
        add("─ " + title + " " + "─" * max(0, room - len(title) - 3), GREEN)

        if spacious and height >= 36:
            add()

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
                    DIM if j == 0 else CYAN,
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
    if live and spacious:
        head.extend([line("─" * room, DIM)])
    if live:
        head.append(
            line(
                ("     " if spacious else "  ").join(
                    f"[{i + 1} {s}]" if i == tab else f" {i + 1} {s} "
                    for i, s in enumerate(("Live", "History", "A/B", "Workers"))
                ),
                CYAN,
            )
        )
    if spacious:
        head.append(line())
    if data is None:
        add("Broker unavailable · state unknown", GOLD)
    else:
        history = data.get("history", [])
        jobs = data.get("jobs", [])
        active = [j for j in jobs if any(s not in DONE for s in j["states"])]

        def total(key):
            return sum(h.get(key, 0) for h in history)

        if tab in (0, 3):
            trial = data.get("trial") if tab == 0 else None
            # Use live model turn leases for the bar. A remote probe can predate
            # the batch, miss a short burst or include independent clients.
            leases = sum(j["states"].count("running") for j in active)
            limit = max(1, min(16, data.get("parallel", 1)))
            if tab == 0 and spacious:
                states = [s for job in active for s in job["states"]]
                stat(
                    [
                        ("WORKERS", f"{leases} / {limit}"),
                        ("QUEUED", states.count("pending")),
                        ("QUESTIONS", states.count("question")),
                        ("INBOX", f"{data.get('inbox_used', 0)} / 32"),
                    ]
                    + (
                        [("POOLS", len(data["pools"])), ("BATCHES", len(active))]
                        if room >= 100
                        else []
                    )
                )
            if trial:
                phase = trial["phase"]
                in_flight = trial.get("batch_active", False)
                if phase == "running":
                    if not data["enabled"]:
                        phase = "held"
                    elif now >= trial["end"]:
                        phase = "ending"
                    elif not in_flight and now - trial["heartbeat"] > 100:
                        phase = "stale"
                    elif in_flight:
                        phase = "running"
                    else:
                        phase = "between rounds"
                bar("TRIAL  /  " + safe(phase).upper())
                if "end" in trial:
                    left = max(0, trial["end"] - now)
                    add(
                        f"{trial['correct']}/{trial['tasks']} correct  ·  {trial['rounds']} scored rounds"
                        + (
                            f"  ·  {seconds(left)} left"
                            if phase in ("running", "between rounds")
                            else ""
                        )
                        if room >= 56
                        else f"{trial['correct']}/{trial['tasks']} correct · {trial['rounds']} rounds",
                        WHITE,
                    )
                    if trial.get("next") and phase in ("running", "between rounds"):
                        at, n = trial["next"]
                        stamp = datetime.fromtimestamp(at).strftime("%H:%M:%S")
                        add(
                            f"Next  {stamp}  ·  {n} workers  ·  in {seconds(max(0, at - now))}"
                            if room >= 48
                            else f"Next {stamp} · {n} workers",
                            CYAN,
                        )
                    h = trial.get("last")
                    if h:
                        add(
                            f"Last  {h['correct']}/{h['size']} correct  ·  {seconds(h['seconds'])} to result  ·  {h['retries']} retries"
                            if room >= 58
                            else f"Last {h['correct']}/{h['size']} · {seconds(h['seconds'])} · {h['retries']} retries",
                            DIM,
                        )
                    if trial.get("checked") and phase in (
                        "running",
                        "between rounds",
                        "stale",
                    ):
                        age = max(0, now - trial["checked"])
                        good = trial["healthy"] and age < 390
                        add(
                            f"Watchdog  {'healthy' if good else 'check needed'}  ·  {seconds(age)} ago",
                            DIM if good else GOLD,
                        )
            bar(
                f"01  OPERATOR  /  {leases} of {limit} workers active"
                if room >= 42
                else f"OPERATOR  {leases}/{limit} active"
            )
            gap = 3 if room >= 110 else 1
            size = max(1, (room + gap) // limit - gap)
            add(
                (" " * gap).join(
                    ("█" if i < leases else "░") * size for i in range(limit)
                ),
                GREEN if leases else DIM,
            )
            if spacious:
                add()
            for name, p in data["pools"].items() if tab == 0 else []:
                state = (
                    "enabled"
                    if p["enabled"]
                    else "selected, inactive"
                    if p["mode"] == "on"
                    else p["mode"]
                )
                sample, _ = stream_reading(p, now)
                add(
                    f"{safe(name)}  ·  {safe(state)}  ·  {p['active']} active leases"
                    if room >= 48
                    else f"{safe(name)} · {safe(state)}",
                    WHITE,
                )
                if p.get("cooldown"):
                    add(f"Pool backoff  {p['cooldown']}s", GOLD)
                summary = stream_line(p, now, room)
                fresh = sample is not None
                add(summary, CYAN if fresh else GOLD)
                if fresh:
                    busy, count = sample["busy"], sample["total"]
                    if room >= 42:
                        cells = min(count, (room + 1) // 2)
                        size = max(1, (room + 1) // cells - 1)
                        add(
                            " ".join(
                                ("█" if i * count < busy * cells else "░") * size
                                for i in range(cells)
                            ),
                            CYAN,
                        )
                    ready = sample.get("available")
                    available = (
                        min(max(0, limit - leases), ready)
                        if type(ready) is int
                        else "—"
                    )
                    add(
                        f"Op capacity {available} · Queue {sample.get('queued', '—')} · Reserved {sample.get('reserve', '—')}"
                        if room >= 46
                        else f"Op cap {available} · Q {sample.get('queued', '—')}",
                        DIM,
                    )
                    if wide and (not active or spacious):
                        add(safe(sample.get("model", "")), DIM)
            bar(
                f"02  WORKERS   /   {len(active)} open batches"
                if room >= 40
                else f"WORKERS · {len(active)} open"
            )
            if not active:
                if history:
                    h = history[-1]
                    stamp = (
                        datetime.fromtimestamp(h["at"]).strftime("%H:%M:%S")
                        if h.get("at")
                        else ""
                    )
                    add(
                        f"Last batch  {h['review']}/{h['tasks']} returned  ·  {seconds(max(0, now - h.get('at', now)))} ago"
                        + ("  ·  logged " + stamp if stamp and wide else "")
                        if room >= 50
                        else f"Returned {h['review']}/{h['tasks']} · {stamp}",
                        DIM,
                    )
                else:
                    add("No active work", DIM)
                if data.get("diagnostics_until"):
                    add(
                        f"Diagnostics  {seconds(max(0, data['diagnostics_until'] - now))} left",
                        DIM,
                    )
            for j in active:
                add(
                    f"{safe(j['ref'])}   {seconds(j.get('elapsed'))} elapsed   {seconds(j.get('queue_seconds'))} initial wait"
                    if room >= 52
                    else f"{safe(j['ref'])} · {seconds(j.get('elapsed'))} elapsed",
                    CYAN,
                )
                if j.get("rolling"):
                    add(
                        f"Rolling · {j.get('accepted', 0)} verified · {j.get('repairs', 0)} repairs",
                        CYAN,
                    )
                columns = [
                    ("ID", 4),
                    ("STATE", 12),
                    ("AGE / TIME", 11),
                    ("TOKENS", 10),
                    ("BUDGET", 10),
                    ("EFFORT", 10),
                    ("RETRY", 7),
                    ("FIX", 6),
                ]
                if room >= 91:
                    columns += [("TOK/S", 9)]
                if room >= 108:
                    columns += [("POOL", min(30, room - 81))]
                if room >= 130:
                    columns += [("BUDGET USED", room - sum(n for _, n in columns))]

                def table(values, columns=columns):
                    return "".join(
                        str(value)[: n - 1].ljust(n)
                        for value, (_, n) in zip(values, columns)
                    )

                if wide:
                    if spacious:
                        add()
                    add(table([name for name, _ in columns]), DIM)
                    add("─" * room, DIM)
                workers = list(enumerate(j.get("workers", []), 1))
                workers.sort(
                    key=lambda pair: (
                        pair[1]["state"] in DONE,
                        pair[1]["state"] == "pending",
                    )
                )
                if sort == "time":
                    workers.sort(
                        key=lambda pair: (
                            -(
                                now - pair[1]["since"]
                                if pair[1]["state"] == "running"
                                and pair[1].get("since")
                                else pair[1]["seconds"]
                            )
                        )
                    )
                elif sort == "tokens":
                    workers.sort(key=lambda pair: -pair[1]["generated"])
                if tab == 0 and live and len(workers) > 8:
                    add(f"Showing 8 of {len(workers)} · 4 for all workers", CYAN)
                    workers = workers[:8]
                for i, w in workers:
                    duration = (
                        now - w["since"]
                        if w["state"] == "running" and w.get("since")
                        else w["seconds"]
                    )
                    tokens = (
                        f"{w['generated']} tok"
                        if w["state"] != "running"
                        else "pending"
                    )
                    if wide:
                        cap = w.get("cap")
                        running = w["state"] == "running"
                        label = safe(w.get("decision") or w["state"])
                        warning = label in (
                            "failed",
                            "question",
                            "rejected",
                            "timeout",
                            "parked",
                            "deferred",
                        )
                        rate = (
                            f"{w['generated'] / w['seconds']:.1f}"
                            if not running and w["seconds"] and w["generated"]
                            else "—"
                        )
                        used = "—"
                        if not running and cap and w.get("turns") == 1 and room >= 130:
                            cells = min(36, columns[-1][1] - 1)
                            fill = min(cells, round(w["generated"] * cells / cap))
                            used = "▰" * fill + "·" * (cells - fill)
                        add(
                            table(
                                [
                                    f"{i:02}",
                                    label,
                                    seconds(max(0, duration)),
                                    f"{w['generated']:,}" if not running else "…",
                                    f"{cap:,}" if cap else "—",
                                    safe(w.get("effort", "—")),
                                    w["retries"],
                                    "yes" if w.get("repaired") else "—",
                                    rate,
                                    safe(w["pool"]),
                                    used,
                                ]
                            ),
                            GOLD
                            if warning
                            else GREEN
                            if running
                            else CYAN
                            if label == "accepted"
                            else DIM
                            if label == "pending"
                            else WHITE,
                        )
                        if spacious and height >= 44 and len(workers) <= 8:
                            add()
                        continue
                    add(
                        f" {i:02}  {safe(w.get('decision') or w['state']):10} {seconds(duration):>6}   {tokens:>8}"
                        + (
                            f"   cap {w['cap'] or '—'}   retries {w['retries']}   {safe(w.get('effort', ''))}"
                            + ("  " + safe(w["pool"]) if len(data["pools"]) > 1 else "")
                            if wide
                            else ""
                        ),
                        GOLD if w["state"] in ("failed", "question") else WHITE,
                    )
        if tab in (0, 1):
            bar(f"03  BROKER HISTORY   /   {len(history)} batches")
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
            if new and (spacious or tab == 1):
                if spacious:
                    add()
                stat(
                    [
                        ("VERIFIED", total("accepted")),
                        ("REPAIRS", total("repairs")),
                        ("LENGTH STOPS", total("length_stops")),
                        ("BENCHMARKS", total("benchmark")),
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
                if spacious:
                    add()
                    add("Completed batches    ·    oldest → newest", DIM)
                    add(
                        "Generated  "
                        + trend(
                            [
                                h.get("generated", 0)
                                for h in history[-max(1, room - 11) :]
                            ]
                        ),
                        GREEN,
                    )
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
                for h in reversed(history if live else history[-5:]):
                    if spacious:
                        add()
                    add(
                        f"{safe(h['ref'][:8])}   {h['review']}/{h['tasks']} returned   {seconds(h.get('elapsed', h['duration']))}"
                        + (
                            "  ·  "
                            + datetime.fromtimestamp(h["at"]).strftime("%H:%M:%S")
                            if wide and h.get("at")
                            else ""
                        ),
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
            if trials:
                add(
                    f"All pairs  {len(trials)}   ·   Lower quality  {len(trials) - len(valid)}",
                    GOLD if len(valid) < len(trials) else WHITE,
                )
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
        "q quit  p pause  r refresh  j/k scroll  1–4 views  g/G top/end"
        if wide
        else "q quit  p pause  j/k scroll"
    )
    if spacious and wide and tab == 0:
        footer = "1–4 views    s sort workers    j/k scroll    p pause    r refresh    q quit"
    if tab == 3:
        footer = "s sort · " + sort + "   q quit   j/k scroll   1 live"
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
    order = 0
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
                due = time.monotonic() + 1
            frame, offset = render(
                data,
                *shutil.get_terminal_size(),
                tab,
                offset,
                paused,
                "NO_COLOR" not in os.environ,
                now=data_time if paused else None,
                with_offset=True,
                sort=("state", "time", "tokens")[order],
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
            if key in (b"1", b"2", b"3", b"4"):
                tab = int(key) - 1
                offset = 0
            elif key == b"s":
                order = (order + 1) % 3
                tab = 3
                offset = 0
            elif key == b"g":
                offset = 0
            elif key == b"G":
                offset = 100000
            elif key in (b"\033[5~", b"\033[6~"):
                offset = max(
                    0,
                    offset
                    + max(1, shutil.get_terminal_size().lines - 6)
                    * (1 if key == b"\033[6~" else -1),
                )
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
