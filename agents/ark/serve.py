"""beast-ark serve: one read-only HTTP server over a drive. docs/BEAST_ARK.md §9.

    /                       an index of what is on the drive, and the client lines
    /files/… /git/… /oci/… /pkgs/…   the stored files (Range supported), ONLY
                            paths ark.lock lists — the stage, and anything
                            planted on the drive after the fact, is never served
    /ark.lock /SHA256SUMS /ARK.md /catalog.toml
    /v2/…                   an OCI distribution registry, PULL ONLY, answered
                            straight out of the *.oci.tar archives (no copy,
                            no daemon): docker, podman, containerd, k3s and
                            kind pull from it by tag or by the pinned digest
    /pypi/simple/…          a PEP 503 index over the stored wheels, hash-tagged
    /npm/…                  an npm registry (packuments built from the stored
                            package-lock.json) for the stored npm sets
    /goproxy/…              a GOPROXY over the stored go module trees

Only a REGULAR file that resolves inside the drive is ever opened: a
lock-listed path that has been swapped for a symlink (to ~/.ssh, or to
.run/clients.json) answers 404, never the file it points at. One archive
that is missing or unreadable is skipped with a warning; the rest of the
drive is still served.

Bound to 127.0.0.1 unless told otherwise; `--tailnet` binds this box's
Tailscale address so the other boxes reach it and the LAN does not. No
write method exists. Every response is software that is already public, so
there is no auth; the bind address is the boundary.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote, urlsplit

from . import oci, store as S

try:                                    # agents/brand/: the look every OpenBeast page shares
    import brand
except ImportError:                     # ark copied somewhere on its own: a plain index still works
    brand = None

TOP = ("ark.lock", "SHA256SUMS", "ARK.md", "catalog.toml", "tool/docs/BEAST_ARK.md")

# The index page's own few rules, on the brand's tokens (docs/BRAND.md). One page, no CSP,
# so the kit and the icon are inline; the fonts are the kit's fallback stacks.
_INDEX_CSS = (
    "body{margin:0 auto;max-width:980px;padding:16px;background:var(--void);color:var(--text);"
    "font:15px/1.55 var(--sans);-webkit-text-size-adjust:100%}"
    "header.top{padding:4px 0 20px}.section-head{margin-bottom:12px}"
    "p{color:var(--muted);margin:0 0 14px}a{color:var(--phosphor);text-underline-offset:.18em}"
    "pre{padding:14px 16px;overflow-x:auto;color:var(--text);font:12.5px/1.6 var(--mono)}"
    "ul{margin:16px 0 0;padding:0;list-style:none;display:flex;flex-wrap:wrap;gap:6px}"
    "li.pill{color:var(--text)}")


def _index_head() -> str:
    """The <head> extras: the brand kit and its glyph, or nothing when the kit is not beside ark."""
    if brand is None:
        return ""
    try:
        return (f'<link rel="icon" href="{html.escape(brand.favicon_data_uri())}" type="image/svg+xml">'
                f'<meta name="theme-color" content="{brand.THEME_COLOR}">'
                f"<style>{brand.style()}\n{_INDEX_CSS}</style>")
    except OSError:
        return ""


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def open_regular(root: str, path: str):
    """-> (binary file, size) for a regular file that resolves inside `root`,
    else None. The last component is opened with O_NOFOLLOW and re-checked
    with fstat, so a symlink swapped in after the realpath check still fails."""
    r = os.path.realpath(root)
    real = os.path.realpath(path)
    if not real.startswith(r + os.sep):
        return None
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        return None
    return os.fdopen(fd, "rb"), st.st_size


class Index:
    """Everything the server can answer, built once from ark.lock."""

    def __init__(self, drive: S.Drive):
        self.drive = drive
        self.lock = drive.read_lock()
        self.paths = set(TOP)
        self.repos: Dict[str, List[oci.OciArchive]] = {}
        self.wheels: Dict[str, List[Tuple[str, str]]] = {}
        self.npm: Dict[str, Dict[str, dict]] = {}
        self.goproxy: List[str] = []
        self.skipped: List[str] = []
        self._lk = threading.Lock()
        for key, it in self.lock["items"].items():
            for f in it.get("files", []):
                try:                                # a tampered lock naming ../x: skipped, never served
                    self.paths.add(S.safe_rel(str(f.get("path", ""))))
                except S.StoreError as e:
                    self.skipped.append(f"{key}: {e}")
                    sys.stderr.write(f"  warning: not serving a file of {key}: {e}\n")
            k = it.get("kind")
            if k == "oci":
                arc = self._open_archive(it)
                if arc:
                    self.repos.setdefault(oci.repo_path(it["image"]), []).append(arc)
            elif k == "pip":
                for f in it["files"]:
                    fn = os.path.basename(f["path"])
                    if fn.endswith((".whl", ".tar.gz", ".zip")):
                        proj = fn.split("-", 1)[0] if fn.endswith(".whl") else fn.rsplit("-", 1)[0]
                        self.wheels.setdefault(_norm(proj), []).append((f["path"], f["sha256"]))
            elif k == "npm":
                self._add_npm(it)
            elif k == "gomod":
                self.goproxy.append(it["primary"])

    def _open_archive(self, it: dict) -> Optional[oci.OciArchive]:
        """One bad archive (deleted to free space, truncated, swapped for a
        link) must not take the whole offline vault down with it."""
        rel = str(it.get("primary", ""))
        try:
            p = self.drive.p(rel)
            got = open_regular(self.drive.root, p)
            if not got:
                raise OSError("missing, not a regular file, or outside the drive")
            got[0].close()
            return oci.OciArchive(p)
        except (OSError, S.StoreError, tarfile.TarError, ValueError, KeyError, IndexError, TypeError) as e:
            self.skipped.append(rel)
            sys.stderr.write(f"  warning: not serving {rel}: {e}\n")
            return None

    def _add_npm(self, it: dict) -> None:
        d = it["primary"]
        try:
            got = open_regular(self.drive.root, self.drive.p(f"{d}/package-lock.json"))
            if not got:
                return
            with got[0] as f:
                pl = json.loads(f.read().decode("utf-8"))
        except (OSError, ValueError, S.StoreError):
            return
        stored = {os.path.basename(f["path"]): f["path"] for f in it["files"] if "/tarballs/" in f["path"]}
        for path, meta in (pl.get("packages") or {}).items():
            if not path or not meta.get("resolved"):
                continue
            name = meta.get("name") or path.split("node_modules/")[-1]
            fn = os.path.basename(meta["resolved"].split("?")[0])
            scope = name.split("/")[0] if name.startswith("@") else ""
            rel = stored.get((scope + "__" if scope else "") + fn)
            if not rel:
                continue
            doc = {k: meta[k] for k in ("dependencies", "optionalDependencies", "peerDependencies",
                                        "bin", "engines", "os", "cpu") if k in meta}
            doc.update({"name": name, "version": meta["version"],
                        "dist": {"tarball": rel, "integrity": meta.get("integrity", "")}})
            self.npm.setdefault(name, {})[meta["version"]] = doc

    def find_manifest(self, repo: str, ref: str) -> Optional[Tuple[bytes, str, str]]:
        for arc in self.repos.get(repo, []):
            with self._lk:
                if ref == arc.tag or ref == arc.digest:
                    return arc.blob(arc.digest), arc.media_type, arc.digest
                if ref.startswith("sha256:") and arc.has(ref):
                    top = json.loads(arc.blob(arc.digest))
                    for d in top.get("manifests", []):
                        if d["digest"] == ref:
                            return arc.blob(ref), d.get("mediaType", oci.MANIFEST_TYPES[0]), ref
        return None

    def find_blob(self, repo: str, digest: str) -> Optional[oci.OciArchive]:
        for arc in self.repos.get(repo, []):
            if arc.has(digest):
                return arc
        return None


def make_handler(ix: Index):
    class H(BaseHTTPRequestHandler):
        server_version = "beast-ark"
        sys_version = ""
        # Keep-alive: pip and go fetch hundreds of small files, and a new TCP
        # connection per file costs a tailnet round trip each. Every reply
        # carries a Content-Length; anything that cannot keep that promise
        # (a short read, an unread request body) closes the connection.
        protocol_version = "HTTP/1.1"
        timeout = 60                           # an idle keep-alive client frees its thread

        def log_message(self, fmt, *args):     # one quiet line, no headers (no secrets to leak, but still)
            sys.stderr.write(f"  {self.address_string()} {fmt % args}\n")

        def _send(self, code: int, body: bytes = b"", ctype: str = "text/plain; charset=utf-8", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, obj, code=200, extra=None):
            self._send(code, json.dumps(obj).encode(), "application/json", extra)

        def do_POST(self):  # noqa: N802
            # the body is never read, so this connection cannot carry another request
            self._send(405, b"beast-ark serve is read-only\n", extra={"Connection": "close"})

        do_PUT = do_PATCH = do_DELETE = do_POST

        def do_HEAD(self):  # noqa: N802
            self.do_GET()

        def do_GET(self):  # noqa: N802
            path = unquote(urlsplit(self.path).path)
            try:
                if path in ("/", "/index.html"):
                    return self._index()
                if path == "/healthz":
                    return self._send(200, b"ok\n")
                if path == "/v2" or path.startswith("/v2/"):
                    return self._v2(path)
                if path.startswith("/pypi/simple"):
                    return self._pypi(path)
                if path.startswith("/npm/"):
                    return self._npm(path[5:])
                if path.startswith("/goproxy/"):
                    return self._goproxy(path[len("/goproxy/"):])
                return self._file(path.lstrip("/"))
            except (BrokenPipeError, ConnectionResetError):   # the client went away mid-answer
                return None
            except S.StoreError:                    # a path the drive refuses: not on this drive
                return self._send(404, b"not on this drive\n")

        # -- static ----------------------------------------------------------
        def _file(self, rel: str, ctype: str = "application/octet-stream"):
            if rel not in ix.paths:
                return self._send(404, b"not on this drive\n")
            got = open_regular(ix.drive.root, ix.drive.p(rel))
            if not got:
                return self._send(404, b"listed in ark.lock but missing from the drive (or not a regular file)\n")
            f, size = got
            with f:
                return self._stream(f, size, rel, ctype)

        def _stream(self, f, size: int, rel: str, ctype: str):
            start, end = 0, size - 1
            rng = self.headers.get("Range", "")
            m = re.fullmatch(r"bytes=(\d+)-(\d*)", rng.strip())
            if m:
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
                if start >= size or end < start:      # unsatisfiable, or last < first (RFC 9110 §14.1.1)
                    return self._send(416, b"", extra={"Content-Range": f"bytes */{size}"})
                end = min(end, size - 1)
            if rel.endswith((".md", ".lock", ".toml")) or rel == "SHA256SUMS":
                ctype = "text/plain; charset=utf-8"
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if m:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return None
            f.seek(start)
            left = end - start + 1
            while left > 0:
                b = f.read(min(1 << 20, left))
                if not b:
                    break
                self.wfile.write(b)
                left -= len(b)
            if left > 0:
                self.close_connection = True       # the file shrank under us: the length is now a lie
            return None

        def _base(self) -> str:
            return f"http://{self.headers.get('Host') or 'localhost'}"

        def _index(self):
            items = ix.lock["items"]
            ents = sorted({v["entry"] for v in items.values()})
            raw = self.headers.get("Host") or "HOST:PORT"
            host = html.escape(raw)
            # pip ignores a plain-http index on a host not marked trusted; the
            # flag takes the host without the port ([v6] keeps its brackets)
            hostname = html.escape(raw.rsplit(":", 1)[0] if not raw.endswith("]") else raw)
            rows = "".join(f'<li class="pill">{html.escape(e)}</li>' for e in ents)
            body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>beast-ark</title>{_index_head()}</head><body>
<header class="top"><a class="brand" href="/"><span class="brand-mark" aria-hidden="true">OB</span><span class="brand-name">OPENBEAST</span><span class="brand-sub">beast-ark</span></a></header>
<div class="section-head"><p class="eyebrow">Cold storage, served read-only</p><h1>beast-ark</h1></div>
<p>{len(items)} items, {len(ents)} entries. Read-only. <a href="/ARK.md">ARK.md</a> ·
<a href="/ark.lock">ark.lock</a> · <a href="/SHA256SUMS">SHA256SUMS</a> · <a href="/pypi/simple/">pypi</a> ·
<a href="/tool/docs/BEAST_ARK.md">the full guide</a></p>
<pre class="panel">
images   docker pull {host}/library/postgres:TAG      (add "{host}" to insecure-registries,
         or a k3s/containerd mirror: see docs/BEAST_ARK.md §9.2)
pip      pip install --index-url http://{host}/pypi/simple/ --trusted-host {hostname} PACKAGE
npm      npm install --registry http://{host}/npm/ PACKAGE
go       GOPROXY=http://{host}/goproxy GOSUMDB=off go build ./...
files    curl -O http://{host}/files/ENTRY/VERSION/PLATFORM/FILE
</pre><ul>{rows}</ul></body></html>"""
            return self._send(200, body.encode(), "text/html; charset=utf-8")

        # -- registry --------------------------------------------------------
        def _v2(self, path: str):
            hdr = {"Docker-Distribution-API-Version": "registry/2.0"}
            if path in ("/v2", "/v2/"):
                return self._json({}, extra=hdr)
            if path == "/v2/_catalog":
                return self._json({"repositories": sorted(ix.repos)}, extra=hdr)
            m = re.fullmatch(r"/v2/(.+)/(manifests|blobs|tags)/(.+)", path)
            if not m:
                return self._json({"errors": [{"code": "NAME_UNKNOWN"}]}, 404, hdr)
            repo, what, ref = m.groups()
            if what == "tags":
                arcs = ix.repos.get(repo)
                if not arcs:
                    return self._json({"errors": [{"code": "NAME_UNKNOWN"}]}, 404, hdr)
                return self._json({"name": repo, "tags": sorted({a.tag for a in arcs})}, extra=hdr)
            if what == "manifests":
                hit = ix.find_manifest(repo, ref)
                if not hit:
                    return self._json({"errors": [{"code": "MANIFEST_UNKNOWN",
                                                   "message": "not archived on this drive"}]}, 404, hdr)
                body, mt, dig = hit
                return self._send(200, body, mt, dict(hdr, **{"Docker-Content-Digest": dig}))
            arc = ix.find_blob(repo, ref)
            if not arc:
                return self._json({"errors": [{"code": "BLOB_UNKNOWN"}]}, 404, hdr)
            mem = arc.member(ref)
            got = open_regular(ix.drive.root, arc.path)
            if not got:
                return self._json({"errors": [{"code": "BLOB_UNKNOWN"}]}, 404, hdr)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(mem.size))
            self.send_header("Docker-Content-Digest", ref)
            for k, v in hdr.items():
                self.send_header(k, v)
            self.end_headers()
            # The archive is an uncompressed tar: a blob is one contiguous
            # byte range, read through a handle of this request's own.
            with got[0] as f:
                if self.command == "HEAD":
                    return None
                f.seek(mem.offset_data)
                left = mem.size
                while left > 0:
                    b = f.read(min(1 << 20, left))
                    if not b:
                        break
                    self.wfile.write(b)
                    left -= len(b)
                if left > 0:
                    self.close_connection = True
            return None

        # -- pip -------------------------------------------------------------
        def _pypi(self, path: str):
            rest = path[len("/pypi/simple"):].strip("/")
            if not rest:
                links = "".join(f'<a href="/pypi/simple/{html.escape(p)}/">{html.escape(p)}</a><br>\n'
                                for p in sorted(ix.wheels))
                return self._send(200, f"<!doctype html><html><body>\n{links}</body></html>".encode(), "text/html")
            files = ix.wheels.get(_norm(rest))
            if not files:
                return self._send(404, b"no such project on this drive\n")
            links = "".join(f'<a href="/{html.escape(p)}#sha256={html.escape(h)}">{html.escape(os.path.basename(p))}</a><br>\n'
                            for p, h in sorted(set(files)))
            return self._send(200, f"<!doctype html><html><body>\n{links}</body></html>".encode(), "text/html")

        # -- npm -------------------------------------------------------------
        def _npm(self, name: str):
            name = name.strip("/")
            if name in ix.paths:                       # a tarball, by its drive path
                return self._file(name)
            vers = ix.npm.get(name)
            if not vers:
                return self._json({"error": "not on this drive"}, 404)
            base = self._base()
            out = {}
            for v, doc in vers.items():
                d = json.loads(json.dumps(doc))
                d["dist"]["tarball"] = f"{base}/npm/{doc['dist']['tarball']}"
                out[v] = d
            latest = npm_latest(out)
            return self._json({"name": name, "versions": out, "dist-tags": {"latest": latest}})

        # -- go --------------------------------------------------------------
        def _goproxy(self, rel: str):
            for base in ix.goproxy:
                cand = f"{base}/{rel}"
                if cand in ix.paths:
                    return self._file(cand, "text/plain; charset=utf-8" if rel.endswith(
                        ("/list", ".info", ".mod")) else "application/zip")
            return self._send(404, b"not found\n")

    return H


def _semver_key(v: str):
    """semver precedence: the numeric core, then a release above any of its
    prereleases (1.2.0 > 1.2.0-rc.1), then the prerelease identifiers
    (numeric below alphanumeric). Build metadata (+…) is ignored."""
    core, _, pre = v.split("+", 1)[0].partition("-")
    nums = [(0, int(p)) if p.isdigit() else (1, p) for p in core.split(".")]
    ids = [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")] if pre else []
    return (nums, 0 if pre else 1, ids)


def npm_latest(versions) -> str:
    """dist-tags.latest: the highest release; a prerelease only when the set
    holds nothing else (npm's own `latest` never moves to a prerelease)."""
    vs = list(versions)
    rel = [v for v in vs if "-" not in v.split("+", 1)[0]]
    return max(rel or vs, key=_semver_key)


def tailnet_ip() -> str:
    ts = shutil.which("tailscale")
    if not ts:
        raise RuntimeError("--tailnet needs the tailscale CLI on this box")
    r = subprocess.run([ts, "ip", "-4"], capture_output=True, text=True, timeout=10)
    ip = (r.stdout.split() or [""])[0]
    if r.returncode != 0 or not re.fullmatch(r"100\.\d+\.\d+\.\d+", ip):
        raise RuntimeError("tailscale has no IPv4 address here (is it up?)")
    return ip


def serve(drive: S.Drive, bind: str, port: int, ready=None) -> ThreadingHTTPServer:
    ix = Index(drive)
    httpd = ThreadingHTTPServer((bind, port), make_handler(ix))
    httpd.daemon_threads = True
    if ready:
        ready(httpd, ix)
    return httpd
