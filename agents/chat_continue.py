#!/usr/bin/env python3
"""beast-chat Continue — a follow-up turn for a finished agent session.

The problem this solves: a T2 agent session that has ended (`done`, `failed`,
`stopped` or `lost`) has nothing listening on its inbox, so /send answers 409
and the conversation is over. The operator's natural next move, "good, now
also do X", had no path from the phone.

Continue starts a NEW agent session, through the same plan/spawn path as the
console's "+" sheet, with:

  task     the operator's follow-up message;
  context  a CHAIN DIGEST of the session it continues and of that session's
           own predecessors (`meta.continued_from`, up to MAX_HOPS sessions),
           newest first, capped at DIGEST_MAX_BYTES.

Why not `runner.py --resume`: resume rebuilds the history from ONE log,
clips tool results, frames the run as "interrupted", skips the environment
block and loses earlier logs when --log-file changes. runner.py is
era-locked, so none of that can be fixed there. A fresh run with a digest is
honest about what it is: "continue with a summary". It also keeps everything
a fresh start gets: the live conf's T2 profile, the environment block, and
the language pack, folded with the digest into one --context-file by
chat_server._pack_context_args.

This module is PURE with respect to the server: it reads ledger records it
is handed and transcript files under the allowed roots, and returns text. It
never writes, never spawns, and never touches the inbox. The route, its auth
and its audit row live in agents/chat_server.py.

The digest is DETERMINISTIC for a given ledger and set of transcripts (no
timestamps, no randomness), so a dry run and the start that follows it
produce the same bytes and the console's confirm_sha256 pins them.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import stat as _stat
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import eval_lock  # noqa: E402  (agents/, beside this module; stdlib only)

#: The digest's hard ceiling, in UTF-8 bytes.
DIGEST_MAX_BYTES = 64 * 1024
#: Most sessions one digest describes: the source plus up to 7 ancestors.
MAX_HOPS = 8
#: Bytes read from the start of a transcript (for its `start` event).
HEAD_BYTES = 64 * 1024
#: Bytes read from the end of a transcript (its last steps and its verdict).
#: A larger transcript is read at both ends only, never in full.
TAIL_BYTES = 4 * 1024 * 1024
#: Steps (assistant messages, tool calls, operator messages) kept per session.
LAST_STEPS = 8
#: Per-field clips, in UTF-8 bytes, before the overall budget applies.
TASK_CLIP = 1500
OUTCOME_CLIP = 1500
FILES_CLIP = 1000
STEP_CLIP = 1200
#: Most file paths listed per session.
FILES_MAX = 40
#: The markers that make chat_server refuse Continue outright, the same pair
#: runner.py and agents/lang/pack_context.py treat as "inside an eval". One
#: tuple, shared with the den's interlock: agents/eval_lock.py.
EVAL_MARKERS = eval_lock.EVAL_MARKERS

#: Where a follow-up runs (owner decision D9, DEN_CONTINUE_TARGET):
#:   host  on this host, against its own configured endpoint (the default:
#:         exactly what Continue did before the setting existed);
#:   gate  on this host's disk and CPU, but against another host's beast-gate
#:         (spark-1's, from the rig): Spark inference without Spark memory.
CONTINUE_TARGETS = ("host", "gate")
#: The AGENT_PROFILE names scripts/lib/conf.sh knows (_OB_AGENT_PROFILES).
#: Each is an alias for the same switch table, "t2", today.
AGENT_PROFILES = ("deepseek-best", "qwen38-best", "inkling-best", "qwen4-best")
#: conf.sh's "t2" switch table (_ob_profile_value), as the environment names
#: agents/runner.py and agents/tools.py read. tests/test_den_continue_target.py
#: parses conf.sh and fails when the two drift apart. LANG_PACK_VARIANT is not
#: here: chat_server picks the pack in its own process from its own env.
T2_PROFILE_ENV = {
    "OPENBEAST_INFERENCE_THINKING": "on",
    "OPENBEAST_AGENT_MAX_TOKENS": "8192",
    "OPENBEAST_AGENT_ACT_NUDGE": "1",
    "BEAST_ASSIST": "1",
    "OPENBEAST_DIAG_EDIT_HINT": "1",
    "OPENBEAST_AGENT_VERIFY_DONE": "1",
    "OPENBEAST_AGENT_ENV_BLOCK": "1",
    "OPENBEAST_AGENT_WALL_WARN": "1",
}
DEFAULT_GATE_KEY_FILE = "~/.config/openbeast/den-continue-gate.key"
_LOOPBACK = ("127.0.0.1", "localhost", "::1")

_EDIT_TOOLS = ("write_file", "edit_file")
_READ_TOOLS = ("read_file",)
_CLIPPED = " […]"


class Refusal(Exception):
    """A reason Continue will not run, with the HTTP status to answer."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def eval_marker(env=None) -> str | None:
    """The first eval marker present in `env` (default os.environ), else None."""
    env = os.environ if env is None else env
    for name in EVAL_MARKERS:
        if (env.get(name) or "").strip():
            return name
    return None


def eval_lock_reason(run_dir: str | None = None) -> str | None:
    """Why Continue must wait: an eval arm holds eval-arm.lock on this host
    (agents/eval_lock.py, D8), or None. A stale lock (its eval is gone) does
    not count; one that is not the tooling's JSON (written by hand) does.
    Host-local: an arm driven from another host is not seen here."""
    st = eval_lock.state(run_dir)
    return st["reason"] if st["live"] else None


def utf8_clip(text: str, limit: int, marker: str = _CLIPPED) -> str:
    """`text` cut to at most `limit` UTF-8 bytes, on a character boundary.

    A clipped value ends with `marker` (counted inside the limit), so the
    model can tell a cut field from a short one.
    """
    text = "" if text is None else str(text)
    data = text.encode("utf-8")
    if len(data) <= limit:
        return text
    mark = marker.encode("utf-8")
    if limit < len(mark):
        mark, marker = b"", ""
    # errors="ignore" drops a multi-byte character cut in half at the end.
    return data[:limit - len(mark)].decode("utf-8", "ignore") + marker


def _nbytes(text: str) -> int:
    return len(text.encode("utf-8"))


def within_roots(path: str, roots) -> bool:
    """Is `path`, symlinks resolved, inside one of `roots`?

    A ledger record's `transcript` is whatever the registering process said.
    Continue reads it and hands what it read to a model, so only files under
    the ledger and log directories are ever opened.
    """
    if not path or not isinstance(path, str) or "\x00" in path:
        return False
    try:
        real = os.path.realpath(path)
    except (OSError, ValueError):
        return False
    for root in roots or ():
        if not root:
            continue
        try:
            base = os.path.realpath(root)
        except (OSError, ValueError):
            continue
        if real == base or real.startswith(base.rstrip(os.sep) + os.sep):
            return True
    return False


def _open_regular(path: str):
    """open(path, "rb") for a regular file only (no FIFO, no device).

    The path has already been resolved by within_roots, so the last
    component is not followed again: a symlink swapped in after the check is
    refused rather than read.
    """
    flags = (os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0))
    fd = os.open(path, flags)
    try:
        if not _stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(f"not a regular file: {path}")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _events(blob: bytes, skip_first: bool):
    """JSON objects, one per complete line of `blob`."""
    lines = blob.split(b"\n")
    if skip_first and lines:
        lines = lines[1:]           # a partial line where the tail read began
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            ev = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            continue
        if isinstance(ev, dict):
            yield ev


def _arg_summary(name: str, args) -> str:
    if not isinstance(args, dict):
        return ""
    for key in ("path", "file_path", "command", "pattern", "query", "url",
                "summary"):
        value = args.get(key)
        if isinstance(value, (str, int, float)) and str(value):
            return f"{key}={utf8_clip(str(value), 300)}"
    try:
        return utf8_clip(json.dumps(args, ensure_ascii=False, sort_keys=True), 200)
    except (TypeError, ValueError):
        return ""


def _step(ev: dict) -> str | None:
    kind = ev.get("type")
    if kind == "assistant":
        content = ev.get("content")
        if not isinstance(content, str) or not content.strip():
            return None
        return "assistant: " + utf8_clip(content.strip(), STEP_CLIP)
    if kind == "tool_call":
        name = str(ev.get("name") or "?")
        result = ev.get("result")
        result = "" if result is None else str(result)
        head = f"tool {name}({_arg_summary(name, ev.get('args'))})"
        return utf8_clip(f"{head} -> {result.strip()}", STEP_CLIP)
    if kind == "steer" and ev.get("op") == "say":
        text = ev.get("text")
        if isinstance(text, str) and text.strip():
            return "operator message: " + utf8_clip(text.strip(), STEP_CLIP)
    if kind in ("error", "context_overflow_unrecoverable"):
        detail = ev.get("error") or ev.get("reason") or ev.get("message") or kind
        return "error: " + utf8_clip(str(detail), 400)
    return None


def scan_transcript(path: str, roots) -> dict:
    """What one runner transcript says, read at both ends and bounded.

    {"available", "reason", "task", "done_summary", "ended_by", "steps",
     "files", "files_dropped", "skipped_bytes"} — `files` maps path ->
    "edited" | "read", newest touch last, at most FILES_MAX of them
    (`files_dropped` says how many older ones fell off); `skipped_bytes` is
    the middle a big transcript was not read for, so then `files` and
    `steps` come from the tail alone.
    """
    out = {"available": False, "reason": "", "task": None,
           "done_summary": None, "ended_by": None, "steps": [],
           "files": collections.OrderedDict(), "files_dropped": 0,
           "skipped_bytes": 0}
    if not path:
        out["reason"] = "no transcript recorded"
        return out
    if not within_roots(path, roots):
        out["reason"] = "transcript outside the ledger and log directories"
        return out
    try:
        with _open_regular(os.path.realpath(path)) as f:
            size = os.fstat(f.fileno()).st_size
            if size <= HEAD_BYTES + TAIL_BYTES:
                head, tail, tail_from = f.read(HEAD_BYTES + TAIL_BYTES), b"", 0
            else:
                head = f.read(HEAD_BYTES)
                tail_from = size - TAIL_BYTES
                # One byte more, before the tail: when it is a newline the
                # tail starts on a whole line, which must not be skipped.
                f.seek(tail_from - 1)
                before = f.read(1)
                tail = f.read(TAIL_BYTES)
                tail_whole = before == b"\n"
                out["skipped_bytes"] = tail_from - HEAD_BYTES
    except OSError as e:
        out["reason"] = f"transcript unreadable ({e.__class__.__name__})"
        return out
    out["available"] = True
    steps = collections.deque(maxlen=LAST_STEPS)
    files = out["files"]

    def feed(ev: dict) -> None:
        kind = ev.get("type")
        if kind == "start" and out["task"] is None:
            task = ev.get("task")
            if isinstance(task, str):
                out["task"] = task
            return
        if kind == "done":
            summary = ev.get("summary")
            out["done_summary"] = summary if isinstance(summary, str) else (
                "" if summary is None else str(summary))
            out["ended_by"] = "done"
            return
        if kind == "max_iterations":
            out["ended_by"] = "max_iterations"
            return
        if kind == "tool_call":
            name = ev.get("name")
            args = ev.get("args")
            if name in _EDIT_TOOLS + _READ_TOOLS and isinstance(args, dict):
                p = args.get("path") or args.get("file_path")
                if isinstance(p, str) and p.strip():
                    p = p.strip()
                    was = files.pop(p, None)
                    files[p] = ("edited" if name in _EDIT_TOOLS or was == "edited"
                                else "read")
                    while len(files) > FILES_MAX:
                        files.popitem(last=False)
                        out["files_dropped"] += 1
        line = _step(ev)
        if line:
            steps.append(line)

    if tail:
        # The head is read only for the task; its steps are hours old and
        # the tail's are what the follow-up needs.
        for ev in _events(head, skip_first=False):
            if ev.get("type") == "start":
                feed(ev)
                break
        for ev in _events(tail, skip_first=not tail_whole):
            feed(ev)
    else:
        for ev in _events(head, skip_first=False):
            feed(ev)
    out["steps"] = list(steps)
    return out


def chain_meta(source: dict) -> dict:
    """The linkage the follow-up's record carries: where it came from, the
    first session of the chain, and its turn number (the source's + 1)."""
    meta = source.get("meta") if isinstance(source.get("meta"), dict) else {}
    root = meta.get("chain_root")
    if not isinstance(root, str) or not root.strip():
        root = source.get("id")
    try:
        turn = int(meta.get("chain_turn") or 1)
    except (TypeError, ValueError):
        turn = 1
    return {"continued_from": source.get("id"), "chain_root": root,
            "chain_turn": max(1, turn) + 1}


def walk_chain(source: dict, get, max_hops: int = MAX_HOPS) -> tuple[list, bool]:
    """([source, its predecessor, ...], earlier_turns_left_out).

    Follows `meta.continued_from` for at most `max_hops` sessions in all.
    Stops at a missing record (pruned after 30 days), a non-agent record and
    a cycle. The bool is True when earlier turns exist that the digest does
    not describe, so the header can say so.
    """
    chain = [source]
    seen = {source.get("id")}
    cur = source
    while True:
        meta = cur.get("meta") if isinstance(cur.get("meta"), dict) else {}
        prev = meta.get("continued_from")
        if not isinstance(prev, str) or not prev.strip() or prev in seen:
            return chain, False
        if len(chain) >= max_hops:
            return chain, True
        try:
            rec = get(prev)
        except Exception:                      # noqa: BLE001  fail-soft
            rec = None
        if not isinstance(rec, dict) or (rec.get("kind") or "agent") != "agent":
            return chain, True
        chain.append(rec)
        seen.add(prev)
        cur = rec


def _turn_of(rec: dict, fallback: int) -> int:
    meta = rec.get("meta") if isinstance(rec.get("meta"), dict) else {}
    try:
        return max(1, int(meta.get("chain_turn") or fallback))
    except (TypeError, ValueError):
        return fallback


def _outcome(rec: dict, scan: dict) -> str:
    state = rec.get("state") or "?"
    if scan.get("ended_by") == "done" and scan.get("done_summary") is not None:
        text = scan["done_summary"].strip() or "(no summary given)"
        if state == "stopped" or text == "stopped by operator":
            return f"stopped by the operator ({state})"
        return f"called task_done ({state}): {text}"
    summary = rec.get("summary")
    summary = summary.strip() if isinstance(summary, str) else ""
    if scan.get("ended_by") == "max_iterations":
        return (f"ran out of iterations without task_done ({state})"
                + (f": {summary}" if summary else ""))
    return f"ended {state} without task_done" + (f": {summary}" if summary else "")


def build_digest(chain: list, roots, *, scrub=None,
                 earlier_left_out: bool = False,
                 cap: int = DIGEST_MAX_BYTES) -> tuple[str, dict]:
    """(digest text, info) for a chain, newest session first.

    Every session gets its CORE (turn, state, task, outcome, files touched),
    each field clipped; then its last steps fill what is left of `cap`,
    newest session first, whole steps only. `scrub` (chat_server's
    scrub_secrets) runs over every piece before it is measured.
    """
    scrub = scrub or (lambda s: s)
    source = chain[0]
    n_turns = _turn_of(source, len(chain))
    header = (f"This is a follow-up to session {source.get('id')} (chain of "
              f"{n_turns}). The digest below is a summary, not the full "
              f"history.\n"
              "It describes the earlier sessions newest first: each one's "
              "task, how it ended, the files it touched and its last steps. "
              "Tool results and messages in it are clipped, and secret-shaped "
              "values are redacted. Re-read a file before you rely on it; the "
              "operator's follow-up is your task.\n")
    if earlier_left_out:
        header += (f"Earlier turns of this chain are not described here "
                   f"(at most {MAX_HOPS} sessions are).\n")
    cores, details = [], []
    total_turns = len(chain)
    for i, rec in enumerate(chain):
        scan = scan_transcript(rec.get("transcript") or "", roots)
        turn = _turn_of(rec, total_turns - i)
        task = scan.get("task")
        task_note = ""
        if not isinstance(task, str) or not task.strip():
            task = rec.get("title") or "(unknown)"
            # No `start` event was read (none, or past the first
            # HEAD_BYTES): say the task is the record's title, which the
            # runner clips to 200 characters.
            task_note = " (task taken from the session title)"
        lines = [f"## Session {rec.get('id')} (turn {turn}, "
                 f"{rec.get('state') or '?'})",
                 "Task: " + utf8_clip(scrub(task.strip()), TASK_CLIP)
                 + task_note,
                 "Outcome: " + utf8_clip(scrub(_outcome(rec, scan)), OUTCOME_CLIP)]
        if rec.get("workdir"):
            lines.append("Working directory: " + utf8_clip(str(rec["workdir"]), 400))
        files = scan.get("files") or {}
        if files:
            listed = ", ".join(f"{p} ({how})" for p, how in
                               reversed(list(files.items())))
            # Say what the list is: in a long transcript only the tail's
            # tool calls were read, and the list keeps the newest FILES_MAX.
            label = ("Files touched in the last steps read"
                     if scan.get("skipped_bytes") else "Files touched")
            if scan.get("files_dropped"):
                label += (f" (the newest {FILES_MAX}; "
                          f"{scan['files_dropped']} older not listed)")
            lines.append(label + " (newest first): "
                         + utf8_clip(scrub(listed), FILES_CLIP))
        if not scan.get("available"):
            lines.append(f"(Transcript not read: {scan.get('reason')}.)")
        elif scan.get("skipped_bytes"):
            lines.append(f"(A long transcript: its middle "
                         f"{scan['skipped_bytes']:,} bytes were not read.)")
        cores.append("\n".join(lines) + "\n")
        details.append([scrub(s) for s in scan.get("steps") or []])

    footer = "\n(End of the digest.)\n"
    budget = cap - _nbytes(header) - _nbytes(footer) - sum(
        _nbytes(c) + 1 for c in cores)
    sections, truncated = [], False
    for core, steps in zip(cores, details):
        block = core
        if steps:
            title = "Last steps (oldest first):\n"
            kept: list[str] = []
            need = _nbytes(title)
            # Newest steps matter most: fill from the end, then restore order.
            for s in reversed(steps):
                line = f"- {s}\n"
                if budget - need - _nbytes(line) < 0:
                    truncated = True
                    break
                kept.append(line)
                need += _nbytes(line)
            if kept and budget - need >= 0:
                block += title + "".join(reversed(kept))
                budget -= need
            elif steps:
                truncated = True
        sections.append(block)
    text = header + "\n" + "\n".join(sections) + footer
    if _nbytes(text) > cap:                      # belt: never over the cap
        text = utf8_clip(text, cap)
        truncated = True
    data = text.encode("utf-8")
    return text, {"bytes": len(data),
                  "sha256": hashlib.sha256(data).hexdigest(),
                  "sessions": len(chain), "truncated": truncated,
                  "earlier_left_out": bool(earlier_left_out)}


# ---------------------------------------------------------------------------
# Where the follow-up runs (D9): this host's endpoint, or another host's gate
# ---------------------------------------------------------------------------


def _den_conf(key: str):
    """A conf key the way the den reads it (OPENBEAST_<KEY>, KEY, then
    openbeast.conf). Imported lazily: Continue exists only with the den on."""
    import den
    return den.conf_value(key)


def gate_url(raw: str | None) -> str:
    """DEN_CONTINUE_GATE_URL, checked and normalised to end in /v1.

    https to any host; plain http only to a loopback address (the `ssh -L`
    break-glass forward). No credentials, query or fragment in the URL: the
    key travels only in the runner's environment."""
    import urllib.parse
    raw = (raw or "").strip()
    if not raw:
        raise Refusal(409, "DEN_CONTINUE_TARGET=gate needs DEN_CONTINUE_GATE_URL "
                           "(e.g. https://spark-1.tailnet.example:8443/v1)")
    try:
        u = urllib.parse.urlsplit(raw)
        host = (u.hostname or "").lower()
        _ = u.port
    except ValueError as e:
        raise Refusal(409, f"DEN_CONTINUE_GATE_URL is not a URL ({e})") from None
    if u.scheme not in ("http", "https") or not host:
        raise Refusal(409, "DEN_CONTINUE_GATE_URL must be an http(s) URL")
    if u.scheme == "http" and host not in _LOOPBACK:
        raise Refusal(409, "DEN_CONTINUE_GATE_URL: plain http only to a loopback "
                           "forward; use https to a gate on the tailnet")
    if u.username or u.password or u.query or u.fragment:
        raise Refusal(409, "DEN_CONTINUE_GATE_URL must carry no credentials, "
                           "query or fragment")
    path = u.path.rstrip("/")
    if not path.endswith("/v1"):
        path += "/v1"
    return urllib.parse.urlunsplit((u.scheme, u.netloc, path, "", ""))


def read_gate_key(path: str | None) -> str:
    """The device key for the remote gate, from a 0600 regular file this
    account owns (never a symlink). The key is returned, never logged; a
    refusal names the file and the reason, never its content."""
    path = os.path.expanduser((path or "").strip() or DEFAULT_GATE_KEY_FILE)
    # O_NONBLOCK as in _open_regular: a FIFO at the path would otherwise
    # block the open until a writer appears and wedge the request thread;
    # with it the open returns and the S_ISREG check below refuses it.
    flags = (os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
    try:
        fd = os.open(path, flags)
    except OSError as e:
        raise Refusal(409, f"the gate key file {path} is unreadable "
                           f"({e.__class__.__name__}); DEN_CONTINUE_GATE_KEY_FILE") from None
    try:
        st = os.fstat(fd)
        if not _stat.S_ISREG(st.st_mode):
            raise Refusal(409, f"the gate key file {path} is not a regular file")
        if st.st_uid != os.geteuid() or _stat.S_IMODE(st.st_mode) & 0o077:
            raise Refusal(409, f"the gate key file {path} must be 0600 and owned "
                               f"by this account")
        data = os.read(fd, 4097)
    finally:
        os.close(fd)
    key = data.decode("utf-8", "replace").strip()
    if len(data) > 4096 or not (16 <= len(key) <= 512) or any(
            not (c.isalnum() or c in "._~+/=-") for c in key):
        raise Refusal(409, f"the gate key file {path} does not hold one device key")
    return key


def continue_target(requested: str | None = None, *, conf=None) -> dict:
    """Where this follow-up runs, from DEN_CONTINUE_TARGET (default host) or
    the request's `target`.

    {"target": "host"} changes nothing. {"target": "gate", "base_url",
    "model", "profile", "key_file", "env"}: the runner gets --base-url (and
    --model) on its argv, so the confirmed plan covers them, and `env` (the
    key, the trusted endpoint, the profile's switches) in its environment
    only. Raises Refusal on a setting that cannot work."""
    conf = conf or _den_conf
    default = (conf("DEN_CONTINUE_TARGET") or "host").strip().lower()
    if default not in CONTINUE_TARGETS:
        raise Refusal(409, f"DEN_CONTINUE_TARGET={default!r} is not one of "
                           f"{', '.join(CONTINUE_TARGETS)}")
    target = (requested or "").strip().lower() or default
    if target not in CONTINUE_TARGETS:
        raise Refusal(400, f"target must be one of {', '.join(CONTINUE_TARGETS)}")
    if target == "host":
        return {"target": "host"}
    url = gate_url(conf("DEN_CONTINUE_GATE_URL"))
    key_file = (conf("DEN_CONTINUE_GATE_KEY_FILE") or "").strip() or DEFAULT_GATE_KEY_FILE
    key = read_gate_key(key_file)
    model = (conf("DEN_CONTINUE_MODEL") or "").strip() or None
    if model is not None and (len(model) > 128 or any(
            not (c.isalnum() or c in "._/:-") for c in model)):
        raise Refusal(409, "DEN_CONTINUE_MODEL is not a model id")
    profile = (conf("DEN_CONTINUE_PROFILE") or "deepseek-best").strip().lower()
    if profile not in AGENT_PROFILES + ("none",):
        raise Refusal(409, f"DEN_CONTINUE_PROFILE={profile!r} is not one of "
                           f"{', '.join(AGENT_PROFILES)}, none")
    env = dict(T2_PROFILE_ENV) if profile != "none" else {}
    env.update({"OPENBEAST_API_KEY": key, "OPENBEAST_AGENT_INFERENCE_URL": url})
    if model:
        env["OPENBEAST_INFERENCE_MODEL"] = model
    return {"target": "gate", "base_url": url, "model": model, "profile": profile,
            "key_file": os.path.expanduser(key_file), "env": env}
