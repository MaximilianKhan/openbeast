#!/usr/bin/env python3
"""Forced tool calls against an engine, WITHOUT beast-gate's tool-schema pass.

beast-gate's pass (agents/schema_inline.py) exists because TensorFold before
Mia's patch 0123 got three things wrong on a forced call (tool_choice
"required" or a named function), Mia issues #303-305, 2026-12-20:

  ref       a schema with `$ref` into `$defs` was refused (HTTP 400, "Cannot
            find field $defs")
  pattern   a string `pattern` not anchored at both ends was matched against
            the whole value: "\\S" allowed exactly one character
  order     properties came out in schema order, so an optional property
            listed before a required one could never be written

Each case here sends one forced call and checks that the arguments are valid
against the schema as sent, plus the symptom of its bug (a one-character
answer; an optional property the prompt asks for but that never came). A
fourth case, `noca`, has all three at once (the shape of NVIDIA NOCA's plan).
Every case must pass before a serve declares GATE_SCHEMA_COMPAT=0 (the gate
stops rewriting schemas for it): docs/TODO.md, the Mia v1.6.1 item.

Run it on the head Spark against the engine itself (loopback :8000, the
engine key), which never passes through the gate:

  scripts/check-forced-schemas.py
  scripts/check-forced-schemas.py --url http://127.0.0.1:8000 --key-file ~/.config/openbeast/tensorfold-api-key

or through beast-gate with the pass skipped for these requests (the eval
header, X-OpenBeast-Gate-Defaults: off) and a device key:

  scripts/check-forced-schemas.py --url http://127.0.0.1:8090 --key-file <device key file> --gate-defaults-off

Options: --model ID (default: the first /v1/models id), --cases ref,pattern,
order,noca, --repeat N (each case N times; all must pass), --named (also send
each case as a named function choice), --thinking on|off (sets
chat_template_kwargs.enable_thinking; default: send none), --max-tokens N
(default 4096), --timeout S (default 600), --json.
The key is read from the file and sent in a header, never on argv. Stdlib only,
no network beyond --url. Exit 0 = every call passed, 1 = a call failed, 2 = usage
or the server did not answer /v1/models.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

DEFAULT_KEY_FILE = "~/.config/openbeast/tensorfold-api-key"

CASES = {
    "ref": {
        "issue": "#303 $ref/$defs",
        "prompt": ("Make a plan of exactly three steps for repotting a houseplant. Each step has an id "
                   "(s1, s2, s3) and a short title. Call the tool."),
        "name": "propose_plan",
        "schema": {
            "$defs": {"Step": {"type": "object", "additionalProperties": False, "required": ["id", "title"],
                               "properties": {"id": {"type": "string", "minLength": 1},
                                              "title": {"type": "string", "minLength": 1}}}},
            "type": "object", "additionalProperties": False, "required": ["steps"],
            "properties": {"steps": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/Step"}}}},
        "symptom": lambda a: None if len(a.get("steps", [])) >= 2 else "fewer than two steps for a three-step plan",
    },
    "pattern": {
        "issue": "#304 unanchored pattern",
        "prompt": ("In two full sentences, explain why the sky looks blue. Put the sentences in `conclusion`. "
                   "Call the tool."),
        "name": "report",
        "schema": {"type": "object", "additionalProperties": False, "required": ["conclusion"],
                   "properties": {"conclusion": {"type": "string", "minLength": 1, "pattern": "\\S"}}},
        # the bug's symptom: the whole value had to match \S, i.e. one character
        "symptom": lambda a: None if len(a.get("conclusion", "").split()) >= 4
        else "conclusion is %r: cut short (an unanchored pattern read as a whole-value match)" % a.get("conclusion"),
    },
    "order": {
        "issue": "#305 required-not-first order",
        "prompt": ("Create one task for fixing a leaking kitchen tap. Give it an id (lowercase, like fix-tap), "
                   "a one-sentence description and priority 2. Call the tool."),
        "name": "create_task",
        "schema": {"type": "object", "additionalProperties": False, "required": ["id"],
                   "properties": {"description": {"type": "string", "minLength": 1},
                                  "id": {"type": "string", "pattern": "^[a-z][a-z0-9_-]{0,31}$"},
                                  "priority": {"type": "integer"}}},
        # the bug: id (required) is written first and description (listed before it) can never follow
        "symptom": lambda a: None if a.get("description") else
        "no description although the prompt asks for one (an optional property listed before a required one)",
    },
    "noca": {
        "issue": "#303-#305 at once (NOCA's plan shape)",
        "prompt": ("Plan how to rename a file on a desktop in two steps, then state a conclusion in one full "
                   "sentence. Each step needs an id (step1, step2) and a description. Call the tool."),
        "name": "propose_plan",
        "schema": {
            "$defs": {"PlanStep": {"type": "object", "additionalProperties": False, "required": ["id"],
                                   "properties": {"description": {"type": "string", "pattern": "\\S"},
                                                  "id": {"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"},
                                                  "profile": {"anyOf": [{"type": "string", "enum": ["computer_use", "browser_use"]},
                                                                        {"type": "null"}]}}}},
            "type": "object", "additionalProperties": False, "required": ["steps", "conclusion"],
            "properties": {"steps": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/PlanStep"}},
                           "conclusion": {"type": "string", "pattern": "\\S"}}},
        "symptom": lambda a: ("a step has no description" if any(not s.get("description") for s in a.get("steps", []))
                              else "conclusion cut short: %r" % a.get("conclusion")
                              if len(str(a.get("conclusion", "")).split()) < 3 else None),
    },
}


# ---- a JSON Schema check for the keywords the cases use (pattern = re.search, as JSON Schema says)

def _types(v):
    if v is None:
        return {"null"}
    if isinstance(v, bool):
        return {"boolean"}
    if isinstance(v, int):
        return {"integer", "number"}
    if isinstance(v, float):
        return {"number"}
    if isinstance(v, str):
        return {"string"}
    if isinstance(v, list):
        return {"array"}
    if isinstance(v, dict):
        return {"object"}
    return set()


def validate(v, s, root, path="$") -> list[str]:
    if "$ref" in s:
        ref = s["$ref"]
        if not ref.startswith(("#/$defs/", "#/definitions/")):
            return [f"{path}: cannot check $ref {ref}"]
        k, name = ref[2:].split("/", 1)
        s = {**root[k][name], **{x: y for x, y in s.items() if x != "$ref"}}
    errs: list[str] = []
    if "anyOf" in s:
        if all(validate(v, alt, root, path) for alt in s["anyOf"]):
            errs.append(f"{path}: matches no anyOf branch")
    t = s.get("type")
    if t and not (_types(v) & ({t} if isinstance(t, str) else set(t))):
        return errs + [f"{path}: {type(v).__name__} is not {t}"]
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path}: {v!r} not in {s['enum']}")
    if isinstance(v, str):
        if len(v) < s.get("minLength", 0):
            errs.append(f"{path}: shorter than {s['minLength']}")
        if "pattern" in s and not re.search(s["pattern"], v):
            errs.append(f"{path}: {v[:40]!r} does not match {s['pattern']!r}")
    if isinstance(v, list):
        if len(v) < s.get("minItems", 0):
            errs.append(f"{path}: fewer than {s['minItems']} items")
        if "items" in s:
            for i, x in enumerate(v):
                errs += validate(x, s["items"], root, f"{path}[{i}]")
    if isinstance(v, dict):
        props = s.get("properties", {})
        for r in s.get("required", []):
            if r not in v:
                errs.append(f"{path}: required {r!r} missing")
        for k, x in v.items():
            if k in props:
                errs += validate(x, props[k], root, f"{path}.{k}")
            elif s.get("additionalProperties") is False:
                errs.append(f"{path}: unexpected property {k!r}")
    return errs


# ---- HTTP

def _req(url, key, body=None, extra=None, timeout=600):
    h = {"Content-Type": "application/json", **(extra or {})}
    if key:
        h["Authorization"] = "Bearer " + key
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(url, data=data, headers=h, method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def run_case(name, args, key, model, named=False) -> dict:
    c = CASES[name]
    tool = {"type": "function", "function": {"name": c["name"], "description": "Record the answer.",
                                             "parameters": c["schema"]}}
    body = {"model": model, "messages": [{"role": "user", "content": c["prompt"]}], "tools": [tool],
            "tool_choice": {"type": "function", "function": {"name": c["name"]}} if named else "required",
            "max_tokens": args.max_tokens, "stream": False}
    if args.thinking:
        body["chat_template_kwargs"] = {"enable_thinking": args.thinking == "on"}
    extra = {"X-OpenBeast-Gate-Defaults": "off"} if args.gate_defaults_off else None
    out = {"case": name, "issue": c["issue"], "tool_choice": "named" if named else "required", "ok": False}
    try:
        status, text = _req(args.url.rstrip("/") + "/v1/chat/completions", key, body, extra, args.timeout)
    except (OSError, ValueError) as e:
        out["error"] = f"no answer: {type(e).__name__}: {e}"
        return out
    out["http"] = status
    if status != 200:
        out["error"] = f"HTTP {status}: {text[:300]}"
        return out
    try:
        msg = json.loads(text)["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError):
        out["error"] = f"not a chat completion: {text[:300]}"
        return out
    calls = [x for x in (msg.get("tool_calls") or []) if (x.get("function") or {}).get("name") == c["name"]]
    if not calls:
        out["error"] = f"no {c['name']} tool call (content: {str(msg.get('content'))[:200]!r})"
        return out
    raw = calls[0]["function"].get("arguments")
    try:
        a = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        out["error"] = f"arguments are not JSON: {str(raw)[:300]!r}"
        return out
    out["arguments"] = a
    errs = validate(a, c["schema"], c["schema"])
    if errs:
        out["error"] = "not valid against the schema: " + "; ".join(errs[:5])
        return out
    sym = c["symptom"](a) if isinstance(a, dict) else "arguments are not an object"
    if sym:
        out["error"] = "schema-valid, but " + sym
        return out
    out["ok"] = True
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 epilog=__doc__.split("\n\n", 1)[1], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--key-file", default=None)
    ap.add_argument("--model", default=None)
    ap.add_argument("--cases", default="ref,pattern,order,noca")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--named", action="store_true")
    ap.add_argument("--thinking", choices=("on", "off"), default=None)
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--timeout", type=float, default=600)
    ap.add_argument("--gate-defaults-off", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    cases = [x.strip() for x in args.cases.split(",") if x.strip()]
    bad = [x for x in cases if x not in CASES]
    if bad or not cases or args.repeat < 1:
        print(f"unknown case(s) {bad} (known: {','.join(CASES)}) or --repeat < 1", file=sys.stderr)
        return 2
    kf = args.key_file or (DEFAULT_KEY_FILE if os.path.isfile(os.path.expanduser(DEFAULT_KEY_FILE)) else None)
    key = ""
    if kf:
        try:
            key = open(os.path.expanduser(kf)).read().strip()
        except OSError as e:
            print(f"cannot read the key file: {e}", file=sys.stderr)
            return 2
    model = args.model
    if not model:
        try:
            status, text = _req(args.url.rstrip("/") + "/v1/models", key, timeout=15)
            model = json.loads(text)["data"][0]["id"] if status == 200 else None
        except (OSError, ValueError, KeyError, IndexError):
            model = None
        if not model:
            print(f"{args.url}/v1/models did not answer with a model (pass --model, check --key-file)", file=sys.stderr)
            return 2
    results = []
    for _ in range(args.repeat):
        for name in cases:
            for named in ((False, True) if args.named else (False,)):
                r = run_case(name, args, key, model, named)
                results.append(r)
                if not args.json:
                    print(f"{'PASS' if r['ok'] else 'FAIL'}  {name:<8} {r['tool_choice']:<8} {r['issue']}"
                          + ("" if r["ok"] else f"\n      {r['error']}"), flush=True)
    ok = all(r["ok"] for r in results)
    if args.json:
        print(json.dumps({"url": args.url, "model": model, "gate_defaults_off": args.gate_defaults_off,
                          "ok": ok, "results": results}, indent=2))
    else:
        print(f"{'ALL PASS' if ok else 'FAILED'}: {sum(r['ok'] for r in results)}/{len(results)} forced calls on "
              f"{model} at {args.url}" + (" (through the gate, pass skipped)" if args.gate_defaults_off else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
