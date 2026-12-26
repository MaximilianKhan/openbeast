"""Crawl one source into the mirror (sync), or fetch one page now (live).

Sync is incremental and resumable:

  * a page checked within `refresh_days` is not requested again — its stored
    links still feed the frontier, so repeated small syncs walk DEEPER instead
    of re-checking the same first N pages;
  * a page older than that is re-requested CONDITIONALLY (If-None-Match /
    If-Modified-Since from the manifest). 304, or a 200 whose rendered
    markdown hashes the same, rewrites nothing — only checked_at moves;
  * the frontier is saved in the manifest every few pages and on the way out,
    so an interrupted sync (^C, a dead network, --max-pages) resumes where it
    stopped — the page in flight and every transient failure (transport
    error, HTTP 5xx / 429) included. An unreachable robots.txt, or
    MAX_CONSECUTIVE_FAILURES transient failures in a row, STOPS the sync
    (SyncAborted) with the queue intact rather than draining it as
    "refused". A sync that empties its frontier is `complete`.

Politeness: one request at a time, `delay` seconds apart per host (robots
Crawl-delay wins when larger), robots.txt checked for the URL we request AND
the human page it stands for, and our own User-Agent. Nothing outside the
source's hosts, ever; a redirect on those hosts is held to the source's
scope and robots.txt too (redirect_page).

One writer per source: sync and live --save take the source's lock
(Store.lock) and fail fast with "in progress" rather than wait, so two
writers never overwrite each other's manifest.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
from collections import deque
from typing import Callable, Optional

from . import config as C
from . import docc
from . import htmlmd as H
from . import net
from . import urls as U
from .store import SourceBusy, Store, age_days, doc_id, now_iso

SAVE_EVERY = 10
MAX_CONSECUTIVE_FAILURES = 5        # transient failures in a row = the network is down: stop


class SyncError(Exception):
    pass


class SyncAborted(SyncError):
    """Stopped for an outage (robots.txt unreachable, the network failing
    over and over). Nothing was dropped: the queue is saved for a resume."""


def terms_gate(src: C.Source, m: dict, accept_terms: bool) -> None:
    """The copying decision for a `requires_ack` source is the operator's,
    made once, explicitly, and recorded in the manifest. Every path that
    WRITES a page into the mirror (sync, live --save) goes through here.
    Raises SyncError when it was never made; records it when made now."""
    if not src.requires_ack or m.get("terms_accepted_at"):
        return
    if not accept_terms:
        raise SyncError(
            f"{src.title}: the publisher's terms restrict copying.\n  {src.license}\n"
            f"  Re-run with --accept-terms to mirror it for your own use on your own "
            f"machines (recorded in the manifest).")
    m["terms_accepted_at"] = now_iso()


def page_url(src: C.Source, url: str) -> str:
    """The ONE spelling a page of `src` is keyed by, or "" when the URL has
    no safe spelling. On top of the normalizer (agents/docs/urls.py):

      * http:// becomes https:// when every root of the source is https —
        Android's own markdown links some pages as http://, and the same
        page must not be mirrored twice under two schemes;
      * for the markdown adapter the suffix and a trailing slash go: the
        request is `page.rstrip("/") + suffix` either way, so `/docs/x`,
        `/docs/x/` and `/docs/x.md` are provably one resource;
      * for DocC the query goes: the JSON is chosen by the path alone, so
        `.../uiview?language=objc` and `.../uiview` are one page."""
    if src.adapter == "apple-docc-json":
        u = U.normalize_url(url, drop_query=True)
    else:
        u = H.canonical(url, src.markdown_suffix if src.adapter == "markdown" else "")
    if not u:
        return ""
    if u.startswith("http://") and src.roots and all(r.startswith("https://") for r in src.roots):
        u = "https://" + u[len("http://"):]
    if src.adapter == "markdown":
        head, sep, rest = u.partition("://")
        host, slash, path = rest.partition("/")
        if path.rstrip("/"):
            u = f"{head}{sep}{host}{slash}{path.rstrip('/')}"
    return u


def page_links(src: C.Source, links) -> list:
    """The links of one page worth queueing: in scope, keyed the way
    page_url keys them, and not a file that is plainly not a page (an
    image, an archive, a PDF, a source file a README points at)."""
    out, seen = [], set()
    for u in links:
        u = page_url(src, u)
        if u and u not in seen and src.in_scope(u) and not H.is_asset(u):
            seen.add(u)
            out.append(u)
    return out


def redirect_page(src: C.Source, hop: str) -> str:
    """The in-scope page a redirect hop of `src` stands for, or "" when the
    hop leaves the source's scope (net.Fetcher's `redirect_scope`).

    A DocC request is a JSON URL under /tutorials/data/, which no
    allow_prefix names; its redirect is mapped back to the /documentation/
    page it renders before scope is judged, or every DocC redirect would be
    refused. A hop that is not a DocC JSON URL at all is out of scope."""
    if src.adapter == "apple-docc-json":
        n = U.normalize_url(hop, drop_query=True)
        p = urllib.parse.urlsplit(n) if n else None
        if (not p or not p.path.startswith(docc.DATA_PREFIX + "/documentation/")
                or not p.path.endswith(".json")):
            return ""
        page = f"{p.scheme}://{p.netloc}{p.path[len(docc.DATA_PREFIX):-len('.json')]}"
    else:
        page = page_url(src, hop)
    return page if page and src.in_scope(page) else ""


def fetcher_for(src: C.Source, delay=None, **kw) -> net.Fetcher:
    """The source's Fetcher: its hosts, its delay, its redirect scope."""
    return net.Fetcher(src.hosts, src.delay if delay is None else delay,
                       redirect_scope=lambda hop: redirect_page(src, hop), **kw)


def fetch_url_for(src: C.Source, page: str) -> str:
    if src.adapter == "apple-docc-json":
        return docc.json_url(page)
    if src.adapter == "markdown":
        return page.rstrip("/") + src.markdown_suffix
    return page


def render(src: C.Source, page: str, body: bytes, hints: Optional[dict] = None) -> dict:
    """{title, markdown, links, meta} for one fetched body, by adapter.

    Raises ONLY SyncError: whatever an adapter trips over on one page (a
    JSON body of the wrong shape, schema drift, pathological HTML) makes
    that page an error the crawl counts and moves past — never an
    exception that ends the whole sync."""
    try:
        return _render(src, page, body, hints or {})
    except SyncError:
        raise
    except Exception as e:                          # noqa: BLE001 — one page, not the crawl
        raise SyncError(f"{page}: cannot render ({type(e).__name__}: {e})") from None


def _render(src: C.Source, page: str, body: bytes, hints: dict) -> dict:
    text = body.decode("utf-8", "replace")
    if src.adapter == "apple-docc-json":
        try:
            doc = json.loads(text)
        except ValueError as e:
            raise SyncError(f"{page}: not DocC JSON ({e})") from None
        if not isinstance(doc, dict):
            raise SyncError(f"{page}: not a DocC RenderNode (a JSON {type(doc).__name__})")
        title, md = docc.to_markdown(doc, page)
        s = docc.summary(doc)
        return {"title": title, "markdown": md, "links": docc.links(doc, page),
                "meta": {"kind": s["kind"], "deprecated": s["deprecated"]}}
    if src.adapter == "markdown":
        # No H1 and no index title (Android's .md.txt files have neither):
        # name the page after its URL rather than "(untitled)".
        r = H.clean_markdown(text, hints.get("title", "") or H.title_from_url(page),
                             hints.get("description", ""))
        return {"title": r["title"], "markdown": r["markdown"],
                "links": H.markdown_links(text, page, src.markdown_suffix), "meta": {}}
    root = H.parse(text)                           # parsed ONCE for both passes
    r = H.html_to_markdown(text, src.content_selectors, src.strip_selectors, root=root)
    return {"title": r["title"], "markdown": r["markdown"], "links": H.html_links(text, page, root=root),
            "meta": {"page_updated": r["updated"]}}


def _discover(src, fetcher, log) -> tuple:
    """(seed URLs, {url: hints}) from llms.txt / sitemap discovery."""
    if src.discovery == "links":
        return [], {}
    try:
        # An index is bigger than a page: Android's reference llms.txt is
        # 9.3 MB and growing (the page cap is 16 MB).
        r = fetcher.get(src.index_url, max_bytes=64 * 1024 * 1024, page=False)
    except (net.FetchError, urllib.error.HTTPError) as e:
        log(f"  ! discovery index {src.index_url}: {e} — falling back to links from the roots")
        return [], {}
    text = r.body.decode("utf-8", "replace")
    if src.discovery == "llms-txt":
        entries = H.llms_index(text, src.index_url, src.markdown_suffix)
        # Hints for the pages this source can mirror only: Android's
        # reference index lists 48,000 pages, and every hint kept is a line
        # of the manifest that each later reader parses.
        keyed = [(page_url(src, u), t, d) for u, t, d in entries]
        scoped = [(u, t, d) for u, t, d in keyed if u and src.in_scope(u)]
        hints = {u: {"title": t, "description": d} for u, t, d in scoped}
        seeds = list(dict.fromkeys(u for u, _t, _d in scoped))
        log(f"  discovery: {len(seeds)} in-scope page(s) of {len(entries)} in {src.index_url}")
        return seeds, hints
    locs, is_index = H.sitemap_locs(text)
    seeds = []
    if is_index:
        for child in locs:
            if not U.host_allowed(src.hosts, child):
                continue
            try:
                c = fetcher.get(child, max_bytes=64 * 1024 * 1024, page=False)
            except (net.FetchError, urllib.error.HTTPError) as e:
                log(f"  ! sitemap {child}: {e}")
                continue
            seeds += [u for u in H.sitemap_locs(c.body.decode("utf-8", "replace"))[0]]
    else:
        seeds = locs
    seeds = [page_url(src, u) for u in seeds]
    seeds = [u for u in dict.fromkeys(seeds) if u and src.in_scope(u) and not H.is_asset(u)]
    log(f"  discovery: {len(seeds)} in-scope page(s) from the sitemap")
    return seeds, {}


def sync(src: C.Source, store: Store, max_pages: Optional[int] = None,
         roots: Optional[list] = None, accept_terms: bool = False, force: bool = False,
         fetcher: Optional[net.Fetcher] = None, log: Callable = print) -> dict:
    """Crawl `src` into `store`. Returns counters; raises SyncError on refusal."""
    reason = C.offline_reason()
    if reason:
        raise SyncError(f"offline: {reason}. A sync needs the internet — build the mirror on "
                        f"a connected box and carry it here: docs.sh pack / docs.sh unpack.")
    try:
        with store.lock(src.name):
            return _sync(src, store, max_pages, roots, accept_terms, force, fetcher, log)
    except SourceBusy as e:
        raise SyncError(str(e)) from None


def _sync(src, store, max_pages, roots, accept_terms, force, fetcher, log) -> dict:
    m = store.load(src.name)
    terms_gate(src, m, accept_terms)
    budget = src.max_pages if max_pages is None else max(0, int(max_pages))
    fetcher = fetcher or fetcher_for(src)
    for r in roots or []:
        if not src.in_scope(r):
            raise SyncError(f"root {r} is outside {src.name}'s scope ({src.allow_prefixes})")
    pages = m["pages"]
    # Resume an interrupted frontier; otherwise start from the roots.
    saved = [tuple(x) for x in m.get("frontier") or [] if isinstance(x, list) and len(x) == 2]
    resumed = bool(saved)
    hints: dict = {}
    if roots:
        # --root jumps the queue; it does not throw away a saved frontier.
        start = [(u, 0) for u in roots] + saved
    elif saved:
        start = saved
    else:
        seeds, hints = _discover(src, fetcher, log)
        start = [(u, 0) for u in src.roots] + [(u, 1) for u in seeds]
    m["hints"] = {**(m.get("hints") or {}), **hints}
    hints = m["hints"]
    # A deque (popleft is O(1); list.pop(0) made a big fresh re-walk
    # quadratic) plus a `queued` set, so a URL linked from a hundred pages is
    # queued once, not a hundred times.
    frontier: deque = deque()
    queued: set = set()
    seen: set = set()

    def enqueue(links, depth):
        for u in links:
            if u not in seen and u not in queued:
                queued.add(u)
                frontier.append((u, depth))

    for u, d in start:
        enqueue([u], d)
    # Pages that failed for a reason that may pass (transport error, HTTP
    # 5xx / 429): kept for the next sync, never silently dropped.
    retry: list = []
    inflight = None                 # the page being processed when an exception escapes
    failures = 0                    # consecutive transient failures
    stats = {"source": src.name, "fetched": 0, "new": 0, "updated": 0, "unchanged": 0,
             "not_modified": 0, "skipped_fresh": 0, "refused": 0, "errors": 0,
             "retry": 0, "requests": 0, "resumed": resumed}
    m["last_sync_started_at"] = now_iso()
    m["sync_complete"] = False
    i = 0

    def transient(url, depth, why):
        nonlocal failures
        stats["errors"] += 1
        stats["retry"] += 1
        retry.append((url, depth))
        failures += 1
        log(f"  ! {why} (kept for the next sync)")
        if failures >= MAX_CONSECUTIVE_FAILURES:
            raise SyncAborted(
                f"{failures} transient failures in a row (last: {why}) — the network or the "
                f"host looks down. Stopped; nothing was dropped: the queue is saved and the "
                f"next sync resumes it.")

    try:
        while frontier:
            inflight = None
            url, depth = frontier.popleft()
            queued.discard(url)
            url = page_url(src, url)
            if not url or url in seen or not src.in_scope(url):
                continue
            seen.add(url)
            inflight = (url, depth)
            rec = pages.get(url)
            fresh = (rec and not force and rec.get("checked_at")
                     and (age_days(rec["checked_at"]) or 0) < src.refresh_days)
            if fresh:
                stats["skipped_fresh"] += 1
                if depth < src.max_depth:
                    enqueue(rec.get("links") or [], depth + 1)
                continue
            if stats["fetched"] >= budget:
                frontier.appendleft((url, depth))
                queued.add(url)
                seen.discard(url)
                inflight = None
                break
            try:
                target = fetch_url_for(src, url)
            except ValueError as e:
                stats["refused"] += 1
                log(f"  - refused  {url}: {e}")
                continue
            rb = fetcher.robots_for(url)
            if rb.unreachable:
                # RFC 9309: an unreachable robots.txt means "crawl nothing" —
                # for NOW. That is an outage, not a verdict on the queued
                # pages: stop, keep every one of them (this page included),
                # and do not call the mirror complete.
                raise SyncAborted(
                    f"robots.txt unreachable ({rb.note}). Stopped; nothing was dropped: "
                    f"the queue is saved and the next sync resumes it.")
            try:
                if not rb.allowed(url):
                    raise net.Refused(f"robots.txt disallows the page {url}")
                stats["fetched"] += 1
                resp = fetcher.get(target, etag=(rec or {}).get("etag", ""),
                                   last_modified=(rec or {}).get("last_modified", ""))
            except net.Refused as e:
                stats["refused"] += 1
                log(f"  - refused  {url}: {e}")
                continue
            except urllib.error.HTTPError as e:
                if e.code >= 500 or e.code == 429:
                    transient(url, depth, f"HTTP {e.code} {target}")
                else:
                    stats["errors"] += 1
                    log(f"  ! HTTP {e.code} {target}")
                continue
            except net.FetchError as e:
                transient(url, depth, str(e))
                continue
            failures = 0
            now = now_iso()
            if resp.status == 304 and rec:
                rec["checked_at"] = now
                stats["not_modified"] += 1
                log(f"  = 304      {url}")
            else:
                try:
                    out = render(src, url, resp.body, hints.get(url))
                except SyncError as e:
                    stats["errors"] += 1
                    log(f"  ! {e}")
                    continue
                prev_sha = (rec or {}).get("sha256")
                meta = {"fetched_from": target, "fetched_at": now, "etag": resp.etag,
                        "last_modified": resp.last_modified, "license": src.license, **out["meta"]}
                links = page_links(src, out["links"])
                if prev_sha and rec and rec.get("file"):
                    # Same rendered bytes = the same page: keep the file (and its
                    # fetched_at) untouched; only the validators and checked_at move.
                    from .store import sha256_bytes  # noqa: PLC0415
                    if sha256_bytes(out["markdown"].encode()) == prev_sha:
                        rec.update({"checked_at": now, "etag": resp.etag or rec.get("etag", ""),
                                    "last_modified": resp.last_modified or rec.get("last_modified", ""),
                                    "links": links})
                        stats["unchanged"] += 1
                        log(f"  = same     {url}")
                        if depth < src.max_depth:
                            enqueue(links, depth + 1)
                        continue
                rel, sha, _changed = store.write_page(src.name, url, out["title"], out["markdown"], meta)
                pages[url] = {"doc_id": doc_id(src.name, url), "file": rel, "title": out["title"],
                              "fetched_from": target, "fetched_at": now, "checked_at": now,
                              "etag": resp.etag, "last_modified": resp.last_modified,
                              "sha256": sha, "links": links, **out["meta"]}
                idx = store.index()
                try:
                    idx.upsert(src.name, url, pages[url]["doc_id"], out["title"], now,
                               store.read_page(src.name, rel))
                finally:
                    idx.close()
                stats["updated" if prev_sha else "new"] += 1
                log(f"  {'~ updated' if prev_sha else '+ new    '} {url}  ({out['title']})")
                rec = pages[url]
            if depth < src.max_depth:
                enqueue((rec or {}).get("links") or [], depth + 1)
            i += 1
            if i % SAVE_EVERY == 0:
                m["frontier"] = [list(x) for x in retry] + [list(x) for x in frontier]
                store.save(src.name, m)
        inflight = None
    finally:
        # Keep everything not finished for a resume: the page in flight when
        # we were stopped (^C, an abort), the transient failures, and the
        # unvisited queue. Drop only what this run actually finished.
        rest, dedup = [], set()
        for u, d in ([inflight] if inflight else []) + retry:
            if u not in dedup:
                dedup.add(u)
                rest.append([u, d])
        for u, d in frontier:
            if u not in seen and u not in dedup and src.in_scope(u):
                dedup.add(u)
                rest.append([u, d])
        m["frontier"] = rest
        # Complete = nothing left to try, transient failures included.
        m["sync_complete"] = not rest
        m["last_sync_at"] = now_iso()
        stats["requests"] = fetcher.requests
        stats["frontier_left"] = len(rest)
        m["robots"] = {h: rb.note for h, rb in fetcher.robots.items()}
        m["last_sync"] = {k: v for k, v in stats.items() if k != "source"}
        store.save(src.name, m)
    stats["pages_total"] = len(pages)
    return stats


# ── live ─────────────────────────────────────────────────────────────────

def source_for_url(sources: dict, url: str) -> Optional[C.Source]:
    for s in sources.values():
        if s.in_scope(page_url(s, url) or url):
            return s
    return None


def guess_docc_url(src: C.Source, symbol: str) -> str:
    """NavigationStack -> <root>/navigationstack; View.navigationTitle(_:) ->
    <root>/view/navigationtitle(_:)."""
    root = src.roots[0].rstrip("/")
    path = "/".join(p for p in symbol.strip().strip("`").split(".") if p)
    return f"{root}/{path.lower()}"


def live(src: C.Source, page: str, fetcher: Optional[net.Fetcher] = None) -> dict:
    """Fetch ONE page now through the source's adapter. Raises SyncError /
    net.Refused / net.FetchError / HTTPError; the caller decides the fallback."""
    reason = C.offline_reason()
    if reason:
        raise SyncError(f"offline: {reason}")
    raw = page
    page = page_url(src, page)
    # Scope, robots and the request all see this one normalized spelling.
    if not page or not src.in_scope(page):
        raise net.Refused(f"{page or raw} is outside {src.name}'s scope")
    # One robots.txt per host per hour across live calls, not one per call.
    fetcher = fetcher or fetcher_for(src, 0.0, robots_cache=net.LIVE_ROBOTS)
    rb = fetcher.robots_for(page)
    if rb.unreachable:
        raise net.FetchError(f"robots.txt unreachable ({rb.note})")
    if not rb.allowed(page):
        raise net.Refused(f"robots.txt disallows {page}")
    try:
        target = fetch_url_for(src, page)
    except ValueError as e:
        raise net.Refused(str(e)) from None
    resp = fetcher.get(target)
    out = render(src, page, resp.body)
    out.update({"url": page, "fetched_from": target, "fetched_at": now_iso(),
                "etag": resp.etag, "last_modified": resp.last_modified, "source": src.name})
    return out


def save_live(src: C.Source, store: Store, out: dict, accept_terms: bool = False) -> str:
    """Write a live result into the mirror, as a sync would have — behind
    the same terms gate (SyncError when the terms were never accepted).
    Under the source's lock, with the manifest re-read under it: raises
    store.SourceBusy while a sync of the source runs."""
    with store.lock(src.name):
        return _save_live(src, store, out, accept_terms)


def _save_live(src: C.Source, store: Store, out: dict, accept_terms: bool) -> str:
    m = store.load(src.name)
    terms_gate(src, m, accept_terms)
    meta = {"fetched_from": out["fetched_from"], "fetched_at": out["fetched_at"],
            "etag": out["etag"], "last_modified": out["last_modified"], "license": src.license,
            **out.get("meta", {})}
    rel, sha, _ = store.write_page(src.name, out["url"], out["title"], out["markdown"], meta)
    m["pages"][out["url"]] = {"doc_id": doc_id(src.name, out["url"]), "file": rel,
                              "title": out["title"], "fetched_from": out["fetched_from"],
                              "fetched_at": out["fetched_at"], "checked_at": out["fetched_at"],
                              "etag": out["etag"], "last_modified": out["last_modified"],
                              "sha256": sha, "links": page_links(src, out["links"]),
                              **out.get("meta", {})}
    store.save(src.name, m)
    idx = store.index()
    try:
        idx.upsert(src.name, out["url"], doc_id(src.name, out["url"]), out["title"],
                   out["fetched_at"], store.read_page(src.name, rel))
    finally:
        idx.close()
    return rel
