#!/usr/bin/env python3
"""beast-gate's live limits: the reply cap and the thinking default, changed
with no restart.

The gate reads two defaults from its environment when it starts:
GATE_DEFAULT_MAX_TOKENS (the `max_tokens` a request that names none gets) and
INFERENCE_THINKING. Changing either meant editing openbeast.conf and
restarting the command center, which drops every generation in flight.

This module is the override: a small JSON file, `.run/gate-limits.json`, that
wins over the environment for the keys it holds. The gate stats it on every
request and re-reads it when it changed (the same idea as the device
registry), so `scripts/limits.sh reply 32k` takes effect on the next request.
The dashboard reads the same file for `/api/slot`, and `scripts/limits.sh`
writes it. Stdlib only: the dashboard loads this file by path.

    {"max_tokens_default": 16384, "thinking_default": "on"}

- max_tokens_default: a whole number; 0 = the gate adds no cap.
- thinking_default: "on", "off", or "none" (the gate adds nothing).
- A key that is absent leaves the environment's value in force.
- A file that is missing, unreadable or malformed overrides NOTHING: the gate
  falls back to what it started with, never to "no limit".

It holds no secret and names no device. Per-device caps stay in the device
registry (`scripts/clients.sh max-tokens`), which wins over this for that
device.

The serve declaration: `.run/gate-serve.json`, a second file with the same
live re-read, written by whatever starts the model (beast-spark's switches on
the Spark pair, start.sh for an engine this stack manages) or by hand
(`scripts/limits.sh schema on|off|clear`). It says what the SERVE needs from
the gate, not what an operator wants:

    {"schema_compat": true, "serve": "dsv41-1214d", "why": "..."}

- schema_compat: whether the engine needs beast-gate's tool-schema pass
  (agents/schema_inline.py: inline local $refs, drop unanchored patterns,
  required properties first). Absent, or the file missing: the gate's default,
  OFF. An explicit OPENBEAST_GATE_SCHEMA_INLINE wins over the file.
- serve / why: free text for /gate/health and the logs (at most 200 chars).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

FILENAME = "gate-limits.json"
SERVE_FILENAME = "gate-serve.json"
THINKING = ("on", "off", "none")
# A cap above 1,048,576 tokens is treated as a typo, not a wish: it is larger
# than the context of any serve behind the gate.
MAX_CAP = 1 << 20


def path_for(run_dir: str) -> str:
    return os.path.join(run_dir, FILENAME)


def serve_path_for(run_dir: str) -> str:
    return os.path.join(run_dir, SERVE_FILENAME)


def clean_serve(doc) -> dict:
    """The serve declaration's known keys, valid values only: schema_compat a
    JSON bool, serve / why short strings."""
    out: dict = {}
    if not isinstance(doc, dict):
        return out
    v = doc.get("schema_compat")
    if isinstance(v, bool):
        out["schema_compat"] = v
    for k in ("serve", "why"):
        t = doc.get(k)
        if isinstance(t, str) and t.strip():
            out[k] = t.strip()[:200]
    return out


def clean(doc) -> dict:
    """Only the keys this module knows, only valid values. Anything else in
    the file is dropped, so a typo cannot become a limit."""
    out: dict = {}
    if not isinstance(doc, dict):
        return out
    v = doc.get("max_tokens_default")
    if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= MAX_CAP:
        out["max_tokens_default"] = v
    t = doc.get("thinking_default")
    if isinstance(t, str) and t.strip().lower() in THINKING:
        out["thinking_default"] = t.strip().lower()
    return out


def read(path: str, cleaner=clean) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return cleaner(json.load(f))
    except (OSError, ValueError):
        return {}


def write(path: str, doc: dict, cleaner=clean) -> dict:
    """Replace the file atomically with the cleaned document; an empty one
    removes the file. Returns what is now in force from the file."""
    doc = cleaner(doc)
    if not doc:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        return {}
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".gate-limits.", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2, sort_keys=True)
            f.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return doc


class Live:
    """The file as of now, re-read only when (mtime, size, inode) moved."""

    def __init__(self, path: str, cleaner=clean):
        self.path = path
        self.cleaner = cleaner
        self._stamp = None
        self._doc: dict = {}
        self.degraded = False

    def get(self) -> dict:
        self.degraded = False
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            self._stamp, self._doc = None, {}
            return self._doc
        except OSError:
            self.degraded = True
            return self._doc
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        if stamp != self._stamp:
            try:
                with open(self.path, encoding="utf-8") as f:
                    doc = self.cleaner(json.load(f))
            except (OSError, ValueError):
                self.degraded = True
                return self._doc  # retain the last good policy, retry this stamp next time
            self._stamp, self._doc = stamp, doc
        return self._doc

    def schema_compat(self):
        """The serve declaration's schema_compat: True, False, or None (none)."""
        return self.get().get("schema_compat")

    def max_tokens(self, default: int) -> int:
        v = self.get().get("max_tokens_default")
        return default if v is None else v

    def thinking(self, default):
        """`default` is the environment's value ("on", "off" or None)."""
        v = self.get().get("thinking_default")
        if v is None:
            return default
        return None if v == "none" else v


def parse_tokens(raw: str):
    """"16384", "16k", "16,384" -> 16384; "off" / "0" -> 0. None when it is
    not a token count."""
    s = (raw or "").strip().lower().replace(",", "").replace("_", "")
    if s in ("off", "none", "0"):
        return 0
    mult = 1
    if s.endswith("k"):
        mult, s = 1024, s[:-1]
    if not s.isdigit():
        return None
    n = int(s) * mult
    return n if 0 < n <= MAX_CAP else None


_ON = ("on", "1", "true", "yes")
_OFF = ("off", "0", "false", "no")


def main(argv=None) -> int:
    """get FILE | set FILE KEY VALUE | unset FILE KEY  (scripts/limits.sh)
    serve-get FILE | serve-set FILE on|off|clear [SERVE [WHY]]  (the serve
    declaration: beast-spark, start.sh, scripts/limits.sh schema)"""
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) == 2 and a[0] == "serve-get":
        print(json.dumps(read(a[1], clean_serve), sort_keys=True))
        return 0
    if 3 <= len(a) <= 5 and a[0] == "serve-set":
        v = a[2].strip().lower()
        if v == "clear":
            print(json.dumps(write(a[1], {}, clean_serve), sort_keys=True))
            return 0
        if v not in _ON + _OFF:
            print("schema_compat is on, off or clear, not %r" % a[2], file=sys.stderr)
            return 2
        doc = {"schema_compat": v in _ON}
        if len(a) >= 4:
            doc["serve"] = a[3]
        if len(a) == 5:
            doc["why"] = a[4]
        print(json.dumps(write(a[1], doc, clean_serve), sort_keys=True))
        return 0
    if len(a) >= 2 and a[0] == "get":
        print(json.dumps(read(a[1]), sort_keys=True))
        return 0
    if len(a) == 4 and a[0] == "set":
        doc = read(a[1])
        if a[2] == "max_tokens_default":
            n = parse_tokens(a[3])
            if n is None:
                print("not a token count: %r (a whole number, 16k, or off)" % a[3], file=sys.stderr)
                return 2
            doc["max_tokens_default"] = n
        elif a[2] == "thinking_default":
            if a[3].strip().lower() not in THINKING:
                print("thinking is on, off or none, not %r" % a[3], file=sys.stderr)
                return 2
            doc["thinking_default"] = a[3].strip().lower()
        else:
            print("unknown key %r" % a[2], file=sys.stderr)
            return 2
        print(json.dumps(write(a[1], doc), sort_keys=True))
        return 0
    if len(a) == 3 and a[0] == "unset":
        doc = read(a[1])
        doc.pop(a[2], None)
        print(json.dumps(write(a[1], doc), sort_keys=True))
        return 0
    print(main.__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
