#!/usr/bin/env python3
"""OpenAI-API bench client (stdlib only). Copied from strata-bench-2026-11-23; 2026-11-23 inkling-perf adds --extra and the vLLM `reasoning` delta field.
2026-12-15 (docs/reports/BASALT_V073_SPEED-2026-12-15.md): checked in as scripts/engines/basalt_bench.py, the
instrument of every Basalt speed number in docs/reports since 2026-11-23, unchanged but for the `longdecode` mode.

decode:  streamed chat completions, greedy, max_tokens N; decode tok/s = (completion_tokens-1)/(t_last-t_first).
         --streams K runs K identical-shape requests at once (aggregate = sum tokens / wall of the decode window).
prefill: one request per size; prompt built from /data/longtext.txt cut to ~N tokens; reports usage.prompt_tokens
         and TTFT -> prefill tok/s = prompt_tokens / TTFT (max_tokens 1).
longdecode: per size, --runs requests of ~N tokens of /data/longtext.txt (a unique first line defeats prompt caches)
         asking for a long summary, max_tokens --max-tokens; reports prefill tok/s = prompt_tokens / TTFT and
         decode tok/s = (completion_tokens-1)/(t_last-t_first) of the same request: decode at that context depth.
needle:  plants a passphrase at 40% depth of ~N tokens and asks for it.

The API key: --key-file F (a 0600 file, like basalt_probe_588.py) or the
environment variable OPENBEAST_BENCH_KEY. --key K still works but warns: a
value on argv is readable by every local user in ps and /proc/<pid>/cmdline
for the whole run. The key is never written to the --out record.
"""
import argparse, json, os, statistics, sys, threading, time, urllib.request

def post_stream(base, key, body, timeout):
    req = urllib.request.Request(base + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})})
    t0 = time.perf_counter(); t_first = t_last = None; text = []; usage = None; timings = None; n_chunks = 0; reasoning = []
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            ev = json.loads(data)
            if ev.get("usage"): usage = ev["usage"]
            if ev.get("timings"): timings = ev["timings"]
            for ch in ev.get("choices") or []:
                d = ch.get("delta") or {}
                piece = d.get("content") or ""
                rpiece = d.get("reasoning_content") or d.get("reasoning") or ""
                if piece or rpiece:
                    now = time.perf_counter()
                    if t_first is None: t_first = now
                    t_last = now; n_chunks += 1
                    text.append(piece); reasoning.append(rpiece)
    t_end = time.perf_counter()
    return dict(t0=t0, t_first=t_first, t_last=t_last, t_end=t_end, text="".join(text), reasoning="".join(reasoning),
                usage=usage, timings=timings, n_chunks=n_chunks)

def post_raw(base, body, timeout):
    # llama-server /completion stream; prompt pre-rendered like Strata's inkling_dialect (effort none + text opener)
    req = urllib.request.Request(base + "/completion", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.perf_counter(); t_first = t_last = None; text = []; timings = None; n_chunks = 0; n_pred = None
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            ev = json.loads(line[5:].strip())
            if ev.get("content"):
                now = time.perf_counter(); t_first = t_first or now; t_last = now; n_chunks += 1; text.append(ev["content"])
            if ev.get("timings"): timings = ev["timings"]
            if ev.get("stop"):
                n_pred = ev.get("tokens_predicted"); break
    return dict(t0=t0, t_first=t_first, t_last=t_last, t_end=time.perf_counter(), text="".join(text), reasoning="",
                usage={"completion_tokens": n_pred or (timings or {}).get("predicted_n")}, timings=timings, n_chunks=n_chunks)

_RAW_CACHE = {}
def raw_prompt(base, prompt):
    if prompt not in _RAW_CACHE:
        req = urllib.request.Request(base + "/apply-template", json.dumps({"messages": [{"role": "user", "content": prompt}],
              "chat_template_kwargs": {"reasoning_effort": "none", "enable_thinking": False}}).encode(), {"Content-Type": "application/json"})
        _RAW_CACHE[prompt] = json.loads(urllib.request.urlopen(req, timeout=60).read())["prompt"] + "<|message_model|><|content_text|>"
    return _RAW_CACHE[prompt]

def chat_body(model, prompt, max_tokens, stream=True):
    return {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
            "temperature": 0, "top_p": 1, "stream": stream, "stream_options": {"include_usage": True}} | EXTRA

def decode(a):
    prompts = json.load(open(a.prompts))
    out = []
    for kind in ("code", "prose"):
        for pi, p in enumerate(prompts[kind]):
            if a.warmup:
                if a.raw:
                    post_raw(a.base, {"prompt": raw_prompt(a.base, p), "n_predict": 32, "temperature": 0, "stream": True}, a.timeout)
                else:
                    post_stream(a.base, a.key, chat_body(a.model, p, 32), a.timeout)
            for run in range(a.runs):
                res = [None] * a.streams
                def go(i):
                    if a.raw:
                        res[i] = post_raw(a.base, {"prompt": raw_prompt(a.base, p), "n_predict": a.max_tokens, "temperature": 0,
                                                   "top_k": 1, "stream": True}, a.timeout)
                    else:
                        res[i] = post_stream(a.base, a.key, chat_body(a.model, p, a.max_tokens), a.timeout)
                th = [threading.Thread(target=go, args=(i,)) for i in range(a.streams)]
                [t.start() for t in th]; [t.join() for t in th]
                per = []
                for r in res:
                    n = (r["usage"] or {}).get("completion_tokens") or 0
                    dt = (r["t_last"] - r["t_first"]) if r["t_first"] else 0
                    per.append(dict(n=n, tps=(n - 1) / dt if dt > 0 and n > 1 else 0.0, ttft=(r["t_first"] - r["t0"]) if r["t_first"] else None,
                                    server_tps=(r["timings"] or {}).get("predicted_per_second"),
                                    draft_n=(r["timings"] or {}).get("draft_n"), draft_acc=(r["timings"] or {}).get("draft_n_accepted"),
                                    chunks=r["n_chunks"]))
                w0 = min(r["t_first"] for r in res if r["t_first"]); w1 = max(r["t_last"] for r in res if r["t_last"])
                agg = sum(x["n"] for x in per) / (w1 - w0) if w1 > w0 else 0
                rec = dict(kind=kind, prompt=pi, run=run, streams=a.streams, per=per, agg_tps=agg,
                           sample=res[0]["text"][:300] if run == 0 else None)
                out.append(rec)
                print(json.dumps({k: rec[k] for k in ("kind", "prompt", "run", "agg_tps")} | {"tps": [round(x["tps"], 1) for x in per], "n": [x["n"] for x in per]}), flush=True)
                if run == 0:
                    with open(a.out + f".{kind}{pi}.txt", "w") as f: f.write(res[0]["text"])
    summ = {}
    for kind in ("code", "prose"):
        rows = [r for r in out if r["kind"] == kind]
        summ[kind] = dict(median_per_stream_tps=statistics.median(x["tps"] for r in rows for x in r["per"]),
                          median_agg_tps=statistics.median(r["agg_tps"] for r in rows),
                          median_tokens=statistics.median(x["n"] for r in rows for x in r["per"]),
                          per_prompt_median=[statistics.median(x["tps"] for r in rows if r["prompt"] == pi for x in r["per"]) for pi in range(len(prompts[kind]))])
    json.dump(dict(args=record_args(a), summary=summ, rows=out), open(a.out, "w"), indent=1)
    print("SUMMARY", json.dumps(summ))

def build_long(n_tokens, chars_per_tok):
    txt = open(a_global.longtext).read()
    need = int(n_tokens * chars_per_tok)
    while len(txt) < need: txt += "\n\n" + txt
    return txt[:need]

def prefill(a):
    out = []
    for size in a.sizes:
        body_text = build_long(size, a.cpt)
        prompt = "Read the following document, then answer with one word: OK.\n\n" + body_text + "\n\nAnswer with one word: OK."
        for run in range(a.runs):
            prefix = f"[run {run} {time.time_ns()}] "   # defeat prompt caches
            try:
                r = post_stream(a.base, a.key, chat_body(a.model, prefix + prompt, 1), a.timeout)
            except Exception as e:
                print(json.dumps(dict(size=size, run=run, error=repr(e))), flush=True); out.append(dict(size=size, run=run, error=repr(e))); break
            pt = (r["usage"] or {}).get("prompt_tokens")
            ttft = (r["t_first"] or r["t_end"]) - r["t0"]
            rec = dict(size=size, run=run, prompt_tokens=pt, ttft=ttft, pp_tps=pt / ttft if pt else None,
                       server_pp_tps=(r["timings"] or {}).get("prompt_per_second"))
            out.append(rec); print(json.dumps(rec), flush=True)
    summ = {}
    for size in a.sizes:
        rows = [r for r in out if r["size"] == size and r.get("pp_tps")]
        if rows:
            summ[str(size)] = dict(prompt_tokens=rows[0]["prompt_tokens"], median_pp_tps=statistics.median(r["pp_tps"] for r in rows),
                                   median_ttft=statistics.median(r["ttft"] for r in rows), n=len(rows))
    json.dump(dict(args=record_args(a), summary=summ, rows=out), open(a.out, "w"), indent=1)
    print("SUMMARY", json.dumps(summ))

def longdecode(a):
    out = []
    for size in a.sizes:
        body_text = build_long(size, a.cpt)
        ask = ("\n\nWrite a long, detailed, section-by-section summary of the document above, in plain prose, "
               "covering every component it describes. Do not stop early.")
        for run in range(a.runs):
            prefix = f"[run {run} {time.time_ns()}] "   # defeat prompt caches
            try:
                r = post_stream(a.base, a.key, chat_body(a.model, prefix + "Read the following document.\n\n" + body_text + ask, a.max_tokens), a.timeout)
            except Exception as e:
                print(json.dumps(dict(size=size, run=run, error=repr(e))), flush=True); out.append(dict(size=size, run=run, error=repr(e))); break
            pt = (r["usage"] or {}).get("prompt_tokens"); n = (r["usage"] or {}).get("completion_tokens") or 0
            ttft = (r["t_first"] or r["t_end"]) - r["t0"]
            dt = (r["t_last"] - r["t_first"]) if r["t_first"] else 0
            rec = dict(size=size, run=run, prompt_tokens=pt, ttft=ttft, pp_tps=pt / ttft if pt else None,
                       n=n, tps=(n - 1) / dt if dt > 0 and n > 1 else None)
            out.append(rec); print(json.dumps(rec), flush=True)
    summ = {}
    for size in a.sizes:
        rows = [r for r in out if r["size"] == size and r.get("tps")]
        if rows:
            summ[str(size)] = dict(prompt_tokens=rows[0]["prompt_tokens"], median_pp_tps=statistics.median(r["pp_tps"] for r in rows),
                                   median_tps=statistics.median(r["tps"] for r in rows), median_tokens=statistics.median(r["n"] for r in rows),
                                   n=len(rows))
    json.dump(dict(args=record_args(a), summary=summ, rows=out), open(a.out, "w"), indent=1)
    print("SUMMARY", json.dumps(summ))

def needle(a):
    body_text = build_long(a.sizes[0], a.cpt)
    cut = int(len(body_text) * 0.4); cut = body_text.rfind("\n", 0, cut) + 1
    fact = "\nIMPORTANT NOTE: The secret passphrase for the archive vault is cobalt-heron-4471.\n"
    prompt = body_text[:cut] + fact + body_text[cut:] + "\n\nQuestion: What is the secret passphrase for the archive vault? Reply with the passphrase only."
    r = post_stream(a.base, a.key, chat_body(a.model, prompt, a.max_tokens), a.timeout)
    ok = "cobalt-heron-4471" in r["text"]
    rec = dict(prompt_tokens=(r["usage"] or {}).get("prompt_tokens"), answer=r["text"].strip()[:200], ok=ok, reasoning_tail=r["reasoning"][-300:], in_reasoning="cobalt-heron-4471" in r["reasoning"], ttft=(r["t_first"] or r["t_end"]) - r["t0"])
    json.dump(rec, open(a.out, "w"), indent=1); print("NEEDLE", json.dumps(rec))

def record_args(a):
    """The arguments as recorded in --out: never the key."""
    return {k: v for k, v in vars(a).items() if k not in ("key", "key_file")}

def resolve_key(ap, a):
    """--key-file, else OPENBEAST_BENCH_KEY, else --key (with a warning)."""
    if a.key_file:
        try:
            with open(a.key_file) as f:
                return f.read().strip()
        except OSError as e:
            ap.error(f"--key-file {a.key_file}: {e.strerror}")
    if a.key:
        print("basalt_bench: WARNING: --key puts the API key on argv, readable by every local user "
              "(ps, /proc/<pid>/cmdline); use --key-file F or OPENBEAST_BENCH_KEY", file=sys.stderr)
        return a.key
    return os.environ.get("OPENBEAST_BENCH_KEY", "")

ap = argparse.ArgumentParser()
ap.add_argument("mode", choices=["decode", "prefill", "longdecode", "needle"])
ap.add_argument("--base", default="http://127.0.0.1:8097")
ap.add_argument("--key-file", default="", help="file holding the API key (preferred; or OPENBEAST_BENCH_KEY)")
ap.add_argument("--key", default="", help="the API key itself (deprecated: visible on argv)")
ap.add_argument("--model", default="inkling-2-mini"); ap.add_argument("--prompts", default="")
ap.add_argument("--runs", type=int, default=5); ap.add_argument("--streams", type=int, default=1)
ap.add_argument("--max-tokens", type=int, default=512); ap.add_argument("--timeout", type=float, default=600)
ap.add_argument("--warmup", action="store_true"); ap.add_argument("--out", required=True)
ap.add_argument("--sizes", type=int, nargs="*", default=[4096]); ap.add_argument("--cpt", type=float, default=4.0)
ap.add_argument("--longtext", default=""); ap.add_argument("--raw", action="store_true", help="llama-server: Strata-equivalent non-thinking prompt via /completion")
ap.add_argument("--extra", default="{}", help="JSON merged into every chat body, e.g. {\"reasoning_effort\":\"none\"}")
a_global = a = ap.parse_args()
if a.mode == "decode" and not a.prompts:
    ap.error("decode needs --prompts FILE (JSON: {\"code\": [...], \"prose\": [...]})")
if a.mode in ("prefill", "longdecode", "needle") and not a.longtext:
    ap.error(f"{a.mode} needs --longtext FILE (the text the long prompts are cut from)")
a.key = resolve_key(ap, a)
EXTRA = json.loads(a.extra)
{"decode": decode, "prefill": prefill, "longdecode": longdecode, "needle": needle}[a.mode](a)
