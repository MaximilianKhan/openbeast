#!/usr/bin/env python3
"""Does THIS engine honour the per-request reasoning knobs the budget-schedule
proxy writes? Run it before any arm (the HARNESS_NOTES rule for any
thinking-off mechanism: probe first, at agent context lengths, gate the arm).

    python3 evals/proxies/probe_knobs.py --url http://127.0.0.1:8080 \
        --engine llama.cpp --model <served id> [--api-key-env NAME] \
        [--pad-chars 400000] [--json]

Four requests, each non-streamed, at temperature 0 and a fixed seed, with the
same question that makes a thinking model think at length:
  base      thinking on, max_tokens --cap
  budget    + the engine's budget field at --budget tokens
  off       chat_template_kwargs.enable_thinking=false
  effort    + reasoning_effort=--effort (only with --effort)
plus what the server says about itself (llama.cpp /props reasoning_effort_levels;
TensorFold /v1/models capabilities.thinking_budget / thinking_switch).

Verdicts (exit 0 only when every probed knob is HONOURED):
  budget   HONOURED when budget's reasoning is under half of base's and base
           thought more than 4x the budget (else INCONCLUSIVE); REFUSED on a 4xx
  off      HONOURED when off's reasoning_chars == 0 and base thought at all
           (INCONCLUSIVE when base did not)
  effort   CHANGED when its reasoning differs from base by more than 25%
  any      ERROR when a run it reads got no HTTP answer (refused connection,
           timeout, a body that is not JSON): status 0 in the runs
Reasoning counts both the reasoning_content / reasoning fields and a think
block left inline in content (<think>...</think>, or text before a lone
</think>), so a server without a reasoning parser cannot pass "off" by
hiding its thoughts in content.

--pad-chars puts filler text (an inert reference block) in the system message
so the probe runs at an agent-sized prompt (400,000 chars ~ 100K+ tokens).
Never run it against an endpoint an eval is using: it holds a slot.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import schedule_policy as sp  # noqa: E402

QUESTION = ("Find every integer n with 1 <= n <= 60 such that n^2 + n + 41 is composite. "
            "Check each case carefully before answering, then give the list only.")


def _post(url: str, body: dict, key: str | None, timeout: float) -> tuple[int, dict, float]:
    data = json.dumps(body).encode()
    hdr = {"Content-Type": "application/json", "X-OpenBeast-Gate-Defaults": "off"}
    if key:
        hdr["Authorization"] = f"Bearer {key}"
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=hdr),
                                    timeout=timeout) as r:
            return r.status, json.load(r), time.monotonic() - t0
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read() or b"{}")
        except ValueError:
            j = {}
        return e.code, j, time.monotonic() - t0
    except (urllib.error.URLError, OSError, ValueError) as e:
        # no HTTP answer (refused, DNS, timeout) or a body that is not JSON:
        # status 0, so the verdicts read ERROR and the other runs still print
        return 0, {"error": {"message": type(e).__name__}}, time.monotonic() - t0


def _get(url: str, key: str | None, timeout: float) -> dict | None:
    hdr = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=timeout) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def _split_inline_think(content: str) -> tuple[int, int]:
    """(reasoning chars, answer chars) of a content string that may carry its
    think block inline: <think>...</think>, an unclosed <think>..., or the
    text before a lone </think> (a template that opened the block itself)."""
    open_at, close_at = content.find("<think>"), content.find("</think>")
    if open_at >= 0:
        start = open_at + len("<think>")
        end = content.find("</think>", start)
        if end < 0:
            return len(content) - start, open_at
        return end - start, len(content) - (end + len("</think>")) + open_at
    if close_at >= 0:
        return close_at, len(content) - (close_at + len("</think>"))
    return 0, len(content)


def _shape(status: int, j: dict, secs: float) -> dict:
    ch = ((j.get("choices") or [{}])[0]) if isinstance(j, dict) else {}
    ch = ch if isinstance(ch, dict) else {}
    m = ch.get("message") or {}
    r = m.get("reasoning_content") or m.get("reasoning") or ""
    content = m.get("content") if isinstance(m.get("content"), str) else ""
    inline, answer = _split_inline_think(content)
    usage = j.get("usage") if isinstance(j, dict) else None
    err = (j.get("error") or {}) if isinstance(j, dict) else {}
    return {"status": status, "finish_reason": ch.get("finish_reason"),
            "reasoning_chars": (len(r) if isinstance(r, str) else 0) + inline,
            "inline_think": inline > 0,
            "content_chars": answer,
            "completion_tokens": (usage or {}).get("completion_tokens"),
            "seconds": round(secs, 2),
            "error": err.get("message") if (status >= 400 or status == 0) and isinstance(err, dict) else None}


def probe(url: str, model: str, engine: sp.EngineProfile, key: str | None = None, cap: int = 4096,
          budget: int = 256, effort: str | None = None, pad_chars: int = 0,
          timeout: float = 900.0) -> dict:
    base_url = url.rstrip("/")
    sys_msg = "You are a careful assistant."
    if pad_chars:
        line = "Reference note: this line is inert filler for a context-length probe. "
        sys_msg += "\n\n" + (line * (pad_chars // len(line) + 1))[:pad_chars]
    body = {"model": model, "messages": [{"role": "system", "content": sys_msg},
                                         {"role": "user", "content": QUESTION}],
            "max_tokens": cap, "temperature": 0, "seed": 7,
            "chat_template_kwargs": {"enable_thinking": True}}
    chat = base_url + "/v1/chat/completions"
    out: dict = {"engine": engine.name, "model": model, "cap": cap, "pad_chars": pad_chars,
                 "server": {}, "runs": {}, "verdicts": {}}
    props = _get(base_url + "/props", key, 30)
    if isinstance(props, dict):
        caps = props.get("chat_template_caps") or {}
        out["server"]["reasoning_effort_levels"] = caps.get("reasoning_effort_levels")
    models = _get(base_url + "/v1/models", key, 30)
    if isinstance(models, dict):
        for m in models.get("data") or []:
            if isinstance(m, dict) and isinstance(m.get("capabilities"), dict):
                c = m["capabilities"]
                out["server"]["capabilities"] = {k: c.get(k) for k in (
                    "thinking_budget", "thinking_switch", "thinking_applicable", "reasoning")}
                break
    out["runs"]["base"] = _shape(*_post(chat, body, key, timeout))
    if engine.budget_field:
        out["runs"]["budget"] = _shape(*_post(chat, {**body, engine.budget_field: budget}, key, timeout))
    out["runs"]["off"] = _shape(*_post(chat, {**body, "chat_template_kwargs": {"enable_thinking": False}},
                                       key, timeout))
    if effort and engine.effort_field:
        out["runs"]["effort"] = _shape(*_post(chat, {**body, engine.effort_field: effort}, key, timeout))
    b = out["runs"]["base"]
    base_err = b["status"] == 0 or b["status"] >= 400
    if "budget" in out["runs"]:
        r = out["runs"]["budget"]
        if r["status"] == 0 or b["status"] == 0:
            out["verdicts"]["budget"] = "ERROR"
        elif 400 <= r["status"] < 500:
            out["verdicts"]["budget"] = "REFUSED"
        elif b["reasoning_chars"] <= 4 * budget * 3:
            out["verdicts"]["budget"] = "INCONCLUSIVE"   # base did not think long enough
        elif r["reasoning_chars"] < b["reasoning_chars"] / 2:
            out["verdicts"]["budget"] = "HONOURED"
        else:
            out["verdicts"]["budget"] = "IGNORED"
    off = out["runs"]["off"]
    if off["status"] == 0:
        out["verdicts"]["off"] = "ERROR"
    elif off["status"] >= 400:
        out["verdicts"]["off"] = "REFUSED"
    elif off["reasoning_chars"] > 0:
        out["verdicts"]["off"] = "IGNORED"
    elif base_err:
        out["verdicts"]["off"] = "ERROR"          # no base to compare against
    elif b["reasoning_chars"] == 0:
        out["verdicts"]["off"] = "INCONCLUSIVE"   # base did not think: nothing to turn off
    else:
        out["verdicts"]["off"] = "HONOURED"
    if "effort" in out["runs"]:
        e = out["runs"]["effort"]
        if e["status"] == 0 or base_err:
            out["verdicts"]["effort"] = "ERROR"
        elif e["status"] >= 400:
            out["verdicts"]["effort"] = "REFUSED"
        else:
            base_r = max(1, b["reasoning_chars"])
            out["verdicts"]["effort"] = ("CHANGED" if abs(e["reasoning_chars"] - base_r) / base_r > 0.25
                                         else "UNCHANGED")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", required=True, help="engine origin (no /v1)")
    ap.add_argument("--model", required=True)
    ap.add_argument("--engine", required=True, choices=sorted(sp.ENGINES))
    ap.add_argument("--api-key-env")
    ap.add_argument("--cap", type=int, default=4096)
    ap.add_argument("--budget", type=int, default=256)
    ap.add_argument("--effort")
    ap.add_argument("--pad-chars", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=900.0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    key = os.environ.get(a.api_key_env, "") if a.api_key_env else None
    res = probe(a.url, a.model, sp.ENGINES[a.engine], key, a.cap, a.budget, a.effort,
                a.pad_chars, a.timeout)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        for k, v in res["runs"].items():
            print(f"{k:7s} {v}")
        print("server ", res["server"])
        for k, v in res["verdicts"].items():
            print(f"verdict {k}: {v}")
    good = {"budget": "HONOURED", "off": "HONOURED", "effort": "CHANGED"}
    return 0 if all(v == good[k] for k, v in res["verdicts"].items()) else 1


if __name__ == "__main__":
    sys.exit(main())
