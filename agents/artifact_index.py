#!/usr/bin/env python3
"""beast-artifact index — a DERIVED SQLite index over the artifact store.

The store on disk (agents/artifact.py: <root>/<id>/meta.json + vN/) stays the
single source of truth. This file is a cache of it, kept in
<root>/.index/artifacts.sqlite3 (0600 in a 0700 directory, a name no artifact
id can take), and it exists for two reasons:

  * **Listing at scale.** Every gallery page, every `artifact.sh list`, every
    trusted health probe and every /metrics scrape used to listdir the store
    and json.load EVERY meta.json: ~375 ms a request at 10,000 artifacts
    (measured, review 2026-11-29), on sync handlers in a bounded threadpool.
    A listing is now one indexed SQL query.
  * **Full-text search.** The gallery's `?q=` only ever matched the title,
    description, id and tags. The index also holds the visible text of each
    page's CURRENT version, in an FTS5 table when this Python's SQLite has
    FTS5, and searched by a plain substring scan over the same text when it
    does not (slower, same answers modulo ranking and prefix matching).

What this module is NOT: an authority on who may read what. artifact.py
filters by visibility in SQL for speed and for honest totals, and then
re-checks every row it is about to return against the meta.json on disk
(artifact._verify_rows). A stale or damaged index can therefore cost a missing
row for a few seconds; it can never show a title or a snippet of a page the
viewer may not open. Deleting the whole .index directory is always safe: the
next start (or `artifact.sh reindex`) rebuilds it.

Pure stdlib, no import of artifact.py (it imports this). Everything here takes
the store root explicitly.
"""
from __future__ import annotations

import html as _html
import os
import re
import stat as _stat

try:                                    # a Python built without _sqlite3
    import sqlite3
except ImportError:                     # pragma: no cover - not our builds
    sqlite3 = None

__all__ = [
    "IndexUnavailable", "SCHEMA_VERSION", "clean_text", "scrub", "unescape",
    "extract_text",
    "parse_query", "make_snippet", "fts5_available", "connect", "db_path",
    "has_fts", "upsert", "delete", "stamps", "text_key", "get_kv", "set_kv",
    "search", "bodies", "count", "wipe", "clear", "query_words",
    "is_corrupt", "healthy", "real_dir",
]

SCHEMA_VERSION = 1
INDEX_DIR = ".index"
DB_NAME = "artifacts.sqlite3"

# How much of a page is read for text, and how much text is kept. A page may
# be 16 MB; nobody searches for the 9th megabyte, and the caps are what bound
# the index's size and the time a publish spends extracting.
SCAN_BYTES = 4 * 1024 * 1024
BODY_CHARS = 200_000

MAX_QUERY_CHARS = 200
MAX_TERMS = 12
# Exact-match lists (tags, sessions) are stored wrapped in this separator, so
# "is this tag in the list" is one instr() and can never match a substring.
SEP = "\x1f"
# Bounds for LIMIT/OFFSET: sqlite3 raises OverflowError on an integer past
# 2**63, and `?page=99999999999999999999` is one hand-edited URL away.
MAX_OFFSET = 10 ** 9


class IndexUnavailable(Exception):
    """The index cannot be used right now. The caller falls back to the
    store walk, which is always correct."""


# --- text hygiene -------------------------------------------------------------

# Control characters and the Unicode BIDI controls. A title is shown in the
# gallery, in a terminal (`artifact.sh list`) and inside a model's context
# (`list_artifacts`), and it comes from a model-authored page or a publish
# argument: a raw ESC repaints the operator's terminal, U+202E reverses the
# text that follows it ("gnp.exe" reads "exe.png"), and a newline forges extra
# rows in the tool output another user's model reads. Zero-width JOINERS are
# kept: emoji sequences and several scripts need them.
#
# Second review (2026-11-29) added two ranges:
#   U+D800-DFFF  lone surrogates. JSON carries them ("\ud800"), Python holds
#                them, and nothing can ENCODE them: one in a description was a
#                500 on the gallery and the API for every user, and it failed
#                the index write for the whole store.
#   U+E0000-E007F  tag characters: invisible in every renderer, and a clean
#                copy of ASCII, so a title could carry a hidden instruction
#                into a model's context through list_artifacts. (The cost: a
#                subdivision flag emoji, which is spelled with them, shows as
#                its plain black flag.)
# Written as escapes on purpose: every member of this class is invisible.
_UNSAFE_CHARS = re.compile(
    "[\x00-\x1f\x7f-\x9f\u061c\u200b\u200e\u200f\u202a-\u202e"
    "\u2060-\u2069\ufeff\ufff9-\ufffb\ud800-\udfff"
    "\U000e0000-\U000e007f]")


def clean_text(value, limit: int | None = None) -> str:
    """`value` as one line of display text: whitespace runs (newlines and tabs
    included) collapsed to a space, control and BIDI-control characters
    removed, then truncated to `limit` characters."""
    if value is None:
        return ""
    text = " ".join(str(value).split())
    text = _UNSAFE_CHARS.sub("", text)
    text = " ".join(text.split())
    return text[:limit] if limit is not None else text


def scrub(value: str) -> str:
    """`value` with the unsafe characters removed and nothing else changed:
    no whitespace folding, no length cap. For strings that are passed on as
    DATA (a file name in a version's list, a field of a record this code did
    not write) rather than shown as one line of text."""
    return _UNSAFE_CHARS.sub("", value) if isinstance(value, str) else value


# A numeric character reference with more digits than any code point has.
# html.unescape() calls int() on the digits, and CPython refuses to convert a
# decimal string past 4300 digits (sys.set_int_max_str_digits): "&#" followed
# by 5000 digits is a ValueError out of the standard library. Eight decimal
# or seven hex digits are already past U+10FFFF, which unescape() answers with
# U+FFFD; so does this, without the int().
_LONG_CHARREF = re.compile(r"&#(?:[0-9]{8,}|[xX][0-9A-Fa-f]{7,});?")


def unescape(text: str) -> str:
    """html.unescape() that cannot raise, whatever the page holds."""
    text = _LONG_CHARREF.sub("\ufffd", text)
    try:
        return _html.unescape(text)
    except Exception:               # nothing known gets here; stay total
        return text


# Elements whose content is not text a reader sees.
_RAW_ELEMENTS = ("script", "style", "template", "noscript", "textarea")
_CLOSERS = {name: re.compile(r"</%s\b" % name, re.I) for name in _RAW_ELEMENTS}
_TAG_NAME_RE = re.compile(r"/?\s*([A-Za-z][A-Za-z0-9]*)")
# Tags that do NOT break a word: "<b>un</b>likely" is one word.
_INLINE = frozenset({
    "a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn", "em",
    "font", "i", "kbd", "mark", "q", "s", "samp", "small", "span", "strong",
    "sub", "sup", "time", "u", "var", "wbr"})


# The <script> blocks whose content is DATA the page shows, by the media
# type in their `type` attribute. It was `"json" in tag`, which also took
# <script src="/json-viewer.js"> and <script data-format="json">: code,
# indexed as text and shown in snippets.
_DATA_SCRIPTS = frozenset({"application/json", "application/ld+json"})
_TYPE_ATTR_RE = re.compile(
    r"""(?:^|\s)type\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.I)


def _script_type(tag: str) -> str:
    """The media type a <script ...> tag declares, lowercased, without
    parameters; "" when it declares none."""
    m = _TYPE_ATTR_RE.search(tag)
    if not m:
        return ""
    value = m.group(1) or m.group(2) or m.group(3) or ""
    return value.split(";")[0].strip().lower()


def extract_text(data, *, limit: int = BODY_CHARS,
                 scan: int = SCAN_BYTES) -> str:
    """The text a reader would see in an HTML page, as one cleaned line.

    A hand-rolled scanner rather than html.parser: the input is hostile and
    up to 16 MB, and this runs inside a publish. Every step below is a
    str.find or an anchored match that moves the cursor forward, so the cost
    is linear in the input whatever the input is (html.parser has had
    quadratic cases on malformed markup). It does not have to be a correct
    HTML parser — a `>` inside an attribute value costs a few stray
    characters of text, which is escaped wherever it is shown.

    Skipped: comments, <script>, <style>, <template>, <noscript>, <textarea>.
    One exception: a <script type="application/json"> (or ld+json) block is
    data the page renders from, and pages are told to bake their data in, so
    its text is kept.

    TOTAL: no input makes it raise. A page that did (a character reference
    5000 digits long) was published, served, and then missing from every
    listing, search and count for good (second review, 2026-11-29).
    """
    if isinstance(data, (bytes, bytearray)):
        text = bytes(data[:scan]).decode("utf-8", "replace")
    else:
        text = str(data or "")[:scan]
    out: list[str] = []
    kept = 0
    pos, end = 0, len(text)

    def keep(chunk: str) -> None:
        nonlocal kept
        if chunk:
            out.append(chunk)
            kept += len(chunk)

    while pos < end and kept < limit * 2:
        lt = text.find("<", pos)
        if lt < 0:
            keep(text[pos:])
            break
        if lt > pos:
            keep(text[pos:lt])
        if text.startswith("<!--", lt):
            close = text.find("-->", lt + 4)
            pos = end if close < 0 else close + 3
            out.append(" ")
            continue
        gt = text.find(">", lt + 1)
        if gt < 0:
            break                       # an unterminated tag: nothing after it
        tag = text[lt + 1:gt]
        m = _TAG_NAME_RE.match(tag)
        name = m.group(1).lower() if m else ""
        pos = gt + 1
        if name in _RAW_ELEMENTS and not tag.lstrip().startswith("/"):
            closer = _CLOSERS[name].search(text, pos)
            stop = closer.start() if closer else end
            if name == "script" and _script_type(tag) in _DATA_SCRIPTS:
                keep(" " + text[pos:stop] + " ")
            after = text.find(">", stop)
            pos = end if after < 0 else after + 1
            out.append(" ")
            continue
        if name not in _INLINE:
            out.append(" ")
    return clean_text(unescape("".join(out)), limit)


# --- queries ------------------------------------------------------------------

_TERM_RE = re.compile(r'"([^"]*)"|(\S+)')
_WORD_RE = re.compile(r"\w+", re.UNICODE)


def parse_query(q) -> list:
    """[(text, is_phrase)] out of what a person typed: bare words, and
    "quoted phrases". Anything with no letter or digit in it is dropped (the
    tokenizer would make nothing of it). Bounded: MAX_TERMS terms."""
    out = []
    for m in _TERM_RE.finditer(str(q or "")[:MAX_QUERY_CHARS]):
        phrase = m.group(1) is not None
        text = clean_text(m.group(1) if phrase else m.group(2))
        if not phrase:
            text = text.strip('"')
        if text and any(ch.isalnum() for ch in text):
            out.append((text, phrase))
        if len(out) >= MAX_TERMS:
            break
    return out


def query_words(terms) -> list:
    """The individual words of a parsed query, lowercased — what a snippet
    is centred on and what the gallery highlights."""
    words: list = []
    for text, _ in terms or []:
        for w in _WORD_RE.findall(text.lower()):
            if w not in words:
                words.append(w)
    return words


def _fts_match(terms) -> str:
    """An FTS5 MATCH expression that cannot be anything but a list of quoted
    strings: every term is a double-quoted FTS5 string (embedded quotes
    doubled), so no operator, column filter or NEAR() a user typed is ever
    parsed as query syntax. Bare words match as PREFIXES ("bench" finds
    "benchmark"); a quoted phrase matches exactly."""
    parts = []
    for text, phrase in terms:
        quoted = '"' + text.replace('"', '""') + '"'
        parts.append(quoted if phrase else quoted + "*")
    return " ".join(parts)


def _like(text: str) -> str:
    return "%" + (text.replace("\\", "\\\\").replace("%", "\\%")
                  .replace("_", "\\_")) + "%"


def make_snippet(body: str, words, width: int = 180) -> str:
    """A window of `body` around the first query word found in it; the
    opening of the page when none is (the match was in the title, or through
    a folded diacritic). PLAIN TEXT derived from a hostile page: whoever
    renders it escapes it."""
    body = body or ""
    if not body:
        return ""
    low = body.lower()
    if len(low) != len(body):           # a case mapping that changed lengths
        low = body
    at = -1
    for w in words or []:
        hit = low.find(w)
        if hit >= 0 and (at < 0 or hit < at):
            at = hit
    if at < 0:
        at = 0
    start = max(0, at - width // 3)
    if start > 0:
        space = body.find(" ", start, at)
        start = space + 1 if space >= 0 else start
    stop = min(len(body), start + width)
    if stop < len(body):
        space = body.rfind(" ", start + width // 2, stop)
        stop = space if space > 0 else stop
    piece = body[start:stop].strip()
    return ("… " if start > 0 else "") + piece + \
        (" …" if stop < len(body) else "")


# --- the database -------------------------------------------------------------

_FTS5: dict = {"known": None}


def fts5_available() -> bool:
    """Does this Python's SQLite have FTS5? Probed once. An operator (or a
    test) can force the scan path with OPENBEAST_ARTIFACT_FTS=off."""
    if (os.environ.get("OPENBEAST_ARTIFACT_FTS") or "").strip().lower() in (
            "off", "0", "false", "no"):
        return False
    if _FTS5["known"] is None:
        ok = False
        if sqlite3 is not None:
            try:
                probe = sqlite3.connect(":memory:")
                try:
                    probe.execute("CREATE VIRTUAL TABLE t USING fts5(a)")
                    ok = True
                finally:
                    probe.close()
            except sqlite3.Error:
                ok = False
        _FTS5["known"] = ok
    return bool(_FTS5["known"])


def db_path(root: str) -> str:
    return os.path.join(root, INDEX_DIR, DB_NAME)


_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def real_dir(path: str) -> bool:
    """Make `path` a REAL directory of ours (0700). True when it is one.

    For the store's own housekeeping directories (.index, .trash), whose
    names no artifact can take. Anything else found at the name — a symlink
    above all — is removed (the link, never what it points at) and a
    directory made in its place: with `.trash` a symlink, purge_trash()
    emptied the directory it pointed to, and with `.index` one the database
    was created inside the target (second review, 2026-11-29). Planting the
    link takes write access to the 0700 store, so this is hardening, not a
    boundary; it costs one lstat."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        st = None
    except OSError:
        return False
    try:
        if st is not None and not _stat.S_ISDIR(st.st_mode):
            os.unlink(path)
            st = None
        if st is None:
            os.mkdir(path, 0o700)
    except FileExistsError:
        pass                            # somebody made it between the two
    except OSError:
        return False
    try:
        return _stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


# Two tables on purpose. `artifacts` is what every listing scans — filters,
# counts, the sort — so it is kept LEAN (a few hundred bytes a row); the
# gallery row and the page text live in `docs` and are fetched only for the
# rows a page returns. With the text inline every COUNT(*) walked one 4 KB
# page per artifact.
_TABLES = ("""
CREATE TABLE artifacts(
  rid INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,      -- the directory name: how the store is addressed
  id TEXT NOT NULL,               -- the row's id (sort tie-break, as the walk)
  stamp TEXT NOT NULL,            -- meta.json's mtime_ns:size:inode when read
  ok INTEGER NOT NULL,            -- 0: a record the listing skips (corrupt)
  owner TEXT NOT NULL,            -- normalized; '' = no recorded owner
  visibility TEXT NOT NULL,
  pinned INTEGER NOT NULL,
  updated_at TEXT NOT NULL,       -- the sort key, exactly as stored
  meta_lc TEXT NOT NULL,          -- title, description, id, tags: lowercased
  tags TEXT NOT NULL,             -- SEP-wrapped exact-match list
  sessions TEXT NOT NULL,         -- SEP-wrapped exact-match list
  text_key TEXT NOT NULL          -- which version's text docs.body holds
)""", """
CREATE TABLE docs(
  rid INTEGER PRIMARY KEY,        -- = artifacts.rid
  row TEXT NOT NULL,              -- the gallery row, JSON, as the walk builds it
  title TEXT NOT NULL,
  description TEXT NOT NULL,
  tags_text TEXT NOT NULL,
  body TEXT NOT NULL              -- visible text of the current version
)""",
    "CREATE INDEX artifacts_recent ON artifacts(updated_at DESC, id DESC)",
    "CREATE TABLE kv(key TEXT PRIMARY KEY, value TEXT NOT NULL)",
)

# External-content FTS5: the text lives once, in `docs`, and these three
# triggers keep the full-text index in step with it inside the same
# transaction. No `prefix=` index: it doubled the index on disk, and a prefix
# query over the term index is already sub-millisecond at this scale.
_FTS = ("""
CREATE VIRTUAL TABLE artifacts_fts USING fts5(
  title, description, tags_text, body,
  content='docs', content_rowid='rid',
  tokenize='unicode61 remove_diacritics 2')""", """
CREATE TRIGGER docs_fts_ai AFTER INSERT ON docs BEGIN
  INSERT INTO artifacts_fts(rowid, title, description, tags_text, body)
  VALUES (new.rid, new.title, new.description, new.tags_text, new.body);
END""", """
CREATE TRIGGER docs_fts_ad AFTER DELETE ON docs BEGIN
  INSERT INTO artifacts_fts(artifacts_fts, rowid, title, description, tags_text, body)
  VALUES ('delete', old.rid, old.title, old.description, old.tags_text, old.body);
END""", """
CREATE TRIGGER docs_fts_au AFTER UPDATE OF title, description, tags_text, body
ON docs BEGIN
  INSERT INTO artifacts_fts(artifacts_fts, rowid, title, description, tags_text, body)
  VALUES ('delete', old.rid, old.title, old.description, old.tags_text, old.body);
  INSERT INTO artifacts_fts(rowid, title, description, tags_text, body)
  VALUES (new.rid, new.title, new.description, new.tags_text, new.body);
END""")


def has_fts(conn) -> bool:
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                       "AND name='artifacts_fts'").fetchone()
    return row is not None


def _drop_all(conn) -> None:
    for kind, name in conn.execute(
            "SELECT type, name FROM sqlite_master WHERE name NOT LIKE "
            "'sqlite_%' AND type IN ('trigger', 'table')").fetchall():
        if kind == "trigger":
            conn.execute(f'DROP TRIGGER IF EXISTS "{name}"')
    for name in ("artifacts_fts", "docs", "artifacts", "kv"):
        conn.execute(f'DROP TABLE IF EXISTS "{name}"')


def _ensure_schema(conn) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    fts_ok = fts5_available()
    if version == SCHEMA_VERSION and (has_fts(conn) or not fts_ok):
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            # Another schema (or none): the index is derived data, so the
            # migration is "throw it away" — the next reconcile refills it.
            _drop_all(conn)
            for stmt in _TABLES:
                conn.execute(stmt)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        if fts_ok and not has_fts(conn):
            # Built by a Python without FTS5 and opened by one with it: add
            # the full-text table over the rows already there.
            for stmt in _FTS:
                conn.execute(stmt)
            conn.execute("INSERT INTO artifacts_fts(artifacts_fts) "
                         "VALUES ('rebuild')")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def connect(root: str, *, timeout: float = 2.0):
    """An open connection to the store's index, schema in place.

    Raises IndexUnavailable for anything that stops it — no sqlite3, a
    read-only store, a file that is not a database. A file that is not a
    database is REMOVED first (it is a cache): the next call starts clean.
    """
    if sqlite3 is None:
        raise IndexUnavailable("this Python has no sqlite3 module")
    folder = os.path.join(root, INDEX_DIR)
    path = db_path(root)
    try:
        if not os.path.isdir(root):
            os.makedirs(root, mode=0o700, exist_ok=True)
        if not real_dir(folder):
            raise IndexUnavailable(
                f"cannot create the index: {folder} is not a directory")
        for suffix in ("", "-wal", "-shm"):
            # The same rule one level down: SQLite opens whatever these
            # names resolve to.
            if os.path.islink(path + suffix):
                os.unlink(path + suffix)
        if not os.path.exists(path):
            # Created 0600 BEFORE sqlite opens it; the -wal and -shm files
            # sqlite adds take their mode from this one.
            os.close(os.open(path, os.O_RDWR | os.O_CREAT | _NOFOLLOW, 0o600))
    except OSError as e:
        raise IndexUnavailable(f"cannot create the index: {e}")
    conn = None
    try:
        conn = sqlite3.connect(path, timeout=timeout, isolation_level=None)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        _ensure_schema(conn)
        return conn
    except sqlite3.DatabaseError as e:
        if conn is not None:
            conn.close()
        if is_corrupt(e):
            wipe(root)
        raise IndexUnavailable(f"index unusable: {e}")
    except BaseException:
        if conn is not None:
            conn.close()
        raise


def is_corrupt(exc) -> bool:
    """Is this SQLite saying the FILE is damaged (as opposed to busy, full
    or read-only)? A damaged cache has one repair: delete it."""
    if sqlite3 is None or not isinstance(exc, sqlite3.DatabaseError):
        return False
    text = str(exc).lower()
    return any(mark in text for mark in (
        "malformed", "not a database", "disk image", "corrupt"))


def healthy(conn) -> bool:
    """SQLite's own quick structural check of the file. False for damage a
    query has not happened to run into yet."""
    try:
        rows = conn.execute("PRAGMA quick_check(1)").fetchall()
    except sqlite3.DatabaseError:
        return False
    return [r[0] for r in rows] == ["ok"]


def wipe(root: str) -> None:
    """Delete the index files. Always safe: it is a cache of the store."""
    base = db_path(root)
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            os.unlink(base + suffix)
        except OSError:
            pass


def get_kv(conn, key: str):
    row = conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def set_kv(conn, key: str, value: str) -> None:
    conn.execute("INSERT INTO kv(key, value) VALUES (?, ?) ON CONFLICT(key) "
                 "DO UPDATE SET value=excluded.value", (key, str(value)))


def stamps(conn) -> dict:
    return dict(conn.execute("SELECT name, stamp FROM artifacts").fetchall())


def text_key(conn, name: str):
    row = conn.execute("SELECT text_key FROM artifacts WHERE name=?",
                       (name,)).fetchone()
    return row[0] if row else None


def _wrap(items) -> str:
    seen = []
    for item in items or []:
        if isinstance(item, str) and item and SEP not in item \
                and item not in seen:
            seen.append(item)
    return SEP + SEP.join(seen) + SEP if seen else ""


def upsert(conn, rec: dict, body=None) -> None:
    """Insert or refresh one artifact's rows. `body` None keeps the text
    already indexed (a pin or a tag change does not re-read the page)."""
    title = rec.get("title") or ""
    description = rec.get("description") or ""
    tags_text = " ".join(rec.get("tags") or [])
    row = rec.get("row") or "{}"
    flat = (rec["id"], rec["stamp"], 1 if rec.get("ok", True) else 0,
            rec.get("owner") or "", rec.get("visibility") or "private",
            1 if rec.get("pinned") else 0, rec.get("updated_at") or "",
            rec.get("meta_lc") or "", _wrap(rec.get("tags")),
            _wrap(rec.get("sessions")))
    old = conn.execute(
        "SELECT a.rid, d.title, d.description, d.tags_text, d.row "
        "FROM artifacts a LEFT JOIN docs d ON d.rid = a.rid "
        "WHERE a.name=?", (rec["name"],)).fetchone()
    if old is None:
        rid = conn.execute(
            "INSERT INTO artifacts(name, id, stamp, ok, owner, visibility, "
            "pinned, updated_at, meta_lc, tags, sessions, text_key) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (rec["name"],) + flat + (rec.get("text_key") or "",)).lastrowid
        conn.execute(
            "INSERT INTO docs(rid, row, title, description, tags_text, body) "
            "VALUES (?,?,?,?,?,?)",
            (rid, row, title, description, tags_text, body or ""))
        return
    rid = old[0]
    conn.execute(
        "UPDATE artifacts SET id=?, stamp=?, ok=?, owner=?, visibility=?, "
        "pinned=?, updated_at=?, meta_lc=?, tags=?, sessions=? WHERE rid=?",
        flat + (rid,))
    if old[4] is None:                  # an artifacts row with no docs row
        conn.execute(
            "INSERT INTO docs(rid, row, title, description, tags_text, body) "
            "VALUES (?,?,?,?,?,?)",
            (rid, row, title, description, tags_text, body or ""))
        if body is not None:
            conn.execute("UPDATE artifacts SET text_key=? WHERE rid=?",
                         (rec.get("text_key") or "", rid))
        return
    if body is not None:
        conn.execute(
            "UPDATE docs SET row=?, title=?, description=?, tags_text=?, "
            "body=? WHERE rid=?",
            (row, title, description, tags_text, body, rid))
        conn.execute("UPDATE artifacts SET text_key=? WHERE rid=?",
                     (rec.get("text_key") or "", rid))
    elif (title, description, tags_text) != tuple(old[1:4]):
        conn.execute(
            "UPDATE docs SET row=?, title=?, description=?, tags_text=? "
            "WHERE rid=?", (row, title, description, tags_text, rid))
    elif row != old[4]:
        conn.execute("UPDATE docs SET row=? WHERE rid=?", (row, rid))


def delete(conn, name: str) -> None:
    hit = conn.execute("SELECT rid FROM artifacts WHERE name=?",
                       (name,)).fetchone()
    if hit is not None:
        conn.execute("DELETE FROM docs WHERE rid=?", (hit[0],))
        conn.execute("DELETE FROM artifacts WHERE rid=?", (hit[0],))


def clear(conn) -> None:
    """Empty the index and mark it NOT BUILT (a full rebuild starts here),
    in ONE transaction.

    These were three autocommitted statements. Between the first and the
    second every artifact had its `artifacts` row and no `docs` row; between
    the second and the third the index was empty and still said built. A
    reader in either gap answered from it: rows of `{}` out of the API and a
    500 out of the gallery, under `reindex --full` (second review,
    2026-11-29). Now a reader sees the index before this, or an index that
    says it is not built — and then it walks the store."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM docs")
        conn.execute("DELETE FROM artifacts")
        set_kv(conn, "built", "0")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def count(conn) -> int:
    return int(conn.execute(
        "SELECT COUNT(*) FROM artifacts WHERE ok=1").fetchone()[0])


def bodies(conn, names) -> dict:
    names = list(names)
    if not names:
        return {}
    marks = ",".join("?" * len(names))
    return dict(conn.execute(
        f"SELECT a.name, d.body FROM artifacts a JOIN docs d ON d.rid = a.rid "
        f"WHERE a.name IN ({marks})", names).fetchall())


def _bounded(value, default: int, top: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(n, top))


def search(conn, *, viewer=None, admin=False, owner=None, session=None,
           tag=None, query=None, visibility=None, since=None, until=None,
           pinned_first=False, sort="recent", limit=25, offset=0,
           every=None):
    """(candidates, total, engine).

    candidates  [(name, row_json, stamp)] for one page, in order. row_json
                is None for a row whose `docs` half is missing: the caller
                builds that row from the record on disk.
    total       how many rows the same filters admit.
    engine      "fts5" | "scan" (substring over the same text) | "" (no query).

    every       a list to FILL with (name, stamp) for every row the filters
                admit — all `total` of them, not one page. It is how the
                caller checks, with one stat each, that the total counts no
                row that changed on disk since it was indexed.

    `viewer`, `owner` and `tag` arrive NORMALIZED by the caller, which owns
    those rules; viewer None means "no visibility filter" (the rig's own
    housekeeping), exactly as in artifact._rows. The visibility clause mirrors
    artifact.can_view — and the caller re-checks every candidate against the
    record on disk, so this clause is for speed and honest totals, never the
    last word.
    """
    where, args = ["a.ok = 1"], []
    if viewer is not None and not admin:
        # A row with no recorded owner is the rig's (artifact.can_view,
        # U078-2): only the rig principal itself, or an admin, sees it.
        where.append("(a.visibility = 'tailnet' OR a.owner = ? "
                     "OR (a.owner = '' AND ? = 'rig'))")
        args.extend((viewer, viewer))
    if owner is not None:
        where.append("a.owner = ?")
        args.append(owner)
    if visibility:
        where.append("a.visibility = ?")
        args.append(visibility)
    if session:
        where.append("instr(a.sessions, ?) > 0")
        args.append(SEP + session + SEP)
    if tag:
        where.append("instr(a.tags, ?) > 0")
        args.append(SEP + tag + SEP)
    if since:
        where.append("a.updated_at >= ?")
        args.append(since)
    if until:
        where.append("a.updated_at < ?")
        args.append(until + "~")          # "~" sorts after every time-of-day
    join, engine, ranked = "", "", False
    q = str(query or "").strip().lower()
    if q:
        terms = parse_query(q)
        if terms and has_fts(conn) and fts5_available():
            engine, ranked = "fts5", True
            # The matches go into a temp table FIRST. Joined as a subquery,
            # SQLite ran the MATCH once per artifact row — 10,000 full-text
            # probes, half a second, for a query whose own cost is under a
            # millisecond (measured). A title hit outweighs a body hit 10:1.
            conn.execute("CREATE TEMP TABLE IF NOT EXISTS hit("
                         "rid INTEGER PRIMARY KEY, rank REAL)")
            conn.execute("DELETE FROM hit")
            conn.execute(
                "INSERT INTO hit SELECT rowid, "
                "bm25(artifacts_fts, 10.0, 4.0, 4.0, 1.0) "
                "FROM artifacts_fts WHERE artifacts_fts MATCH ?",
                (_fts_match(terms),))
            join = "LEFT JOIN temp.hit f ON f.rid = a.rid"
            where.append("(f.rid IS NOT NULL OR instr(a.meta_lc, ?) > 0)")
            args.append(q)
        elif terms:
            # No FTS5 in this SQLite: the same text, searched by substring.
            # Slower (it reads every page's text) and unranked, same answers
            # otherwise. Also via the temp table, so it runs once.
            engine = "scan"
            hay = ("(d.title || ' ' || d.description || ' ' || d.tags_text "
                   "|| ' ' || d.body)")
            each = " AND ".join(f"{hay} LIKE ? ESCAPE '\\'" for _ in terms)
            conn.execute("CREATE TEMP TABLE IF NOT EXISTS hit("
                         "rid INTEGER PRIMARY KEY, rank REAL)")
            conn.execute("DELETE FROM hit")
            conn.execute(f"INSERT INTO hit SELECT d.rid, 0 FROM docs d "
                         f"WHERE {each}", [_like(text) for text, _ in terms])
            join = "LEFT JOIN temp.hit f ON f.rid = a.rid"
            where.append("(f.rid IS NOT NULL OR instr(a.meta_lc, ?) > 0)")
            args.append(q)
        else:
            engine = "fts5" if has_fts(conn) and fts5_available() else "scan"
            where.append("instr(a.meta_lc, ?) > 0")
            args.append(q)
    clause = " AND ".join(where)
    total = int(conn.execute(
        f"SELECT COUNT(*) FROM artifacts a {join} WHERE {clause}",
        args).fetchone()[0])
    recent = "a.updated_at DESC, a.id DESC"
    if ranked and sort == "relevance":
        order = f"(f.rid IS NULL), f.rank, {recent}"
    elif pinned_first:
        order = f"a.pinned DESC, {recent}"
    else:
        order = recent
    lim = _bounded(limit, 25, MAX_OFFSET)
    found = conn.execute(
        f"SELECT a.rid, a.name, a.stamp FROM artifacts a {join} "
        f"WHERE {clause} ORDER BY {order} LIMIT ? OFFSET ?",
        args + [lim if lim > 0 else -1,
                _bounded(offset, 0, MAX_OFFSET)]).fetchall()
    rows = {}
    for at in range(0, len(found), 500):
        chunk = [r[0] for r in found[at:at + 500]]
        rows.update(conn.execute(
            f"SELECT rid, row FROM docs WHERE rid IN "
            f"({','.join('?' * len(chunk))})", chunk).fetchall())
    page = [(name, rows.get(rid), stamp) for rid, name, stamp in found]
    if every is not None:
        every.extend(conn.execute(
            f"SELECT a.name, a.stamp FROM artifacts a {join} "
            f"WHERE {clause}", args).fetchall())
    return page, total, engine
