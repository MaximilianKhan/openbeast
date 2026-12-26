"""obconf — openbeast.conf and env knobs read the way scripts/lib/conf.sh reads them.

One module, stdlib only, so every Python reader of openbeast.conf gives the
answer the shell gives. Before it there were seven readers and they
disagreed (review X11, 2026-12): `KEY="x"  # note` read as `x` in the shell,
`x"  # note` in agents/lang/packs.py and `"x"  # note` in agents/artifact.py;
`LANG_PACKS="zig"   # just zig` therefore activated no language at all
(U014-2). The rules here are ports, pinned against the shell functions by
tests/test_conf_value.py, which runs the same lines through both:

  conf_value / value_from_lines   _ob_conf_value: the LAST `KEY=` line wins;
      surrounding whitespace is trimmed; a value that starts with a quote
      and has only whitespace or a `# comment` after its matching closing
      quote is the text between the quotes; anything else keeps the rest of
      the line verbatim (an unquoted value containing " #" is a password,
      not a comment), minus one leading and one trailing `"`, then `'`. An
      empty result counts as absent.
  first_word                      _ob_word's token: the first whitespace
      word, cut at `#`, quotes dropped.
  as_bool                         _ob_bool: first_word, then
      true|yes|1|on / false|no|0|off; empty -> the default; anything else ->
      False with one warning naming the key (a typo must not flip a mode
      on, nor silently keep a default-on mode on).
  env_int / env_float             a numeric env knob that can never take a
      server down at import: a value that is not a number (`600s`,
      `60/min`) or is out of range is reported once on stderr, naming the
      key, and the default is used.

Reading never sources or executes the conf: this is imported by serving
paths (beast-gate, beast-chat, the tool server).

Not here on purpose: agents/runner.py keeps its own reader, because it is
an eval-era file (evals/cache.py CONTEXT_FILES); it moves at the next era
roll (docs/TODO.md).
"""
from __future__ import annotations

import os
import re
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: bash's [[:space:]] in the C locale (Python's str.strip() would also take
#: Unicode spaces, which the shell keeps).
_WS = " \t\n\r\v\f"
_TRUE = ("true", "yes", "1", "on")
_FALSE = ("false", "no", "0", "off")
_WARNED: set = set()
_INT_RE = r"[+-]?[0-9]+"
_FLOAT_RE = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"


def default_path() -> str:
    """<checkout>/openbeast.conf: where scripts/lib/conf.sh reads it."""
    return os.path.join(_REPO, "openbeast.conf")


def _warn_once(msg: str) -> None:
    if msg in _WARNED:
        return
    _WARNED.add(msg)
    print(msg, file=sys.stderr, flush=True)


def parse_value(raw: str | None) -> str | None:
    """The value part of one `KEY=<raw>` line, as _ob_conf_value prints it;
    None where it prints nothing (fails)."""
    if raw is None:
        return None
    line = raw.strip(_WS)
    q = line[:1]
    if q in ('"', "'"):
        rest = line[1:]
        if q in rest:
            inner, after = rest.split(q, 1)
            after = after.lstrip(_WS)
            if not after or after.startswith("#"):
                return inner or None
    if line.startswith('"'):
        line = line[1:]
    if line.endswith('"'):
        line = line[:-1]
    if line.startswith("'"):
        line = line[1:]
    if line.endswith("'"):
        line = line[:-1]
    return line or None


def last_assignment(lines, key: str) -> str | None:
    """The raw text after `=` on the LAST `KEY=` line (grep | tail -n1),
    or None when no line assigns KEY. Lets a caller tell an absent key
    from one written empty, which _ob_conf_value alone cannot."""
    pat = re.compile(r"^[ \t\n\r\v\f]*%s[ \t\n\r\v\f]*=(.*)$" % re.escape(key))
    found = None
    for line in lines:
        m = pat.match(line)
        if m:
            found = m.group(1)
    return found


def value_from_lines(lines, key: str) -> str | None:
    """KEY's value in these conf lines (last assignment wins), or None."""
    return parse_value(last_assignment(lines, key))


def read_lines(path: str | None = None):
    """openbeast.conf's lines, or None when it cannot be read."""
    try:
        with open(path or default_path(), "r", encoding="utf-8",
                  errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return None


def conf_value(key: str, path: str | None = None, missing=None):
    """KEY= from openbeast.conf (default: this checkout's), read exactly as
    _ob_conf_value reads it. `missing` when the key is absent or empty, or
    the file cannot be read."""
    lines = read_lines(path)
    if lines is None:
        return missing
    val = value_from_lines(lines, key)
    return missing if val is None else val


def first_word(raw: str | None) -> str:
    """The first whitespace word of raw, cut at `#`, quotes removed (the
    token _ob_bool and _ob_word read). "" when there is none."""
    words = (raw or "").split()
    if not words:
        return ""
    return words[0].split("#", 1)[0].replace('"', "").replace("'", "")


def strip_comment(raw: str | None) -> str:
    """raw cut at the first whitespace followed by `#`, then right-trimmed:
    the `${v%%[[:space:]]#*}` conf.sh applies to keys whose value is one
    word or one path (the DEN_* export loop, _ob_repo_path). Never for a
    password or secret, where " #" may be part of the value."""
    return re.split(r"[ \t\n\r\v\f]#", raw or "", maxsplit=1)[0].rstrip(_WS)


def as_bool(raw: str | None, default: bool, key: str = "value") -> bool:
    """_ob_bool: True / False from raw; `default` when it is empty or None;
    False plus one stderr warning for anything that is not a boolean."""
    tok = first_word(raw)
    if not tok:
        return default
    low = tok.lower()
    if low in _TRUE:
        return True
    if low in _FALSE:
        return False
    _warn_once(f"WARNING: {key}='{raw}' is not a boolean (true/false, yes/no, "
               "1/0, on/off) — treating it as false.")
    return False


def _env_number(name, default, cast, lo, hi, env, what):
    env = os.environ if env is None else env
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    tok = re.split(r"[ \t\n\r\v\f#]", raw.strip(), maxsplit=1)[0]
    tok = tok.replace('"', "").replace("'", "")
    if not tok:
        return default
    # A plain decimal only: int()/float() would also take `1_000`, `nan`
    # and `inf`, which the shell's checks refuse.
    val = None
    if re.fullmatch(_INT_RE if cast is int else _FLOAT_RE, tok):
        try:
            val = cast(tok)
        except (TypeError, ValueError, OverflowError):
            val = None
    if val is None:
        _warn_once(f"WARNING: {name}={raw.strip()!r} is not {what} — using {default}.")
        return default
    if (lo is not None and val < lo) or (hi is not None and val > hi):
        bounds = (f"{lo} to {hi}" if lo is not None and hi is not None
                  else f"at least {lo}" if lo is not None else f"at most {hi}")
        _warn_once(f"WARNING: {name}={raw.strip()!r} is out of range ({bounds}) "
                   f"— using {default}.")
        return default
    return val


def env_int(name: str, default, lo=None, hi=None, env=None):
    """An integer env knob: its first word (a trailing `# comment` is
    dropped, as conf.sh drops it); not a whole number or outside [lo, hi]
    -> `default`, with one warning naming the key."""
    return _env_number(name, default, int, lo, hi, env, "a whole number")


def env_float(name: str, default, lo=None, hi=None, env=None):
    """env_int for a number that may have a fraction (seconds, MiB)."""
    return _env_number(name, default, float, lo, hi, env, "a number")
