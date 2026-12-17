"""The code draft inside a capped, call-free reply's reasoning (next era).

docs/reports/HARNESS_LOOSENESS-2026-12-16.md section 2.3: 78 of the 123 empty
capped replies of DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) T2 with
session caching on held a code draft, 68 of them in the last 40% of the
reasoning; for Qwen4 Mix-33G, 91 of 141. The runner hands back the last
6,000 characters of that reasoning (`_capped_think_nudge`), so a draft that
started earlier is cut in half, and the next reply often re-derives it.

`extract_draft` returns the draft as a file-shaped block: the last fenced
block, else the longest run of code-looking lines, scored so that a later
and longer block wins. The next-era runner would save it beside the unit's
files and say so in the capped-think message (`offer_message`): omp's "spill
to a file, then point at it" applied to reasoning.

Pure functions; no I/O.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

TAIL_CHARS = 6000  # agents/runner.py _CAPPED_REASONING_TAIL_CHARS (harness11)

_FENCE = re.compile(r"^([ \t]*)(```|~~~)[ \t]*([\w+#.-]*)[^\n]*\n", re.M)

#: Lines that start a definition in our six languages (and asm / shell).
_DEF = re.compile(
    r"^\s*(def |class |async def |import |from \w[\w.]* import |fn |pub fn |pub const |const \w+ = |"
    r"var \w+ = |struct |enum |impl |use |func |package |#include|#define|typedef |template\s*<|"
    r"static |int main|void |uint\d+_t |size_t |namespace |extern |\.globl|\.text|[a-z_]\w*:\s*$|"
    r"#!/|function |local |set -)")
_CODEISH = re.compile(r"[;{}()\[\]=]|^\s{2,}\S|^\t|^\s*(return|if|for|while|else|elif|let|var|const)\b")
_PROSE = re.compile(r"^\s*([A-Z][a-z]+(\s+[a-z']+){4,}[.,:?]?)\s*$|^\s*(So|But|Wait|Hmm|Let me|Now|Then|"
                    r"Actually|OK|Okay|We|I|This|That|The|Also|Note)\b[^;{}=]*$")

EXT_LANG = {".py": "python", ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp", ".hpp": "cpp",
            ".rs": "rust", ".go": "go", ".zig": "zig", ".s": "asm", ".S": "asm", ".sh": "shell",
            ".js": "javascript", ".ts": "typescript"}
_FENCE_LANG = {"python": "python", "py": "python", "c": "c", "cpp": "cpp", "c++": "cpp", "cc": "cpp",
               "rust": "rust", "rs": "rust", "go": "go", "golang": "go", "zig": "zig", "asm": "asm",
               "s": "asm", "riscv": "asm", "bash": "shell", "sh": "shell", "shell": "shell"}


@dataclass
class Draft:
    code: str
    lang: str | None
    start: int          # char offset in the reasoning
    end: int
    lines: int
    complete: bool      # a closed fence (False: cut by the cap or never fenced)
    fenced: bool
    in_tail: bool       # wholly inside the tail the runner already hands back

    @property
    def position(self) -> float:
        return self.start / max(self.end, 1)


def _guess_lang(code: str) -> str | None:
    c = code
    if re.search(r"^\s*(def |import |from \w+ import )", c, re.M) and ":" in c:
        return "python"
    if re.search(r"\bfn \w+\(|\blet mut\b|\bimpl\b|::new\(", c):
        return "rust"
    if re.search(r"^package \w+|\bfunc \w*\(", c, re.M):
        return "go"
    if re.search(r"@import\(|\bpub fn\b|\bconst \w+ = @|\bcomptime\b", c):
        return "zig"
    if re.search(r"#include\s*<\w+(\.h)?>", c):
        return "cpp" if re.search(r"#include\s*<(vector|iostream|string|algorithm)>|std::", c) else "c"
    if re.search(r"^\s*\.(globl|text|section)\b|^\s*(addi|lw|sw|beqz|mv|li)\s", c, re.M):
        return "asm"
    return None


def _fenced_blocks(text: str) -> list[Draft]:
    out = []
    pos = 0
    while True:
        m = _FENCE.search(text, pos)
        if not m:
            break
        fence, tag = m.group(2), (m.group(3) or "").lower()
        close = re.compile(r"^[ \t]*" + re.escape(fence) + r"[ \t]*$", re.M).search(text, m.end())
        body_end = close.start() if close else len(text)
        code = text[m.end():body_end].rstrip("\n")
        lang = _FENCE_LANG.get(tag) or _guess_lang(code)
        out.append(Draft(code, lang, m.start(), close.end() if close else len(text),
                         code.count("\n") + 1 if code else 0, bool(close), True, False))
        pos = close.end() if close else len(text)
    return out


def _code_runs(text: str, min_lines: int) -> list[Draft]:
    """Unfenced drafts: runs of code-looking lines (blank lines allowed
    inside), started by a definition line."""
    out = []
    lines = text.splitlines(keepends=True)
    offs = [0]
    for ln in lines:
        offs.append(offs[-1] + len(ln))
    i = 0
    while i < len(lines):
        if not _DEF.match(lines[i]):
            i += 1
            continue
        j, code_lines, prose_run = i, 0, 0
        while j < len(lines):
            ln = lines[j]
            if not ln.strip():
                j += 1
                continue
            if _PROSE.match(ln) and not _CODEISH.search(ln):
                prose_run += 1
                if prose_run >= 2:
                    break
            else:
                prose_run = 0
                code_lines += 1
            j += 1
        end = j
        while end > i and (not lines[end - 1].strip() or _PROSE.match(lines[end - 1])):
            end -= 1
        if code_lines >= min_lines:
            code = "".join(lines[i:end]).rstrip("\n")
            out.append(Draft(code, _guess_lang(code), offs[i], offs[end], code.count("\n") + 1,
                             False, False, False))
        i = max(j, i + 1)
    return out


def extract_draft(reasoning: str, *, dest: str | None = None, min_lines: int = 8,
                  tail_chars: int = TAIL_CHARS) -> Draft | None:
    """The draft a capped reasoning text holds, or None.

    `dest` (the unit's destination path) sets the language a block must not
    contradict. Of the candidate blocks (fenced first; unfenced runs only when
    there is no fenced block of at least `min_lines`), the one with the best
    lines x lateness score wins: a long block near the end is the draft the
    reply was converging on."""
    if not reasoning:
        return None
    want = EXT_LANG.get(os.path.splitext(dest)[1]) if dest else None
    cands = [d for d in _fenced_blocks(reasoning) if d.lines >= min_lines]
    if not cands:
        cands = _code_runs(reasoning, min_lines)
    if want:
        cands = [d for d in cands if d.lang in (None, want)] or []
    if not cands:
        return None
    n = len(reasoning)
    best = max(cands, key=lambda d: d.lines * (0.5 + 0.5 * d.start / max(n, 1)))
    best.in_tail = best.start >= n - tail_chars
    if want and not best.lang:
        best.lang = want
    return best


def offer_message(d: Draft, saved_path: str) -> str:
    state = "complete" if d.complete else "cut off by the cap"
    return (f"Your cut reasoning held a {d.lines}-line {d.lang or 'code'} draft ({state}). It is saved "
            f"at {saved_path}. If it is what you meant to write, copy it to the destination now "
            f"(bash: cp {saved_path} <destination>) and run your check; fix it with edit_file if not. "
            "Do not re-derive it.")


def similarity(a: str, b: str) -> float:
    """Line-set similarity of two code texts (0..1), whitespace-insensitive:
    how much of the draft survives in a file written later."""
    la = {ln.strip() for ln in a.splitlines() if len(ln.strip()) > 3}
    lb = {ln.strip() for ln in b.splitlines() if len(ln.strip()) > 3}
    if not la or not lb:
        return 0.0
    return len(la & lb) / len(la)
