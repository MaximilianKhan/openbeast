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
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

FILENAME = "gate-limits.json"
THINKING = ("on", "off", "none")
# A cap above this is a typo, not a wish: the pair's whole KV pool is 524,288.
MAX_CAP = 1 << 20


def path_for(run_dir: str) -> str:
    return os.path.join(run_dir, FILENAME)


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


def read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return {}


def write(path: str, doc: dict) -> dict:
    """Replace the file atomically with the cleaned document; an empty one
    removes the file. Returns what is now in force from the file."""
    doc = clean(doc)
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

    def __init__(self, path: str):
        self.path = path
        self._stamp = None
        self._doc: dict = {}

    def get(self) -> dict:
        try:
            st = os.stat(self.path)
        except OSError:
            self._stamp, self._doc = None, {}
            return self._doc
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        if stamp != self._stamp:
            self._stamp, self._doc = stamp, read(self.path)
        return self._doc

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


def main(argv=None) -> int:
    """get FILE | set FILE KEY VALUE | unset FILE KEY  (scripts/limits.sh)"""
    a = list(sys.argv[1:] if argv is None else argv)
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
