#!/usr/bin/env python3
"""beast-chat Continue (POST /api/chat/sessions/{id}/continue), beast-den M0.

The eight acceptance tests of the beast-den plan (docs/BEAST_DEN.md §10,
Continue with a summary), plus the unit checks they lean on. Continue is
mounted only with BEAST_DEN=true; the off state is tested too:

  1. done session -> dry run -> start with the matching confirm_sha256: 201,
     a NEW id, and the chain linkage in its meta AFTER the runner registered
     itself (the fake runner follows the real sessions.register pattern);
  2. running -> 409, job -> 409, no key / a key without `chat` -> 404, and
     the eval lock -> 409;
  3. a zig follow-up: one --context-file holding the pinned pack AND the
     digest, with the same pack label a fresh "+" start gets;
  4. a three-turn chain: turn 3's context holds turn 1's task and summary;
  5. a 5 MB source transcript: digest under 64 KiB, cut on a UTF-8 boundary;
  6. a transcript outside the ledger/log roots is refused with no read;
  7. the audit row is route "POST /continue" and carries no message text;
  8. the dry run's digest is the start's digest (content-addressed).

No model is called and no real runner starts: agent spawns run a fake runner
that registers itself in a temp ledger and writes a tiny transcript.

Run: python3 -m pytest tests/test_chat_continue.py -q
"""
import hashlib
import json
import os
import re
import shlex
import stat
import sys
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS = os.path.join(REPO, "agents")
TESTS = os.path.dirname(os.path.abspath(__file__))
for _p in (AGENTS, TESTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import chat_continue  # noqa: E402
import chat_server  # noqa: E402
import sessions  # noqa: E402
from test_chat_server import Rig, wait_state  # noqa: E402

#: A fake agents/runner.py. It registers ITSELF (the runner owns its record,
#: cursor included), writes a start and a done event to its --log-file, dumps
#: its argv where the test can read it, and finalizes `done` — the same order
#: the real runner uses with --session-id.
FAKE_RUNNER = """import json, os, sys
sys.path.insert(0, {agents!r})
import sessions
argv = sys.argv[1:]
sid = argv[argv.index("--session-id") + 1]
log = argv[argv.index("--log-file") + 1]
task = argv[argv.index("--") + 1]
with open(os.path.join(os.environ["FAKE_RUNNER_DIR"], sid + ".json"), "w") as f:
    f.write(json.dumps(argv))
sessions.register(sid, kind="agent", title=task[:200], pid=os.getpid(),
                  workdir=os.getcwd(), model="qwen", transcript=log,
                  meta={{"cursor": 4242}})
with open(log, "a") as f:
    f.write(json.dumps({{"type": "start", "task": task}}) + "\\n")
    f.write(json.dumps({{"type": "assistant", "content": "working on " + task}}) + "\\n")
    f.write(json.dumps({{"type": "done", "summary": "summary of " + task}}) + "\\n")
sessions.finalize(sid, "done", summary="summary of " + task)
"""


def den_on(monkeypatch, tmp_path):
    """Continue is mounted only with BEAST_DEN=true. The den itself stays
    inert here: its dir is in tmp and its tmux does not exist, so no tmux
    server is ever started by these tests."""
    monkeypatch.setenv("OPENBEAST_BEAST_DEN", "true")
    monkeypatch.setenv("OPENBEAST_DEN_DIR", str(tmp_path / "den"))
    monkeypatch.setenv("OPENBEAST_DEN_TMUX", str(tmp_path / "no-tmux"))


@pytest.fixture()
def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_server, "_SCOPE_PREFIX", [])
    for k in chat_continue.EVAL_MARKERS:
        monkeypatch.delenv(k, raising=False)
    # No language pack unless a test asks for one (test 3 does).
    monkeypatch.setenv("OPENBEAST_LANG_PACK_CONTEXT", "off")
    monkeypatch.delenv("OPENBEAST_BASH_WRAPPER", raising=False)
    den_on(monkeypatch, tmp_path)
    r = Rig(tmp_path, monkeypatch)
    fake = tmp_path / "fake_runner.py"
    fake.write_text(FAKE_RUNNER.format(agents=AGENTS))
    argv_dir = tmp_path / "argv"
    argv_dir.mkdir()
    monkeypatch.setenv("FAKE_RUNNER_DIR", str(argv_dir))
    monkeypatch.setattr(chat_server, "RUNNER_PATH", str(fake))
    r.argv_dir = argv_dir
    return r


def agent_lines(task, summary, extra=()):
    return ([{"type": "start", "task": task, "model": "qwen"},
             {"type": "iteration", "number": 1}]
            + list(extra)
            + [{"type": "tool_call", "name": "edit_file",
                "args": {"path": "src/app.py", "old_string": "a",
                         "new_string": "b"}, "result": "edited"},
               {"type": "done", "summary": summary, "iterations": 1}])


def done_session(rig, task="tidy the parser", summary="parser tidied",
                 meta=None, **kw):
    sid = rig.session(kind="agent", state="running",
                      lines=kw.pop("lines", None) or agent_lines(task, summary),
                      **kw)
    if meta:
        sessions.touch(sid, meta=meta)
    sessions.finalize(sid, "done", summary=summary)
    return sid


def cont(rig, sid, headers=None, **body):
    return rig.client.post(f"/api/chat/sessions/{sid}/continue",
                           headers=rig.local if headers is None else headers,
                           json=body)


def runner_argv(rig, sid):
    p = rig.argv_dir / f"{sid}.json"
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not p.exists():
        time.sleep(0.05)
    return json.loads(p.read_text())


def context_of(argv):
    if "--context-file" in argv:
        with open(argv[argv.index("--context-file") + 1], encoding="utf-8") as f:
            return f.read()
    return argv[argv.index("--context") + 1]


def wait_meta(sid, key, timeout=10.0):
    deadline = time.monotonic() + timeout
    rec = None
    while time.monotonic() < deadline:
        rec = sessions.get(sid) or {}
        if key in (rec.get("meta") or {}):
            return rec
        time.sleep(0.05)
    return rec


# ---------------------------------------------------------------------------
# 1. dry run, confirm, start: a new id with the linkage merged in
# ---------------------------------------------------------------------------

def test_1_continue_a_done_session_starts_a_new_linked_agent(rig, tmp_path):
    src = done_session(rig)
    dry = cont(rig, src, message="now add a test for it", dry_run=True)
    assert dry.status_code == 200, dry.text
    d = dry.json()
    assert d["dry_run"] is True and d["kind"] == "agent"
    assert d["continued_from"] == src and d["chain_turn"] == 2
    assert d["chain_root"] == src
    assert d["argv"][-2:] == ["--", "now add a test for it"]
    assert "--steer" in d["argv"] and "--context" not in d["argv"]
    # U004-6: the digest (earlier transcripts) reaches the runner through a
    # 0600 content-addressed file, never argv (/proc/<pid>/cmdline).
    path = d["argv"][d["argv"].index("--context-file") + 1]
    assert re.fullmatch(r"continue-[0-9a-f]{24}\.txt", os.path.basename(path))
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    with open(path, "rb") as f:
        assert hashlib.sha256(f.read()).hexdigest() == d["digest_sha256"]
    assert 0 < d["digest_bytes"] <= chat_continue.DIGEST_MAX_BYTES
    # the default workdir is the source session's
    assert d["workdir"] == str(tmp_path)
    assert not list(rig.argv_dir.iterdir()), "a dry run spawned something"

    r = cont(rig, src, message="now add a test for it",
             confirm_sha256=d["plan_sha256"])
    assert r.status_code == 201, r.text
    new = r.json()["session"]["id"]
    assert new != src
    rec = wait_state(new, "done")
    assert rec, sessions.get(new)
    rec = wait_meta(new, "continued_from")
    meta = rec["meta"]
    # The runner registered itself (its cursor survived), and our linkage
    # was MERGED over it afterwards, not wiped by its register().
    assert meta["cursor"] == 4242
    assert meta["continued_from"] == src
    assert meta["chain_turn"] == 2 and meta["chain_root"] == src
    assert meta["started_by"] == "local"
    # The source is untouched: Continue never writes to it.
    assert "continued_from" not in (sessions.get(src).get("meta") or {})

    # A changed plan between review and start is refused, as for "+".
    r = cont(rig, src, message="something else entirely",
             confirm_sha256=d["plan_sha256"])
    assert r.status_code == 409 and "review again" in r.json()["detail"]


# ---------------------------------------------------------------------------
# 2. refusals: running, job, credentials, eval lock
# ---------------------------------------------------------------------------

def test_2_refusals(rig, monkeypatch):
    running = rig.session(kind="agent", state="running")
    r = cont(rig, running, message="more")
    assert r.status_code == 409 and "use Send" in r.json()["detail"]

    job = rig.session(kind="job", state="done")
    r = cont(rig, job, message="more")
    assert r.status_code == 409 and "only an agent session" in r.json()["detail"]

    src = done_session(rig)
    # a tailnet login can read, but not write: no key -> 404
    assert cont(rig, src, headers={}, message="more").status_code == 404
    # a key without the chat scope -> 404, the same answer
    hdr = rig.enroll("phone", "k-no-chat-0123456789", scopes=[])
    assert cont(rig, src, headers=hdr, message="more").status_code == 404
    # an unknown session -> 404
    assert cont(rig, "20990101-000000-deadbeef", message="more").status_code == 404
    # an empty message -> 400
    assert cont(rig, src, message="   ").status_code == 400
    # a chat-scoped key may continue
    ok = rig.enroll("laptop", "k-chat-0123456789abc", scopes=["chat"])
    assert cont(rig, src, headers=ok, message="more",
                dry_run=True).status_code == 200

    # the eval lock: either marker in the server env refuses, key or not
    for marker in chat_continue.EVAL_MARKERS:
        monkeypatch.setenv(marker, "1")
        r = cont(rig, src, message="more", dry_run=True)
        assert r.status_code == 409 and marker in r.json()["detail"]
        monkeypatch.delenv(marker)
    # Review 2026-12-15: an eval arm's eval-arm.lock on this host refuses
    # it too (D8), not only the environment markers.
    lock = rig.run / "eval-arm.lock"
    monkeypatch.setenv("OPENBEAST_EVAL_LOCK", str(lock))
    lock.write_text(json.dumps({"v": 1, "holders": [
        {"pid": os.getpid(), "tool": "campaign", "detail": "arm T2"}]}))
    r = cont(rig, src, message="more", dry_run=True)
    assert r.status_code == 409 and "eval-arm.lock" in r.json()["detail"]
    lock.write_text(json.dumps({"v": 1, "holders": [{"pid": 0, "tool": "x"}]}))
    assert cont(rig, src, message="more", dry_run=True).status_code == 200, "stale"
    lock.unlink()
    assert not list(rig.argv_dir.iterdir()), "a refusal spawned something"


# ---------------------------------------------------------------------------
# 3. the zig pack is folded with the digest into one --context-file
# ---------------------------------------------------------------------------

def test_3_a_zig_follow_up_keeps_the_pack(rig, tmp_path, monkeypatch):
    from lang import pack_context as PC
    pack = os.path.join(AGENTS, "packs", "zig-0.16.md")
    pack_bytes = open(pack, "rb").read()
    pack_sha = hashlib.sha256(pack_bytes).hexdigest()
    # The same hermetic pin tests/test_pack_context.py uses.
    monkeypatch.setenv("OPENBEAST_LANG_PACK_CONTEXT", "auto")
    monkeypatch.setenv("OPENBEAST_LANG_PACKS", "auto")
    monkeypatch.setenv("OPENBEAST_PACK_CONTEXT_DIR", str(tmp_path / "pack-ctx"))
    monkeypatch.setattr(PC, "_installed_zig", lambda ttl=60.0: "0.16.0")
    monkeypatch.setattr(PC, "MEASURED_SHA256", {"zig": pack_sha})
    PC._LOGGED.clear()

    wd = tmp_path / "proj"
    wd.mkdir()
    (wd / "build.zig").write_text("")
    src = done_session(rig, task="make the tests pass",
                       summary="tests pass now")
    sessions.touch(src, workdir=str(wd))

    fresh = rig.client.post("/api/chat/sessions", headers=rig.local, json={
        "kind": "agent", "task": "make the tests pass", "workdir": str(wd),
        "dry_run": True}).json()
    assert fresh["pack"], "the fixture did not produce a pack"

    d = cont(rig, src, message="also handle the empty input",
             dry_run=True).json()
    assert d["pack"] == fresh["pack"] == f"zig@{pack_sha[:8]}"
    argv = d["argv"]
    assert "--context" not in argv, "the digest must not ride beside the file"
    path = argv[argv.index("--context-file") + 1]
    body = open(path, encoding="utf-8").read()
    assert pack_bytes.decode("utf-8").rstrip("\n") in body
    assert f"follow-up to session {src}" in body
    assert "make the tests pass" in body and "tests pass now" in body

    r = cont(rig, src, message="also handle the empty input",
             confirm_sha256=d["plan_sha256"])
    assert r.status_code == 201, r.text
    new = r.json()["session"]["id"]
    assert context_of(runner_argv(rig, new)) == body
    rec = wait_meta(new, "pack")
    assert rec["meta"]["pack"] == fresh["pack"]


# ---------------------------------------------------------------------------
# 4. a three-turn chain
# ---------------------------------------------------------------------------

def test_4_turn_three_sees_turn_one(rig):
    t1 = done_session(rig, task="TURN-ONE-TASK write the parser",
                      summary="TURN-ONE-SUMMARY parser written")
    r = cont(rig, t1, message="TURN-TWO-TASK add error messages")
    assert r.status_code == 201, r.text
    t2 = r.json()["session"]["id"]
    assert wait_state(t2, "done")
    assert wait_meta(t2, "continued_from")["meta"]["chain_turn"] == 2

    d = cont(rig, t2, message="TURN-THREE add docs", dry_run=True).json()
    assert d["chain_turn"] == 3 and d["chain_root"] == t1
    assert d["continued_from"] == t2 and d["digest_sessions"] == 2
    ctx = context_of(d["argv"])
    assert f"follow-up to session {t2} (chain of 2)" in ctx
    assert "TURN-ONE-TASK" in ctx and "TURN-ONE-SUMMARY" in ctx
    assert "TURN-TWO-TASK" in ctx and "summary of TURN-TWO-TASK" in ctx
    # newest first
    assert ctx.index(f"Session {t2}") < ctx.index(f"Session {t1}")
    # the files a session touched are listed
    assert "src/app.py (edited)" in ctx

    r = cont(rig, t2, message="TURN-THREE add docs",
             confirm_sha256=d["plan_sha256"])
    assert r.status_code == 201, r.text
    t3 = r.json()["session"]["id"]
    meta = wait_meta(t3, "chain_root")["meta"]
    assert meta["chain_root"] == t1 and meta["chain_turn"] == 3


def test_walk_chain_stops_at_cycles_missing_records_and_the_hop_cap():
    recs = {f"s{i}": {"id": f"s{i}", "kind": "agent",
                      "meta": {"continued_from": f"s{i - 1}"} if i else {}}
            for i in range(12)}
    chain, left = chat_continue.walk_chain(recs["s11"], recs.get)
    assert [c["id"] for c in chain] == [f"s{i}" for i in range(11, 3, -1)]
    assert len(chain) == chat_continue.MAX_HOPS and left is True
    chain, left = chat_continue.walk_chain(recs["s2"], recs.get)
    assert [c["id"] for c in chain] == ["s2", "s1", "s0"] and left is False
    recs["s0"]["meta"] = {"continued_from": "s2"}           # a cycle
    chain, _ = chat_continue.walk_chain(recs["s2"], recs.get)
    assert [c["id"] for c in chain] == ["s2", "s1", "s0"]
    gone = {"id": "x", "kind": "agent", "meta": {"continued_from": "pruned"}}
    chain, left = chat_continue.walk_chain(gone, lambda _id: None)
    assert [c["id"] for c in chain] == ["x"] and left is True


# ---------------------------------------------------------------------------
# 5. a 5 MB transcript: bounded digest, UTF-8 safe
# ---------------------------------------------------------------------------

def test_5_a_huge_transcript_gives_a_bounded_utf8_digest(rig):
    big = "é漢🙂" * 400                                  # multibyte on purpose
    steps = []
    while sum(len(json.dumps(s)) for s in steps) < 5 * 1024 * 1024:
        steps.append({"type": "assistant", "content": big})
        steps.append({"type": "tool_call", "name": "read_file",
                      "args": {"path": f"f{len(steps)}.txt"}, "result": big})
    src = done_session(rig, lines=agent_lines("BIG-TASK " + big, "BIG-DONE",
                                              steps))
    assert os.path.getsize(sessions.get(src)["transcript"]) > 5 * 1024 * 1024
    d = cont(rig, src, message="carry on", dry_run=True).json()
    ctx = context_of(d["argv"])
    raw = ctx.encode("utf-8")
    assert len(raw) == d["digest_bytes"] <= chat_continue.DIGEST_MAX_BYTES
    assert raw.decode("utf-8") == ctx                   # round-trips cleanly
    assert "BIG-TASK" in ctx and "BIG-DONE" in ctx
    assert "�" not in ctx, "a character was cut in half"


def test_5b_a_long_chain_is_bound_by_the_cap(rig):
    """Test 5's one session cannot reach the cap (per-step clips keep it
    near 12 KiB). Eight hops of multibyte steps can: the cap must be what
    stops the digest, and the cut must stay on a character boundary."""
    big = "é漢🙂" * 400
    steps = []
    for n in range(12):
        steps.append({"type": "assistant", "content": f"STEP{n} " + big})
    prev = None
    for i in range(8):
        meta = {"continued_from": prev, "chain_turn": i + 1} if prev else None
        prev = done_session(rig, task=f"HOP{i} " + big, summary=f"DONE{i} " + big,
                            lines=agent_lines(f"HOP{i} " + big,
                                              f"DONE{i} " + big, steps),
                            meta=meta)
    d = cont(rig, prev, message="carry on", dry_run=True).json()
    assert d["digest_sessions"] == 8
    assert d["digest_truncated"] is True
    cap = chat_continue.DIGEST_MAX_BYTES
    assert cap - 4096 < d["digest_bytes"] <= cap, "the cap did not bind it"
    ctx = context_of(d["argv"])
    assert len(ctx.encode("utf-8")) == d["digest_bytes"]
    assert ctx.encode("utf-8").decode("utf-8") == ctx


def test_build_digest_belt_clip_holds_the_cap(tmp_path):
    """Cores alone over the cap: the final utf8_clip is what holds it."""
    big = "é漢🙂" * 600
    chain = []
    for i in range(3):
        t = tmp_path / f"s{i}.jsonl"
        t.write_text("\n".join(json.dumps(e) for e in agent_lines(
            f"T{i} " + big, f"S{i} " + big)) + "\n", encoding="utf-8")
        chain.append({"id": f"s{i}", "kind": "agent", "state": "done",
                      "transcript": str(t), "summary": f"S{i} " + big})
    text, info = chat_continue.build_digest(chain, (str(tmp_path),), cap=4096)
    raw = text.encode("utf-8")
    assert info["truncated"] is True and len(raw) == info["bytes"] <= 4096
    assert info["bytes"] > 4096 - 8                     # clipped AT the cap
    assert raw.decode("utf-8") == text


def _line(ev):
    return (json.dumps(ev) + "\n").encode("utf-8")


def _padded(ev_head, size):
    """One assistant line of exactly `size` bytes (newline included)."""
    base = _line({"type": "assistant", "content": ev_head})
    return _line({"type": "assistant",
                  "content": ev_head + "p" * (size - len(base))})


def test_tail_mode_labels_the_file_list_and_reads_a_whole_first_line(tmp_path,
                                                                    monkeypatch):
    """U003-15: in a long transcript only the tail's tool calls are read,
    and a task with no parsed `start` comes from the record title — the
    digest now says both. A tail that begins on a line boundary keeps that
    first whole line (it used to be skipped as if partial)."""
    monkeypatch.setattr(chat_continue, "HEAD_BYTES", 256)
    monkeypatch.setattr(chat_continue, "TAIL_BYTES", 1024)
    # The start line is longer than HEAD_BYTES, so it never parses.
    head = _line({"type": "start", "task": "T" * 400})
    head += _padded("head", 300)
    first = _line({"type": "tool_call", "name": "edit_file",
                   "args": {"path": "first-line.py"}, "result": "ok"})
    tail = first + _padded("tail", 1024 - len(first))
    assert len(tail) == 1024
    t = tmp_path / "long.jsonl"
    t.write_bytes(head + tail)
    scan = chat_continue.scan_transcript(str(t), (str(tmp_path),))
    assert scan["skipped_bytes"] == len(head) - 256
    assert "first-line.py" in scan["files"], "the whole first tail line was skipped"
    rec = {"id": "s1", "kind": "agent", "state": "done", "transcript": str(t),
           "title": "the title task"}
    text, _ = chat_continue.build_digest([rec], (str(tmp_path),))
    assert "Task: the title task (task taken from the session title)" in text
    assert "Files touched in the last steps read (newest first): first-line.py" in text


def test_a_clipped_file_list_says_how_many_are_not_listed(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_continue, "FILES_MAX", 2)
    t = tmp_path / "s.jsonl"
    evs = [{"type": "start", "task": "touch three files"}] + [
        {"type": "tool_call", "name": "read_file", "args": {"path": f"f{i}.py"},
         "result": "x"} for i in range(3)]
    t.write_text("".join(json.dumps(e) + "\n" for e in evs))
    rec = {"id": "s1", "kind": "agent", "state": "done", "transcript": str(t)}
    text, _ = chat_continue.build_digest([rec], (str(tmp_path),))
    assert ("Files touched (the newest 2; 1 older not listed) (newest first): "
            "f2.py (read), f1.py (read)") in text
    assert "Task: touch three files\n" in text          # from the start event


def test_utf8_clip_never_splits_a_character():
    s = "a" + "🙂" * 10                                 # 1 + 40 bytes
    for n in range(0, 45):
        out = chat_continue.utf8_clip(s, n, marker="")
        assert len(out.encode("utf-8")) <= n
        assert s.startswith(out)
    assert chat_continue.utf8_clip("short", 100) == "short"
    clipped = chat_continue.utf8_clip("x" * 100, 20)
    assert clipped.endswith("[…]") and len(clipped.encode("utf-8")) <= 20


def test_a_tiny_cap_still_keeps_every_sessions_core(rig):
    """The newest steps fill the budget last: every session's task and
    outcome survive even when the steps do not fit."""
    recs = []
    prev = None
    for i in range(3):
        meta = {"continued_from": prev, "chain_turn": i + 1} if prev else None
        sid = done_session(rig, task=f"TASK-{i}", summary=f"SUM-{i}", meta=meta,
                           lines=agent_lines(f"TASK-{i}", f"SUM-{i}", [
                               {"type": "assistant", "content": "z" * 3000}]))
        recs.append(sid)
        prev = sid
    chain, _ = chat_continue.walk_chain(sessions.get(prev), sessions.get)
    roots = (sessions.SESSIONS_DIR,)
    text, info = chat_continue.build_digest(chain, roots, cap=4096)
    assert len(text.encode("utf-8")) <= 4096 and info["truncated"]
    for i in range(3):
        assert f"TASK-{i}" in text and f"SUM-{i}" in text


# ---------------------------------------------------------------------------
# 6. a transcript outside the roots is refused before any read
# ---------------------------------------------------------------------------

def test_6_a_transcript_outside_the_roots_is_never_read(rig, tmp_path,
                                                        monkeypatch):
    outside = tmp_path / "elsewhere" / "secret.jsonl"
    outside.parent.mkdir()
    outside.write_text(json.dumps({"type": "start", "task": "SECRET"}) + "\n")
    src = done_session(rig)
    sessions.touch(src, transcript=str(outside))
    opened = []
    real_open = chat_continue._open_regular
    monkeypatch.setattr(chat_continue, "_open_regular",
                        lambda p: opened.append(p) or real_open(p))
    r = cont(rig, src, message="more", dry_run=True)
    assert r.status_code == 409 and "outside" in r.json()["detail"]
    assert opened == [], "the transcript was opened before the refusal"

    # A symlink INSIDE the ledger that points outside is refused the same way.
    link = rig.sdir / "transcripts" / "link.jsonl"
    os.symlink(outside, link)
    sessions.touch(src, transcript=str(link))
    assert cont(rig, src, message="more", dry_run=True).status_code == 409
    assert opened == []

    # An ANCESTOR outside the roots is not refused, just not read.
    sessions.touch(src, transcript=str(outside))
    child = done_session(rig, meta={"continued_from": src, "chain_turn": 2})
    d = cont(rig, child, message="more", dry_run=True).json()
    assert "SECRET" not in context_of(d["argv"])
    assert "Transcript not read" in context_of(d["argv"])
    assert all(not str(p).startswith(str(tmp_path / "elsewhere"))
               for p in opened)


# ---------------------------------------------------------------------------
# 7. audit: route POST /continue, hashes only
# ---------------------------------------------------------------------------

def test_7_the_audit_row_carries_no_message_text(rig):
    src = done_session(rig, task="AUDIT-TASK-TEXT", summary="AUDIT-SUMMARY")
    msg = "PRIVATE-FOLLOW-UP-0451 please refactor"
    d = cont(rig, src, message=msg, dry_run=True).json()
    r = cont(rig, src, message=msg, confirm_sha256=d["plan_sha256"])
    assert r.status_code == 201, r.text
    new = r.json()["session"]["id"]
    rows = [a for a in rig.audit_rows() if a["route"] == "POST /continue"]
    assert len(rows) == 2 and all(a["session"] == src for a in rows)
    assert rows[0]["dry_run"] is True and rows[1]["outcome"] == "ok"
    start = rows[1]
    assert start["message_sha256"] == hashlib.sha256(msg.encode()).hexdigest()
    assert start["message_len"] == len(msg)
    assert start["continued_from"] == src and start["chain_turn"] == 2
    assert start["new_session"] == new
    raw = rig.audit_raw()
    assert "PRIVATE-FOLLOW-UP-0451" not in raw
    assert "AUDIT-TASK-TEXT" not in raw and "AUDIT-SUMMARY" not in raw
    # The recorded command is the argv with placeholders for the message and
    # the digest (its hash proves which; the text never lands here).
    argv = [sys.executable, chat_server.RUNNER_PATH] + runner_argv(rig, new)
    shown = " ".join(
        f"<digest sha256={hashlib.sha256(a.encode()).hexdigest()[:12]}>"
        if i and argv[i - 1] == "--context" else
        f"<message sha256={hashlib.sha256(a.encode()).hexdigest()[:12]}>"
        if i == len(argv) - 1 else shlex.quote(a)
        for i, a in enumerate(argv))
    assert start["command_sha256"] == hashlib.sha256(shown.encode()).hexdigest()
    rec = wait_meta(new, "command")
    assert rec["meta"]["command"] == shown[:500]
    assert "PRIVATE-FOLLOW-UP-0451" not in rec["meta"]["command"]


# ---------------------------------------------------------------------------
# 8. the dry run's digest is the start's digest
# ---------------------------------------------------------------------------

def test_8_dry_run_digest_equals_the_start_digest(rig):
    src = done_session(rig)
    d1 = cont(rig, src, message="again", dry_run=True).json()
    d2 = cont(rig, src, message="again", dry_run=True).json()
    assert d1["digest_sha256"] == d2["digest_sha256"]
    assert d1["plan_sha256"] == d2["plan_sha256"]
    r = cont(rig, src, message="again", confirm_sha256=d1["plan_sha256"])
    assert r.status_code == 201, r.text
    new = r.json()["session"]["id"]
    ctx = context_of(runner_argv(rig, new))
    assert hashlib.sha256(ctx.encode("utf-8")).hexdigest() == d1["digest_sha256"]
    start = [a for a in rig.audit_rows()
             if a["route"] == "POST /continue" and not a.get("dry_run")][-1]
    assert start["digest_sha256"] == d1["digest_sha256"]


# ---------------------------------------------------------------------------
# Wiring: the "+" start is unchanged by the shared spawn helper
# ---------------------------------------------------------------------------

def test_caller_meta_cannot_forge_the_chain(rig, tmp_path):
    """continued_from / chain_root / chain_turn are server provenance: a
    plain start that sends them gets none of them recorded."""
    other = done_session(rig, task="SOMEONE-ELSES-TASK")
    r = rig.client.post("/api/chat/sessions", headers=rig.local, json={
        "kind": "agent", "task": "forger", "workdir": str(tmp_path),
        "meta": {"continued_from": other, "chain_root": other,
                 "chain_turn": 50, "note": "kept"}})
    assert r.status_code == 201, r.text
    sid = r.json()["session"]["id"]
    meta = wait_meta(sid, "started_by")["meta"]
    assert meta.get("note") == "kept"
    for k in ("continued_from", "chain_root", "chain_turn"):
        assert k not in meta, k


def test_a_plain_start_carries_no_chain_meta(rig, tmp_path):
    r = rig.client.post("/api/chat/sessions", headers=rig.local, json={
        "kind": "agent", "task": "plain start", "workdir": str(tmp_path)})
    assert r.status_code == 201, r.text
    sid = r.json()["session"]["id"]
    rec = wait_meta(sid, "started_by")
    assert "continued_from" not in rec["meta"]
    argv = runner_argv(rig, sid)
    assert "--context" not in argv and argv[-2:] == ["--", "plain start"]
    row = [a for a in rig.audit_rows()
           if a["route"] == "POST /api/chat/sessions"][-1]
    # unchanged for "+": the whole argv, as before the shared spawn helper
    shown = " ".join(shlex.quote(a) for a in
                     [sys.executable, chat_server.RUNNER_PATH] + argv)
    assert row["command_sha256"] == hashlib.sha256(shown.encode()).hexdigest()
    assert row["preset"] is None and "continued_from" not in row


# ---------------------------------------------------------------------------
# Off by default: with BEAST_DEN unset, Continue does not exist
# ---------------------------------------------------------------------------

def test_den_off_continue_route_push_action_and_health_are_absent(
        tmp_path, monkeypatch):
    monkeypatch.setattr(chat_server, "_SCOPE_PREFIX", [])
    for k in ("OPENBEAST_BEAST_DEN", "BEAST_DEN"):
        monkeypatch.delenv(k, raising=False)
    r = Rig(tmp_path, monkeypatch)
    src = done_session(r)
    resp = cont(r, src, message="carry on", dry_run=True)
    assert resp.status_code == 404
    assert "continue" not in r.client.get("/api/chat/health",
                                          headers=r.local).json()
    # The env scrub is as before: *NOTIFY_TOPIC* passes with the den off.
    assert not chat_server.is_notify_env_name("MY_NOTIFY_TOPIC")
    sent = []
    n = chat_server.Notifier("https://ntfy.example/topic",
                             state_path=str(tmp_path / "ns.json"),
                             public_url="https://beast.example:8445",
                             min_interval=0.0,
                             poster=lambda body, h: sent.append(h) or True)
    assert n.notify_session({"id": src, "kind": "agent", "state": "done",
                             "title": "t"})
    assert "Actions" not in sent[-1]


def test_den_on_push_carries_the_continue_action(rig, tmp_path):
    assert rig.client.get("/api/chat/health",
                          headers=rig.local).json().get("continue") is True
    assert chat_server.is_notify_env_name("OPENBEAST_DEN_NOTIFY_TOPIC")
    sent = []
    n = chat_server.Notifier("https://ntfy.example/topic",
                             state_path=str(tmp_path / "ns.json"),
                             public_url="https://beast.example:8445",
                             min_interval=0.0,
                             poster=lambda body, h: sent.append(h) or True)
    n.continue_action = True                       # what create_app sets
    n.notify_session({"id": "agent-x", "kind": "agent", "state": "done",
                      "title": "t"})
    assert sent[-1]["Actions"].startswith("view, Continue, https://")
    assert sent[-1]["Actions"].endswith("/continue")


# ---------------------------------------------------------------------------
# The console, in a real headless Chromium (skips without one; CHROME_BIN or
# OPENBEAST_TEST_CHROME points at a binary). Stops at the confirm sheet:
# Start is the same #csGo path test_chat_console_browser.py drives, and the
# fixture's real server would spawn the real runner.
# ---------------------------------------------------------------------------

from chat_cdp import find_chrome  # noqa: E402
from test_chat_console_browser import (  # noqa: E402
    AGENT, KEY, _open, _session, _visible, make_world)


def _in_logs(w, kind, lines, state):
    """_session, with the transcript moved under the server's log dir: a
    transcript outside the ledger and log roots is refused, by design."""
    sid, path = _session(w, kind, lines, state=state)
    moved = os.path.join(str(w["srv"].logs), os.path.basename(path))
    os.replace(path, moved)
    sessions.touch(sid, transcript=moved)
    return sid, moved


@pytest.fixture(scope="module")
def den_env():
    """BEAST_DEN=true for the module's real server, with an inert den: no
    tmux, its dir in a temp dir. Passed to the server explicitly: it no
    longer inherits os.environ's OpenBeast settings (review U080-2)."""
    import shutil
    import tempfile
    tmp = tempfile.mkdtemp(prefix="cont-den-")
    try:
        yield {"OPENBEAST_BEAST_DEN": "true",
               "OPENBEAST_DEN_DIR": os.path.join(tmp, "den"),
               "OPENBEAST_DEN_TMUX": os.path.join(tmp, "no-tmux")}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture(scope="module")
def world(den_env, tmp_path_factory):
    yield from make_world(tmp_path_factory, den_env)


@pytest.mark.skipif(find_chrome() is None,
                    reason="no chromium/chrome binary on this box")
def test_console_continue_button_sheet_and_breadcrumb(world):
    b = world["b"]
    running, _ = _session(world, "agent", AGENT, state="running")
    _open(world, f"#/s/{running}", key=KEY)
    b.until("document.querySelector('#subtitle').textContent.indexOf('running') >= 0")
    assert not b.eval(_visible("#continueBtn")), "Continue on a running agent"

    done, _ = _in_logs(world, "agent", AGENT, state="done")
    _open(world, f"#/s/{done}", key=KEY)
    b.until(_visible("#continueBtn"))
    b.eval("document.querySelector('#continueBtn').click()")
    b.until(_visible("#contSheet"))
    b.eval("document.querySelector('#ctMsg').value = 'BROWSER-FOLLOW-UP'")
    b.eval("document.querySelector('#ctReview').click()")
    b.until(_visible("#confirmSheet"))
    argv = b.eval("document.querySelector('#csArgv').textContent")
    assert "<message sha256=" in argv and "BROWSER-FOLLOW-UP" not in argv
    info = b.eval("document.querySelector('#csInfo').textContent")
    assert "turn 2" in info and "digest" in info and "pack: none" in info
    b.eval("document.querySelector('#csCancel').click()")

    # A follow-up session links back to its source and its chain's start.
    child, _ = _in_logs(world, "agent", AGENT, state="done")
    sessions.touch(child, meta={"continued_from": done, "chain_root": "ROOTID",
                                "chain_turn": 3})
    _open(world, f"#/s/{child}", key=KEY)
    b.until("!!document.querySelector('#chainbar')")
    hrefs = b.eval("Array.prototype.map.call(document.querySelectorAll("
                   "'#chainbar a'), function(a){return a.getAttribute('href')})")
    assert hrefs == ["#/s/ROOTID", f"#/s/{done}"]
    assert "turn 3" in b.eval("document.querySelector('#chainbar').textContent")

    # The deep link a notification can carry opens the sheet directly.
    _open(world, f"#/s/{done}/continue", key=KEY)
    b.until(_visible("#contSheet"))
    # ...and a job is never offered Continue.
    job, _ = _session(world, "job", ["line"], state="done")
    _open(world, f"#/s/{job}/continue", key=KEY)
    b.until("document.querySelector('#subtitle').textContent.indexOf('job') >= 0")
    assert not b.eval(_visible("#contSheet"))
    assert not b.eval(_visible("#continueBtn"))
