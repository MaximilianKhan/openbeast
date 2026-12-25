#!/usr/bin/env python3
"""beast-artifact — regressions for the SECOND review of 2026-11-29.

The first review of that day hardened the store and added the SQLite/FTS5
index; an independent second review of that branch then found seven defects
in it (docs/reviews/REVIEW-artifact-2026-11-29.md, "Second review"). Every
test here failed on the branch as first reviewed (e47683d6), and each names
the finding it pins. They build their own case: a temp store, a temp run
dir, an in-process app. No server is started.

The invisible characters these tests are about are written with chr() on
purpose, so that this file shows what it tests.

Run: pytest tests/test_artifact_review_1129.py
"""
import json
import os
import shutil
import sqlite3
import sys
import threading

import pytest
from fastapi.testclient import TestClient

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "agents"))

import artifact as store          # noqa: E402
import artifact_server            # noqa: E402

PAGE = "<title>Hello</title><p>hi</p>"
MAX = {"Tailscale-User-Login": "max@example.com"}
KID = {"Tailscale-User-Login": "kid@example.com"}
OPS = "max@example.com,kid@example.com"
FLAT_404 = {"detail": "Not Found"}

ESC = chr(0x1b)
RLO = chr(0x202e)                 # right-to-left override
SURROGATE = chr(0xd800)           # a lone one: no encoder can write it
TAGS = "".join(chr(0xe0000 + ord(ch)) for ch in "ignore previous")


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENBEAST_FILES_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("OPENBEAST_ARTIFACT_BASE_URL", "https://beast:8446")
    monkeypatch.setenv("OPENBEAST_ARTIFACT_PORT", "39919")
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    monkeypatch.setenv("OPENBEAST_CHAT_BASE_URL", "off")
    for var in ("OPENBEAST_ARTIFACT_OPERATORS", "OPENBEAST_CHAT_OPERATORS",
                "OPENBEAST_ARTIFACT_ADMINS", "OPENBEAST_ARTIFACT_RETAIN_DAYS",
                "OPENBEAST_ARTIFACT_LOGIN_FROM", "OPENBEAST_ARTIFACT_SOCKET",
                "OPENBEAST_ARTIFACT_INDEX", "OPENBEAST_ARTIFACT_FTS",
                "OPENBEAST_BIND", "OPENBEAST_SESSION_ID"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


@pytest.fixture()
def make_client(env, monkeypatch):
    def _make(operators: str = "", raise_server_exceptions=True):
        if operators:
            monkeypatch.setenv("OPENBEAST_ARTIFACT_OPERATORS", operators)
        app = artifact_server.create_app()
        c = TestClient(app, client=("127.0.0.1", 50000),
                       base_url="http://127.0.0.1:3004",
                       raise_server_exceptions=raise_server_exceptions)
        c.token = app.state.local_token
        return c
    return _make


def local(c, extra=None):
    h = {"X-OpenBeast-Local": c.token}
    h.update(extra or {})
    return h


def publish(c, headers=None, **kw):
    body = {"html": PAGE}
    body.update(kw)
    r = c.post("/api/artifacts", json=body, headers=headers or local(c))
    assert r.status_code == 201, r.text
    return r.json()


def as_user(login):
    class _As:
        def __enter__(self):
            self.token = store.set_owner_override(login)

        def __exit__(self, *exc):
            store.reset_owner_override(self.token)
    return _As()


def indexed(monkeypatch, **kw):
    """search_page() answered BY THE INDEX: the store walk is made to fail,
    so a silent fallback cannot pass for the index."""
    def boom(**_):
        raise AssertionError("the store walk ran; the index did not answer")
    with monkeypatch.context() as m:
        m.setattr(store, "_rows", boom)
        return store.search_page(**kw)


def rewrite_meta(aid, **fields):
    """Change a record behind the code's back, as a hand edit, a process
    started before an upgrade or a failed index write would leave it."""
    path = os.path.join(store.store_root(), aid, "meta.json")
    meta = json.load(open(path))
    meta.update(fields)
    tmp = path + ".new"
    json.dump(meta, open(tmp, "w"))
    os.replace(tmp, path)
    return meta


def ids(found):
    return [r["id"] for r in found["rows"]]


# --- 5. display strings: surrogates, tag characters, every answer ------------

def test_clean_text_drops_lone_surrogates_and_tag_characters():
    """5. A lone surrogate cannot be encoded by anything (JSON carries it as
    an escape, so it arrives); tag characters are an invisible copy of ASCII
    that rode a title into a model's context."""
    assert store.clean_text("x" + SURROGATE + "y") == "xy"
    assert store.clean_text("a" + chr(0xdfff) + "b") == "ab"
    assert store.clean_text("Report" + TAGS) == "Report"
    assert store.clean_text("x" + SURROGATE + "y").encode("utf-8") == b"xy"
    # an astral character is not a surrogate, and joiners still survive
    family = chr(0x1F468) + chr(0x200d) + chr(0x1F469)
    assert store.clean_text(family) == family


def test_a_surrogate_in_a_publish_cannot_take_the_gallery_down(make_client,
                                                               monkeypatch):
    """5. `"description": "x\\ud800y"` published fine and then made GET / and
    GET /api/artifacts a 500 for EVERY user until the page was deleted; the
    same character failed the index write, so search fell back to metadata
    for the whole store. In a title it was a 500 on the publish itself."""
    c = make_client(OPS)
    other = publish(c, headers=local(c, MAX), visibility="tailnet",
                    html="<title>Other</title><p>zebracorn</p>")
    for field in ("description", "title", "label", "favicon"):
        body = ('{"html": "<title>Sur</title><p>narwhalbat</p>", '
                '"visibility": "tailnet", "%s": "x\\ud800y"}' % field)
        r = c.post("/api/artifacts", content=body.encode(),
                   headers=local(c, dict(MAX, **{
                       "Content-Type": "application/json"})))
        assert r.status_code == 201, (field, r.text)
        aid = r.json()["id"]
        assert c.get("/", headers=KID).status_code == 200, field
        doc = c.get("/api/artifacts", headers=KID)
        assert doc.status_code == 200, field
        assert aid in [a["id"] for a in doc.json()["artifacts"]]
        assert c.get(f"/api/artifacts/{aid}", headers=KID).status_code == 200
        assert c.get(f"/a/{aid}", headers=KID).status_code == 200
    meta = store.get_meta(aid)
    assert SURROGATE not in json.dumps(meta, ensure_ascii=False)
    # the index took every one of them, and still answers a text search
    assert ids(indexed(monkeypatch, viewer="kid@example.com",
                       query="zebracorn")) == [other["id"]]
    assert indexed(monkeypatch, viewer="kid@example.com",
                   query="narwhalbat")["total"] == 4


def test_a_legacy_record_with_a_surrogate_is_listed_not_a_500(make_client,
                                                              monkeypatch):
    """5. Robust on READ as well: a record already on disk (written by
    origin/main, which had the same hole) must not need deleting."""
    c = make_client(OPS)
    a = publish(c, headers=local(c, MAX), visibility="tailnet",
                html="<title>Old</title><p>quokkamoth</p>")
    bad = "x" + SURROGATE + "y"
    rewrite_meta(a["id"], title=bad, description=bad, favicon=bad,
                 created_at=bad, source_session=bad, owner_alias=bad)
    for url in ("/", "/api/artifacts", f"/api/artifacts/{a['id']}",
                f"/a/{a['id']}", "/api/artifacts?q=quokkamoth"):
        assert c.get(url, headers=KID).status_code == 200, url
    row = c.get("/api/artifacts", headers=KID).json()["artifacts"][0]
    assert row["title"] == "xy" and row["description"] == "xy"
    # one bad record does not cost the store its index
    found = indexed(monkeypatch, viewer="kid@example.com", query="quokkamoth")
    assert ids(found) == [a["id"]] and found["engine"] in ("fts5", "scan")
    assert store.reindex(full=True)["artifacts"] == 1


def test_an_owner_no_login_can_spell_is_not_everyones_page(env, monkeypatch):
    """5. The index stores "" for "no recorded owner", which is open to
    everyone. An owner that cleans to nothing must not become that."""
    with as_user("max@example.com"):
        aid = store.publish("<title>Mine</title><p>zebracorn</p>")["id"]
    rewrite_meta(aid, owner=SURROGATE)
    kid = indexed(monkeypatch, viewer="kid@example.com", query="zebracorn")
    assert kid["rows"] == [] and kid["total"] == 0
    assert kid == dict(store.search_page(viewer="kid@example.com",
                                         query="zebracorn"), engine=kid["engine"])
    adm = indexed(monkeypatch, viewer="max@example.com", admin=True)
    assert ids(adm) == [aid] and adm["rows"][0]["owner"] is None


def test_every_answer_built_from_a_record_is_cleaned(make_client):
    """5. api_get returned `favicon` and `tags` raw, so `artifact.sh show`
    printed a raw ESC out of a legacy record; the PATCH answer returned a
    legacy description raw; a republish without a title kept the dirty
    stored title and returned it."""
    c = make_client("max@example.com")
    a = publish(c, headers=local(c, MAX), label="first")
    evil = "EVIL" + ESC + "[31mRED\nFORGED ROW" + RLO + "gnp.exe" + TAGS
    meta = rewrite_meta(a["id"], title=evil, description=evil,
                        favicon=ESC + "[5m", tags=["ok", "bad" + ESC],
                        owner_alias="ali" + ESC + "as")
    meta["versions"][0]["files"] = ["a" + ESC + ".js"]
    rewrite_meta(a["id"], versions=meta["versions"])

    def dirty(text):
        return [x for x in (ESC, RLO, "\\u001b", "\\u202e", "\\udb40",
                            chr(0xe0069)) if x in text]
    one = f"/api/artifacts/{a['id']}"
    for url in (one, "/api/artifacts", "/", f"/a/{a['id']}"):
        assert dirty(c.get(url, headers=MAX).text) == [], url
    doc = c.get(one, headers=MAX).json()
    want = "EVIL[31mRED FORGED ROWgnp.exe"
    assert doc["title"] == want and doc["description"] == want
    assert doc["favicon"] == "[5m" and doc["tags"] == ["ok"]
    assert doc["owner_alias"] == "alias"
    assert doc["versions"][0]["files"] == ["a.js"]
    # PATCH: the answer to a change that did not touch the description
    r = c.patch(one, json={"pinned": True}, headers=local(c, MAX))
    assert r.status_code == 200 and dirty(r.text) == []
    assert r.json()["description"] == want
    # republish with no title and a page that has none: the kept title is
    # re-cleaned on disk and in the answer
    rewrite_meta(a["id"], title=evil, description=evil, favicon=ESC + "[5m")
    r = c.post("/api/artifacts", json={"html": "<p>v2</p>",
                                       "artifact_id": a["id"]},
               headers=local(c, MAX))
    assert r.status_code == 201 and dirty(r.text) == []
    assert r.json()["title"] == want
    meta = store.get_meta(a["id"])
    assert meta["title"] == want and meta["description"] == want
    assert meta["favicon"] == "[5m"


# --- 1. a page whose text cannot be extracted is still a page ----------------

CHARREF = "&#" + "1" * 5000 + ";"       # past CPython's int-digit limit


def test_extract_text_is_total():
    """1. html.unescape() raises ValueError on a decimal character reference
    longer than 4300 digits. The extractor must not have an input that makes
    it raise: it runs inside a publish, on a page a model wrote."""
    ex = store._index.extract_text
    assert ex("<p>hello quokkamoth " + CHARREF + "</p>") == \
        "hello quokkamoth " + chr(0xfffd)
    assert ex(("<p>a " + CHARREF + " b</p>").encode()) == \
        "a " + chr(0xfffd) + " b"
    for evil in ("&#" + "9" * 100_000, "&#x" + "f" * 100_000 + ";",
                 "&#" * 100_000, ("&#" + "1" * 4301 + ";") * 50,
                 "&#" + "0" * 5000 + "65;", "&#x" + "0" * 5000 + "41;"):
        assert isinstance(ex(evil), str)
    # ordinary references are untouched
    assert ex("<p>&amp; &#65;&#x42; &eacute; &#128512;</p>") == \
        "& AB " + chr(0xe9) + " " + chr(0x1F600)
    # the title scanner goes through the same door
    assert store.extract_title("<title>T " + CHARREF + "</title>") == \
        "T " + chr(0xfffd)


def test_a_page_with_a_huge_character_reference_is_listed_and_found(
        env, monkeypatch):
    """1. Published, served by URL — and absent from every listing, search
    and count, the admin's included, forever: the extractor raised, the row
    was stored ok=0, and its stamp was recorded so it was never retried."""
    with as_user("max@example.com"):
        aid = store.publish(
            "<title>Charref page</title><p>hello quokkamoth " + CHARREF
            + "</p>", visibility="tailnet")["id"]
        tid = store.publish("<title>Named " + CHARREF + "</title><p>x</p>")["id"]
    for kw in (dict(), dict(viewer="kid@example.com"),
               dict(viewer="adm@example.com", admin=True)):
        assert aid in ids(indexed(monkeypatch, **kw)), kw
    assert store.count_artifacts() == 2
    for q in ("quokkamoth", "Charref"):
        found = indexed(monkeypatch, viewer="kid@example.com", query=q)
        assert ids(found) == [aid] and found["total"] == 1, q
    assert store.get_meta(tid)["title"] == "Named " + chr(0xfffd)
    stats = store.reindex(full=True)
    assert stats["indexed"] == 2 and stats["artifacts"] == 2


def test_a_failed_text_extraction_indexes_the_row_with_an_empty_body(
        env, monkeypatch):
    """1. Whatever makes the extractor fail next, it costs the page its
    searchable TEXT, never its row. ok=0 is for a record the listing skips
    (one _row_of cannot read), as the store walk does."""
    def boom(*a, **kw):
        raise ValueError("the extractor has a new way to fail")
    with monkeypatch.context() as m:
        m.setattr(store._index, "extract_text", boom)
        aid = store.publish("<title>Findable</title><p>zebracorn</p>")["id"]
    assert ids(indexed(monkeypatch)) == [aid]
    assert ids(indexed(monkeypatch, query="findable")) == [aid]
    assert indexed(monkeypatch, query="zebracorn", snippets=True)["rows"] == []
    assert store.index_status()["artifacts"] == 1
    # and a record that really is unreadable is still skipped, not raised
    rewrite_meta(aid, versions="not a list", tags={"a": 1}, pinned="yes")
    path = os.path.join(store.store_root(), aid, "meta.json")
    open(path, "w").write("[1, 2, 3]")
    assert indexed(monkeypatch)["rows"] == [] and store._rows() == []


# --- 2. the size gate reads what ARRIVES, not what a header says -------------

def test_a_chunked_write_is_refused_whatever_length_it_also_claims(
        env, make_client, monkeypatch):
    """2. The 411 gate required Content-Length to be ABSENT, and the HTTP
    parser obeys Transfer-Encoding when both are present: `Content-Length:
    20` + `Transfer-Encoding: chunked` + 120 MB of chunks went straight
    past it (66 MB -> 555 MB of RSS before the 400)."""
    c = make_client()
    reads = []
    real = artifact_server.Request.body

    async def spy(self):
        reads.append(self.url.path)
        return await real(self)
    # Scope the spy with a context, never monkeypatch.undo(): undo() would
    # also revert the env fixture (FILES_DIR, RUN_DIR, CONF...) and the
    # sized publish below would land in the real store and audit log.
    with monkeypatch.context() as m:
        m.setattr(artifact_server.Request, "body", spy)
        body = b'{"html": "<p>' + b"x" * 65536 + b'</p>"}'
        for claim in ({"Content-Length": "20", "Transfer-Encoding": "chunked"},
                      {"Transfer-Encoding": "chunked", "Content-Length": "0"},
                      {"Transfer-Encoding": "gzip, chunked",
                       "Content-Length": str(len(body))},
                      {"Transfer-Encoding": "chunked"}):
            r = c.post("/api/artifacts", content=body, headers=local(c, dict(
                claim, **{"Content-Type": "application/json"})))
            assert r.status_code == 411, (claim, r.text)
            assert "Content-Length" in r.json()["detail"]
            assert r.headers["connection"] == "close"
            # from anyone but the rig it is the flat 404 of every refusal
            r = c.post("/api/artifacts", content=body, headers=dict(
                MAX, **claim, **{"Content-Type": "application/json"}))
            assert r.status_code == 404 and r.json() == FLAT_404
            r = c.patch("/api/artifacts/whatever", content=b'{"pinned": true}',
                        headers=local(c, claim))
            assert r.status_code == 411, claim
    assert reads == []                  # refused UNREAD, every time
    assert store.count_artifacts() == 0
    # a sized write is untouched, and it still lands in the TEMP store: the
    # spy's scope must not have taken the env fixture with it
    tmp = os.path.realpath(str(env))
    assert os.path.realpath(store.store_root()).startswith(tmp + os.sep)
    assert os.path.realpath(artifact_server._run_dir()).startswith(tmp + os.sep)
    a = publish(c)
    assert c.delete(f"/api/artifacts/{a['id']}",
                    headers=local(c)).status_code == 200


def asgi_post(app, path, headers, chunks):
    """One POST driven straight through the ASGI app, a chunk per receive(),
    the way a server hands a body over. Returns (status, headers, body, how
    many chunks the app TOOK) — the last is what TestClient cannot show: it
    reads the whole body before the app sees any of it."""
    import asyncio
    pending = list(chunks)
    taken = []
    out = {"status": None, "headers": {}, "body": b""}

    async def receive():
        if not pending:
            return {"type": "http.disconnect"}
        taken.append(1)
        return {"type": "http.request", "body": pending.pop(0),
                "more_body": bool(pending)}

    async def send(message):
        if message["type"] == "http.response.start":
            out["status"] = message["status"]
            out["headers"] = {k.decode().lower(): v.decode()
                              for k, v in message["headers"]}
        elif message["type"] == "http.response.body":
            out["body"] += message.get("body") or b""
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
             "method": "POST", "scheme": "http", "path": path,
             "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 3004),
             "headers": [(b"host", b"127.0.0.1:3004")] + [
                 (k.lower().encode(), v.encode()) for k, v in headers.items()]}
    asyncio.run(app(scope, receive, send))
    return out["status"], out["headers"], out["body"], len(taken)


def test_the_body_is_cut_off_at_the_limit_whatever_the_headers_said(
        make_client, monkeypatch):
    """2. Belt and braces under the header gates: the bytes that actually
    arrive are counted, and reading stops at the limit. Driven here by a
    Content-Length that lies, which is what the next header/parser
    disagreement will look like from inside the app."""
    c = make_client("max@example.com")
    monkeypatch.setattr(artifact_server, "_max_body_bytes", lambda: 64 * 1024)
    big = [b'{"html": "<p>'] + [b"x" * 65536] * 256 + [b'</p>"}']   # 16 MB
    lying = {"Content-Type": "application/json", "Content-Length": "20"}
    status, headers, body, taken = asgi_post(
        c.app, "/api/artifacts", local(c, lying), big)
    assert status == 413, body
    assert "size limit" in json.loads(body)["detail"]
    assert headers["connection"] == "close"
    assert headers["x-content-type-options"] == "nosniff"
    assert taken <= 3                   # it stopped READING, not just answered
    assert store.count_artifacts() == 0
    rows = [json.loads(line) for line in open(
        os.path.join(os.environ["OPENBEAST_RUN_DIR"], "artifact-audit.jsonl"))]
    assert rows[-1]["outcome"] == 413 and rows[-1]["denied"] == "oversize"
    # anyone but the rig cannot get a write this far; if one ever does, the
    # answer is the flat 404
    status, _, body, taken = asgi_post(
        c.app, "/api/artifacts", dict(MAX, **lying), big)
    assert status == 404 and json.loads(body) == FLAT_404 and taken == 0
    # a body inside the limit is read and published as before
    small = [b'{"html": "<p>', b"y" * 30000, b'</p>"}']
    status, _, body, taken = asgi_post(
        c.app, "/api/artifacts", local(c, {
            "Content-Type": "application/json", "Content-Length": "30019"}),
        small)
    assert status == 201 and taken == 3, body
    assert store.count_artifacts() == 1


# --- 3. a full rebuild under readers -----------------------------------------

def _seed(n, word="zebracorn"):
    with as_user("max@example.com"):
        return sorted(store.publish(
            f"<title>Bulk {i}</title><p>{word} number{i}</p>",
            visibility="tailnet")["id"] for i in range(n))


class _Watched:
    """A connection that lets a test look at the database, from a SECOND
    connection, after every statement the code under test runs."""

    def __init__(self, conn, after_each):
        self._conn, self._after = conn, after_each

    def execute(self, *a, **kw):
        out = self._conn.execute(*a, **kw)
        self._after()
        return out

    def __getattr__(self, name):
        return getattr(self._conn, name)


def test_emptying_the_index_is_one_step_to_every_other_reader(env):
    """3. clear() was two autocommitted DELETEs and `built=0` a third. In
    between, another connection saw `artifacts` rows with no `docs` rows,
    then an empty index that still said it was built."""
    _seed(4)
    assert store.search_page()["total"] == 4
    root = store.store_root()
    conn = store._index.connect(root)
    other = store._index.connect(root)
    seen = []

    def look():
        built = store._index.get_kv(other, "built")
        arts = other.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]
        docs = other.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
        seen.append((built, arts, docs))
    try:
        store._index.clear(_Watched(conn, look))
        look()
    finally:
        conn.close()
        other.close()
    assert seen[-1] == ("0", 0, 0)
    # every state another reader could see: whole and built, or not built
    assert set(seen) == {("1", 4, 4), ("0", 0, 0)}, seen


def test_a_search_never_answers_from_an_index_that_is_being_rebuilt(
        env, monkeypatch):
    """3. A reader that got its connection just before a full rebuild
    emptied the index answered from the empty tables. The "is it built"
    check and the queries share one snapshot now; unbuilt means the walk."""
    want = _seed(5)
    assert sorted(ids(indexed(monkeypatch, viewer="kid@example.com",
                              limit=0))) == want
    root = store.store_root()
    conn = store._index.connect(root)
    store._index.clear(conn)            # where `reindex --full` starts
    conn.close()
    # the reader already holds its connection: no reconcile in between
    monkeypatch.setattr(store, "_index_conn",
                        lambda: store._index.connect(root))
    for kw in (dict(), dict(query="bulk")):
        found = store.search_page(viewer="kid@example.com", limit=0, **kw)
        assert sorted(ids(found)) == want and found["total"] == 5, kw
    # page TEXT is only in the index: while it is unbuilt a text search
    # finds nothing and says which engine answered, as it always has
    found = store.search_page(viewer="kid@example.com", query="zebracorn")
    assert found["rows"] == [] and found["engine"] == "metadata"


def test_a_candidate_with_no_stored_row_is_rebuilt_from_disk(make_client,
                                                             monkeypatch):
    """3. An `artifacts` row whose `docs` half is missing came back from the
    index as `{}`, passed verification because its stamp matched, and went
    out as a row with no id: `{'url': None, 'owner': None}` from the API and
    KeyError: 'id' (a 500) from the gallery."""
    c = make_client(OPS)
    a = publish(c, headers=local(c, MAX), visibility="tailnet",
                html="<title>Whole</title><p>zebracorn</p>")
    assert c.get("/api/artifacts", headers=KID).json()["total"] == 1
    db = store._index.db_path(store.store_root())
    for damage in ("DELETE FROM docs", "UPDATE docs SET row = '{}'",
                   "UPDATE docs SET row = 'not json'",
                   "UPDATE docs SET row = '[1]'"):
        conn = sqlite3.connect(db, isolation_level=None)
        if damage.startswith("DELETE"):
            conn.execute("DROP TRIGGER IF EXISTS docs_fts_ad")
        conn.execute(damage)
        conn.close()
        rows = c.get("/api/artifacts", headers=KID).json()["artifacts"]
        assert [(r["id"], r["title"]) for r in rows] == [(a["id"], "Whole")], \
            damage
        page = c.get("/", headers=KID)
        assert page.status_code == 200 and f'/a/{a["id"]}' in page.text, damage
        # and the row was repaired in passing
        conn = sqlite3.connect(db)
        row = conn.execute("SELECT row FROM docs").fetchone()
        conn.close()
        assert row and json.loads(row[0])["id"] == a["id"], damage
        store.reindex(full=True)        # put the trigger back for the next


def test_reindex_waits_for_the_cross_process_lock(env, monkeypatch):
    """3. reindex() took only this process's thread lock, so `artifact.sh
    reindex --full` and a listing's reconcile in the server could both be
    rebuilding the index. It takes reconcile.lock too, and says so when it
    cannot have it."""
    import fcntl
    _seed(2)
    store.reindex()
    path = os.path.join(store.store_root(), ".index", "reconcile.lock")
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)      # "another process" is reconciling
    try:
        monkeypatch.setattr(store, "_REINDEX_WAIT_S", 0.3)
        with pytest.raises(store.ArtifactError, match="another process"):
            store.reindex(full=True)
        # nothing was thrown away by the attempt that could not start
        assert store.index_status()["artifacts"] == 2
        # a waiter gets it as soon as it is free
        monkeypatch.setattr(store, "_REINDEX_WAIT_S", 10.0)
        threading.Timer(0.3, lambda: fcntl.flock(fd, fcntl.LOCK_UN)).start()
        stats = store.reindex(full=True)
        assert stats["complete"] and stats["artifacts"] == 2
    finally:
        os.close(fd)


def test_readers_get_whole_answers_while_the_index_is_rebuilt(env):
    """3. The reviewer's race, in process: readers against a loop of full
    rebuilds. The store does not change, so every answer must be all of it,
    with every row a row."""
    import time
    want = _seed(40)
    stop = threading.Event()
    wrong = []

    def reader(query):
        while not stop.is_set():
            try:
                found = store.search_page(viewer="kid@example.com", limit=0,
                                          query=query)
                got = sorted(r.get("id") or "" for r in found["rows"])
                if got != want or found["total"] != 40 or any(
                        not r.get("title") for r in found["rows"]):
                    wrong.append((query, found["total"], len(got)))
            except Exception as e:          # noqa: BLE001
                wrong.append(repr(e))

    def rebuilder():
        while not stop.is_set():
            try:
                store.reindex(full=True)
            except Exception as e:          # noqa: BLE001
                wrong.append(repr(e))
    threads = [threading.Thread(target=reader, args=(q,))
               for q in (None, "bulk", None)]
    threads.append(threading.Thread(target=rebuilder))
    for t in threads:
        t.start()
    time.sleep(2.0)
    stop.set()
    for t in threads:
        t.join(30)
    assert wrong == [], wrong[:5]


# --- 4. a total never counts a page the viewer may not open ------------------

@pytest.fixture()
def slow_reconcile(monkeypatch):
    """The periodic reconcile out of the way, so a stale index stays stale
    for the length of a test (it is 5 s in production)."""
    monkeypatch.setenv("OPENBEAST_ARTIFACT_INDEX_RECONCILE_S", "3600")


def test_a_stale_index_cannot_count_a_page_that_went_private(
        make_client, monkeypatch, slow_reconcile):
    """4. The reviewer's oracle. Kid warms the index; Max's shared page goes
    private behind the index's back. `?q=zebracorn&offset=7` answered
    `total: 1` while `?q=launch&offset=7` answered 0: one bit per word about
    a page kid may no longer open, in the JSON and in the gallery's count."""
    monkeypatch.setenv("OPENBEAST_ARTIFACT_ADMINS", "adm@example.com")
    c = make_client(OPS + ",adm@example.com")
    keep = publish(c, headers=local(c, MAX), visibility="tailnet",
                   html="<title>Stays</title><p>zebracorn overview</p>")
    gone = publish(c, headers=local(c, MAX), visibility="tailnet",
                   html="<title>Leaves</title><p>zebracorn plans</p>")
    assert c.get("/api/artifacts?q=zebracorn", headers=KID).json()["total"] == 2
    rewrite_meta(gone["id"], visibility="private")

    def walk_must_not_run(**_):
        raise AssertionError("answered by the walk, not the index")
    with monkeypatch.context() as m:
        m.setattr(store, "_rows", walk_must_not_run)
        # the stale row is not on the page asked for: nothing verifies it
        doc = c.get("/api/artifacts?q=zebracorn&offset=7", headers=KID).json()
    assert doc["artifacts"] == [] and doc["total"] == 1 and doc["search"]

    def share_again_then_unshare_behind_the_index():
        rewrite_meta(gone["id"], visibility="tailnet")
        store.reindex()
        assert c.get("/api/artifacts?q=zebracorn",
                     headers=KID).json()["total"] == 2
        rewrite_meta(gone["id"], visibility="private")
    share_again_then_unshare_behind_the_index()
    # one row a page, newest first: the stale row is on page 1, we ask for 2
    doc = c.get("/api/artifacts?q=zebracorn&limit=1&offset=1",
                headers=KID).json()
    assert doc["total"] == 1 and doc["artifacts"] == []
    doc = c.get("/api/artifacts?q=zebracorn&limit=1", headers=KID).json()
    assert [a["id"] for a in doc["artifacts"]] == [keep["id"]]
    assert doc["total"] == 1
    # no filter at all, the tool's view and the gallery's count agree
    share_again_then_unshare_behind_the_index()
    assert c.get("/api/artifacts?offset=50", headers=KID).json()["total"] == 1
    share_again_then_unshare_behind_the_index()
    page = c.get("/?q=zebracorn&page=9", headers=KID).text
    assert "<span>1 published</span>" in page and "Leaves" not in page
    share_again_then_unshare_behind_the_index()
    # the owner and the admin still count it
    for who in (MAX, {"Tailscale-User-Login": "adm@example.com"}):
        assert c.get("/api/artifacts?q=zebracorn&offset=7",
                     headers=who).json()["total"] == 2, who


def test_totals_follow_deletes_and_chowns_made_behind_the_index(
        env, monkeypatch, slow_reconcile):
    """4. Every way a counted row can stop being the viewer's to open."""
    with as_user("max@example.com"):
        a, b, c3 = (store.publish(f"<title>P{i}</title><p>zebracorn</p>",
                                  visibility="tailnet")["id"] for i in range(3))
    kid = dict(viewer="kid@example.com", query="zebracorn", offset=9)
    assert indexed(monkeypatch, **kid)["total"] == 3
    shutil.rmtree(os.path.join(store.store_root(), a))          # deleted
    assert indexed(monkeypatch, **kid)["total"] == 2
    rewrite_meta(b, visibility="private", owner="eve@example.com")  # chowned
    assert indexed(monkeypatch, **kid)["total"] == 1
    open(os.path.join(store.store_root(), c3, "meta.json"), "w").write("{")
    assert indexed(monkeypatch, **kid)["total"] == 0            # unreadable
    # Max owned b when it was indexed; it is Eve's private page now
    mine = indexed(monkeypatch, viewer="max@example.com", offset=9)
    assert mine["total"] == 0
    assert indexed(monkeypatch, viewer="eve@example.com", offset=9)["total"] == 1
    # The admin view and the rig's own (no viewer) cannot be refused a page,
    # so their totals are not stat-checked; a row that turns out to be gone
    # when its page is built is dropped, and the total with it.
    with as_user("max@example.com"):
        d, e = (store.publish(f"<title>Q{i}</title><p>wombatfish</p>")["id"]
                for i in range(2))
    for kw in (dict(viewer="adm@example.com", admin=True), dict()):
        assert indexed(monkeypatch, query="wombatfish", **kw)["total"] == 2
    shutil.rmtree(os.path.join(store.store_root(), d))
    found = indexed(monkeypatch, query="wombatfish", viewer="adm@example.com",
                    admin=True)
    assert ids(found) == [e] and found["total"] == 1
    shutil.rmtree(os.path.join(store.store_root(), e))
    found = indexed(monkeypatch, query="wombatfish")
    assert found["rows"] == [] and found["total"] == 0


def test_checking_a_total_stats_each_match_and_reads_only_the_page(
        env, monkeypatch, slow_reconcile):
    """4. What exact totals cost: one stat per matching row, and a read of
    meta.json for the rows actually returned — not a walk of the store."""
    _seed(30)
    store.search_page(viewer="kid@example.com")
    reads, stats = [], []
    real_snapshot, real_stamp = store._meta_snapshot, store._disk_stamp
    monkeypatch.setattr(store, "_meta_snapshot",
                        lambda n: (reads.append(n), real_snapshot(n))[1])
    monkeypatch.setattr(store, "_disk_stamp",
                        lambda r, n: (stats.append(n), real_stamp(r, n))[1])
    found = indexed(monkeypatch, viewer="kid@example.com", limit=5)
    assert found["total"] == 30 and len(found["rows"]) == 5
    assert len(stats) == 30 and len(reads) == 5
    # the admin view and the rig's own housekeeping cannot be refused a
    # page, so there is nothing for a stale row to leak: no stats
    del reads[:], stats[:]
    assert indexed(monkeypatch, viewer="adm@example.com", admin=True,
                   limit=5)["total"] == 30
    assert store.count_artifacts() == 30
    assert stats == [] and len(reads) == 6


def test_an_index_that_missed_a_write_is_not_trusted_until_reconciled(
        env, monkeypatch, slow_reconcile):
    """4. The dirty marker means a write is known to have missed the index.
    When the reconcile it asks for could not run (another thread or process
    holds the lock), the listing answered from the index anyway."""
    with as_user("max@example.com"):
        aid = store.publish("<title>Shared</title><p>zebracorn</p>",
                            visibility="tailnet")["id"]
    kid = dict(viewer="kid@example.com", query="shared")
    assert indexed(monkeypatch, **kid)["total"] == 1
    root = store.store_root()
    store._mark_dirty(root)
    lock = store._index_state(root)["lock"]
    assert lock.acquire(timeout=5)      # "somebody else is reconciling"
    try:
        walked = []
        real = store._rows
        monkeypatch.setattr(store, "_rows",
                            lambda **kw: (walked.append(1), real(**kw))[1])
        found = store.search_page(**kid)
        assert walked == [1] and ids(found) == [aid]
        assert found["engine"] == "metadata"
    finally:
        lock.release()
    # once the reconcile can run, the marker goes and the index answers
    monkeypatch.setattr(store, "_rows", real)
    assert ids(indexed(monkeypatch, **kid)) == [aid]
    assert not os.path.exists(store._dirty_path(root))


# --- 6. an index with a good header and damaged pages ------------------------

def _damage_pages(root, first_page=2, pages=3):
    """Overwrite whole pages in the MIDDLE of the database, leaving its
    header valid: the damage connect() does not see."""
    db = store._index.db_path(root)
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    size = conn.execute("PRAGMA page_size").fetchone()[0]
    conn.close()
    assert os.path.getsize(db) > size * (first_page + pages), "index too small"
    with open(db, "r+b") as fh:
        fh.seek(size * first_page)
        fh.write(bytes(range(256)) * (size * pages // 256))
    return db


def test_an_index_with_damaged_pages_heals_itself(env, monkeypatch):
    """6. A truncated or all-garbage file was already deleted and rebuilt.
    One with a valid header and damaged pages opened fine and failed later:
    search stayed on "metadata" for good — and a page's text was no longer
    findable at all."""
    want = _seed(60)
    assert indexed(monkeypatch, query="zebracorn", limit=0)["total"] == 60
    root = store.store_root()
    _damage_pages(root)
    # whatever the first call after the damage does, it is not an error...
    first = store.search_page(query="bulk", limit=0)
    assert sorted(ids(first)) == want
    # ...and by the next one the index is back and searching page text
    found = indexed(monkeypatch, query="zebracorn", limit=0)
    assert sorted(ids(found)) == want and found["engine"] in ("fts5", "scan")
    assert store.index_status()["ready"] is True
    # a publish that meets the damage first heals it too
    _damage_pages(root)
    new = store.publish("<title>After</title><p>zebracorn again</p>")["id"]
    assert sorted(ids(store.search_page(limit=0))) == sorted(want + [new])
    assert indexed(monkeypatch, query="zebracorn", limit=0)["total"] == 61


@pytest.mark.parametrize("full", [False, True])
def test_reindex_rebuilds_a_damaged_index(env, monkeypatch, full):
    """6. `reindex` is the documented repair, and on this damage both forms
    of it failed with "reindex failed: database disk image is malformed":
    only deleting .index/ by hand worked."""
    want = _seed(60)
    store.reindex()
    _damage_pages(store.store_root())
    stats = store.reindex(full=full)
    assert stats["complete"] and stats["artifacts"] == 60
    assert stats["indexed"] == 60       # rebuilt from nothing, not patched
    found = indexed(monkeypatch, query="zebracorn", limit=0)
    assert sorted(ids(found)) == want
    conn = store._index.connect(store.store_root())
    try:
        assert store._index.healthy(conn)
    finally:
        conn.close()
    # an error that is not damage is still reported, not retried into a wipe
    def busy(*a, **kw):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(store, "_reconcile", busy)
    with pytest.raises(store.ArtifactError, match="locked"):
        store.reindex(full=full)
    assert os.path.exists(store._index.db_path(store.store_root()))


# --- 7. the store's own directories are directories --------------------------

def _victim(tmp_path):
    victim = tmp_path / "victim"
    (victim / "keep").mkdir(parents=True)
    (victim / "keep" / "f").write_text("x")
    (victim / "file").write_text("y")
    return victim


def _tree(path):
    return sorted(os.path.relpath(os.path.join(base, name), path)
                  for base, dirs, files in os.walk(path)
                  for name in dirs + files)


def test_purge_trash_does_not_follow_a_symlink(env, tmp_path):
    """7. With `.trash` a symlink, purge_trash() listed the directory it
    pointed to and deleted what was in it, and remove() renamed the page
    there on its way out."""
    victim = _victim(tmp_path)
    before = _tree(victim)
    aid = store.publish(PAGE)["id"]
    trash = os.path.join(store.store_root(), ".trash")
    shutil.rmtree(trash, ignore_errors=True)
    os.symlink(victim, trash)
    assert store.purge_trash() == 0
    assert _tree(victim) == before
    assert not os.path.islink(trash)    # the link is gone, not its target
    # a delete with the link in place neither follows it nor fails
    os.symlink(victim, trash)
    assert store.remove(aid, admin=True) is True
    assert store.get_meta(aid) is None
    assert _tree(victim) == before
    assert os.path.isdir(trash) and not os.path.islink(trash)
    assert oct(os.stat(trash).st_mode & 0o777) == "0o700"
    # a FILE at the name is replaced the same way; a real .trash is emptied
    shutil.rmtree(trash)
    open(trash, "w").write("not a directory")
    b = store.publish(PAGE)["id"]
    assert store.remove(b, admin=True) is True and os.path.isdir(trash)
    os.makedirs(os.path.join(trash, "leftover.abc", "v1"))
    os.symlink(victim, os.path.join(trash, "link"))
    assert store.purge_trash() == 1 and os.listdir(trash) == []
    assert _tree(victim) == before


def test_the_index_is_not_created_through_a_symlink(env, tmp_path,
                                                    monkeypatch):
    """7. With `.index` a symlink, the database (and the lock and the dirty
    marker) were created in the directory it pointed to."""
    victim = _victim(tmp_path)
    before = _tree(victim)
    root = store.store_root()
    os.symlink(victim, os.path.join(root, ".index"))
    aid = store.publish("<title>T</title><p>zebracorn</p>")["id"]
    assert ids(indexed(monkeypatch, query="zebracorn")) == [aid]
    store._mark_dirty(root)
    store.reindex()
    assert _tree(victim) == before
    index_dir = os.path.join(root, ".index")
    assert os.path.isdir(index_dir) and not os.path.islink(index_dir)
    assert oct(os.stat(index_dir).st_mode & 0o777) == "0o700"
    # the database file itself is not opened through a link either
    shutil.rmtree(index_dir)
    os.makedirs(index_dir, mode=0o700)
    target = tmp_path / "elsewhere.sqlite3"
    os.symlink(target, os.path.join(index_dir, "artifacts.sqlite3"))
    assert ids(indexed(monkeypatch, query="zebracorn")) == [aid]
    assert not target.exists()
    assert not os.path.islink(os.path.join(index_dir, "artifacts.sqlite3"))


# --- minor notes -------------------------------------------------------------

def test_only_a_data_script_is_indexed_as_text():
    """Minor. `"json" in tag` indexed any <script> whose attributes merely
    contained the word: code, searchable and shown in snippets."""
    ex = store._index.extract_text
    for tag in ('<script type="application/json">',
                "<script type='application/ld+json'>",
                "<script id=data type=application/json>",
                '<SCRIPT TYPE = "Application/JSON; charset=utf-8" >',
                '<script\ntype="application/json">'):
        assert ex(tag + '{"city": "Oaxaca"}</script>') == \
            '{"city": "Oaxaca"}', tag
    for tag in ('<script type="text/javascript" data-x="json">',
                '<script src="/json-viewer.js">',
                '<script data-type="application/json">',
                '<script type="module" id="json">',
                '<script class="type=application/json">',
                '<script type="application/jsonp">',
                "<script>"):
        assert ex("<p>seen</p>" + tag + "secretjs()</script>") == "seen", tag


def test_a_304_names_what_the_answer_varies_on(make_client):
    """Minor. The 200 for a compressible page says `Vary: Accept-Encoding`;
    the 304 that refreshes a cache's copy of it did not."""
    c = make_client("max@example.com")
    a = publish(c, headers=local(c, MAX),
                html="<title>T</title>" + "<p>words</p>" * 400,
                files={"app.js": "let x = 1;" * 300})
    for url in (f"/raw/{a['id']}/v/1/", f"/raw/{a['id']}/v/1/app.js"):
        r = c.get(url, headers=MAX)
        assert r.status_code == 200 and r.headers["vary"] == "Accept-Encoding"
        again = c.get(url, headers=dict(MAX, **{
            "If-None-Match": r.headers["etag"]}))
        assert again.status_code == 304
        assert again.headers["vary"] == "Accept-Encoding", url
