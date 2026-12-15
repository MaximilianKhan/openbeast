#!/usr/bin/env python3
"""beast-den status parser (agents/den_status.py): fixtures and fuzz.

Pure tests: no tmux, no I/O. They pin the OSC 7501 rev 0.4 grammar, the
OSC 9 / 777 / 99 and BEL fallbacks, the per-terminal model, and the property
the den depends on most: a stream fed in ANY chunking yields exactly the
events it yields fed whole (a terminal's bytes arrive split at arbitrary
points, mid-sequence included).
"""

import base64
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agents"))

import den_status as ds  # noqa: E402
from den_status import (Attention, Probe, PromptMark, Report, Reset,  # noqa: E402
                        StatusModel, StatusParser)

ESC = b"\x1b"
ST = b"\x1b\\"
BEL = b"\x07"


def osc(body: bytes, term: bytes = ST) -> bytes:
    return b"\x1b]" + body + term


def s7501(body: str, term: bytes = ST) -> bytes:
    return osc(b"7501;" + body.encode(), term)


def b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def events(data: bytes) -> list:
    return StatusParser().feed(data)


def one(data: bytes):
    evs = events(data)
    assert len(evs) == 1, evs
    return evs[0]


# --- OSC 7501 grammar --------------------------------------------------------

class TestGrammar7501:
    def test_minimal_report_both_terminators(self):
        assert one(s7501("state=working")) == Report("working")
        assert one(s7501("state=working", BEL)) == Report("working")

    def test_every_state_accepted(self):
        for st in ("idle", "working", "done", "blocked", "error", "clear"):
            assert one(s7501(f"state={st}")).state == st

    def test_unknown_or_missing_state_drops_report(self):
        assert events(s7501("state=thinking")) == []
        assert events(s7501("kind=question")) == []
        assert events(s7501("")) == []

    def test_full_report(self):
        ev = one(s7501(f"state=blocked:kind=permission:progress=40:id=a/b.c:app=claude-code"
                       f":title={b64('Edit file?')}:msg={b64('src/x.py ✓')}"))
        assert ev == Report("blocked", id="a/b.c", kind="permission", progress=40,
                            app="claude-code", title="Edit file?", msg="src/x.py ✓")

    def test_whitespace_trimmed_unknown_keys_ignored_last_duplicate_wins(self):
        ev = one(s7501(" state = idle : colour=red : state=done "))
        assert ev == Report("done")

    def test_malformed_pairs_skipped_not_fatal(self):
        assert one(s7501("state=working:junk:KEY=1:=x:progress=1;2")) == Report("working")

    def test_kind_only_for_blocked(self):
        assert one(s7501("state=working:kind=question")).kind is None
        assert one(s7501("state=blocked:kind=nope")).kind is None
        assert one(s7501("state=blocked:kind=auth")).kind == "auth"

    def test_progress_bounds_and_states(self):
        assert one(s7501("state=working:progress=100")).progress == 100
        assert one(s7501("state=working:progress=101")).progress is None
        assert one(s7501("state=working:progress=-1")).progress is None
        assert one(s7501("state=working:progress=5x")).progress is None
        assert one(s7501("state=done:progress=50")).progress is None

    def test_id_rules(self):
        assert one(s7501("state=idle:id=" + "/".join(["s"] * 8))).id == "/".join(["s"] * 8)
        assert events(s7501("state=idle:id=" + "/".join(["s"] * 9))) == []
        assert events(s7501("state=idle:id=" + "a" * 33)) == []
        assert events(s7501("state=idle:id=a//b")) == []
        assert events(s7501("state=idle:id=a b")) == []
        long_ok = "/".join(["x" * 15] * 8)          # 127 bytes
        assert one(s7501("state=idle:id=" + long_ok)).id == long_ok
        too_long = "/".join(["x" * 16] * 8)         # 135 bytes
        assert events(s7501("state=idle:id=" + too_long)) == []

    def test_app_limits(self):
        assert one(s7501("state=idle:app=" + "a" * 32)).app == "a" * 32
        assert one(s7501("state=idle:app=" + "a" * 33)).app is None

    def test_text_limits_and_refusals(self):
        assert one(s7501("state=idle:title=" + b64("t" * 192))).title == "t" * 192
        # oversize or invalid base64: only that pair is skipped
        assert one(s7501("state=idle:title=" + b64("t" * 193))).title is None
        assert one(s7501("state=idle:msg=" + b64("m" * 2048))).msg == "m" * 2048
        assert one(s7501("state=idle:msg=" + b64("m" * 2049))).msg is None
        assert one(s7501("state=idle:msg=!!notbase64")).msg is None
        assert one(s7501("state=idle:msg=" + base64.b64encode(b"\xff\xfe").decode())).msg is None
        # a control character in decoded text refuses the WHOLE report
        for bad in ("a\x1bb", "line\nbreak", "bell\x07", "del\x7f", "c1\u009b"):
            assert events(s7501("state=error:msg=" + b64(bad))) == [], bad
            assert events(s7501("state=error:title=" + b64(bad))) == [], bad

    def test_markup_is_just_text(self):
        html = "<img src=x onerror=alert(1)>"
        assert one(s7501("state=done:title=" + b64(html))).title == html

    def test_whole_sequence_cap(self):
        pad = ":pad=" + "x" * (ds.MAX_SEQUENCE)
        evs = events(s7501("state=working" + pad) + s7501("state=done"))
        assert evs == [Report("done")]      # oversize dropped, parser recovered

    def test_probe(self):
        assert one(s7501("?")) == Probe()
        assert one(s7501(" ? ", BEL)) == Probe()

    def test_probe_reply_is_fixed(self):
        assert ds.PROBE_REPLY == b"\x1b]7501;?:states=idle,working,done,blocked,error\x1b\\"


# --- fallbacks ---------------------------------------------------------------

class TestFallbacks:
    def test_osc9(self):
        assert one(osc(b"9;Build finished")) == Attention("osc9", body="Build finished")
        assert events(osc(b"9;4;1;50")) == []          # ConEmu progress
        assert events(osc(b"9;12")) == []
        assert events(osc(b"9;")) == []

    def test_osc777(self):
        assert one(osc(b"777;notify;Title;Body")) == Attention("osc777", "Title", "Body")
        assert one(osc(b"777;notify;Only")) == Attention("osc777", "Only", "")
        assert events(osc(b"777;preexec")) == []

    def test_osc99(self):
        assert one(osc(b"99;;Hello")) == Attention("osc99", title="Hello")
        assert one(osc(b"99;i=1:p=body;World")) == Attention("osc99", body="World")
        enc = base64.b64encode(b"Encoded").decode().encode()
        assert one(osc(b"99;e=1;" + enc)) == Attention("osc99", title="Encoded")
        assert events(osc(b"99;p=icon;abc")) == []
        assert events(osc(b"99;e=1;***")) == []

    def test_attention_text_is_inert_and_clipped(self):
        ev = one(osc(b"9;a\x01b\x7fc" + b"z" * 1000))
        assert ev.body.startswith("abc") and len(ev.body) == ds.MAX_ATTENTION_TEXT

    def test_bel_only_in_ground_state(self):
        assert events(b"hi" + BEL) == [Attention("bel")]
        assert events(s7501("state=idle", BEL)) == [Report("idle")]      # terminator
        assert events(b"\x1bPq#0;1" + BEL + b"x" + ST) == []           # inside DCS
        assert events(b"\x1b_apc" + BEL + ST) == []                     # inside APC
        assert events(b"\x1b[31" + BEL) == []                           # inside a CSI: not counted

    def test_prompt_mark_and_ris(self):
        assert events(osc(b"133;A")) == [PromptMark()]
        assert events(osc(b"133;B")) == []
        assert events(b"\x1bc") == [Reset()]


class TestScanner:
    def test_other_oscs_and_csi_ignored(self):
        data = b"\x1b[1;31mred\x1b[0m" + osc(b"0;window title") + osc(b"8;;http://x") + b"\x1b[?1049h"
        assert events(data) == []

    def test_esc_aborts_osc_and_starts_new_sequence(self):
        data = b"\x1b]7501;state=working\x1b]7501;state=done" + ST
        assert events(data) == [Report("done")]
        assert events(b"\x1b]7501;state=working\x1bc") == [Reset()]

    def test_can_sub_abort(self):
        assert events(b"\x1b]7501;state=done\x18" + ST) == []
        assert events(b"\x1b]7501;state=done\x1a" + BEL) == [Attention("bel")]

    def test_utf8_c1_bytes_are_text(self):
        # U+00DB encodes as C3 9B; 0x9B must not start a CSI
        assert events("Û".encode() + s7501("state=done")) == [Report("done")]

    def test_reset_forgets_half_sequence(self):
        p = StatusParser()
        assert p.feed(b"\x1b]7501;state=wor") == []
        p.reset()
        assert p.feed(b"king" + ST) == []
        assert p.feed(s7501("state=idle")) == [Report("idle")]


# --- the model ---------------------------------------------------------------

class TestModel:
    def test_precedence_and_kind(self):
        m = StatusModel()
        assert m.state == "idle"
        m.apply(Report("done"))
        assert m.state == "done"
        m.apply(Report("working", id="sub"))
        assert m.state == "working"
        m.apply(Report("error", id="other"))
        assert m.state == "error"
        m.apply(Report("blocked", id="sub", kind="question"))
        assert m.state == "blocked" and m.kind == "question"

    def test_clear_removes_subtree(self):
        m = StatusModel()
        for rid in ("a", "a/b", "a/b/c", "ab", "z"):
            m.apply(Report("working", id=rid))
        m.apply(Report("clear", id="a"))
        assert sorted(m.records) == ["ab", "z"]
        m.apply(Report("clear"))
        assert m.records == {}

    def test_prompt_mark_and_exit_drop_transient_only(self):
        m = StatusModel()
        m.apply(Report("working"))
        m.apply(Report("blocked", id="x"))
        m.apply(Report("done", id="y"))
        m.apply(Report("error", id="z"))
        m.apply(PromptMark())
        assert sorted(m.records) == ["y", "z"]
        m.apply(Report("working", id="w"))
        m.exited(3)
        assert m.state == "exited" and m.exit_status == 3
        assert sorted(m.records) == ["y", "z"]

    def test_turns_count_root_leaving_working(self):
        m = StatusModel()
        for st in ("working", "done", "working", "blocked", "working", "working"):
            m.apply(Report(st))
        assert m.turns == 2
        m.apply(PromptMark())
        assert m.turns == 3

    def test_lru_cap(self):
        m = StatusModel()
        for i in range(ds.MAX_RECORDS + 10):
            m.apply(Report("done", id=f"r{i}"))
        assert len(m.records) == ds.MAX_RECORDS
        assert "r0" not in m.records and f"r{ds.MAX_RECORDS + 9}" in m.records

    def test_ris_and_app_inheritance(self):
        m = StatusModel()
        m.apply(Report("working", app="pi"))
        m.apply(Report("working", id="t/u"))
        assert m.app_of("t/u") == "pi"
        m.apply(Report("working", id="t", app="sub"))
        assert m.app_of("t/u") == "sub"
        m.apply(Reset())
        assert m.records == {} and m.state == "idle"

    def test_attention_counted_and_summary_has_no_text(self):
        m = StatusModel()
        m.apply(Attention("osc9", body="secret-ish text"))
        m.apply(Report("blocked", kind="auth", msg="paste your key"))
        s = m.summary()
        assert s["attention"] == 1 and s["state"] == "blocked" and s["kind"] == "auth"
        assert "secret" not in repr(s) and "paste" not in repr(s)


# --- fuzz: split-sequence safety ---------------------------------------------

FRAGMENTS = [
    s7501("state=working:progress=10"),
    s7501("state=blocked:kind=question:msg=" + b64("Allow?")),
    s7501("state=done", BEL),
    s7501("?"),
    s7501("state=bogus"),
    osc(b"9;notify me"),
    osc(b"9;4;1;20"),
    osc(b"777;notify;T;B"),
    osc(b"99;;kitty"),
    osc(b"133;A"),
    osc(b"0;title"),
    b"\x1bc",
    b"\x1b[38;5;200mcolour\x1b[0m",
    b"\x1bPdcs" + BEL + ST,
    b"plain text \xc3\x9b\xe2\x9c\x93 ",
    BEL,
    b"\r\n",
    b"\x1b]7501;state=wor\x1b]7501;state=idle" + ST,
    b"\x18\x1a",
]


def _stream(rng: random.Random, n: int) -> bytes:
    parts = []
    for _ in range(n):
        if rng.random() < 0.15:
            parts.append(bytes(rng.randrange(256) for _ in range(rng.randrange(1, 12))))
        else:
            parts.append(rng.choice(FRAGMENTS))
    return b"".join(parts)


def _chunked(data: bytes, rng: random.Random) -> list:
    p = StatusParser()
    out, i = [], 0
    while i < len(data):
        step = rng.choice((1, 1, 2, 3, 5, 8, 64, 4096))
        out += p.feed(data[i:i + step])
        i += step
    return out


@pytest.mark.parametrize("seed", range(40))
def test_fuzz_any_chunking_equals_whole(seed):
    rng = random.Random(seed)
    data = _stream(rng, 60)
    whole = StatusParser().feed(data)
    for _ in range(5):
        assert _chunked(data, rng) == whole


def test_every_split_point_of_every_fragment():
    data = b"".join(FRAGMENTS)
    whole = StatusParser().feed(data)
    for cut in range(len(data) + 1):
        p = StatusParser()
        assert p.feed(data[:cut]) + p.feed(data[cut:]) == whole, cut


@pytest.mark.parametrize("seed", range(10))
def test_fuzz_random_bytes_never_raise(seed):
    rng = random.Random(1000 + seed)
    p = StatusParser()
    m = StatusModel()
    for _ in range(200):
        for ev in p.feed(bytes(rng.randrange(256) for _ in range(rng.randrange(1, 300)))):
            m.apply(ev)
    assert m.state in ds.TERMINAL_STATES
    assert len(m.records) <= ds.MAX_RECORDS


def test_parser_never_produces_bytes_for_the_pty():
    # The parser is pure: its only output is events. Replies are the den's
    # job (agents/den.py), and only PROBE_REPLY exists.
    evs = StatusParser().feed(b"".join(FRAGMENTS) * 3)
    assert all(not isinstance(e, (bytes, bytearray)) for e in evs)
    assert sum(isinstance(e, Probe) for e in evs) == 3
