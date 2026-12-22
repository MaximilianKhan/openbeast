#!/usr/bin/env python3
"""Replay the next-era helpers (agents/harness_next/) over existing transcripts.

  python3 evals/audit/next_era_replay.py ARM [ARM ...] [--json FILE] [--multi LOGDIR ...]

  ARM = LABEL=RESULTS[,RESULTS...]@LOGS_DIR[@tz=UTC][@engine=NAME]

RESULTS are run_eval results files (later files override earlier rows, as a
rerun does); LOGS_DIR holds the arm's agents/logs transcripts (a COPY: never
point this at a live eval tree's logs while an arm runs; the 2026-12-10 rule).
Units are matched to transcripts with evals/audit/transcripts.py, using this
checkout's task texts. `engine` names a row of textcall.ENGINE_QUIRKS.

For every scored unit it feeds the transcript, reply by reply and call by
call, to each helper exactly as the next-era runner would, and records what
the helper would have said and when. Nothing is re-run and no validator is
called: a "plausible conversion" is a reading of the transcript, judged
against the unit's real outcome, never a measured pass.

Per arm it reports:
  stall      units / replies where each pattern fires (pass vs fail units),
             fires in passing units before their last 5 replies (the false-
             alarm proxy), replies left after the first fire in failed units,
             and how often the runner's own repeat guard fired in the same units
  textcall   replies with no structured call, by verdict; on rows whose server
             returned cut calls (tool_call_parse_error, cut_by_cap) the
             withheld-call rule is scored against them as ground truth by
             hiding them (what patch 0086 does)
  draft      empty capped replies, how many hold a draft, how many of those
             start before the 6,000-char tail the runner already hands back,
             and whether the next write to a destination reused it
  overwrite  warnings, and whether the file passed again later (recovered) or
             the unit ended on a version that never passed (regression)
  turn_hint  adjacent single-call replies one reply could have held

The JSON (--json) holds per-unit detail but no model output; read samples
from the transcripts themselves, outside the repository (they quote
solutions).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(REPO, "agents")]

import transcripts as T  # noqa: E402
from harness_next import draft as D  # noqa: E402
from harness_next import overwrite as O  # noqa: E402
from harness_next import stall as S  # noqa: E402
from harness_next import textcall as TC  # noqa: E402
from harness_next import turn_hint as TH  # noqa: E402

_DEST = re.compile(r"(/tmp/eval_[\w.-]+/[\w./-]*\.[A-Za-z0-9]{1,5})\b")
NEW_STALL = ("same_result", "error_repeat", "file_churn", "ab_pingpong")
#: The runner's tool names (agents/tools.py's registry, harness11): a text
#: call naming anything else is not one the runner could run.
RUNNER_TOOLS = {"bash", "read_file", "write_file", "edit_file", "list_files", "grep", "fetch",
                "web_search", "update_plan", "task_done"}


@dataclass
class Reply:
    n: int
    t: float | None = None
    finish: str | None = None
    reasoning: str = ""
    content: str = ""
    calls: list = field(default_factory=list)       # (name, args, result)
    parse_errors: list = field(default_factory=list)  # (tool, chars, cut_by_cap)
    capped_empty: bool = False
    capped_text: bool = False
    act_nudge: bool = False
    repeat_guard: int = 0


def _ts(s):
    try:
        return datetime.fromisoformat(s).timestamp() if s else None
    except ValueError:
        return None


def parse_transcript(path: str) -> tuple[dict, list[Reply]]:
    start, replies, cur = {}, [], None
    for e in T.read_events(path):
        t = e.get("type")
        if t == "start":
            start = e
        elif t == "iteration":
            cur = Reply(e.get("number") or len(replies) + 1, _ts(e.get("timestamp")))
            replies.append(cur)
        elif cur is None:
            continue
        elif t == "response_model":
            cur.finish = e.get("finish_reason")
        elif t == "reasoning":
            cur.reasoning = e.get("text") or ""
        elif t == "assistant":
            cur.content = e.get("content") or ""
        elif t == "tool_call":
            cur.calls.append((e.get("name"), e.get("args"), e.get("result") or ""))
        elif t == "tool_call_parse_error":
            cur.parse_errors.append((e.get("tool"), e.get("chars"), e.get("cut_by_cap")))
        elif t == "output_cap":
            if "reasoning_chars" in e:
                cur.capped_empty = True
            else:
                cur.capped_text = True
        elif t == "act_nudge":
            cur.act_nudge = True
        elif t == "repeat_guard":
            cur.repeat_guard += 1
    return start, replies


def dests_of(task_text: str) -> list[str]:
    """The source files a task names under /tmp/eval_*: the graded
    destinations. Inputs and fixtures (.txt, .json, ...) are left out."""
    seen = []
    for m in _DEST.finditer(task_text or ""):
        p = m.group(1).rstrip(".")
        if os.path.splitext(p)[1] in D.EXT_LANG and p not in seen:
            seen.append(p)
    return seen


def parse_arm(spec: str) -> dict:
    label, rest = spec.split("=", 1)
    parts = rest.split("@")
    arm = {"label": label, "results": parts[0].split(","), "logs": parts[1], "tz": None, "engine": None}
    for p in parts[2:]:
        k, _, v = p.partition("=")
        arm[k] = v
    return arm


def load_units(arm: dict, tasks: dict) -> list[dict]:
    T.set_default_tz(arm.get("tz"))
    rows, paths = {}, {}
    for rp in arm["results"]:
        with open(rp) as f:
            data = json.load(f)
        rr = {r["id"]: r for r in data.get("tasks", []) if r.get("role", "scored") == "scored"}
        since, until = T.results_window(rp)
        idx = T.index_logs(arm["logs"], since, until)
        got = T.match_transcripts({u: (tasks.get(u) or {}).get("task") for u in rr}, idx)
        for u, r in rr.items():
            rows[u] = r
            if u in got:
                paths[u] = got[u]
    T.set_default_tz(None)
    out = []
    for u, r in sorted(rows.items()):
        if u not in paths:
            continue
        code, it, mx = r.get("agent_exit_code"), r.get("iterations") or 0, r.get("max_iter") or 0
        end = "wall" if code == -1 else ("turns" if mx and it >= mx else "own")
        out.append({"unit": u, "passed": bool(r.get("passed")), "end": end, "iterations": it,
                    "max_iter": mx, "elapsed": r.get("elapsed_seconds"), "transcript": paths[u],
                    "dests": dests_of((tasks.get(u) or {}).get("task", ""))})
    return out


# ------------------------------------------------------------------ helpers

def run_stall(replies: list[Reply]) -> dict:
    det = S.StallDetector()
    fires = []
    for r in replies:
        fires += det.observe_reply(len(r.calls))
        for name, args, result in r.calls:
            fires += det.observe_call(name, args, result)
    return {"fires": [(f.pattern, f.reply_index, f.count) for f in fires],
            "repeat_guard": sum(r.repeat_guard for r in replies)}


def run_textcall(replies: list[Reply], engine: str | None) -> dict:
    verdicts = Counter()
    ex = []
    sim = Counter()   # 0086 simulation on rows that still return cut calls
    for r in replies:
        if r.calls and not r.parse_errors:
            continue
        if r.parse_errors and any(c for _, _, c in r.parse_errors):
            # Ground truth: the server returned a cut call. Hide it as 0086 does.
            v = TC.classify(finish_reason=r.finish or "", content="", reasoning=r.reasoning,
                            has_tool_calls=False, engine=None)
            sim["cut_hidden_" + ("hit" if v.kind == "withheld_cut" else "miss")] += 1
            continue
        if r.calls:
            continue
        v = TC.classify(finish_reason=r.finish or "", content=r.content, reasoning=r.reasoning,
                        has_tool_calls=False, engine=engine, tools=RUNNER_TOOLS)
        verdicts[v.kind] += 1
        if v.kind == "prose" and TC.find_text_calls(r.content):
            verdicts["text_call_unknown_tool"] += 1
        if v.kind in ("text_call", "cut_text", "withheld_cut"):
            ex.append({"reply": r.n, "kind": v.kind, "tool": v.tool, "finish": r.finish,
                       "calls": [c.name for c in v.calls]})
        if r.finish == "length" and not r.content.strip():
            # Same rule, engine-agnostic: its false-positive rate on think-only replies.
            v2 = TC.classify(finish_reason="length", content="", reasoning=r.reasoning,
                             has_tool_calls=False, engine=None)
            sim["thinkonly_" + ("flagged" if v2.kind == "withheld_cut" else "clear")] += 1
    return {"verdicts": dict(verdicts), "examples": ex, "sim0086": dict(sim)}


def _writes_to(name, args, dests):
    if not isinstance(args, dict):
        return None
    if name in ("write_file", "edit_file"):
        p = O._norm(str(args.get("path", "")))
        if p in [O._norm(d) for d in dests]:
            return p, str(args.get("content") or args.get("new_string") or "")
    if name == "bash":
        for p, content in O.heredoc_writes(str(args.get("command", ""))):
            if O._norm(p) in [O._norm(d) for d in dests]:
                return O._norm(p), content
    return None


def run_draft(replies: list[Reply], dests: list[str]) -> dict:
    primary = dests[0] if dests else None
    rows = []
    for i, r in enumerate(replies):
        if not r.capped_empty:
            continue
        d = D.extract_draft(r.reasoning, dest=primary)
        row = {"reply": r.n, "draft": bool(d), "lines": d.lines if d else 0,
               "outside_tail": bool(d and not d.in_tail), "complete": bool(d and d.complete),
               "next_write_in": None, "next_write_s": None, "reuse": None}
        if d:
            for j in range(i + 1, len(replies)):
                hit = next((w for w in (_writes_to(n, a, dests) for n, a, _ in replies[j].calls) if w), None)
                if hit:
                    row["next_write_in"] = j - i
                    if replies[j].t and r.t:
                        row["next_write_s"] = round(replies[j].t - (replies[i + 1].t or r.t), 1) \
                            if i + 1 < len(replies) else None
                    row["reuse"] = round(D.similarity(d.code, hit[1]), 2)
                    break
        rows.append(row)
    wrote_ever = any(_writes_to(n, a, dests) for r in replies for n, a, _ in r.calls)
    return {"capped_empty": rows, "dest_written": wrote_ever}


def run_overwrite(replies: list[Reply], dests: list[str]) -> dict:
    g = O.OverwriteGuard(dests)
    warns = []
    for r in replies:
        for name, args, result in r.calls:
            if name == "write_file" and isinstance(args, dict) and str(result).startswith("Wrote"):
                w = g.check_write(str(args.get("path", "")), str(args.get("content", "")), r.n)
                if w:
                    warns.append(w)
            cut = len(result or "") >= 2000 and not re.search(r"\(exit code -?\d+\)\s*$", result or "")
            warns += g.observe_call(name, args, result, r.n, result_cut=cut)
    out = []
    for w in warns:
        hist = g.history.get(w.path, [])
        later = [v for v in hist if v.written_at >= w.reply_index]
        repassed = any(v.passed_at is not None for v in later)
        final = g.versions.get(w.path)
        final_is_good = bool(final and final.digest == O._h(w.lastgood))
        out.append({"path": os.path.basename(w.path), "reply": w.reply_index, "passed_at": w.passed_at,
                    "repassed_later": repassed, "final_is_lastgood": final_is_good,
                    "final_passed": bool(final and final.passed_at is not None)})
    # The end state: a destination whose final content never passed, while
    # an earlier version did (the "worse file at the end" behaviour).
    regress = []
    for p, hist in g.history.items():
        final = g.versions[p]
        if final.passed_at is None and any(v.passed_at is not None for v in hist[:-1]):
            last_good = max(v.written_at for v in hist[:-1] if v.passed_at is not None)
            regress.append({"path": os.path.basename(p), "last_good_written": last_good,
                            "final_written": final.written_at, "final_known": final.digest is not None})
    return {"warnings": out, "end_regressions": regress,
            "passes": sum(1 for h in g.history.values() for v in h if v.passed_at is not None)}


def run_turn_hint(replies: list[Reply]) -> dict:
    return TH.batchable_pairs([[(n, a if isinstance(a, dict) else {}, res) for n, a, res in r.calls]
                               for r in replies])


# ------------------------------------------------------------------ aggregate

def replay_unit(u: dict, engine: str | None) -> dict:
    _, replies = parse_transcript(u["transcript"])
    return {**u, "transcript": os.path.basename(u["transcript"]), "replies": len(replies),
            "stall": run_stall(replies), "textcall": run_textcall(replies, engine),
            "draft": run_draft(replies, u["dests"]), "overwrite": run_overwrite(replies, u["dests"]),
            "turn_hint": run_turn_hint(replies)}


def summarize(units: list[dict]) -> dict:
    s: dict = {"units": len(units), "pass": sum(u["passed"] for u in units)}
    # stall
    st = {}
    for pat in NEW_STALL + ("monologue",):
        fired = [u for u in units if any(f[0] == pat for f in u["stall"]["fires"])]
        st[pat] = {"units_pass": sum(u["passed"] for u in fired),
                   "units_fail": sum(not u["passed"] for u in fired),
                   "fires": sum(1 for u in units for f in u["stall"]["fires"] if f[0] == pat)}
    anyf = [u for u in units if any(f[0] in NEW_STALL for f in u["stall"]["fires"])]
    first = {u["unit"]: min(f[1] for f in u["stall"]["fires"] if f[0] in NEW_STALL) for u in anyf}
    passing = [u for u in units if u["passed"]]
    early_fp = [u["unit"] for u in anyf if u["passed"] and first[u["unit"]] <= u["replies"] - 5]
    fails = [u for u in anyf if not u["passed"]]
    st["any"] = {"units_pass": sum(u["passed"] for u in anyf), "units_fail": len(fails),
                 "early_fire_in_pass": len(early_fp),
                 "early_fire_in_pass_share": round(len(early_fp) / max(len(passing), 1), 3),
                 "replies_after_first_fire_in_fails": sum(u["replies"] - first[u["unit"]] for u in fails),
                 "fails_ending_on_turns_with_fire": sum(u["end"] == "turns" for u in fails),
                 "runner_repeat_guard_units": sum(1 for u in units if u["stall"]["repeat_guard"]),
                 "fired_where_repeat_guard_silent": sum(1 for u in anyf if not u["stall"]["repeat_guard"])}
    s["stall"] = st
    # textcall
    v = Counter()
    sim = Counter()
    for u in units:
        v.update(u["textcall"]["verdicts"])
        sim.update(u["textcall"]["sim0086"])
    tcu = [u for u in units if any(e["kind"] in ("text_call", "cut_text", "withheld_cut")
                                   for e in u["textcall"]["examples"])]
    s["textcall"] = {"verdicts": dict(v), "sim0086": dict(sim),
                     "units": len(tcu), "units_fail": sum(not u["passed"] for u in tcu)}
    # draft
    rows = [r for u in units for r in u["draft"]["capped_empty"]]
    dr = [r for r in rows if r["draft"]]
    reused = [r for r in dr if r["reuse"] is not None and r["reuse"] >= 0.5]
    s["draft"] = {"capped_empty": len(rows), "with_draft": len(dr),
                  "outside_tail": sum(r["outside_tail"] for r in dr),
                  "complete_fence": sum(r["complete"] for r in dr),
                  "next_dest_write_reused_ge_0.5": len(reused),
                  "seconds_to_that_write": sum(r["next_write_s"] or 0 for r in reused),
                  "fail_units_with_draft": sum(1 for u in units if not u["passed"]
                                               and any(r["draft"] for r in u["draft"]["capped_empty"])),
                  "fail_units_draft_dest_never_written": sorted(
                      u["unit"] for u in units if not u["passed"] and not u["draft"]["dest_written"]
                      and any(r["draft"] for r in u["draft"]["capped_empty"]))}
    # overwrite
    ws = [(u, w) for u in units for w in u["overwrite"]["warnings"]]
    s["overwrite"] = {"warnings": len(ws), "units_pass": len({u["unit"] for u, _ in ws if u["passed"]}),
                      "units_fail": len({u["unit"] for u, _ in ws if not u["passed"]}),
                      "fail_warn_not_recovered": sorted({u["unit"] for u, w in ws if not u["passed"]
                                                         and not w["repassed_later"]}),
                      "end_regression_units_fail": sorted(u["unit"] for u in units if not u["passed"]
                                                          and u["overwrite"]["end_regressions"]),
                      "end_regression_units_pass": sum(1 for u in units if u["passed"]
                                                       and u["overwrite"]["end_regressions"]),
                      "units_with_a_pass_mark": sum(1 for u in units if u["overwrite"]["passes"])}
    # turn hint
    th = Counter()
    for u in units:
        th.update({k: v for k, v in u["turn_hint"].items()})
    tl = [u for u in units if u["end"] == "turns" and not u["passed"]]
    s["turn_hint"] = {**dict(th), "turn_limit_fails": len(tl),
                      "pairs_in_turn_limit_fails": sum(u["turn_hint"]["write_then_run"]
                                                       + u["turn_hint"]["read_then_read"] for u in tl)}
    return s


def multi_call_stats(log_dirs: list[str]) -> dict:
    out: dict = defaultdict(Counter)
    for d in log_dirs:
        for p in sorted(os.listdir(d)):
            if not p.startswith("agent-"):
                continue
            start, replies = parse_transcript(os.path.join(d, p))
            m = start.get("model") or "?"
            for r in replies:
                out[m]["replies"] += 1
                out[m]["multi"] += len(r.calls) >= 2
    return {m: {**c, "share": round(c["multi"] / max(c["replies"], 1), 4)} for m, c in out.items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("arms", nargs="*", help="LABEL=RESULTS[,RESULTS]@LOGS_DIR[@tz=UTC][@engine=NAME]")
    ap.add_argument("--json", help="write {label: {summary, units}} here")
    ap.add_argument("--multi", nargs="*", default=[], help="log dirs: multi-call reply share per model")
    a = ap.parse_args(argv)
    tasks = T.load_task_texts(REPO)
    report = {}
    for spec in a.arms:
        arm = parse_arm(spec)
        units = [replay_unit(u, arm.get("engine")) for u in load_units(arm, tasks)]
        report[arm["label"]] = {"summary": summarize(units), "units": units, "engine": arm.get("engine")}
        s = report[arm["label"]]["summary"]
        print(f"\n== {arm['label']}: {s['units']} units, {s['pass']} pass")
        print(json.dumps({k: s[k] for k in ("stall", "textcall", "draft", "overwrite", "turn_hint")}, indent=1))
    if a.multi:
        report["_multi"] = multi_call_stats(a.multi)
        print(json.dumps(report["_multi"], indent=1))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(report, f, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
