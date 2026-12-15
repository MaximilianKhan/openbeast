#!/usr/bin/env python3
"""beast-den status: a pure parser for the status a terminal program reports.

A den terminal (agents/den.py) delivers the raw bytes its program writes,
before tmux's own parser runs. This module reads those bytes and answers one
question per terminal: is the program idle, working, blocked on the operator,
done, in error, or exited? It does no I/O. It never writes into a terminal:
the one reply a program may ever receive (the OSC 7501 feature-probe answer,
PROBE_REPLY) is returned to the caller as a `Probe` event, and the caller
(agents/den.py) decides whether to send it.

Sources, in order of authority:

  1. OSC 7501, the Program Status Protocol, revision 0.4:
         ESC ] 7501 ; key=value(:key=value)* ST          (ST = ESC \\ or BEL)
     Keys are [a-z]+; values exclude ':' and ';'; whitespace is trimmed; a
     malformed pair is skipped; an unknown key is ignored; the last
     duplicate wins. `state` is required and one of idle, working, done,
     blocked, error, clear (an unknown state drops the whole report). `id`
     is a '/'-separated path (1-32 chars of [A-Za-z0-9_.+-] per segment, at
     most 8 segments and 128 bytes); without it the report addresses the
     root record. `kind` (blocked only) is permission, question or auth.
     `progress` (working or blocked only) is 0-100. `app` is at most 32
     bytes and is inherited from the nearest ancestor. `title` and `msg` are
     base64 UTF-8, at most 192 and 2048 decoded bytes; a control character
     in either refuses the whole report. A whole sequence is at most 4096
     bytes. `ESC ] 7501 ; ? ST` is the feature probe.
  2. OSC 9 (a plain notification; ConEmu's numbered `9;N;...` sub-commands
     such as `9;4` progress are not notifications and are ignored),
     OSC 777 `notify;title;body`, and OSC 99 (kitty). Each is a one-off
     `Attention` event, never a state.
  3. BEL (0x07) outside any string sequence: also `Attention`.

Semantics kept from the protocol (StatusModel):

  * each report replaces its record; `clear` removes a record and its
    children; RIS (ESC c) removes every record;
  * at process exit, and at an OSC 133 `A` prompt mark, `working` and
    `blocked` records are dropped; `done` and `error` survive;
  * at most 256 records per terminal, least recently reported evicted first;
  * the turn counter counts the root record leaving `working`.

Report text is untrusted. It is kept as plain text, never interpreted, and
the den never puts it in a push (push payloads are id-only, docs/BEAST_DEN.md §9 Push).

Split-sequence safety: `StatusParser.feed` is an incremental byte state
machine. Feeding a stream in any chunking yields exactly the events feeding
it whole does (tests/test_den_status.py fuzzes this).
"""

from __future__ import annotations

import base64
import binascii
import re
from collections import OrderedDict
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Protocol constants
# ---------------------------------------------------------------------------

#: The fixed answer to `OSC 7501 ; ? ST`. The den writes exactly these bytes
#: into a terminal that probes, and nothing else, ever.
PROBE_REPLY = b"\x1b]7501;?:states=idle,working,done,blocked,error\x1b\\"

STATES_7501 = ("idle", "working", "done", "blocked", "error", "clear")
KINDS_7501 = ("permission", "question", "auth")

#: The merged per-terminal status the den reports.
TERMINAL_STATES = ("idle", "working", "blocked", "done", "error", "exited")

MAX_SEQUENCE = 4096        # bytes of OSC payload, the protocol's cap
MAX_ID_BYTES = 128
MAX_ID_SEGMENTS = 8
MAX_APP_BYTES = 32
MAX_TITLE_BYTES = 192
MAX_MSG_BYTES = 2048
MAX_RECORDS = 256
#: Longest attention text kept (OSC 9/777/99). The protocol sets no cap.
MAX_ATTENTION_TEXT = 256

_KEY_RE = re.compile(r"[a-z]+\Z")
_SEGMENT_RE = re.compile(r"[A-Za-z0-9_.+\-]{1,32}\Z")
_CONEMU_RE = re.compile(r"\d+(;|\Z)")

ESC, BEL, CAN, SUB = 0x1B, 0x07, 0x18, 0x1A

# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Report:
    """One accepted OSC 7501 report."""
    state: str
    id: str = ""
    kind: str | None = None
    progress: int | None = None
    app: str | None = None
    title: str | None = None
    msg: str | None = None


@dataclass(frozen=True)
class Probe:
    """The program asked `OSC 7501 ; ?`. The caller may answer PROBE_REPLY."""


@dataclass(frozen=True)
class Attention:
    """A one-off "look at me": OSC 9, OSC 777 notify, OSC 99 or BEL."""
    source: str                 # osc9 | osc777 | osc99 | bel
    title: str = ""
    body: str = ""


@dataclass(frozen=True)
class PromptMark:
    """OSC 133 ; A: a shell prompt began. Drops working/blocked."""


@dataclass(frozen=True)
class Reset:
    """RIS (ESC c): every status record is removed."""


# ---------------------------------------------------------------------------
# OSC 7501 grammar
# ---------------------------------------------------------------------------


def _clean_text(raw: bytes, limit: int) -> str | None:
    """Decoded base64 UTF-8 text, or None when it must refuse the report.

    None means a control character (C0, DEL or C1) is present: the protocol
    refuses the whole report then. A value that is not valid base64, not
    UTF-8 or too long raises ValueError, which skips only that pair."""
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("bad base64") from exc
    if len(data) > limit:
        raise ValueError("too long")
    text = data.decode("utf-8")          # UnicodeDecodeError is a ValueError
    for ch in text:
        o = ord(ch)
        if o < 0x20 or o == 0x7F or 0x80 <= o < 0xA0:
            return None
    return text


def _valid_id(value: str) -> bool:
    if len(value.encode("utf-8")) > MAX_ID_BYTES:
        return False
    parts = value.split("/")
    if len(parts) > MAX_ID_SEGMENTS:
        return False
    return all(_SEGMENT_RE.match(p) for p in parts)


def parse_7501(payload: bytes) -> Report | Probe | None:
    """The body after `7501;` -> a Report, a Probe, or None (dropped).

    `payload` excludes the `7501;` prefix and the string terminator."""
    if len(payload) + 5 > MAX_SEQUENCE:
        return None
    try:
        text = payload.decode("ascii")
    except UnicodeDecodeError:
        # Values are ASCII by construction (title/msg are base64); a
        # non-ASCII byte can only sit in a malformed pair. Decode leniently
        # so the pair is skipped, not the report.
        text = payload.decode("ascii", errors="replace")
    if text.strip() == "?":
        return Probe()
    pairs: dict[str, str] = {}
    for item in text.split(":"):
        if "=" not in item:
            continue
        key, value = item.split("=", 1)
        key, value = key.strip(), value.strip()
        if not _KEY_RE.match(key) or ";" in value or "�" in value:
            continue
        pairs[key] = value                      # last duplicate wins
    state = pairs.get("state")
    if state not in STATES_7501:
        return None
    out: dict = {"state": state}
    if "id" in pairs:
        if not pairs["id"] or not _valid_id(pairs["id"]):
            # A report whose target cannot be named is not applied to the
            # root by accident: it is dropped.
            return None
        out["id"] = pairs["id"]
    kind = pairs.get("kind")
    if state == "blocked" and kind in KINDS_7501:
        out["kind"] = kind
    prog = pairs.get("progress")
    if state in ("working", "blocked") and prog is not None and prog.isdigit():
        n = int(prog)
        if 0 <= n <= 100:
            out["progress"] = n
    app = pairs.get("app")
    if app is not None and 0 < len(app.encode("utf-8")) <= MAX_APP_BYTES \
            and all(0x20 < ord(c) < 0x7F for c in app):
        out["app"] = app
    for key, limit in (("title", MAX_TITLE_BYTES), ("msg", MAX_MSG_BYTES)):
        raw = pairs.get(key)
        if raw is None:
            continue
        try:
            val = _clean_text(raw.encode("ascii", errors="replace"), limit)
        except ValueError:
            continue                            # malformed pair: skipped
        if val is None:
            return None                         # control char: refused
        out[key] = val
    return Report(**out)


# ---------------------------------------------------------------------------
# Fallback notifications
# ---------------------------------------------------------------------------


def _plain(raw: bytes | str, limit: int = MAX_ATTENTION_TEXT) -> str:
    """Untrusted text made inert: decoded leniently, every control character
    (C0, DEL, C1) removed, clipped."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    return "".join(c for c in raw if not (ord(c) < 0x20 or ord(c) == 0x7F
                                          or 0x80 <= ord(c) < 0xA0))[:limit]


def _parse_99(rest: bytes) -> Attention | None:
    """kitty OSC 99: `metadata ; payload`, metadata `k=v:k=v`. `p=title`
    or `p=body` (default title), `e=1` means base64. Chunks (`d=0`) are not
    reassembled: each chunk is one attention event at most."""
    meta, sep, payload = rest.partition(b";")
    if not sep:
        return None
    opts = {}
    for item in meta.split(b":"):
        k, eq, v = item.partition(b"=")
        if eq:
            opts[k.strip()] = v.strip()
    if opts.get(b"p", b"title") not in (b"title", b"body"):
        return None          # icons, buttons, queries: not a notification
    if opts.get(b"e") == b"1":
        try:
            payload = base64.b64decode(payload, validate=True)
        except (binascii.Error, ValueError):
            return None
    text = _plain(payload)
    if not text:
        return None
    if opts.get(b"p") == b"body":
        return Attention("osc99", body=text)
    return Attention("osc99", title=text)


def _dispatch_osc(payload: bytes):
    """A complete OSC payload -> an event, or None."""
    num, sep, rest = payload.partition(b";")
    if num == b"7501" and sep:
        return parse_7501(rest)
    if num == b"9" and sep:
        text = rest.decode("utf-8", errors="replace")
        if _CONEMU_RE.match(text):
            return None          # ConEmu sub-command (9;4 progress, ...)
        body = _plain(text)
        return Attention("osc9", body=body) if body else None
    if num == b"777" and sep:
        parts = rest.split(b";", 2)
        if parts[0] != b"notify":
            return None
        title = _plain(parts[1]) if len(parts) > 1 else ""
        body = _plain(parts[2]) if len(parts) > 2 else ""
        return Attention("osc777", title=title, body=body) if (title or body) else None
    if num == b"99" and sep:
        return _parse_99(rest)
    if num == b"133" and rest[:1] == b"A":
        return PromptMark()
    return None


# ---------------------------------------------------------------------------
# The incremental byte scanner
# ---------------------------------------------------------------------------

_GROUND, _ESC, _CSI, _OSC, _OSC_ESC, _STR, _STR_ESC = range(7)


class StatusParser:
    """Incremental scanner over one terminal's raw output.

    Only what status needs is recognised: OSC strings, BEL in ground state,
    RIS, and the boundaries of CSI and DCS/SOS/PM/APC strings (so a BEL or
    an OSC-looking byte run inside them is never misread). Everything else
    passes through untouched. State survives between `feed` calls, so a
    sequence split across reads parses exactly as a whole one.

    C1 controls (0x80-0x9F) are not treated as controls: in a UTF-8 stream
    those bytes are continuation bytes.
    """

    def __init__(self) -> None:
        self._state = _GROUND
        self._buf = bytearray()
        self._overflow = False

    def reset(self) -> None:
        """Forget any half-read sequence (after a gap in the stream)."""
        self._state = _GROUND
        self._buf.clear()
        self._overflow = False

    def _osc_byte(self, b: int) -> None:
        if self._overflow:
            return
        if len(self._buf) >= MAX_SEQUENCE:
            self._overflow = True       # too long: discarded at its end
            self._buf.clear()
            return
        self._buf.append(b)

    def _end_osc(self, out: list) -> None:
        if not self._overflow:
            ev = _dispatch_osc(bytes(self._buf))
            if ev is not None:
                out.append(ev)
        self._buf.clear()
        self._overflow = False
        self._state = _GROUND

    def _after_esc(self, b: int, out: list) -> int:
        """The state after ESC followed by byte `b`."""
        if b == 0x5D:                               # ']' OSC
            self._buf.clear()
            self._overflow = False
            return _OSC
        if b == 0x5B:                               # '[' CSI
            return _CSI
        if b in (0x50, 0x58, 0x5E, 0x5F):           # P X ^ _: DCS SOS PM APC
            return _STR
        if b == 0x63:                               # 'c' RIS
            out.append(Reset())
            return _GROUND
        if b == ESC or 0x20 <= b <= 0x2F:           # ESC again, intermediate
            return _ESC
        return _GROUND                              # final byte, CAN, SUB

    def feed(self, data: bytes) -> list:
        """Scan `data`; return the events it completed, in order."""
        out: list = []
        st = self._state
        for b in data:
            if st == _GROUND:
                if b == ESC:
                    st = _ESC
                elif b == BEL:
                    out.append(Attention("bel"))
            elif st == _ESC:
                st = self._after_esc(b, out)
            elif st == _CSI:
                if 0x40 <= b <= 0x7E or b in (CAN, SUB):
                    st = _GROUND
                elif b == ESC:
                    st = _ESC
            elif st == _OSC:
                if b == BEL:
                    self._end_osc(out)
                    st = _GROUND
                elif b == ESC:
                    st = _OSC_ESC
                elif b in (CAN, SUB):
                    self._buf.clear()
                    st = _GROUND
                else:
                    self._osc_byte(b)
            elif st == _OSC_ESC:
                if b == 0x5C:                       # ESC \ = ST
                    self._end_osc(out)
                    st = _GROUND
                else:
                    # An ESC that is not ST aborts the string. That ESC
                    # starts a new sequence, and this byte belongs to it.
                    self._buf.clear()
                    self._overflow = False
                    st = self._after_esc(b, out)
            elif st == _STR:
                if b == ESC:
                    st = _STR_ESC
                elif b in (CAN, SUB):
                    st = _GROUND
            elif st == _STR_ESC:
                if b == 0x5C:
                    st = _GROUND
                elif b == ESC:
                    st = _STR_ESC
                else:
                    st = _STR
        self._state = st
        return out


# ---------------------------------------------------------------------------
# The per-terminal model
# ---------------------------------------------------------------------------


@dataclass
class Record:
    state: str
    kind: str | None = None
    progress: int | None = None
    app: str | None = None
    title: str | None = None
    msg: str | None = None


@dataclass
class StatusModel:
    """Everything the den knows about one terminal's status.

    `apply` takes parser events; `exited` is called by the den when the
    pane's program ends. `state` is the merged terminal status."""

    records: "OrderedDict[str, Record]" = field(default_factory=OrderedDict)
    turns: int = 0
    attention: int = 0
    last_attention: Attention | None = None
    exit_status: int | None = None
    is_exited: bool = False
    reported: bool = False          # any 7501 report ever accepted

    def _drop_transient(self) -> None:
        for key in [k for k, r in self.records.items()
                    if r.state in ("working", "blocked")]:
            if key == "" and self.records[key].state == "working":
                self.turns += 1
            del self.records[key]

    def apply(self, ev) -> None:
        if isinstance(ev, Report):
            self.reported = True
            if ev.state == "clear":
                prefix = ev.id + "/"
                for key in [k for k in self.records
                            if k == ev.id or (ev.id == "" or k.startswith(prefix))]:
                    del self.records[key]
                return
            old = self.records.pop(ev.id, None)
            if ev.id == "" and old is not None and old.state == "working" \
                    and ev.state != "working":
                self.turns += 1
            self.records[ev.id] = Record(ev.state, ev.kind, ev.progress,
                                         ev.app, ev.title, ev.msg)
            while len(self.records) > MAX_RECORDS:
                self.records.popitem(last=False)          # LRU eviction
        elif isinstance(ev, Attention):
            self.attention += 1
            self.last_attention = ev
        elif isinstance(ev, PromptMark):
            self._drop_transient()
        elif isinstance(ev, Reset):
            self.records.clear()

    def exited(self, status: int | None) -> None:
        self._drop_transient()
        self.is_exited = True
        self.exit_status = status

    def app_of(self, rid: str) -> str | None:
        """`app` with ancestor inheritance."""
        parts = rid.split("/") if rid else []
        for n in range(len(parts), -1, -1):
            rec = self.records.get("/".join(parts[:n]))
            if rec is not None and rec.app:
                return rec.app
        return None

    @property
    def state(self) -> str:
        """idle | working | blocked | done | error | exited.

        A blocked record anywhere wins (the operator is needed), then error,
        working, done; no record is idle."""
        if self.is_exited:
            return "exited"
        states = {r.state for r in self.records.values()}
        for s in ("blocked", "error", "working", "done"):
            if s in states:
                return s
        return "idle"

    @property
    def kind(self) -> str | None:
        for r in reversed(self.records.values()):
            if r.state == "blocked":
                return r.kind
        return None

    def summary(self) -> dict:
        """JSON-able view: state and counters, never report text."""
        return {"state": self.state, "kind": self.kind, "turns": self.turns,
                "attention": self.attention, "records": len(self.records),
                "exit_status": self.exit_status, "reported": self.reported}


__all__ = [
    "PROBE_REPLY", "TERMINAL_STATES", "Report", "Probe", "Attention",
    "PromptMark", "Reset", "StatusParser", "StatusModel", "parse_7501",
]
