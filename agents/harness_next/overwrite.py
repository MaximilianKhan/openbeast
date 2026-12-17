"""Warn before a destination file that last passed its own check is overwritten (next era).

docs/HARNESS_NOTES.md, failure audit 2026-12-09, behaviour 4 (Qwen4 Mix-33G,
Q4-T2-H11): "Five units ended with a worse file than an earlier one; one
rewrote a compiling, test-matching file on its final turn." And behaviour 5
(DeepSeek-V4.1-Flash-1017): a correct pricer sat in a scratch script and was
never saved. The ledger's candidate arm 3 asks for a notice that the file as
it stands is what gets graded; omp has checkpoint/rewind tools. This guard is
the smallest version of both: it remembers the content of each destination
file at the moment one of the agent's own checks passed on it, and when a
later full rewrite would replace that content it returns a warning (and the
runner may keep a `.lastgood` copy). It never blocks and never restores.

What counts as "passed its own check": a bash call whose command names the
file (or the binary built from it), whose exit code is 0, whose output holds
a success word (OK, pass, match, correct, all good...) and no failure word
(Traceback, FAIL, mismatch, error:...), or a diff/cmp with empty output.
Deliberately strict: a false "passed" would make the warning noise.

Use (next era): `OverwriteGuard(dests)`; `check_write(path, new_content,
reply_index)` BEFORE running a write_file (or a bash heredoc that writes a
destination), then `observe_call(name, args, result, reply_index)` after
every call.
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field

_POS = re.compile(r"(?<![A-Za-z0-9])(ok|okay|pass(?:ed|es)?|all (?:tests? )?pass(?:ed)?|match(?:es|ed)?|"
                  r"identical|correct|success(?:ful)?|all good|verified|✓)(?![A-Za-z0-9])", re.I)
_NEG = re.compile(r"Traceback|AssertionError|\bFAIL(?:ED|URE)?\b|\bfail(?:ed|ure|s)?\b|mismatch|MISMATCH|"
                  r"\bwrong\b|\bWRONG\b|error:|Error:|panic|Segmentation|Abort|differ|"
                  r"\bnot ok\b|\bBAD\b|\bbad\b|timed out|exit code [1-9]", re.I)
_ZERO_BAD = re.compile(r"\b0 (?:failed|failures|errors|mismatch(?:es)?|bad|wrong)\b", re.I)
#: A command that compares something: a diff, an assert, a test runner, an
#: expected-output file, or a script named like a check.
_CHECK_CMD = re.compile(r"\b(diff|cmp|assert|tests?|check|verify|validate|compare|expected|expect|"
                        r"sample_output|pytest|unittest|ref(?:erence)?|brute|oracle|fuzz|random)\b|==|"
                        r"\bcargo test\b|\bgo test\b|\bzig (?:build )?test\b|test_\w+|\w+_test\b", re.I)
_DIFF_CMD = re.compile(r"(^|[;&|]\s*)(diff|cmp)\s")
_HEREDOC = re.compile(r"cat\s*>\s*([^\s<>;&|]+)\s*<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n(.*?)\n\2\s*(?:\n|$)", re.S)
_TMPDIR = re.compile(r"^/private/tmp/")
_EXIT = re.compile(r"\(exit code (-?\d+)\)\s*$")


def _norm(path: str) -> str:
    return _TMPDIR.sub("/tmp/", os.path.normpath(path)) if path else path


def _h(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()[:12]


def check_passed(command: str, result: str, *, result_cut: bool = False) -> bool:
    """Did this bash call report success? Unknown (a cut result with no exit
    line) counts as not passed."""
    r = result or ""
    m = _EXIT.search(r)
    code = int(m.group(1)) if m else (None if result_cut else 0)
    if code != 0:
        return False
    body = _EXIT.sub("", r).strip()
    if not body:
        return bool(_DIFF_CMD.search(command or ""))
    if not _CHECK_CMD.search(command or ""):
        return False     # a run, a profile, a listing: not a check
    neg = _NEG.search(_ZERO_BAD.sub("", body))
    # The success word must stand on a short line of its own ("OK",
    # "SAMPLE_OK", "93 passed, 0 failed"), not inside longer output.
    pos = any(_POS.search(ln) for ln in body.splitlines() if len(ln.strip()) <= 60)
    return pos and not neg


def heredoc_writes(command: str) -> list[tuple[str, str]]:
    """(path, content) for each `cat > path <<'EOF' ... EOF` in a command."""
    out = []
    for m in _HEREDOC.finditer(command or ""):
        out.append((m.group(1).strip("'\""), m.group(3) + "\n"))
    return out


def _cd_dir(command: str) -> str | None:
    m = re.match(r"\s*cd\s+([^\s;&|]+)", command or "")
    return m.group(1) if m else None


@dataclass
class Version:
    digest: str | None        # None: content unknown (changed by sed, a script...)
    content: str | None
    written_at: int           # reply index
    passed_at: int | None = None
    passed_cmd: str | None = None


@dataclass
class Warning:
    path: str
    reply_index: int
    passed_at: int
    passed_cmd: str
    lastgood: str              # the passing content
    message: str


@dataclass
class OverwriteGuard:
    dests: list
    versions: dict = field(default_factory=dict)       # path -> current Version
    history: dict = field(default_factory=dict)        # path -> [Version]

    def __post_init__(self):
        self.dests = [_norm(d) for d in self.dests]

    def _match(self, path: str) -> str | None:
        p = _norm(path or "")
        return p if p in self.dests else None

    def _set(self, path: str, content: str | None, reply: int) -> None:
        v = Version(_h(content) if content is not None else None, content, reply)
        self.versions[path] = v
        self.history.setdefault(path, []).append(v)

    def current(self, path: str) -> Version | None:
        return self.versions.get(self._match(path) or "")

    def check_write(self, path: str, new_content: str, reply_index: int) -> Warning | None:
        """Before a full rewrite of `path`: a Warning when the current
        content passed a check and the new content differs."""
        p = self._match(path)
        if not p:
            return None
        v = self.versions.get(p)
        if not v or v.passed_at is None or v.digest is None or v.digest == _h(new_content):
            return None
        msg = (f"[Overwrite check: {os.path.basename(p)} as it stands passed your own check at turn "
               f"{v.passed_at} (`{(v.passed_cmd or '')[:80]}`). This write replaces it, and the file as "
               f"it stands when you stop is what gets graded. The passing version is kept at "
               f"{p}.lastgood; restore it with cp if this version does worse.]")
        return Warning(p, reply_index, v.passed_at, v.passed_cmd or "", v.content or "", msg)

    def observe_call(self, name: str, args, result: str, reply_index: int,
                     *, result_cut: bool = False) -> list[Warning]:
        """After a call has run: update the versions and the pass marks.
        Returns the warnings a heredoc rewrite in this call would have drawn
        (the guard can only see a heredoc's content from the command)."""
        warns: list[Warning] = []
        if not isinstance(args, dict):
            return warns
        r = result or ""
        if name == "write_file" and r.startswith("Wrote"):
            p = self._match(args.get("path", ""))
            if p:
                self._set(p, str(args.get("content", "")), reply_index)
        elif name == "edit_file" and r.startswith("Edited"):
            p = self._match(args.get("path", ""))
            if p:
                v = self.versions.get(p)
                old, new = args.get("old_string", ""), args.get("new_string", "")
                if v and v.content is not None and isinstance(old, str) and old in v.content:
                    content = (v.content.replace(old, new) if args.get("replace_all")
                               else v.content.replace(old, new, 1))
                else:
                    content = None
                self._set(p, content, reply_index)
        elif name == "bash":
            cmd = str(args.get("command", ""))
            base = _cd_dir(cmd)
            for path, content in heredoc_writes(cmd):
                full = path if os.path.isabs(path) or not base else os.path.join(base, path)
                p = self._match(full)
                if p:
                    w = self.check_write(p, content, reply_index)
                    if w:
                        warns.append(w)
                    self._set(p, content, reply_index)
            touched = [d for d in self.dests if _mentions(cmd, d)]
            # Any other in-place change (sed -i, a python rewrite, cp, mv) makes
            # the content unknown: the guard stops vouching for it.
            for d in touched:
                b = re.escape(os.path.basename(d))
                if re.search(r"sed\s+-i[^;&|]*" + b + r"|>>?\s*\S*" + b + r"(?![\w.])|\b(?:cp|mv)\s+(?:-\w+\s+)*\S+\s+\S*"
                             + b + r"(?![\w.])|open\([^)]*" + b + r"[^)]*['\"][wa]|\btee\s+\S*" + b, cmd) \
                        and not any(self._match(
                                 path if os.path.isabs(path) or not base else os.path.join(base, path)) == d
                                 for path, _ in heredoc_writes(cmd)):
                    self._set(d, None, reply_index)
            if check_passed(cmd, r, result_cut=result_cut):
                for d in touched:
                    v = self.versions.get(d)
                    if v and v.digest is not None:
                        v.passed_at, v.passed_cmd = reply_index, cmd
        return warns


def _mentions(command: str, dest: str) -> bool:
    """The command names the file, or the binary / module built from it."""
    base = os.path.basename(dest)
    stem, ext = os.path.splitext(base)
    if re.search(r"(?<![\w.-])" + re.escape(base) + r"(?![\w-])", command):
        return True
    if stem and re.search(r"\b(?:test|check)_?" + re.escape(stem) + r"\b|\b" + re.escape(stem)
                          + r"_?(?:test|check)\b", command):
        return True     # its own test script: test_sol.py, sol_test.go
    if ext in (".c", ".cc", ".cpp", ".rs", ".go", ".zig", ".s") and stem:
        return bool(re.search(r"(?:\./|/)" + re.escape(stem) + r"(?![\w.-])", command))
    if ext == ".py" and stem:
        return bool(re.search(r"\bimport\s+" + re.escape(stem) + r"\b|\bfrom\s+" + re.escape(stem)
                              + r"\s+import\b", command))
    return False
