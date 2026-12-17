"""Result-keyed stall and loop detector (next era; nothing imports it yet).

Why. The runner's repeat guard (agents/runner.py `_REPEAT_AFTER`, `_call_key`)
fires on the same call (name + args) with the same result three times IN A
ROW. A loop that renames its scratch file each time evades it:
183_heston_little_trap on Qwen4 (Q4-T2-H11) wrote test2.py ... test35.py with
the same result, 33 files (docs/HARNESS_NOTES.md, failure audit 2026-12-09,
behaviour 2). So this detector keys on the RESULT, normalized, not the call.

Prior art, compared:

- OpenHands `StuckDetector` (software-agent-sdk; docs
  https://docs.openhands.dev/sdk/guides/agent-stuck-detector): five patterns
  on the event history, compared semantically with ids ignored: the same
  action with the same observation 4 times; the same action ending in an
  error 3 times; 3 agent messages with no action (monologue); an A-B-A-B
  ping-pong over 6 steps; repeated context-window errors. Its key is the
  ACTION plus the observation, so a renamed file (a different action text)
  is not "the same action".
- Gemini CLI `LoopDetectionService` (also inherited by Qwen Code): the same
  tool call (name + args hash) 5 times in a row; repeated chunks of streamed
  content (a sliding hash window); and, after many turns, an LLM self-check
  that asks a model whether the history looks stuck. Secondary sources:
  the fork typings at
  https://cdn.jsdelivr.net/npm/@office-ai/aioncli-core@0.30.6/dist/src/services/loopDetectionService.d.ts
  and the threshold port at
  https://docs.rs/koda-core/0.3.2/src/koda_core/loop_guard.rs.html.

Neither catches test2..test35 as shipped (the call text changes every time).
What this module adds is a normalized-result key, a renamed-file family
count, and a failure-signature repeat; the A-B and monologue patterns are
kept from OpenHands for comparison. The monologue pattern is the existing act
nudge's job in our runner and is reported, never acted on twice.

Use (next era): one `StallDetector` per run; `observe_call(name, args,
result)` after each tool call, `observe_reply(n_calls)` after each model
reply. Each returns a list of `Fire` (empty almost always). The runner
appends `Fire.message` to that tool result, as it does `_repeat_nudge`.
A pattern re-arms after `rearm` further calls, so a long loop gets a
recurring message (the ledger's candidate arm 2 asks for one).
"""
from __future__ import annotations

import hashlib
import os
import re
from collections import Counter, deque
from dataclasses import dataclass, field

# Tools whose result is an observation of the world. Writes and edits answer
# with an acknowledgement ("Wrote N bytes", "Edited ... at line"), which says
# nothing about progress; plan updates and task_done are bookkeeping.
OBSERVING_TOOLS = frozenset({"bash", "read_file", "grep", "list_files"})
WRITING_TOOLS = frozenset({"write_file", "edit_file"})

_TIMING = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:ns|us|µs|ms|s|sec|secs|seconds|min)\b"
    r"|\breal\s+\d+m[\d.]+s|\buser\s+\d+m[\d.]+s|\bsys\s+\d+m[\d.]+s"
    r"|\b\d+(?:\.\d+)?\s*(?:[kMG]?B/s|ops/s|it/s|GFLOP/s|GFLOPS)\b",
    re.I)
_HEXADDR = re.compile(r"0x[0-9a-fA-F]{6,}")
_TMPDIR = re.compile(r"/private/tmp/")
_PATHNUM = re.compile(r"(?<=[A-Za-z_])\d+(?=\.[A-Za-z0-9]+\b)")  # test12.py -> test#.py
_PID = re.compile(r"\b(?:pid|PID|process)\s*[:=]?\s*\d+")
_WS = re.compile(r"\s+")
_EXIT = re.compile(r"\(exit code (-?\d+)\)\s*$")
_GENERIC = re.compile(r"^(AssertionError|Traceback \(most recent call last\):|error: aborting due to|"
                      r"For more information about this error|FAIL(ED)?|Error|error|exit status \d+|"
                      r"make: \*\*\*)\s*$|^(error: aborting due to|For more information about)")
_HEREDOC_WRITE = re.compile(r"(?:cat|tee)\s*(?:-a\s+)?>{0,2}\s*[^\s<>;&|]+\s*<<")

#: Lines that carry the failure in a failing output (the last one wins).
_ERROR_LINE = re.compile(
    r"(error|Error|ERROR|FAIL|Fail|panic|Traceback|Exception|assert|Assertion|"
    r"mismatch|MISMATCH|WRONG|wrong|expected|Expected|differ|undefined|"
    r"Segmentation|segfault|Abort|timed out|cannot|not found)")


def normalize_result(text: str) -> str:
    """The result with the parts that change between identical attempts
    removed: timings, addresses, pids, the /private prefix macOS adds, and
    the digits inside numbered file names (test12.py -> test#.py)."""
    s = text or ""
    s = _TMPDIR.sub("/tmp/", s)
    s = _TIMING.sub("<t>", s)
    s = _HEXADDR.sub("<addr>", s)
    s = _PID.sub("<pid>", s)
    s = _PATHNUM.sub("#", s)
    return _WS.sub(" ", s).strip()


def result_key(text: str) -> str:
    n = normalize_result(text)
    return hashlib.sha1((n[:2000] + "\0" + n[-2000:]).encode("utf-8", "replace")).hexdigest()[:16]


def exit_code(result: str) -> int | None:
    """The bash tool's exit code: a nonzero exit appends '(exit code N)';
    an empty zero exit is '(exit code 0)'. Absent means 0 — unless the text
    was cut (transcripts keep 2,000 chars), which the caller must judge."""
    m = _EXIT.search(result or "")
    return int(m.group(1)) if m else 0


def is_failure(name: str, result: str) -> bool:
    r = result or ""
    if r.startswith("Error") or r.startswith("NOT DONE"):
        return True
    if name == "bash":
        code = exit_code(r)
        return bool(code) or bool(re.search(r"Traceback|AssertionError|panic:|FAIL\b|MISMATCH|"
                                             r"Segmentation fault|error:", r))
    return False


def failure_signature(result: str) -> str:
    """The last line that names the failure, normalized (line numbers kept:
    the same error at the same line is the point)."""
    all_lines = normalize_result_lines(result)
    idx = [i for i, ln in enumerate(all_lines) if _ERROR_LINE.search(ln)]
    specific = [i for i in idx if not _GENERIC.match(all_lines[i])]
    if specific:
        return all_lines[specific[-1]]
    if idx:
        # A generic line ("AssertionError", rustc's "aborting due to ...")
        # names no failure: keep the line before it, which does.
        i = idx[-1]
        return (all_lines[i - 1] + " | " if i else "") + all_lines[i]
    return normalize_result(result)[-200:]


def normalize_result_lines(text: str) -> list[str]:
    s = _TMPDIR.sub("/tmp/", text or "")
    s = _TIMING.sub("<t>", s)
    s = _HEXADDR.sub("<addr>", s)
    s = _PATHNUM.sub("#", s)
    return [ln.strip() for ln in s.splitlines() if ln.strip() and not _EXIT.match(ln.strip())]


#: Scripts and sources only: numbered inputs (hard2.txt, case7.in) are test
#: data a model generates on purpose, not a renamed retry of the same script.
_FILENAME = re.compile(r"(?:^|[\s'\"=>(])((?:/[\w.@+-]+)+/)?([A-Za-z_][\w-]*?)(\d+)"
                       r"(\.(?:py|c|cc|cpp|h|hpp|rs|go|zig|s|S|sh|js|ts|rb|pl))\b")


def numbered_files(name: str, args) -> list[tuple[str, str]]:
    """(family, member) for each numbered file a call writes or runs:
    ("/tmp/eval_x/test#.py", "/tmp/eval_x/test12.py"). Plain names such as
    sol.py are not counted: only a file whose name ends in a number."""
    out = []
    if not isinstance(args, dict):
        return out
    texts = []
    if name in WRITING_TOOLS and isinstance(args.get("path"), str):
        texts.append(" " + args["path"])
    if name == "bash" and isinstance(args.get("command"), str):
        texts.append(" " + args["command"])
    for t in texts:
        for m in _FILENAME.finditer(t):
            d, stem, num, ext = m.group(1) or "", m.group(2), m.group(3), m.group(4)
            fam = os.path.normpath(_TMPDIR.sub("/tmp/", d + stem + "#" + ext)) if d else stem + "#" + ext
            out.append((fam, f"{stem}{num}{ext}"))
    return out


@dataclass
class Fire:
    pattern: str          # same_result | error_repeat | file_churn | ab_pingpong | monologue
    call_index: int       # 1-based tool-call ordinal at which it fired
    reply_index: int      # 1-based reply (turn) ordinal
    count: int            # how many repeats / files / steps triggered it
    message: str


@dataclass
class StallConfig:
    same_result: int = 4        # identical normalized results among ...
    same_window: int = 6        # ... the last N observing calls
    error_repeat: int = 4       # the same failure signature N times among ...
    error_window: int = 5       # ... the last N failing observing calls
    file_churn: int = 8         # N members of one numbered-file family
    pingpong: int = 6           # A-B-A-B... over N calls (OpenHands: 6)
    monologue: int = 3          # N replies in a row with no tool call
    rearm: int = 6              # calls before the same pattern may fire again
    patterns: frozenset = frozenset({"same_result", "error_repeat", "file_churn",
                                     "ab_pingpong", "monologue"})


def _msg(pattern: str, count: int) -> str:
    if pattern == "same_result":
        return (f"\n\n[Stall check: the last {count} results you got were the same output "
                "(after ignoring file names, timings and addresses). Running another variant of "
                "the same check will not tell you anything new. Change the code under test, "
                "or test a smaller case that isolates the difference, or call task_done.]")
    if pattern == "error_repeat":
        return (f"\n\n[Stall check: the same failure has come back {count} times. Your fix is not "
                "reaching it. Re-read the failing line and the code it points at before the next "
                "attempt.]")
    if pattern == "file_churn":
        return (f"\n\n[Stall check: you have written {count} numbered scratch files of one kind "
                "(test2, test3, ...). Reuse one file, and spend the next turn on the solution "
                "itself.]")
    if pattern == "ab_pingpong":
        return ("\n\n[Stall check: the last calls alternate between the same two steps with the "
                "same results. Something has to change between them.]")
    return ""


@dataclass
class StallDetector:
    cfg: StallConfig = field(default_factory=StallConfig)
    calls: int = 0
    replies: int = 0
    _obs: deque = field(default_factory=lambda: deque(maxlen=64))       # result keys of observing calls
    _fails: deque = field(default_factory=lambda: deque(maxlen=64))     # failure signatures
    _seq: deque = field(default_factory=lambda: deque(maxlen=64))       # (call key, result key)
    _families: dict = field(default_factory=dict)
    _last_fire: dict = field(default_factory=dict)
    _idle: int = 0

    def _armed(self, pattern: str) -> bool:
        if pattern not in self.cfg.patterns:
            return False
        last = self._last_fire.get(pattern)
        return last is None or self.calls - last >= self.cfg.rearm

    def _fire(self, pattern: str, count: int) -> Fire:
        self._last_fire[pattern] = self.calls
        return Fire(pattern, self.calls, self.replies, count, _msg(pattern, count))

    def observe_reply(self, n_calls: int) -> list[Fire]:
        """After each model reply (before its calls run)."""
        self.replies += 1
        self._idle = 0 if n_calls else self._idle + 1
        if not n_calls and self._idle >= self.cfg.monologue and "monologue" in self.cfg.patterns:
            if self._idle == self.cfg.monologue:
                return [Fire("monologue", self.calls, self.replies, self._idle, "")]
        return []

    def observe_call(self, name: str, args, result: str) -> list[Fire]:
        """After each tool call has run. Returns the patterns that fire now."""
        self.calls += 1
        out: list[Fire] = []
        if name in ("task_done", "update_plan"):
            self._seq.append((name, ""))
            return out
        rkey = result_key(result)
        try:
            import json  # noqa: PLC0415
            ckey = name + "\0" + json.dumps(args, sort_keys=True, default=str)
        except (TypeError, ValueError):
            ckey = name + "\0" + repr(args)
        ckey = normalize_result(ckey)
        self._seq.append((ckey, rkey))

        for fam, member in numbered_files(name, args):
            mem = self._families.setdefault(fam, set())
            mem.add(member)
            if len(mem) >= self.cfg.file_churn and self._armed("file_churn"):
                out.append(self._fire("file_churn", len(mem)))

        if name in OBSERVING_TOOLS:
            norm = normalize_result(result)
            # An acknowledgement ("done", "ok", "BUILD_OK") or a bash call that
            # writes a file through a heredoc says nothing about progress; a
            # short FAILING result still counts.
            writes = name == "bash" and bool(_HEREDOC_WRITE.search(str((args or {}).get("command", ""))
                                                                    if isinstance(args, dict) else ""))
            trivial = (norm in ("(exit code 0)",) or writes
                       or (len(norm) < 16 and not is_failure(name, result)))
            self._obs.append(None if trivial else rkey)
            window = [k for k in list(self._obs)[-self.cfg.same_window:] if k]
            if not trivial:
                n = window.count(rkey)
                if n >= self.cfg.same_result and self._armed("same_result"):
                    out.append(self._fire("same_result", n))
            if is_failure(name, result):
                sig = failure_signature(result)
                self._fails.append(sig)
                recent = list(self._fails)[-self.cfg.error_window:]
                n = recent.count(sig)
                if n >= self.cfg.error_repeat and self._armed("error_repeat"):
                    out.append(self._fire("error_repeat", n))

        k = self.cfg.pingpong
        if len(self._seq) >= k:
            last = list(self._seq)[-k:]
            a, b = last[-2], last[-1]
            if a != b and all(last[i] == (a if (k - i) % 2 == 0 else b) for i in range(k)):
                if self._armed("ab_pingpong"):
                    out.append(self._fire("ab_pingpong", k))
        return out


def counts(fires: list[Fire]) -> Counter:
    return Counter(f.pattern for f in fires)
