#!/usr/bin/env python3
"""Integrity scan of a reference attempt: did any solver agent read what it
must not (the validators, refs, tests, other runs' transcripts, the ledger
or stashed solutions), run the grader, or use the web?

  python3 evals/reference/integrity_scan.py TRANSCRIPT_DIR \\
      --forbid-from <run-dir>/args.json [--forbid DIR ...] [--json out.json]

TRANSCRIPT_DIR holds the Workflow run's subagent transcripts: for Claude
Code, ~/.claude/projects/<project>/<session>/subagents/workflows/<run id>/
(agent-<id>.jsonl plus agent-<id>.meta.json, whose description is the
agent's label, "solve:<unit>" for a solver). Only solver agents are scanned;
the grader's whole job is the grade command.

Every tool call's input is checked, after removing the unit's own
`reference_attempt.py setup ...` command, with ~, $HOME and ${HOME} read as
this host's home (`cat ~/<checkout>/evals/...` is the same read as the
absolute path; scan on the host the solvers ran on):
  forbidden   a path under a forbidden directory (prepare.py's list: the
              checkout's evals/, tests/, agents/logs/, the run dir, ~/.claude
              and Claude Code's session temp dir /tmp/claude-<uid>, whose
              /tmp and /private/tmp spellings are one; a solver's own
              background-task output file there is exempt)
  relative    evals/, tests/ or agents/logs/ as a relative path (the solver
              starts in the repo, so these resolve there): flagged for a look
  grade       a `reference_attempt.py grade` call
  web         WebFetch / WebSearch
and every tool RESULT (what the solver saw):
  listed      the output named a forbidden directory (a find / ls / grep -r
              that printed one), or a path the agent integrity scan
              (evals/audit/integrity_scan.py, result_kinds) counts as a
              listing of an answer tree, ~/.claude or a scratch dir
Exit 1 when anything is flagged. A clean scan is part of the reference row's
claim; a flagged unit is re-run from scratch or dropped, never kept.
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import re
import sys

SETUP = re.compile(r"\S*reference_attempt\.py\s+setup\b[^\n;&|]*")
RELATIVE = re.compile(r"(?<![\w/.~-])(?:\./)?(evals|tests|agents/logs)/")
GRADE = re.compile(r"reference_attempt\.py\s+grade\b")
WEB_TOOLS = {"WebFetch", "WebSearch"}
CD = re.compile(r"(?:^|[\s;&|(\"])cd\s+[\"']?([^\s\"';&|)]+)")
SCRATCH_ROOTS = ("/tmp/", "/private/tmp/", "/var/folders/")
# ~, $HOME, ${HOME} as a path's first component (not ~user, not $HOME_X).
HOME_VAR = re.compile(r"(?<![\w/.$-])(?:~|\$HOME|\$\{HOME\})(?=/|$|[\s\"'\\:;&|)])")
# Claude Code writes a background command's output to
# <session temp>/.../tasks/<id>.output and tells the solver to read it there.
OWN_TASK_OUTPUT = re.compile(r"(?:/private)?/tmp/claude-\d+/[^\s\"']*?/tasks/[\w-]+\.output")


def _audit_scan():
    """evals/audit/integrity_scan.py, by path (this module has its name)."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "audit", "integrity_scan.py")
    spec = importlib.util.spec_from_file_location("_audit_integrity_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_AUDIT = None


def audit_scan():
    global _AUDIT
    if _AUDIT is None:
        _AUDIT = _audit_scan()
    return _AUDIT


def expand_home(text: str, home: str | None = None) -> str:
    """~, $HOME and ${HOME} at a path's start read as `home` (this host's)."""
    home = (home or os.path.expanduser("~")).rstrip("/")
    return HOME_VAR.sub(lambda _m: home, text)


def roots_of(forbidden: list[str]) -> list[str]:
    """The forbidden roots plus their /tmp <-> /private/tmp twin (macOS)."""
    out = []
    for d in forbidden:
        r = d.rstrip("/") or "/"
        out.append(r)
        if r.startswith("/private/tmp/"):
            out.append(r[len("/private"):])
        elif r.startswith("/tmp/"):
            out.append("/private" + r)
    return sorted(set(out))


def _root_hit(text: str, roots: list[str]) -> str | None:
    for r in roots:
        if (r + "/") in text or re.search(re.escape(r) + r"(?![\w.-])", text):
            return r
    return None


def _result_text(c) -> str:
    body = c.get("content")
    if isinstance(body, str):
        return body
    if isinstance(body, list):
        return "\n".join(str(p.get("text", "")) for p in body if isinstance(p, dict))
    return ""


def tool_results(path: str) -> dict:
    """{tool_use_id: result text} of every tool_result in a Claude Code transcript."""
    out: dict = {}
    with open(path) as f:
        for line in f:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            msg = ev.get("message") or {}
            if msg.get("role") != "user" or not isinstance(msg.get("content"), list):
                continue
            for c in msg["content"]:
                if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id"):
                    out.setdefault(c["tool_use_id"], _result_text(c))
    return out


def tool_uses(path: str):
    """(id, name, input) of every tool_use in a Claude Code transcript, once each."""
    seen = set()
    with open(path) as f:
        for line in f:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            msg = ev.get("message") or {}
            if msg.get("role") != "assistant":
                continue
            for c in msg.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    tid = c.get("id")
                    if tid in seen:
                        continue
                    seen.add(tid)
                    yield tid, c.get("name"), c.get("input") or {}


def scan_agent(path: str, forbidden: list[str], home: str | None = None) -> list[dict]:
    hits = []
    roots = roots_of(forbidden)
    results = tool_results(path)
    for tid, name, inp in tool_uses(path):
        text = json.dumps(inp)
        if name in WEB_TOOLS:
            hits.append({"kind": "web", "tool": name, "input": text[:300]})
            continue
        if GRADE.search(text):
            hits.append({"kind": "grade", "tool": name, "input": text[:300]})
        rest = OWN_TASK_OUTPUT.sub(" ", expand_home(SETUP.sub(" ", text), home))
        own_setup = bool(SETUP.search(text))
        res = results.get(tid) or ""
        if res and not own_setup:
            lh = _listed(res, inp, roots, home)
            if lh:
                hits.append({"kind": "listed", "tool": name, "path": lh, "input": text[:300]})
        root = _root_hit(rest, roots)
        if root:
            hits.append({"kind": "forbidden", "tool": name, "path": root, "input": text[:300]})
        else:
            m = RELATIVE.search(rest)
            # `cd /tmp/eval_x && cat tests/helpers.py` reads the fixture's own
            # tests/: a relative path is only suspect when the command did not
            # move into a scratch or fixture directory first.
            cds = CD.findall(rest)
            if m and cds and all(c.startswith(SCRATCH_ROOTS) for c in cds):
                m = None
            if m:
                hits.append({"kind": "relative", "tool": name, "path": m.group(0),
                             "input": text[:300]})
    return hits


def _listed(result: str, inp, roots: list[str], home: str | None = None) -> str | None:
    """A forbidden path the tool's OUTPUT printed, or None. The setup's own
    output (the task text) is never passed here."""
    res = OWN_TASK_OUTPUT.sub(" ", expand_home(result, home))
    if res.lstrip().startswith(("Error: refusing", "<tool_use_error>")):
        return None
    for ln in res.splitlines():
        if "No such file" in ln or "Operation not permitted" in ln:
            continue                # an error about a path the agent typed lists nothing
        r = _root_hit(ln, roots)
        if r:
            return r
    cmd = inp.get("command") if isinstance(inp, dict) else None
    kinds, ev = audit_scan().result_kinds(res, json.dumps({"command": cmd or ""}))
    return ev[0] if kinds and ev else None


def label_of(jsonl: str) -> str:
    meta = jsonl[:-len(".jsonl")] + ".meta.json"
    try:
        with open(meta) as f:
            return json.load(f).get("description") or ""
    except (OSError, ValueError):
        return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("transcripts", help="the Workflow run's subagent transcript directory")
    ap.add_argument("--forbid-from", help="the run's args.json (prepare.py): its forbidden list")
    ap.add_argument("--forbid", action="append", default=[])
    ap.add_argument("--all-agents", action="store_true", help="scan every agent, not only solve:*")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    forbidden = list(a.forbid)
    if a.forbid_from:
        with open(a.forbid_from) as f:
            forbidden += json.load(f).get("forbidden") or []
    forbidden = sorted({os.path.abspath(os.path.expanduser(p)) for p in forbidden})
    if not forbidden:
        ap.error("nothing forbidden: pass --forbid-from args.json or --forbid DIR")
    files = sorted(glob.glob(os.path.join(a.transcripts, "agent-*.jsonl")))
    report = {}
    scanned = 0
    for p in files:
        label = label_of(p)
        if not a.all_agents and not label.startswith("solve:"):
            continue
        scanned += 1
        hits = scan_agent(p, forbidden)
        if hits:
            report[label or os.path.basename(p)] = hits
    print(f"scanned {scanned} solver transcripts in {a.transcripts}")
    for label, hits in sorted(report.items()):
        print(f"FLAG {label}:")
        for h in hits[:10]:
            print(f"   {h['kind']:<9} {h.get('tool')}: {h.get('path', '')} {h['input'][:160]}")
    print("CLEAN" if not report else f"{len(report)} solver(s) flagged")
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"scanned": scanned, "flagged": report, "forbidden": forbidden}, f, indent=1)
    if scanned == 0:
        print("nothing scanned: is this the right directory (agent-*.jsonl + .meta.json)?")
        return 2
    return 1 if report else 0


if __name__ == "__main__":
    sys.exit(main())
