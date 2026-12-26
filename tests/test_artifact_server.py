#!/usr/bin/env python3
"""beast-artifact server (agents/artifact_server.py) — isolation, auth, API.

The load-bearing tests here are the two CSP assertions: the exact policy on
/raw/ (model-authored content) and the different, stricter policy on our own
shell and gallery. They pin the strings character for character on purpose —
if someone ever adds `allow-same-origin`, drops `connect-src 'none'`, or
widens the CDN allowlist, this file fails loudly rather than the isolation
quietly disappearing.

The second load-bearing group is the security model
(docs/BEAST_ARTIFACT_PLAN.md as amended after three adversarial reviews).
Each of these tests failed before the fix it names:

  D1   identity is REQUIRED — anonymous is 404 on every route but health,
       and is never more privileged than a caller who names themselves
  D4   the publish body cannot name an owner
  D9   no /docs, /redoc, /openapi.json; every refusal is one flat 404,
       including method-not-allowed and parameter validation
  D10  size and auth run in middleware, before any body is parsed
  D11  /metrics is operator-only, and an unmatched route cannot forge a
       metric series named after the request path
  D12  health is minimal and does not scan the store; limit=0 is clamped
  D16  template substitution is single pass — a title cannot delete the
       iframe's src and sandbox
  D18  a failed second start never overwrites a live server's token
  D23  every version resolution goes through the store's hardened helper:
       eleven ordinary corruptions of meta.json, through every route, are
       the page or a flat 404 — never a 500 for the legitimate owner
  D24  a trailing slash is not a route oracle (the 307 outlived D9)
  D27  refusals cannot grow the audit file without bound
  D29  an ownership refusal is the flat 404; HEAD works on health; two
       identity headers are refused rather than silently resolved
  R2   all FOUR mutations name their owner explicitly — proven with the
       ContextVar taken away, because a ContextVar crossing
       BaseHTTPMiddleware into the threadpool was the only thing gating
       three of them
  R5   the audit budget is per REASON and per WINDOW, the reason is a
       bounded metric label, and a flood of the cheapest refusal cannot
       blind the log to the ambiguous-identity signal
  R6   the provenance id (meta["owner_webui_id"]) is never returned by the
       API — see tests/test_artifact_mcp_tools.py, which can publish one

Also covers:
  - publish → /raw/ round trip, skeleton applied at serve time
  - republish: same URL, v2 current, v1 still served
  - supporting files: content type from the extension, nosniff, traversal 404
  - read auth: unlisted Tailscale-User-Login → 404 on every route
  - a private artifact of another owner → 404; tailnet visibility → 200
  - write auth: POST/PATCH/DELETE without the locality token → 404, with → 201
  - caps rejected with a 400 and a readable message
  - audit log: 0600, one row per request, no HTML inside

Run: pytest tests/test_artifact_server.py
"""
import json
import os
import re
import stat
import socket
import sys
import time

import pytest
from fastapi.testclient import TestClient

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "agents"))

import artifact as store          # noqa: E402
import artifact_server            # noqa: E402
from _artifact_fixtures import (  # noqa: E402
    PAGE, enroll, isolate_artifact_env, local, publish)
MAX = {"Tailscale-User-Login": "max@example.com"}
KID = {"Tailscale-User-Login": "kid@example.com"}
STRANGER = {"Tailscale-User-Login": "nobody@example.com"}

# The body EVERY refusal carries, byte for byte (D9).
FLAT_404 = {"detail": "Not Found"}

# The exact policy /raw/ must carry. Duplicated here (not imported) so a typo
# in the server constant cannot silently agree with itself.
EXPECTED_RAW_CSP = (
    "sandbox allow-scripts allow-forms allow-modals allow-popups "
    "allow-popups-to-escape-sandbox; "
    "default-src 'none'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdnjs.cloudflare.com "
    "https://cdn.jsdelivr.net/npm/ https://cdn.tailwindcss.com "
    "https://code.jquery.com; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: blob:; "
    "media-src 'self' data: blob:; "
    "connect-src 'none'; frame-src 'none'; object-src 'none'; "
    "form-action 'none'; base-uri 'none'; frame-ancestors 'self'"
)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    # The variable list lives in tests/_artifact_fixtures.py, once: the four
    # copies of this fixture had drifted (OPENBEAST_BIND, the index knobs).
    return isolate_artifact_env(monkeypatch, tmp_path, port=39917)


@pytest.fixture()
def make_client(env, monkeypatch):
    """Client factory.

    It is a FIXTURE, not a module function, so the operator allowlist goes
    through `monkeypatch.setenv`: the old version assigned os.environ
    directly and leaked OPENBEAST_ARTIFACT_OPERATORS into every test that ran
    after it in the session — an allowlist appearing out of nowhere is
    exactly the kind of drift these tests exist to catch.
    """
    def _make(operators: str = ""):
        if operators:
            monkeypatch.setenv("OPENBEAST_ARTIFACT_OPERATORS", operators)
        app = artifact_server.create_app()
        # A REAL Host header. TrustedHostMiddleware now pins it (the v1.4.0
        # review found this server had no Host validation at all), and
        # TestClient's default "testserver" is exactly the kind of foreign
        # name a rebinding attack arrives under.
        c = TestClient(app, client=("127.0.0.1", 50000), base_url="http://127.0.0.1:3004")
        c.app_token = app.state.local_token      # type: ignore[attr-defined]
        c.token = c.app_token                    # what the shared local() reads
        c.tmp = env                              # type: ignore[attr-defined]
        c.asgi_app = app                         # type: ignore[attr-defined]
        return c
    return _make


def _raw_src(tag: str, artifact_id: str, n: int) -> str:
    """The iframe's source when it is this version's CAPABILITY path, else "".

    The template carries it as data-src and the shell's script sets src
    from it exactly once (U012-9), so an src in the markup is a failure."""
    import re
    if re.search(r'\ssrc=', tag):
        return ""
    m = re.search(r'\sdata-src="(/raw/%s/v/%d/~[0-9a-f]{32}/)"'
                  % (re.escape(artifact_id), n), tag)
    return m.group(1) if m else ""


# --- isolation (the load-bearing part) ---------------------------------------
# The exact policy the shell and gallery must carry. Duplicated for the same
# reason as EXPECTED_RAW_CSP above — asserting equality with the server's own
# constant lets a weakening edit pass unnoticed. Review [11].
# {scripts} is the sha256 list of the template's own inline blocks
# (security-3): never 'self', never 'unsafe-inline'.
EXPECTED_SHELL_CSP = (
    "default-src 'none'; "
    "script-src {scripts}; "
    "style-src 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "frame-src 'self'; object-src 'none'; "
    "form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
)


def test_raw_csp_is_exactly_the_pinned_policy(make_client):
    c = make_client()
    a = publish(c)
    r = c.get(f"/raw/{a['id']}/v/1/", headers=local(c))
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert csp == EXPECTED_RAW_CSP
    # the properties the string exists for, asserted individually so a future
    # reader sees WHY each clause matters
    assert "allow-same-origin" not in csp     # opaque origin: no storage/cookies
    assert "allow-downloads" not in csp
    assert "allow-top-navigation" not in csp
    assert "connect-src 'none'" in csp        # no fetch/XHR/WebSocket
    assert "default-src 'none'" in csp
    assert "https://unpkg.com" not in csp
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cross-origin-resource-policy"] == "same-origin"


def test_raw_headers_on_supporting_files_too(make_client):
    c = make_client()
    a = publish(c, files={"app.js": "console.log(1)"})
    r = c.get(f"/raw/{a['id']}/v/1/app.js", headers=local(c))
    assert r.status_code == 200
    assert r.text == "console.log(1)"
    assert r.headers["content-security-policy"] == EXPECTED_RAW_CSP
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-type"].startswith("text/javascript") or \
        r.headers["content-type"].startswith("application/javascript")


def test_shell_and_gallery_carry_a_different_stricter_policy(make_client):
    c = make_client()
    a = publish(c)
    for path in ("/", f"/a/{a['id']}", f"/a/{a['id']}/v/1"):
        r = c.get(path, headers=local(c))
        assert r.status_code == 200, path
        csp = r.headers["content-security-policy"]
        # [11] Comparing to artifact_server.SHELL_CSP asserts only that the
        # header equals the constant that produced it — the policy's CONTENT
        # was unpinned, unlike /raw/'s, which this file duplicates as
        # EXPECTED_RAW_CSP precisely so a typo cannot agree with itself. Pin
        # both: the duplicate catches a silent weakening, the identity catches
        # a header that stops coming from the constant at all.
        import re as _re
        m = _re.search(r"script-src ([^;]*);", csp)
        assert m, csp
        sources = m.group(1).split()
        assert sources and all(_re.fullmatch(r"'sha256-[A-Za-z0-9+/]+=*'", x)
                               for x in sources), sources
        assert csp == EXPECTED_SHELL_CSP.format(scripts=m.group(1))
        assert csp == artifact_server.shell_csp(
            [x[8:-1] for x in sources])
        assert csp != EXPECTED_RAW_CSP
        assert "frame-ancestors 'none'" in csp   # our UI is never framed
        assert "'self'" not in m.group(1)         # security-3
        assert "'unsafe-inline'" not in m.group(1)
        assert "sandbox" not in csp              # sandboxing our own UI = broken
        assert "cdnjs.cloudflare.com" not in csp
        assert r.headers["x-frame-options"] == "DENY"


def test_shell_embeds_the_raw_route_in_a_sandboxed_iframe(make_client):
    """The src and the sandbox must be on the SAME TAG.

    This test used to assert that each string appeared ANYWHERE in the body,
    which is vacuous against the bug it sits next to: the D16 splice closed
    the <iframe> tag early, leaving `src=` and `sandbox=` in the document —
    as loose text, on no element — while the frame that actually loaded had
    neither. Two `in body` checks pass happily through that. Parse the tag.
    """
    c = make_client()
    a = publish(c)
    body = c.get(f"/a/{a['id']}", headers=local(c)).text
    tag = _iframe_tag(body)
    assert _raw_src(tag, a["id"], 1)
    assert IFRAME_SANDBOX in tag
    # exactly one frame, and the sandbox never gains the escape hatch
    assert body.count("<iframe") == 1
    assert "allow-same-origin" not in tag


def test_head_returns_the_headers_without_a_body(make_client):
    """`curl -I` and header probes must see the policy, not a 405."""
    c = make_client()
    a = publish(c)
    r = c.head(f"/raw/{a['id']}/v/1/", headers=local(c))
    assert r.status_code == 200
    assert r.headers["content-security-policy"] == EXPECTED_RAW_CSP
    assert r.content == b""


def test_unknown_content_type_defaults_to_octet_stream(make_client):
    c = make_client()
    a = publish(c, files={"blob.weird": {"b64": "AAE="}})
    r = c.get(f"/raw/{a['id']}/v/1/blob.weird", headers=local(c))
    assert r.headers["content-type"] == "application/octet-stream"


# --- serving ------------------------------------------------------------------

def test_publish_round_trip_and_skeleton(make_client):
    c = make_client()
    a = publish(c, description="a greeting", favicon="👋")
    assert a["url"] == f"https://beast:8446/a/{a['id']}"
    assert a["title"] == "Hello" and a["version"] == 1

    raw = c.get(f"/raw/{a['id']}/v/1/", headers=local(c)).text
    assert raw.startswith("<!doctype html>")     # skeleton applied at SERVE time
    assert "width=device-width" in raw
    assert PAGE in raw
    # ...and never stored
    on_disk, _ = store.read_file(a["id"], 1)
    assert on_disk.decode() == PAGE

    shell = c.get(f"/a/{a['id']}", headers=local(c)).text
    assert "Hello" in shell and "a greeting" in shell


def test_theme_query_stamps_the_skeleton(make_client):
    c = make_client()
    a = publish(c)
    h = local(c)
    assert 'data-theme="dark"' in \
        c.get(f"/raw/{a['id']}/v/1/?theme=dark", headers=h).text
    assert "data-theme" not in c.get(f"/raw/{a['id']}/v/1/", headers=h).text
    assert "data-theme" not in \
        c.get(f"/raw/{a['id']}/v/1/?theme=bogus", headers=h).text


def test_republish_keeps_url_adds_version(make_client):
    c = make_client()
    h = local(c)
    a = publish(c)
    b = publish(c, html="<title>Two</title>second", artifact_id=a["id"],
                label="pass 2")
    assert b["id"] == a["id"] and b["version"] == 2

    assert "second" in c.get(f"/raw/{a['id']}/v/2/", headers=h).text
    assert PAGE in c.get(f"/raw/{a['id']}/v/1/", headers=h).text   # v1 served
    shell = c.get(f"/a/{a['id']}", headers=h).text
    assert 'value="2" selected' in shell and 'value="1"' in shell
    assert "pass 2" in shell
    meta = c.get(f"/api/artifacts/{a['id']}", headers=h).json()
    assert meta["current"] == 2 and len(meta["versions"]) == 2

    # rollback moves the pointer; both versions stay reachable
    r = c.patch(f"/api/artifacts/{a['id']}", json={"current": 1}, headers=h)
    assert r.status_code == 200 and r.json()["current"] == 1
    assert 'value="1" selected' in c.get(f"/a/{a['id']}", headers=h).text
    assert "second" in c.get(f"/raw/{a['id']}/v/2/", headers=h).text


def test_missing_things_are_404(make_client):
    c = make_client()
    h = local(c)
    a = publish(c)
    assert c.get("/a/00000000-0000-4000-8000-000000000000",
                 headers=h).status_code == 404
    assert c.get(f"/a/{a['id']}/v/7", headers=h).status_code == 404
    assert c.get(f"/raw/{a['id']}/v/7/", headers=h).status_code == 404
    assert c.get(f"/raw/{a['id']}/v/1/nope.js", headers=h).status_code == 404
    assert c.get(f"/raw/{a['id']}/v/1/../../meta.json",
                 headers=h).status_code == 404
    assert c.get("/a/not a valid id", headers=h).status_code == 404


def test_gallery_lists_artifacts(make_client):
    c = make_client()
    alpha = publish(c, html="<title>Alpha</title>a", description="first")
    beta = publish(c, html="<title>Beta</title>b")
    body = c.get("/", headers=local(c)).text
    assert "Alpha" in body and "Beta" in body and "first" in body
    # a card linking to each artifact, whatever the template's wording is
    for a in (alpha, beta):
        assert f'href="/a/{a["id"]}"' in body


# --- D1: identity is required -------------------------------------------------

def test_anonymous_gets_404_on_every_route_but_health(make_client):
    """D1. A caller with no login header and no locality token does not get
    to find out that any of this exists."""
    c = make_client()
    a = publish(c, files={"app.js": "console.log(1)"})
    for path in ("/", f"/a/{a['id']}", f"/a/{a['id']}/v/1",
                 f"/raw/{a['id']}/v/1/", f"/raw/{a['id']}/v/1/app.js",
                 "/api/artifacts", f"/api/artifacts/{a['id']}", "/metrics"):
        r = c.get(path)
        assert r.status_code == 404, path
        assert r.json() == FLAT_404, path
    # health, and only health, answers
    r = c.get("/api/artifacts/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_anonymous_is_not_more_privileged_than_a_named_caller(make_client):
    """D1, the inversion itself. On the SHIPPED default config (no
    allowlist) a caller who sent nothing read every owner's private
    artifacts, while a caller who named themselves correctly got 404."""
    c = make_client()
    mine = publish(c, headers=local(c, MAX))         # owner: max
    assert store.get_meta(mine["id"])["owner"] == "max@example.com"
    assert c.get(f"/a/{mine['id']}", headers=MAX).status_code == 200
    assert c.get(f"/a/{mine['id']}").status_code == 404          # was 200
    assert c.get("/api/artifacts").status_code == 404            # was the lot
    # an unowned/legacy artifact is not a back door either
    assert c.get("/").status_code == 404


def test_anonymous_writes_are_404_before_the_body_is_read(make_client):
    c = make_client()
    r = c.post("/api/artifacts", json={"html": PAGE})
    assert r.status_code == 404 and r.json() == FLAT_404


def test_identified_caller_without_an_allowlist_is_a_viewer(make_client):
    """No allowlist means identity is not CHECKED against a list — it is
    still required, and ownership still governs each artifact."""
    c = make_client()
    mine = publish(c, headers=local(c, MAX))
    assert c.get(f"/a/{mine['id']}", headers=MAX).status_code == 200
    assert c.get(f"/a/{mine['id']}", headers=STRANGER).status_code == 404
    shared = publish(c, headers=local(c, MAX), visibility="tailnet")
    assert c.get(f"/a/{shared['id']}", headers=STRANGER).status_code == 200


def _off_box(c, ip="192.168.1.77"):
    """The same app, reached from a LAN/tailnet peer instead of loopback —
    what BIND_HOST=0.0.0.0 (or a LAN address) exposes it to."""
    return TestClient(c.asgi_app, client=(ip, 5555),
                      base_url="http://localhost:3004",
                      raise_server_exceptions=False)


@pytest.mark.parametrize("operators", ["", "max@example.com"])
def test_a_login_header_from_off_box_is_not_an_identity(make_client,
                                                       operators):
    """Review 2026-09-29 artifact-1. The server binds OPENBEAST_BIND, so on a
    LAN-bound rig any host could send `Host: localhost` + the owner's login
    and read every private page — allowlist or not. The header is what
    `tailscale serve` sets from 127.0.0.1; from anywhere else it is a claim.
    """
    c = make_client(operators=operators)
    a = publish(c, headers=local(c, MAX), html="<p>SECRET</p>")
    assert store.get_meta(a["id"])["owner"] == "max@example.com"
    lan = _off_box(c)
    for path in ("/", "/api/artifacts", f"/api/artifacts/{a['id']}",
                 f"/a/{a['id']}", f"/raw/{a['id']}/v/1/"):
        r = lan.get(path, headers=MAX)
        assert r.status_code == 404, path
        assert r.json() == FLAT_404, path
        assert "SECRET" not in r.text
    # negative control: the SAME header over loopback (the tailscale-serve
    # path) is still the viewer, so the gate did not just close everything
    assert c.get(f"/raw/{a['id']}/v/1/", headers=MAX).status_code == 200
    assert "SECRET" in c.get(f"/raw/{a['id']}/v/1/", headers=MAX).text
    # the locality token is a secret, not a claim: it still works off-box
    assert lan.get("/api/artifacts", headers=local(c)).status_code == 200


# What `tailscale serve` actually sends (captured live, tailscaled 1.102.3):
# it dials from 127.0.0.1 and ALWAYS adds X-Forwarded-For: <tailnet IP>.
TS_SERVE = {**MAX, "X-Forwarded-For": "100.64.10.5",
            "X-Forwarded-Host": "beast.example.ts.net:8446",
            "X-Forwarded-Proto": "https"}


def _served(app, ip="127.0.0.1", config=None):
    """`app` wrapped exactly as main() serves it — uvicorn's Config.load()
    adds ProxyHeadersMiddleware, which a bare TestClient never runs."""
    cfg = config or artifact_server._uvicorn_config(app, "127.0.0.1", 3004)
    cfg.load()
    return TestClient(cfg.loaded_app, client=(ip, 50000),
                      base_url="http://127.0.0.1:3004",
                      raise_server_exceptions=False)


def test_tailscale_serve_login_survives_uvicorn_proxy_headers(make_client):
    """Review 2026-09-29 (fix-pass blocker). uvicorn's default
    proxy_headers=True trusts X-Forwarded-For from 127.0.0.1 and rewrote
    request.client to the tailnet IP, so the loopback gate dropped the login
    and every tailnet viewer got a 404 through the real `tailscale serve`
    mount. main() must serve with the socket peer as the auth peer."""
    import uvicorn
    c = make_client()
    a = publish(c, headers=local(c, MAX), html="<p>SECRET</p>")
    served = _served(c.asgi_app)
    r = served.get(f"/raw/{a['id']}/v/1/", headers=TS_SERVE)
    assert r.status_code == 200 and "SECRET" in r.text
    assert served.get("/api/artifacts", headers=TS_SERVE).status_code == 200
    # the mechanism, pinned: uvicorn's DEFAULT config is what broke it
    broken = _served(c.asgi_app, config=uvicorn.Config(
        c.asgi_app, host="127.0.0.1", port=3004, log_level="warning"))
    assert broken.get("/api/artifacts", headers=TS_SERVE).status_code == 404
    # negative control: an off-box peer cannot launder itself to loopback
    # by forwarding "127.0.0.1" — the login is still only a claim
    lan = _served(c.asgi_app, ip="192.168.1.77")
    spoof = {**MAX, "X-Forwarded-For": "127.0.0.1"}
    assert lan.get(f"/raw/{a['id']}/v/1/", headers=spoof).status_code == 404


@pytest.mark.parametrize("host,ok", [
    ("127.0.0.1", True), ("127.8.9.10", True), ("::1", True),
    ("::ffff:127.0.0.1", True), ("192.168.1.77", False),
    ("100.101.102.103", False), ("::ffff:10.0.0.1", False),
    ("testclient", False), ("", False),
])
def test_peer_is_loopback_fails_closed(host, ok):
    class _Client:
        pass

    class _Req:
        pass
    req = _Req()
    req.client = _Client()
    req.client.host = host
    assert artifact_server._peer_is_loopback(req) is ok
    # No peer address is NOT a Unix socket: uvicorn reports none for a TCP
    # peer that reset before connection_made, and still serves what it sent
    # (review 2026-11-16). Only OUR socket, named by the listener, counts.
    req.client = None
    assert artifact_server._peer_is_loopback(req) is False
    req.scope = {"server": ("127.0.0.1", 3004), "client": None}
    assert artifact_server._peer_is_loopback(req) is False


def _scoped(app, **over):
    """The app with the ASGI scope's client/server replaced — a Unix-socket
    arrival, or a TCP peer that reset before uvicorn read its address."""
    async def wrapped(scope, receive, send):
        if scope.get("type") == "http":
            scope = dict(scope, **over)
        await app(scope, receive, send)
    return wrapped


ART_SOCK = "/run/ob-test/artifact.sock"


def _scoped_client(c, **over):
    return TestClient(_scoped(c.asgi_app, **over),
                      base_url="http://127.0.0.1:3004")


def test_a_reset_tcp_peer_cannot_claim_a_login(make_client):
    """client=None on a TCP listener used to count as 'a Unix socket, on
    this box' and honour any Tailscale-User-Login — from off the box too,
    with BIND_HOST on a LAN address."""
    c = make_client(operators="max@example.com")
    a = publish(c, headers=local(c, MAX), visibility="tailnet")
    reset = _scoped_client(c, client=None, server=("192.168.1.20", 3004))
    assert reset.get(f"/a/{a['id']}", headers=MAX).status_code == 404
    assert reset.get("/api/artifacts", headers=MAX).status_code == 404
    # control: a loopback peer still reads in the default mode
    assert c.get(f"/a/{a['id']}", headers=MAX).status_code == 200


def test_unix_login_mode_honours_the_header_only_on_its_socket(
        make_client, monkeypatch):
    """ARTIFACT_LOGIN_FROM=unix (review 2026-11-16): a host-network
    container is a 127.0.0.1 peer, so in loopback mode it could name the
    operator (or an admin) and read every private page. With unix, the
    header counts ONLY on ARTIFACT_SOCKET, the 0600 socket tailscale serve
    proxies :8446 to."""
    monkeypatch.setenv("OPENBEAST_ARTIFACT_LOGIN_FROM", "unix")
    monkeypatch.setenv("OPENBEAST_ARTIFACT_SOCKET", ART_SOCK)
    c = make_client(operators="max@example.com")
    a = publish(c, headers=local(c, MAX))                       # private
    # TCP loopback with the operator's login: anonymous now
    assert c.get(f"/a/{a['id']}", headers=MAX).status_code == 404
    assert c.get("/api/artifacts", headers=MAX).status_code == 404
    # ...a reset TCP peer too
    reset = _scoped_client(c, client=None, server=("127.0.0.1", 3004))
    assert reset.get(f"/a/{a['id']}", headers=MAX).status_code == 404
    # ...and some other Unix socket
    other = _scoped_client(c, client=None, server=("/tmp/x.sock", None))
    assert other.get(f"/a/{a['id']}", headers=MAX).status_code == 404
    # the configured socket: the login is honoured
    sock = _scoped_client(c, client=None, server=(ART_SOCK, None))
    assert sock.get(f"/a/{a['id']}", headers=MAX).status_code == 200
    # the locality token still works over TCP (a secret, not a claim)
    assert c.get("/api/artifacts", headers=local(c)).status_code == 200
    h = c.get("/api/artifacts/health", headers=local(c)).json()
    assert h["login_from"] == "unix"


def test_loopback_is_still_the_default_login_mode(make_client, monkeypatch):
    c = make_client(operators="max@example.com")
    assert c.get("/api/artifacts/health",
                 headers=local(c)).json()["login_from"] == "loopback"
    assert artifact_server.login_source() == "loopback"
    monkeypatch.setenv("OPENBEAST_ARTIFACT_LOGIN_FROM", "bogus")
    assert artifact_server.login_source() == "loopback"


def test_real_artifact_server_takes_logins_only_on_its_unix_socket(env):
    """main() end to end: the 0600 socket is bound beside the TCP port, a
    login over the socket reads, the same login over TCP loopback is 404."""
    import http.client
    import shutil
    import subprocess
    import tempfile
    import urllib.error
    import urllib.request
    # short: AF_UNIX paths are capped near 104 bytes and pytest's are long
    sock_dir = tempfile.mkdtemp(prefix="obas", dir="/tmp")
    sock_path = os.path.join(sock_dir, "s", "artifact.sock")
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    child_env = dict(os.environ)
    child_env.update({
        "OPENBEAST_ARTIFACT_PORT": str(port),
        "OPENBEAST_BIND": "127.0.0.1",
        "OPENBEAST_ARTIFACT_LOGIN_FROM": "unix",
        "OPENBEAST_ARTIFACT_SOCKET": sock_path,
        "OPENBEAST_ARTIFACT_OPERATORS": "max@example.com",
    })
    proc = subprocess.Popen(
        [sys.executable, os.path.join(REPO, "agents", "artifact_server.py")],
        env=child_env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)

    class UDS(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(10)
            self.sock.connect(sock_path)
    try:
        deadline = time.monotonic() + 20
        up = False
        while time.monotonic() < deadline and not up:
            try:
                urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/artifacts/health", timeout=2)
                up = os.path.exists(sock_path)
            except OSError:
                time.sleep(0.1)
        assert up, "artifact_server did not come up"
        st = os.stat(sock_path)
        assert stat.S_ISSOCK(st.st_mode) and (st.st_mode & 0o777) == 0o600
        conn = UDS("localhost")
        conn.request("GET", "/api/artifacts",
                     headers={**MAX, "Host": "localhost"})
        r = conn.getresponse()
        assert r.status == 200, r.read()
        conn.close()
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/artifacts",
                                     headers=MAX)
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        assert e.value.code == 404
    finally:
        proc.kill()
        proc.wait(10)
        shutil.rmtree(sock_dir, ignore_errors=True)


def test_every_answer_but_the_capability_tree_severs_the_opener(make_client):
    """Review 2026-09-29 artifact-2: without COOP a cross-site page could
    window.open /a/<id>/v/<n> and count frames (1 = exists, 0 = the 404).
    The 404 must carry it too, or `w.closed` becomes the same oracle."""
    c = make_client()
    a = publish(c, headers=local(c, MAX))
    coop = "cross-origin-opener-policy"
    for path in ("/", f"/a/{a['id']}", f"/a/{a['id']}/v/1",
                 f"/a/{a['id']}/v/9", "/a/no-such-id", "/api/artifacts",
                 f"/raw/{a['id']}/v/1/"):
        r = c.get(path, headers=MAX)
        assert r.headers.get(coop) == "same-origin", path
    anon = c.get(f"/a/{a['id']}")                     # the flat 404 itself
    assert anon.status_code == 404
    assert anon.headers.get(coop) == "same-origin"
    assert artifact_server.SHELL_HEADERS[
        "Cross-Origin-Opener-Policy"] == "same-origin"
    # the capability tree stays opener-neutral: the sandboxed page opens its
    # own files from there, and a sandboxed popup cannot load a COOP answer
    tag = _iframe_tag(c.get(f"/a/{a['id']}", headers=MAX).text)
    src = _raw_src(tag, a["id"], 1)
    assert src
    r = c.get(src, headers=MAX)
    assert r.status_code == 200
    assert coop not in r.headers


# --- read auth ----------------------------------------------------------------

def test_unlisted_login_gets_404_everywhere(make_client):
    c = make_client(operators="max@example.com,kid@example.com")
    a = publish(c, visibility="tailnet")
    for path in ("/", f"/a/{a['id']}", f"/a/{a['id']}/v/1",
                 f"/raw/{a['id']}/v/1/", "/api/artifacts",
                 f"/api/artifacts/{a['id']}"):
        r = c.get(path, headers=STRANGER)
        assert r.status_code == 404, path          # never 403
        assert r.json() == FLAT_404, path
    # a listed operator sees the same paths
    for path in ("/", f"/a/{a['id']}", f"/raw/{a['id']}/v/1/",
                 "/api/artifacts"):
        assert c.get(path, headers=KID).status_code == 200, path


def test_private_artifact_of_another_owner_is_404(make_client):
    c = make_client(operators="max@example.com,kid@example.com")
    a = publish(c)                                 # owner: the rig (F-A1)
    assert store.get_meta(a["id"])["owner"] == "rig"
    # max, the first operator, administers the rig's pages; kid does not
    assert c.get(f"/a/{a['id']}", headers=MAX).status_code == 200
    assert c.get(f"/a/{a['id']}", headers=KID).status_code == 404
    assert c.get(f"/raw/{a['id']}/v/1/", headers=KID).status_code == 404
    assert c.get(f"/api/artifacts/{a['id']}", headers=KID).status_code == 404
    assert c.get("/api/artifacts", headers=KID).json()["count"] == 0

    r = c.patch(f"/api/artifacts/{a['id']}", json={"visibility": "tailnet"},
                headers=local(c))
    assert r.status_code == 200 and r.json()["visibility"] == "tailnet"
    assert c.get(f"/a/{a['id']}", headers=KID).status_code == 200
    assert c.get("/api/artifacts", headers=KID).json()["count"] == 1


def test_chat_operators_is_the_fallback_allowlist(make_client, monkeypatch):
    monkeypatch.setenv("OPENBEAST_CHAT_OPERATORS", "max@example.com")
    c = make_client()
    assert c.get("/", headers=MAX).status_code == 200
    assert c.get("/", headers=STRANGER).status_code == 404


# --- write auth ---------------------------------------------------------------

def test_writes_need_the_locality_token(make_client):
    c = make_client(operators="max@example.com")
    a = publish(c)

    # no token: 404 on every write route, even for a listed operator
    assert c.post("/api/artifacts", json={"html": PAGE},
                  headers=MAX).status_code == 404
    assert c.patch(f"/api/artifacts/{a['id']}", json={"visibility": "tailnet"},
                   headers=MAX).status_code == 404
    assert c.delete(f"/api/artifacts/{a['id']}", headers=MAX).status_code == 404
    # a wrong token is no better
    assert c.post("/api/artifacts", json={"html": PAGE},
                  headers={"X-OpenBeast-Local": "deadbeef"}).status_code == 404
    # a non-ASCII token must not become a 500 (latin-1 header decoding)
    assert c.post("/api/artifacts", json={"html": PAGE},
                  headers={"X-OpenBeast-Local": b"t\xc3\xb6k\xc3\xa9n"}
                  ).status_code == 404

    # with the token: 201
    r = c.post("/api/artifacts", json={"html": PAGE}, headers=local(c))
    assert r.status_code == 201
    assert store.get_meta(a["id"]) is not None
    assert c.delete(f"/api/artifacts/{a['id']}",
                    headers=local(c)).status_code == 200
    assert store.get_meta(a["id"]) is None


def test_a_malformed_body_from_the_tailnet_leaks_nothing(make_client):
    """D10. The old version of this test posted WELL-FORMED json ({"nope":1})
    and so asserted the case that already worked. FastAPI parses the body
    BEFORE it solves dependencies, so unparseable json from an unauthorised
    caller used to come back 422 — which confirms the route exists, names the
    fields, and happens after the bytes are already in memory."""
    c = make_client(operators="max@example.com")
    bad = [
        (b"{not json", "application/json"),
        (b"", "application/json"),
        (b"[1,2,3]", "application/json"),
        (b"<xml/>", "application/xml"),
    ]
    for payload, ctype in bad:
        r = c.post("/api/artifacts", content=payload,
                   headers={**MAX, "Content-Type": ctype})
        assert r.status_code == 404, payload
        assert r.json() == FLAT_404, payload
    # ...and a well-formed body that is missing required fields, too
    r = c.post("/api/artifacts", json={"nope": 1}, headers=MAX)
    assert r.status_code == 404 and r.json() == FLAT_404


def test_local_token_file_is_0600(make_client, tmp_path):
    make_client()
    path = tmp_path / "run" / "artifact-local.token"
    assert path.exists()
    assert oct(path.stat().st_mode & 0o777) == "0o600"


def test_publish_owner_defaults_to_the_caller(make_client):
    c = make_client(operators="max@example.com,kid@example.com")
    a = publish(c)                                     # no login header
    assert store.get_meta(a["id"])["owner"] == "rig"   # the rig (F-A1)
    r = c.post("/api/artifacts", json={"html": PAGE}, headers=local(c, KID))
    assert store.get_meta(r.json()["id"])["owner"] == "kid@example.com"


def test_the_body_cannot_name_an_owner(make_client):
    """D4. `owner` in the publish body let a local writer attribute a page to
    anyone — including a login no operator uses, which made the artifact
    invisible to every real person on the rig."""
    c = make_client(operators="max@example.com,kid@example.com")
    r = c.post("/api/artifacts",
               json={"html": PAGE, "owner": "ghost@example.invalid"},
               headers=local(c))
    assert r.status_code == 201                        # ignored, not rejected
    meta = store.get_meta(r.json()["id"])
    assert meta["owner"] == "rig"                      # the principal, not the body
    assert c.get(f"/a/{r.json()['id']}", headers=MAX).status_code == 200
    # the model no longer carries the field at all
    assert "owner" not in artifact_server.PublishBody.model_fields
    # nor can it forge one through the login header without the token
    assert c.post("/api/artifacts", json={"html": PAGE},
                  headers=KID).status_code == 404


def test_a_device_row_without_a_scopes_field_has_no_scope(make_client):
    """Fail closed: a clients.json row written before scopes existed (or with
    the field stripped) grants nothing here, it does not grant everything."""
    c = make_client(operators="max@example.com")
    a = publish(c, headers=local(c, MAX))
    phone = enroll(c.tmp, "phone")
    legacy = enroll(c.tmp, "legacy")
    path = c.tmp / "run" / "clients.json"
    doc = json.loads(path.read_text())
    for d in doc["devices"]:
        if d["id"] == "legacy":
            del d["scopes"]
    path.write_text(json.dumps(doc))
    r = c.patch(f"/api/artifacts/{a['id']}", json={"visibility": "tailnet"},
                headers={**MAX, **legacy})
    assert r.status_code == 404 and r.json() == FLAT_404
    assert store.get_meta(a["id"])["visibility"] != "tailnet"
    # control: the row beside it, with the scope, is let through
    r = c.patch(f"/api/artifacts/{a['id']}", json={"visibility": "tailnet"},
                headers={**MAX, **phone})
    assert r.status_code == 200, r.text


def test_patch_is_attributed_to_the_caller_not_the_first_operator(make_client):
    """The store gates visibility changes on ownership (D5), so the server
    has to say WHO is asking instead of letting it guess."""
    c = make_client(operators="boss@example.com,max@example.com,kid@example.com")
    a = publish(c, headers=local(c, MAX))          # owner: max, not boss
    assert store.get_meta(a["id"])["owner"] == "max@example.com"
    phone = enroll(c.tmp, "phone")
    r = c.patch(f"/api/artifacts/{a['id']}", json={"visibility": "tailnet"},
                headers={**MAX, **phone})
    assert r.status_code == 200, r.text
    assert r.json()["visibility"] == "tailnet"
    # ...and a caller who is somebody else — kid, listed but neither owner
    # nor admin — cannot un-share max's page. The refusal is the FLAT 404
    # (D29): "not your artifact" is a 400 that confirms a page exists at an
    # id where a nonexistent one answers 404, so a second operator could map
    # the store by the shape of the error.
    r = c.patch(f"/api/artifacts/{a['id']}", json={"visibility": "private"},
                headers={**KID, **phone})
    assert r.status_code == 404 and r.json() == FLAT_404
    assert "not your artifact" not in r.text
    # and it really was refused, not quietly applied
    assert store.get_meta(a["id"])["visibility"] == "tailnet"
    # an id that does not exist at all is indistinguishable from it
    r = c.patch("/api/artifacts/00000000-0000-4000-8000-000000000000",
                json={"visibility": "private"}, headers={**KID, **phone})
    assert r.status_code == 404 and r.json() == FLAT_404
    # F-A1: the RIG (locality token) is the administrator of every page —
    # the explicit admin path, not a guess at the first operator.
    r = c.patch(f"/api/artifacts/{a['id']}", json={"visibility": "private"},
                headers=local(c))
    assert r.status_code == 200, r.text
    assert store.get_meta(a["id"])["visibility"] == "private"


def test_a_forged_admin_header_with_someone_elses_key_buys_no_admin(
        make_client):
    """Review (spark-scale) beast-artifact sec: the key was never tied to the
    login, so a process on the rig holding ANY artifact-scoped key (kid's)
    plus a forged `Tailscale-User-Login: <admin>` got admin PATCH (share,
    chown) and DELETE on every page — while the docs said header forgery
    "only ever buys reads". ARTIFACT_ADMINS is unset, so max (first on the
    allowlist) is the admin."""
    c = make_client(operators="max@example.com,kid@example.com")
    rigs = publish(c)                                     # owned by the rig
    kid_key = enroll(c.tmp, "kidtablet", login="kid@example.com")
    r = c.patch(f"/api/artifacts/{rigs['id']}", json={"visibility": "tailnet"},
                headers={**MAX, **kid_key})
    assert r.status_code == 404 and r.json() == FLAT_404
    r = c.delete(f"/api/artifacts/{rigs['id']}", headers={**MAX, **kid_key})
    assert r.status_code == 404 and r.json() == FLAT_404
    assert store.get_meta(rigs["id"]) is not None
    # an UNBOUND key (enrolled without `--login`) still manages the header
    # login's own pages, but never carries admin
    loose = enroll(c.tmp, "loose")
    r = c.delete(f"/api/artifacts/{rigs['id']}", headers={**MAX, **loose})
    assert r.status_code == 404
    assert store.get_meta(rigs["id"]) is not None
    mine = publish(c, headers=local(c, MAX))
    r = c.patch(f"/api/artifacts/{mine['id']}", json={"visibility": "tailnet"},
                headers={**MAX, **loose})
    assert r.status_code == 200, r.text
    # control: the admin's own BOUND key keeps admin power
    max_key = enroll(c.tmp, "maxphone", login="max@example.com")
    r = c.patch(f"/api/artifacts/{rigs['id']}", json={"visibility": "tailnet"},
                headers={**MAX, **max_key})
    assert r.status_code == 200, r.text
    # and kid's bound key still works for kid
    kids = publish(c, headers=local(c, KID))
    r = c.patch(f"/api/artifacts/{kids['id']}", json={"pinned": True},
                headers={**KID, **kid_key})
    assert r.status_code == 200, r.text


def test_a_keyed_non_admin_cannot_touch_an_ownerless_or_corrupt_page(
        make_client):
    """Review (spark-scale) beast-artifact sec: "no recorded owner is open to
    every caller" and "a corrupt record is deletable" were written when only
    the rig could write. Since F-A2 a keyed non-admin operator reached them
    too, and could DELETE another operator's damaged page or share an
    owner-less legacy one. That recovery is now the rig's and admins' only."""
    c = make_client(operators="max@example.com,kid@example.com")
    kid = {**KID, **enroll(c.tmp, "kidtablet", login="kid@example.com")}
    legacy = publish(c, headers=local(c, MAX))
    meta = store.get_meta(legacy["id"])
    meta.pop("owner", None)
    store._write_meta(legacy["id"], meta)
    assert not store._owner_of(store.get_meta(legacy["id"]))
    r = c.patch(f"/api/artifacts/{legacy['id']}",
                json={"visibility": "tailnet"}, headers=kid)
    assert r.status_code == 404 and r.json() == FLAT_404
    assert store.get_meta(legacy["id"])["visibility"] == "private"
    publish(c, headers=local(c), artifact_id=legacy["id"])         # v2
    r = c.delete(f"/api/artifacts/{legacy['id']}/v/1", headers=kid)
    assert r.status_code == 404 and r.json() == FLAT_404
    r = c.delete(f"/api/artifacts/{legacy['id']}", headers=kid)
    assert r.status_code == 404 and r.json() == FLAT_404
    assert store.get_meta(legacy["id"]) is not None
    broken = publish(c, headers=local(c, MAX))
    with open(os.path.join(store.store_root(), broken["id"], "meta.json"),
              "w") as fh:
        fh.write('{"owner": "max@exa')                       # truncated
    r = c.delete(f"/api/artifacts/{broken['id']}", headers=kid)
    assert r.status_code == 404 and r.json() == FLAT_404
    assert os.path.isdir(os.path.join(store.store_root(), broken["id"]))
    # control: the rig still recovers both
    assert c.delete(f"/api/artifacts/{broken['id']}",
                    headers=local(c)).status_code == 200
    assert c.delete(f"/api/artifacts/{legacy['id']}",
                    headers=local(c)).status_code == 200
    # and kid still manages kid's own page with the same key
    kids = publish(c, headers=local(c, KID))
    assert c.delete(f"/api/artifacts/{kids['id']}",
                    headers=kid).status_code == 200


# --- R2: every mutation names its owner, without help from the ContextVar ----
# D22's server half was written for `set_visibility` and never reached the
# other three. They passed their tests anyway, because a ContextVar set in
# BaseHTTPMiddleware happens to survive into Starlette's threadpool — the
# least stable corner of that framework, and the one a reviewer removed to
# PATCH a description, roll back a version and DELETE another owner's page,
# all 200. These tests take that mechanism away on purpose: with the
# override neutered, only an explicit `owner=` can carry the caller.


def _drop_the_contextvar(monkeypatch):
    """Delete the mechanism R2 says is load-bearing but must not be.

    `store.default_owner()` then falls back to the rig principal, exactly
    as it would if the ContextVar silently stopped
    crossing BaseHTTPMiddleware into the threadpool one Starlette release
    from now. Applied AFTER the fixture publishes, because `publish()` is
    owned by the ContextVar by design (D28: `owner=` is an assertion there,
    not an identity) — it is the four METADATA mutations R2 is about.
    """
    monkeypatch.setattr(store, "set_owner_override", lambda *a, **k: None)
    monkeypatch.setattr(store, "reset_owner_override", lambda token: None)


def _maxs_artifact(c, monkeypatch, versions: int = 1) -> dict:
    a = publish(c, headers=local(c, MAX))
    for _ in range(versions - 1):
        publish(c, headers=local(c, MAX), artifact_id=a["id"])
    assert store.get_meta(a["id"])["owner"] == "max@example.com"
    _drop_the_contextvar(monkeypatch)
    return a


# Since F-A1 the locality token is the rig's ADMINISTRATOR, so R2's "second
# operator" is now the one other writer there is: a listed tailnet login on
# an `artifact`-scoped device (F-A2) who owns nothing and administers
# nothing. boss is first on the list, so boss is the admin; max and kid are
# plain operators.
R2_OPERATORS = "boss@example.com,max@example.com,kid@example.com"


def _as(c, who):
    return {**who, **enroll(c.tmp, "phone")}


def test_patching_a_description_refuses_a_non_owner_over_http(
        make_client, monkeypatch):
    """R2. The gallery subtitle is the text every other operator reads."""
    c = make_client(operators=R2_OPERATORS)
    a = _maxs_artifact(c, monkeypatch)
    r = c.patch(f"/api/artifacts/{a['id']}", json={"description": "pwned"},
                headers=_as(c, KID))               # listed, not the owner
    assert r.status_code == 404 and r.json() == FLAT_404
    assert store.get_meta(a["id"]).get("description") != "pwned"
    # and the owner still can, with the ContextVar still gone: the identity
    # travelled as an argument, which is the whole point.
    r = c.patch(f"/api/artifacts/{a['id']}", json={"description": "mine"},
                headers=_as(c, MAX))
    assert r.status_code == 200, r.text
    assert store.get_meta(a["id"])["description"] == "mine"


def test_rolling_back_a_version_refuses_a_non_owner_over_http(
        make_client, monkeypatch):
    """R2. An ungated rollback serves an OLDER page at a URL its owner
    believes is current — a deface that leaves no trace in the version list."""
    c = make_client(operators=R2_OPERATORS)
    a = _maxs_artifact(c, monkeypatch, versions=2)
    assert store.get_meta(a["id"])["current"] == 2
    r = c.patch(f"/api/artifacts/{a['id']}", json={"current": 1},
                headers=_as(c, KID))
    assert r.status_code == 404 and r.json() == FLAT_404
    assert store.get_meta(a["id"])["current"] == 2
    r = c.patch(f"/api/artifacts/{a['id']}", json={"current": 1},
                headers=_as(c, MAX))
    assert r.status_code == 200, r.text
    assert store.get_meta(a["id"])["current"] == 1


def test_deleting_refuses_a_non_owner_over_http(make_client, monkeypatch):
    """R2, the irreversible one: versions are the only copy there is."""
    c = make_client(operators=R2_OPERATORS)
    a = _maxs_artifact(c, monkeypatch)
    r = c.delete(f"/api/artifacts/{a['id']}", headers=_as(c, KID))
    assert r.status_code == 404 and r.json() == FLAT_404
    assert store.get_meta(a["id"]) is not None, "the page was destroyed"
    assert c.get(f"/raw/{a['id']}/v/1/", headers=MAX).status_code == 200
    r = c.delete(f"/api/artifacts/{a['id']}", headers=_as(c, MAX))
    assert r.status_code == 200 and r.json()["removed"] is True
    assert store.get_meta(a["id"]) is None


def test_sharing_refuses_a_non_owner_over_http_too(make_client,
                                                   monkeypatch):
    """The fourth mutation — the only one D22 actually reached — held up
    under the same conditions, which is what made the other three look safe."""
    c = make_client(operators=R2_OPERATORS)
    a = _maxs_artifact(c, monkeypatch)
    r = c.patch(f"/api/artifacts/{a['id']}", json={"visibility": "tailnet"},
                headers=_as(c, KID))
    assert r.status_code == 404 and r.json() == FLAT_404
    assert store.get_meta(a["id"])["visibility"] == "private"


def test_a_mixed_patch_body_cannot_slip_one_field_past_the_guard(
        make_client, monkeypatch):
    """All three fields in ONE request: the guard is per-mutator, so a body
    that sets every field must be refused on the first one and change
    nothing at all."""
    c = make_client(operators=R2_OPERATORS)
    a = _maxs_artifact(c, monkeypatch, versions=2)
    before = dict(store.get_meta(a["id"]))
    r = c.patch(f"/api/artifacts/{a['id']}",
                json={"visibility": "tailnet", "description": "pwned",
                      "current": 1},
                headers=_as(c, KID))
    assert r.status_code == 404 and r.json() == FLAT_404
    after = store.get_meta(a["id"])
    for field in ("visibility", "description", "current"):
        assert after.get(field) == before.get(field), field


def test_the_store_sees_the_caller_for_the_whole_request(make_client):
    """The owner ContextVar is set for the duration of the request, so a
    store call that resolves the caller itself agrees with the one the route
    passes explicitly."""
    c = make_client(operators="boss@example.com,max@example.com")
    seen = []
    publish(c, headers=local(c, MAX))

    @c.asgi_app.get("/_probe_owner")
    def _probe():
        seen.append(store.default_owner())
        return {"ok": True}

    c.get("/_probe_owner", headers=local(c, MAX))
    assert seen == ["max@example.com"]


def test_a_local_publish_cannot_attribute_to_a_non_operator(make_client):
    c = make_client(operators="max@example.com")
    r = c.post("/api/artifacts", json={"html": PAGE},
               headers=local(c, STRANGER))
    assert r.status_code == 201
    assert store.get_meta(r.json()["id"])["owner"] == "rig"


# --- D9: nothing announces the route table ------------------------------------

def test_there_is_no_schema_and_no_docs(make_client):
    """D9. /openapi.json documented the entire write API to anyone who
    asked, and /docs pulled unpinned third-party script into the same origin
    as the viewer shell."""
    c = make_client()
    for path in ("/openapi.json", "/docs", "/redoc",
                 "/docs/oauth2-redirect"):
        for headers in ({}, dict(MAX), local(c)):
            r = c.get(path, headers=headers)
            assert r.status_code == 404, (path, headers)
            assert r.json() == FLAT_404, (path, headers)
            assert "openapi" not in r.text.lower()
            assert "swagger" not in r.text.lower()


def test_every_refusal_is_the_same_flat_404(make_client):
    """D9. A reviewer walked the route table without credentials: 405 named
    the verbs a path takes, and a bad path parameter 422'd with the
    parameter's name — both fire before any route code runs."""
    c = make_client()
    a = publish(c)
    probes = [
        ("options", "/api/artifacts", {}),                 # 405: allowed verbs
        ("options", f"/a/{a['id']}", {}),
        ("get", f"/a/{a['id']}/v/not-a-number", {}),       # 422: parameter name
        ("get", "/api/artifacts?limit=not-a-number", {}),
        ("get", "/definitely/not/a/route", {}),
        ("get", "/api/artifacts/%2e%2e", {}),
    ]
    seen = set()
    for verb, path, extra in probes:
        r = getattr(c, verb)(path, headers={**MAX, **extra})
        assert r.status_code == 404, (verb, path)
        assert r.json() == FLAT_404, (verb, path)
        assert "allow" not in {k.lower() for k in r.headers}
        seen.add((r.text, r.headers.get("content-length")))
    # identical in content AND length — including to an ordinary miss
    r = c.get("/a/00000000-0000-4000-8000-000000000000", headers=MAX)
    seen.add((r.text, r.headers.get("content-length")))
    assert len(seen) == 1, seen


def test_the_rig_itself_still_gets_real_errors(make_client):
    """The flat 404 is for strangers. An operator debugging the CLI keeps
    the diagnosis — they already hold the locality token."""
    c = make_client()
    a = publish(c)
    assert c.get(f"/a/{a['id']}/v/nope", headers=local(c)).status_code == 422
    r = c.post("/api/artifacts", json={"title": "no html"}, headers=local(c))
    assert r.status_code == 400 and "html" in r.json()["detail"]


def test_a_crash_does_not_announce_the_route_to_a_stranger(make_client):
    """D9, the last exit: an unhandled 500 names the route as loudly as a
    405 does. The rig still gets the real failure."""
    c = make_client()

    @c.asgi_app.get("/_boom")
    def _boom():
        raise RuntimeError("kaboom")

    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                         base_url="http://127.0.0.1:3004")
    r = quiet.get("/_boom", headers=MAX)
    assert r.status_code == 404 and r.json() == FLAT_404
    assert "kaboom" not in r.text
    r = quiet.get("/_boom", headers=local(c))
    assert r.status_code == 500                    # operators see the truth


# --- D10: middleware runs before the body ------------------------------------

def test_oversized_content_length_is_refused_before_parsing(make_client,
                                                            monkeypatch):
    """D10. An unauthenticated caller could stream 50 MB into this process
    before anything looked at it, and the validation error that came back
    disclosed the route."""
    c = make_client()
    cap = store.CAPS["version_bytes"]
    monkeypatch.setitem(store.CAPS, "version_bytes", 64)
    payload = b'{"html": "' + b"x" * 200 + b'"}'
    # even WITH the locality token, and even unparseable, it is one flat 404
    for headers in (local(c), dict(MAX), {}):
        r = c.post("/api/artifacts", content=payload,
                   headers={**headers, "Content-Type": "application/json"})
        assert r.status_code == 404
        assert r.json() == FLAT_404
    r = c.post("/api/artifacts", content=b"{not json even" + b"x" * 200,
               headers={**local(c), "Content-Type": "application/json"})
    assert r.status_code == 404                  # size first, parsing never
    assert r.json() == FLAT_404
    # under the cap the same request works
    monkeypatch.setitem(store.CAPS, "version_bytes", cap)
    assert c.post("/api/artifacts", content=payload,
                  headers={**local(c), "Content-Type": "application/json"}
                  ).status_code == 201


def test_the_gate_never_reads_the_body(make_client):
    """The proof that the refusal is in MIDDLEWARE and not in the route:
    drive the ASGI app by hand and count how many times it asks for body
    bytes. Zero, for a caller it is going to refuse."""
    import asyncio
    c = make_client()
    reads, sent = [], []

    async def receive():
        reads.append(1)
        return {"type": "http.request", "body": b'{"html": "x"}',
                "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": "/api/artifacts", "raw_path": b"/api/artifacts",
        "root_path": "", "query_string": b"",
        # A trusted Host: this test is about the IDENTITY gate, and Host
        # pinning is now outside it (a foreign Host is 400'd before this
        # point — see test_foreign_host_refused_before_the_identity_gate).
        "headers": [(b"host", b"127.0.0.1:3004"),
                    (b"content-type", b"application/json"),
                    (b"content-length", b"13"),
                    (b"tailscale-user-login", b"max@example.com")],
        "client": ("127.0.0.1", 1234), "server": ("127.0.0.1", 3004),
    }
    asyncio.run(c.asgi_app(scope, receive, send))
    start = [m for m in sent if m["type"] == "http.response.start"][0]
    assert start["status"] == 404
    assert reads == [], "the body was read before the caller was refused"


def test_publish_still_works_for_the_rig(make_client):
    c = make_client()
    a = publish(c)
    assert c.get(f"/raw/{a['id']}/v/1/", headers=local(c)).status_code == 200


# --- D11: metrics --------------------------------------------------------------

def test_metrics_need_an_operator_or_the_rig(make_client):
    c = make_client(operators="max@example.com")
    assert c.get("/metrics").status_code == 404                  # anonymous
    assert c.get("/metrics", headers=STRANGER).status_code == 404
    assert c.get("/metrics", headers=MAX).status_code == 200
    assert c.get("/metrics", headers=local(c)).status_code == 200


def test_an_unmatched_route_cannot_forge_a_metric_series(make_client):
    """D11. The metric label was the RAW request path, so a stranger could
    mint an unbounded number of series with names of their choosing."""
    c = make_client()
    for path in ('/nope/%22injected%22%20forged',
                 "/also/missing", "/x/y/z", "/api/artifacts/../../etc"):
        c.get(path, headers=MAX)
    m = c.get("/metrics", headers=local(c)).text
    assert 'route="<unmatched>"' in m
    for needle in ("injected", "forged", "also/missing", "/x/y/z"):
        assert needle not in m, needle
    # one series per (route, outcome), not one per path
    unmatched = [ln for ln in m.splitlines()
                 if ln.startswith("openbeast_artifact_requests_total")
                 and "<unmatched>" in ln]
    assert len(unmatched) == 1, unmatched
    # and the labels are still well formed
    for ln in m.splitlines():
        if ln.startswith("openbeast_artifact"):
            assert ln.count('"') % 2 == 0, ln


def test_metric_label_escaping():
    esc = artifact_server._metric_label
    assert esc('a"b') == 'a\\"b'
    assert esc("a\\b") == "a\\\\b"
    assert esc("a\nb") == "a\\nb"
    assert esc("a\r\nb") == "a\\nb"
    assert esc(artifact_server.UNMATCHED_ROUTE) == "<unmatched>"


# --- D12: health + listing limits ---------------------------------------------

def test_health_is_minimal_for_anyone_unauthenticated(make_client):
    """D12. It handed a stranger the absolute store path, the auth mode and
    a count of everyone's artifacts."""
    c = make_client()
    publish(c)
    r = c.get("/api/artifacts/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
    for leak in ("store", "artifacts", "auth", str(store.store_root())):
        assert leak not in r.text
    # the rig still gets the detail it needs
    detail = c.get("/api/artifacts/health", headers=local(c)).json()
    assert detail["status"] == "ok" and detail["artifacts"] == 1
    assert detail["store"] == store.store_root()
    assert detail["auth"] in ("identified", "allowlist")


def test_health_does_not_scan_the_store_for_a_stranger(make_client,
                                                       monkeypatch):
    """D12. 48 ms of CPU per unauthenticated hit at 5k artifacts."""
    c = make_client()
    calls = []
    real = store.count_artifacts
    monkeypatch.setattr(store, "count_artifacts",
                        lambda: (calls.append(1), real())[1])
    walks = []
    real_rows = store._rows
    monkeypatch.setattr(store, "_rows",
                        lambda **kw: (walks.append(kw), real_rows(**kw))[1])
    assert c.get("/api/artifacts/health").json() == {"status": "ok"}
    assert calls == []
    c.get("/api/artifacts/health", headers=local(c))
    assert calls, "the operator body still counts"
    # ... and counts from the index, not by walking the store (review
    # 2026-11-29: one json.load per artifact, per probe).
    assert walks == []


def test_listing_limit_is_clamped(make_client, monkeypatch):
    """D12. limit=0 meant UNLIMITED in the store, so the cheapest request to
    write was the most expensive one to serve."""
    c = make_client()
    for i in range(3):
        publish(c, html=f"<title>T{i}</title>x")
    h = local(c)
    assert c.get("/api/artifacts?limit=0", headers=h).json()["count"] == 1
    assert c.get("/api/artifacts?limit=-9", headers=h).json()["count"] == 1
    seen = []
    real = store.search_page
    monkeypatch.setattr(store, "search_page",
                        lambda **kw: (seen.append(kw.get("limit")),
                                      real(**kw))[1])
    c.get("/api/artifacts?limit=999999999", headers=h)
    assert seen == [artifact_server.MAX_LIST_LIMIT]


# --- D16: single-pass template substitution -----------------------------------

IFRAME_SANDBOX = ('sandbox="allow-scripts allow-forms allow-modals allow-popups '
                  'allow-popups-to-escape-sandbox"')


def _iframe_tag(body: str) -> str:
    i = body.index("<iframe")
    return body[i:body.index(">", i) + 1]


def test_a_placeholder_in_a_title_cannot_delete_the_iframe_sandbox(make_client):
    """D16. Values were substituted one key at a time, so an inserted value
    was re-scanned for the placeholders that had not run yet. A title of
    `{{VERSION_OPTIONS}}` spliced the <option> markup into the iframe's title
    attribute, and the `>` inside it closed the <iframe> tag BEFORE its src
    and sandbox attributes — deleting the sandbox this module calls a
    security control."""
    c = make_client()
    a = publish(c, title="{{VERSION_OPTIONS}}")
    publish(c, artifact_id=a["id"], html="<p>v2</p>", label="two")
    body = c.get(f"/a/{a['id']}", headers=local(c)).text
    tag = _iframe_tag(body)
    assert _raw_src(tag, a["id"], 2)                # the iframe still loads
    assert IFRAME_SANDBOX in tag                    # ...and is still boxed in
    assert "<option" not in tag
    # the title renders as text, not as a placeholder
    assert "&#123;&#123;VERSION_OPTIONS&#125;&#125;" in body


@pytest.mark.parametrize("evil", [
    "{{RAW_URL}}", "{{ARTIFACT_ID}}", "{{DESCRIPTION}}", "{{SANDBOX}}",
    "{{VERSION}}", "{{ROWS}}", "{{COUNT}}", "{{VIEWER}}", "{{",
])
def test_no_placeholder_in_a_title_reaches_the_second_pass(make_client, evil):
    c = make_client()
    a = publish(c, title=evil)
    body = c.get(f"/a/{a['id']}", headers=local(c)).text
    tag = _iframe_tag(body)
    assert _raw_src(tag, a["id"], 1)
    assert IFRAME_SANDBOX in tag
    gallery = c.get("/", headers=local(c)).text
    assert f'href="/a/{a["id"]}"' in gallery


def test_fill_is_one_pass():
    fill = artifact_server._fill
    assert fill("{{A}}", {"A": "{{B}}", "B": "boom"}) == "{{B}}"
    assert fill("{{A}} {{B}}", {"A": "x", "B": "y"}) == "x y"
    assert fill("{{UNKNOWN}}", {"A": "x"}) == "{{UNKNOWN}}"
    # css and js braces are not placeholders
    assert fill("body{margin:0}", {}) == "body{margin:0}"
    assert fill("function(){ return {}; }", {}) == "function(){ return {}; }"


def test_esc_neutralises_braces():
    assert artifact_server._esc("{{X}}") == "&#123;&#123;X&#125;&#125;"
    assert artifact_server._esc('<b>"') == "&lt;b&gt;&quot;"


# --- D18: the token is minted after the bind ----------------------------------

def test_a_live_server_keeps_its_token(make_client, tmp_path, monkeypatch):
    """D18. A second start used to overwrite the running server's token, so
    scripts/artifact.sh authenticated with a secret nobody honoured and the
    operator was told "404 Not Found" for what was really an auth failure."""
    c = make_client()
    first = c.app_token
    token_file = tmp_path / "run" / "artifact-local.token"
    assert token_file.read_text() == first

    monkeypatch.setattr(artifact_server, "_health_answers",
                        lambda *a, **k: True)          # something IS live
    app2 = artifact_server.create_app()
    assert app2.state.local_token == first
    assert token_file.read_text() == first

    monkeypatch.setattr(artifact_server, "_health_answers",
                        lambda *a, **k: False)         # nothing is
    app3 = artifact_server.create_app()
    assert app3.state.local_token != first
    assert token_file.read_text() == app3.state.local_token


def test_main_refuses_a_taken_port_without_touching_the_token(env, monkeypatch,
                                                              tmp_path):
    held = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    held.bind(("127.0.0.1", 0))
    held.listen(1)
    port = held.getsockname()[1]
    try:
        monkeypatch.setenv("OPENBEAST_ARTIFACT_PORT", str(port))
        # main() binds _configured_host(): pin it to the held address, or a
        # LAN OPENBEAST_BIND would bind fine and run uvicorn forever
        monkeypatch.setenv("OPENBEAST_BIND", "127.0.0.1")
        run = tmp_path / "run"
        run.mkdir(parents=True, exist_ok=True)
        token_file = run / "artifact-local.token"
        token_file.write_text("the-live-servers-token")
        with pytest.raises(SystemExit):
            artifact_server.main()
        assert token_file.read_text() == "the-live-servers-token"
    finally:
        held.close()


# --- conventions --------------------------------------------------------------

def test_health_and_metrics(make_client):
    c = make_client()
    publish(c)
    h = c.get("/api/artifacts/health", headers=local(c)).json()
    assert h["status"] == "ok" and h["artifacts"] == 1
    m = c.get("/metrics", headers=local(c)).text
    assert "openbeast_artifact_requests_total" in m
    assert "openbeast_artifacts_stored 1" in m


def test_api_listing_shape(make_client):
    c = make_client()
    h = local(c)
    a = publish(c, description="d")
    body = c.get("/api/artifacts", headers=h).json()
    assert body["count"] == 1
    row = body["artifacts"][0]
    assert row["id"] == a["id"] and row["title"] == "Hello"
    assert row["versions"] == 1 and row["visibility"] == "private"
    assert row["url"].endswith(f"/a/{a['id']}")
    meta = c.get(f"/api/artifacts/{a['id']}", headers=h).json()
    assert meta["description"] == "d"
    assert meta["versions"][0]["url"].endswith(f"/a/{a['id']}/v/1")


def test_audit_log_is_0600_and_has_no_content(make_client, tmp_path):
    c = make_client()
    a = publish(c)
    c.get(f"/raw/{a['id']}/v/1/", headers=local(c))
    path = tmp_path / "run" / "artifact-audit.jsonl"
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    assert len(rows) >= 2
    for row in rows:
        assert {"ts", "login", "route", "id", "n", "outcome", "ms"} <= set(row)
    pub = [r for r in rows if r["route"] == "/api/artifacts"
           and r["outcome"] == 201][0]
    assert len(pub["sha256"]) == 64 and pub["bytes"] == len(PAGE.encode())
    blob = path.read_text()
    assert "<title>" not in blob and "<p>hi</p>" not in blob


def test_unlisted_login_is_audited_too(make_client, tmp_path):
    c = make_client(operators="max@example.com")
    c.get("/", headers=STRANGER)
    rows = [json.loads(x) for x in
            (tmp_path / "run" / "artifact-audit.jsonl").read_text().splitlines()]
    denied = [r for r in rows if r["outcome"] == 404]
    # security-2: the RESOLVED identity is null (it was refused); what was
    # claimed, and from which peer, is kept beside it — never logged as if
    # the named user had made the request.
    assert denied and denied[-1]["login"] is None
    assert denied[-1]["claimed_login"] == "nobody@example.com"
    assert denied[-1]["peer"] == "127.0.0.1"
    assert denied[-1]["denied"] == "anonymous"     # why, for the operator


# --- D23: every version resolution goes through the store ---------------------
# The store learned to survive a damaged meta.json (D14) and the SERVER kept
# re-deriving the version list from raw metadata in three more places, so the
# corruptions below turned five routes into an HTTP 500 — for the artifact's
# legitimate owner, over a record the store itself can still serve pages out
# of. `test_corrupt_record_does_not_poison_the_listing` in the store suite
# only ever covered list_artifacts(); nothing covered a route. These do.

def _meta_file(artifact_id: str) -> str:
    return os.path.join(store.store_root(), artifact_id, "meta.json")


def _corrupt(artifact_id: str, mutate) -> None:
    """Damage meta.json the way a truncated write or a hand-edit does."""
    with open(_meta_file(artifact_id), "r", encoding="utf-8") as fh:
        meta = json.load(fh)
    mutate(meta)
    with open(_meta_file(artifact_id), "w", encoding="utf-8") as fh:
        json.dump(meta, fh)


def _set(key, value):
    def mutate(meta):
        meta[key] = value
    return mutate


def _drop(key):
    def mutate(meta):
        meta.pop(key, None)
    return mutate


def _prepend(entry):
    def mutate(meta):
        meta["versions"] = [entry] + list(meta.get("versions") or [])
    return mutate


CORRUPTIONS = {
    # `versions` is not a list at all (a dict is what a hand-merge produces)
    "versions-is-a-dict": _set("versions", {"1": {"n": 1}}),
    "versions-is-a-string": _set("versions", "v1"),
    "versions-is-missing": _drop("versions"),
    # the list is a list, but the entries are not records
    "entry-is-null": _prepend(None),
    "entry-is-a-string": _prepend("v1"),
    "n-is-not-a-number": _set("versions", [{"n": "two", "ts": "2026-01-01"}]),
    # the pointer is junk, or points at a version that is not there
    "current-points-nowhere": _set("current", 99),
    "current-is-a-string": _set("current", "latest"),
    "current-is-null": _set("current", None),
    # the record cannot even name itself — meta["id"] was a KeyError away
    # from a 500 on five routes
    "id-is-missing": _drop("id"),
    "id-is-not-a-string": _set("id", 7),
}


@pytest.mark.parametrize("corruption", sorted(CORRUPTIONS))
def test_a_corrupt_record_never_500s_any_route(make_client, corruption):
    """D23. Every route, for the OWNER, on a record whose vN directories are
    all still on disk: the answer is the page, not a server error."""
    c = make_client()
    a = publish(c, files={"app.js": "console.log(1)"})
    _corrupt(a["id"], CORRUPTIONS[corruption])
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                         base_url="http://127.0.0.1:3004")
    h = local(c)
    for path in ("/",
                 f"/a/{a['id']}",
                 f"/a/{a['id']}/v/1",
                 f"/raw/{a['id']}/v/1/",
                 f"/raw/{a['id']}/v/1/app.js",
                 f"/api/artifacts/{a['id']}",
                 "/api/artifacts"):
        r = quiet.get(path, headers=h)
        assert r.status_code == 200, (corruption, path, r.status_code, r.text)
    # the page still renders, from the version that really exists
    assert PAGE in quiet.get(f"/raw/{a['id']}/v/1/", headers=h).text
    assert "console.log(1)" in \
        quiet.get(f"/raw/{a['id']}/v/1/app.js", headers=h).text
    # ...and the shell still frames it, sandbox intact
    tag = _iframe_tag(quiet.get(f"/a/{a['id']}", headers=h).text)
    assert _raw_src(tag, a["id"], 1) and IFRAME_SANDBOX in tag


@pytest.mark.parametrize("corruption", sorted(CORRUPTIONS))
def test_a_corrupt_record_never_500s_a_stranger_either(make_client,
                                                       corruption):
    """The same corruptions through a caller who may NOT see the page: the
    answer must be the flat 404, never a 500 (which announces the route as
    loudly as a 405 does — D9)."""
    c = make_client(operators="max@example.com,kid@example.com")
    a = publish(c)                                    # owner: max
    _corrupt(a["id"], CORRUPTIONS[corruption])
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                         base_url="http://127.0.0.1:3004")
    for path in (f"/a/{a['id']}", f"/a/{a['id']}/v/1", f"/raw/{a['id']}/v/1/",
                 f"/raw/{a['id']}/v/1/app.js", f"/api/artifacts/{a['id']}"):
        r = quiet.get(path, headers=KID)
        assert r.status_code == 404, (corruption, path)
        assert r.json() == FLAT_404, (corruption, path)


def test_a_dangling_current_resolves_to_the_newest_version(make_client):
    """D23, the coercion. `current` is a pointer, not a fact: a rollback that
    lost its write, or a hand-edit, must not 404 the owner out of a page
    whose versions are all present."""
    c = make_client()
    a = publish(c)
    publish(c, artifact_id=a["id"], html="<title>Two</title>second")
    _corrupt(a["id"], _set("current", 99))
    h = local(c)
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                         base_url="http://127.0.0.1:3004")
    assert quiet.get(f"/a/{a['id']}", headers=h).status_code == 200
    assert 'value="2" selected' in quiet.get(f"/a/{a['id']}", headers=h).text
    assert quiet.get(f"/api/artifacts/{a['id']}", headers=h).json()["current"] == 2
    # an explicitly addressed version is still exactly what was asked for
    assert PAGE in quiet.get(f"/raw/{a['id']}/v/1/", headers=h).text


def test_a_version_the_meta_lost_is_still_served_from_disk(make_client):
    """D23/D14 together: meta's list is unusable, the vN directories are
    fine, and the store's helper falls back to them. The owner keeps their
    page instead of meeting a 500."""
    c = make_client()
    a = publish(c)
    publish(c, artifact_id=a["id"], html="<title>Two</title>second")
    _corrupt(a["id"], _set("versions", "gone"))
    h = local(c)
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                         base_url="http://127.0.0.1:3004")
    assert "second" in quiet.get(f"/raw/{a['id']}/v/2/", headers=h).text
    assert PAGE in quiet.get(f"/raw/{a['id']}/v/1/", headers=h).text
    body = quiet.get(f"/a/{a['id']}", headers=h)
    assert body.status_code == 200
    assert 'value="2"' in body.text and 'value="1"' in body.text
    meta = quiet.get(f"/api/artifacts/{a['id']}", headers=h).json()
    assert [v["n"] for v in meta["versions"]] == [1, 2]
    assert meta["versions"][1]["url"].endswith(f"/a/{a['id']}/v/2")


def test_the_server_asks_the_store_to_resolve_versions(make_client,
                                                       monkeypatch):
    """The mechanism, not just the symptom: every route resolves through
    store._resolvable_versions() rather than re-deriving the list itself."""
    c = make_client()
    a = publish(c, files={"app.js": "x"})
    seen = []
    real = store._resolvable_versions
    monkeypatch.setattr(store, "_resolvable_versions",
                        lambda aid, meta: (seen.append(aid),
                                           real(aid, meta))[1])
    h = local(c)
    for path in (f"/a/{a['id']}", f"/a/{a['id']}/v/1", f"/raw/{a['id']}/v/1/",
                 f"/raw/{a['id']}/v/1/app.js", f"/api/artifacts/{a['id']}"):
        assert c.get(path, headers=h).status_code == 200, path
        assert seen, f"{path} resolved versions without the store helper"
        seen.clear()


# --- D24: the slash redirect was an oracle ------------------------------------

def test_a_trailing_slash_is_not_a_route_oracle(make_client):
    """D24. Starlette answers an unmatched `/api/artifacts/` with a 307 to
    `/api/artifacts` — from the ROUTER, after the identity middleware and
    before any route code, so no auth check could suppress it. 307 here and
    404 there reads the route table out one path at a time."""
    c = make_client()
    a = publish(c)
    probes = [
        "/api/artifacts/",                       # exists without the slash
        f"/api/artifacts/{a['id']}/",
        "/api/artifacts/health/",
        f"/a/{a['id']}/",
        f"/a/{a['id']}/v/1/",
        "/metrics/",
        "/nope/",                                # does not exist either way
        "/definitely/not/a/route/",
    ]
    seen = set()
    for path in probes:
        r = c.get(path, headers=MAX, follow_redirects=False)
        assert r.status_code == 404, (path, r.status_code)
        assert r.json() == FLAT_404, path
        assert "location" not in {k.lower() for k in r.headers}, path
        seen.add((r.text, r.headers.get("content-length")))
    # byte-identical to an ordinary miss, exactly like every other refusal
    r = c.get("/a/00000000-0000-4000-8000-000000000000", headers=MAX)
    seen.add((r.text, r.headers.get("content-length")))
    assert len(seen) == 1, seen
    # and the real paths still work, for everyone who should have them
    assert c.get("/api/artifacts", headers=local(c)).status_code == 200
    assert c.get(f"/a/{a['id']}", headers=local(c)).status_code == 200


def test_the_slash_oracle_is_shut_for_writes_too(make_client):
    c = make_client()
    r = c.post("/api/artifacts/", json={"html": PAGE}, headers=local(c),
               follow_redirects=False)
    assert r.status_code == 404 and r.json() == FLAT_404
    assert "location" not in {k.lower() for k in r.headers}


# --- D27: refusals cannot grow the audit file without bound -------------------

def _rows(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def _denied(path, reason):
    return [r for r in _rows(path) if r.get("denied") == reason]


def _metric(text, **labels):
    """The counter for one exact label set, or 0."""
    want = [f'{k}="{v}"' for k, v in labels.items()]
    for ln in text.splitlines():
        if ln.startswith("openbeast_artifact_requests_total") and \
                all(w in ln for w in want):
            return int(ln.rsplit(" ", 1)[1])
    return 0


def test_refusals_stop_growing_the_audit_file(make_client, tmp_path,
                                              monkeypatch):
    """D27. ~89 bytes a row, no rotation, no bound, and writable by anyone
    who can reach the port: a disk-fill primitive that needed no credentials
    at all. Past the budget, refusals of THAT REASON are counter-only.

    R5 corrected what this test asserted. The budget was one process-lifetime
    counter for every reason at once, so ~1000 anonymous GETs — about a
    second of typing — blinded the audit log to every later refusal for the
    life of the process; and the code's claim that "nothing is lost but the
    repetition" was false, which this test faithfully repeated. What is lost
    is the per-request detail. What survives is the count AND the reason.
    """
    monkeypatch.setattr(artifact_server, "DENY_AUDIT_ROWS", 3)
    c = make_client()
    publish(c)                                   # a real row, not a refusal
    path = tmp_path / "run" / "artifact-audit.jsonl"

    for _ in range(40):
        assert c.get("/api/artifacts").status_code == 404      # anonymous
    settled = path.stat().st_size
    assert len(_denied(path, "anonymous")) == 3
    # one row says where the trail went, so the operator is never puzzled —
    # and it names the reason, because the budget is per reason now.
    notes = _denied(path, "audit-budget")
    assert len(notes) == 1
    assert notes[0]["reason"] == "anonymous"
    assert "anonymous" in notes[0]["note"] and "metrics" in notes[0]["note"]

    for _ in range(40):
        c.get("/api/artifacts")
    assert path.stat().st_size == settled, "the file is still growing"

    # What is NOT lost: the count, and the REASON, as a bounded label (R5).
    # A middleware refusal never reaches the router, so the route labels as
    # the constant "<unmatched>" (D11) — no attacker-named series either.
    m = c.get("/metrics", headers=local(c)).text
    n = _metric(m, route=artifact_server.UNMATCHED_ROUTE, outcome="404",
                reason="anonymous")
    assert n >= 80, m
    # What IS lost, stated honestly: the suppressed rows themselves. The
    # comment in the server used to claim otherwise.
    assert len(_denied(path, "anonymous")) == 3 < n

    # The shipped budget is finite and the window is finite. Asserted on the
    # REAL constants, so raising either past sanity fails here instead of
    # leaving a monkeypatched test green.
    assert isinstance(artifact_server.DENY_AUDIT_ROWS, int)
    assert 0 < artifact_server.DENY_AUDIT_ROWS <= 10_000
    assert 0 < artifact_server.DENY_AUDIT_WINDOW_S <= 3600


def test_a_flood_of_one_refusal_cannot_blind_the_others(make_client, tmp_path,
                                                        monkeypatch):
    """R5, the finding itself. The budget was shared, so the cheapest refusal
    an anonymous caller can mint bought silence for every other kind — the
    `ambiguous-identity` signal D29 exists to catch included. Per reason, the
    flood only silences itself."""
    monkeypatch.setattr(artifact_server, "DENY_AUDIT_ROWS", 2)
    c = make_client()
    path = tmp_path / "run" / "artifact-audit.jsonl"

    for _ in range(30):                          # spend the anonymous budget
        assert c.get("/api/artifacts").status_code == 404
    assert len(_denied(path, "anonymous")) == 2

    two = [("tailscale-user-login", "max@example.com"),
           ("tailscale-user-login", "kid@example.com")]
    assert c.get("/", headers=two).status_code == 404
    assert len(_denied(path, "ambiguous-identity")) == 1, \
        "the signal D29 exists to catch was suppressed by an unrelated flood"

    # a third reason keeps its own budget too
    monkeypatch.setitem(store.CAPS, "version_bytes", 64)
    r = c.post("/api/artifacts", content=b'{"html": "' + b"x" * 200 + b'"}',
               headers={"Content-Type": "application/json"})
    assert r.status_code == 404
    assert len(_denied(path, "oversize")) == 1

    # every reason is its own metric series, and the set is bounded: five
    # constants, none of them attacker-named.
    m = c.get("/metrics", headers=local(c)).text
    for reason in ("anonymous", "ambiguous-identity", "oversize"):
        assert _metric(m, outcome="404", reason=reason) >= 1, reason
    reasons = {ln.split('reason="', 1)[1].split('"', 1)[0]
               for ln in m.splitlines()
               if ln.startswith("openbeast_artifact_requests_total")}
    assert reasons <= (set(artifact_server.DENY_REASONS)
                       | {"", artifact_server.DENY_OTHER}), reasons


class _FakeClock:
    """artifact_server's audit clock, advanced by hand. The budget tests used
    a real 0.05 s window and needed five TestClient requests to land inside
    it; on a loaded runner they failed 8 times in 10 (review 2026-11-16).
    The window stays the production 300 s and time only moves when told."""

    def __init__(self, monkeypatch, start=1000.0):
        self.now = start
        monkeypatch.setattr(artifact_server, "_audit_clock", lambda: self.now)

    def advance(self, seconds):
        self.now += seconds


def test_the_audit_budget_recovers_when_the_window_turns_over(
        make_client, tmp_path, monkeypatch):
    """R5. A process-lifetime budget stays spent until the next restart, so
    one flood blinded the log for as long as the server ran. It resets."""
    monkeypatch.setattr(artifact_server, "DENY_AUDIT_ROWS", 1)
    clock = _FakeClock(monkeypatch)
    c = make_client()
    path = tmp_path / "run" / "artifact-audit.jsonl"
    for _ in range(5):
        c.get("/api/artifacts")
    assert len(_denied(path, "anonymous")) == 1
    clock.advance(artifact_server.DENY_AUDIT_WINDOW_S - 1)
    for _ in range(5):                  # still inside the window: no new row
        c.get("/api/artifacts")
    assert len(_denied(path, "anonymous")) == 1
    clock.advance(2)
    for _ in range(5):
        c.get("/api/artifacts")
    assert len(_denied(path, "anonymous")) == 2, "the window never turned over"


def test_a_refusal_reason_can_never_forge_a_metric_series(make_client):
    """R5's label is bounded by construction, not by hoping the middleware
    only ever writes constants."""
    assert artifact_server._deny_label("anonymous") == "anonymous"
    assert artifact_server._deny_label("") == ""
    assert artifact_server._deny_label(None) == ""
    for hostile in ('x" nasty="1', "../../etc", "a" * 500, 17, ["x"]):
        assert artifact_server._deny_label(hostile) == artifact_server.DENY_OTHER


def test_a_refused_operator_is_still_audited(make_client, tmp_path,
                                             monkeypatch):
    """The budget applies to callers the server cannot identify. The rig's
    own failures — an oversized publish, say — stay in the log."""
    monkeypatch.setattr(artifact_server, "DENY_AUDIT_ROWS", 0)
    c = make_client()
    monkeypatch.setitem(store.CAPS, "version_bytes", 64)
    r = c.post("/api/artifacts", content=b'{"html": "' + b"x" * 200 + b'"}',
               headers={**local(c), "Content-Type": "application/json"})
    assert r.status_code == 404
    rows = [json.loads(x) for x in
            (tmp_path / "run" / "artifact-audit.jsonl").read_text().splitlines()
            if x.strip()]
    assert [r for r in rows if r.get("denied") == "oversize"]


# --- D29: the small ones ------------------------------------------------------

def test_head_on_health_is_not_a_404(make_client):
    """D29. FastAPI does not add HEAD to an @app.get route, so `curl -I` —
    the cheapest liveness probe there is — reported a healthy server down."""
    c = make_client()
    r = c.head("/api/artifacts/health")
    assert r.status_code == 200
    assert r.content == b""
    assert c.head("/api/artifacts/health", headers=local(c)).status_code == 200
    # GET is unchanged, body and all
    assert c.get("/api/artifacts/health").json() == {"status": "ok"}


def test_two_identity_headers_are_refused_not_resolved(make_client):
    """D29. Starlette keeps every copy of a header and `.get()` returns the
    first, so two logins used to authorise silently as whichever one a proxy
    chain happened to put first. Ambiguous identity is no identity."""
    c = make_client(operators="max@example.com,kid@example.com")
    a = publish(c, headers=local(c, MAX))
    two = [("tailscale-user-login", "max@example.com"),
           ("tailscale-user-login", "kid@example.com")]
    for path in ("/", f"/a/{a['id']}", "/api/artifacts", "/metrics",
                 "/api/artifacts/health"):
        r = c.get(path, headers=two)
        assert r.status_code == 404, path
        assert r.json() == FLAT_404, path
    # the order does not rescue it either way round
    assert c.get(f"/a/{a['id']}", headers=two[::-1]).status_code == 404
    # ...nor does doubling the locality token on a write
    r = c.post("/api/artifacts", json={"html": PAGE},
               headers=[("x-openbeast-local", c.app_token),
                        ("x-openbeast-local", c.app_token),
                        ("content-type", "application/json")])
    assert r.status_code == 404
    # one header each is still fine
    assert c.get(f"/a/{a['id']}", headers=MAX).status_code == 200


def test_the_ambiguity_is_audited_with_its_reason(make_client, tmp_path):
    c = make_client()
    c.get("/", headers=[("tailscale-user-login", "max@example.com"),
                        ("tailscale-user-login", "kid@example.com")])
    rows = [json.loads(x) for x in
            (tmp_path / "run" / "artifact-audit.jsonl").read_text().splitlines()
            if x.strip()]
    assert rows[-1]["denied"] == "ambiguous-identity"


def test_an_ownership_refusal_is_indistinguishable_from_a_miss(make_client):
    """D29. `400 "not your artifact"` confirmed a page exists at an id where
    a nonexistent one answers 404 — a map of the store, one id at a time, for
    anyone holding the locality token."""
    c = make_client(operators=R2_OPERATORS)
    a = publish(c, headers=local(c, MAX))          # owner: max
    miss = c.patch("/api/artifacts/00000000-0000-4000-8000-000000000000",
                   json={"description": "x"}, headers=_as(c, KID))
    hit = c.patch(f"/api/artifacts/{a['id']}", json={"visibility": "tailnet"},
                  headers=_as(c, KID))             # kid, not max
    assert hit.status_code == miss.status_code == 404
    assert hit.text == miss.text
    assert hit.headers.get("content-length") == miss.headers.get("content-length")
    # the republish path says exactly as little: the rig administers max's
    # page, but PUBLISHING into it stays the owner's own act
    r = c.post("/api/artifacts", json={"html": PAGE, "artifact_id": a["id"]},
               headers=local(c))
    assert r.status_code == 404 and r.json() == FLAT_404
    # and a real failure is still a real failure for the rig
    r = c.post("/api/artifacts", json={"title": "no html"}, headers=local(c))
    assert r.status_code == 400 and "html" in r.json()["detail"]


# --- v1.4.0 adversarial review ----------------------------------------------

def test_a_foreign_host_is_refused_before_the_identity_gate(make_client):
    """DNS rebinding. This server had NO Host validation while beast-chat,
    written the same week and published the same way, had it.

    A page loaded from `http://evil.example:3004/` that then rebinds that name
    to 127.0.0.1 becomes SAME-ORIGIN with this server — and same-origin lets
    it set arbitrary request headers, including the `Tailscale-User-Login`
    header that IS the read gate. On a default rig the owner string is the
    public constant LOCAL_LOGIN, so nothing had to be guessed. A browser
    cannot forge `Host`; that is what makes pinning it the fix.
    """
    c = make_client()
    a = publish(c)
    evil = TestClient(c.asgi_app, client=("127.0.0.1", 50000), base_url="http://evil.example:3004",
                      raise_server_exceptions=False)
    # Identify with the LOCALITY TOKEN, not with LOCAL_LOGIN as a header.
    # This test used to present `Tailscale-User-Login: local`, which worked
    # only because the rig's own login was accepted from a header — the read
    # hole closed alongside this (a constant printed in the docs is not a
    # credential). The test is about HOST pinning, so any working identity
    # serves; the token is the one a rig-local caller actually has.
    me = local(c)
    for path in ("/", f"/a/{a['id']}", "/api/artifacts",
                 f"/api/artifacts/{a['id']}", f"/raw/{a['id']}/v/1/",
                 "/api/artifacts/health"):
        r = evil.get(path, headers=me)
        assert r.status_code == 400, f"{path} answered a rebound Host: {r.status_code}"
    # and the trusted client is unaffected
    assert c.get("/api/artifacts", headers=me).status_code == 200


def test_the_rigs_own_login_is_not_a_presentable_credential(make_client):
    """`LOCAL_LOGIN` is the documented constant every CLI and campaign publish
    is owned by on a rig with no allowlist, and it was accepted FROM A HEADER
    — so any caller that could reach the port and set headers read every
    private page the rig had published, because `can_view` is a plain owner
    comparison. Same defect class R6 deleted `owner_webui_id` for."""
    c = make_client()
    a = publish(c)                                    # owned by the rig
    assert store.get_meta(a["id"])["visibility"] == "private"
    forged = {"Tailscale-User-Login": artifact_server.LOCAL_LOGIN}
    assert c.get("/api/artifacts", headers=forged).status_code == 404
    assert c.get(f"/api/artifacts/{a['id']}", headers=forged).status_code == 404
    assert c.get(f"/raw/{a['id']}/v/1/", headers=forged).status_code == 404
    # the real rig identity — the locality token — still works
    assert c.get(f"/api/artifacts/{a['id']}", headers=local(c)).status_code == 200


def test_the_rig_owner_is_a_valid_identity_not_the_first_allowlist_entry(make_client):
    """`operators[0]` verbatim became an artifact OWNER via the ContextVar
    that feeds `default_owner()`, so a malformed first entry silently owned
    every rig publish — and `can_view` could then never match anyone.

    Deliberately NOT fixed by filtering the allowlist itself: an all-invalid
    list would become indistinguishable from NO list, flipping the server from
    allowlist mode into accept-any-identity. That fail-open would be worse
    than the bug."""
    c = make_client(operators="not-an-email, max@example.com")
    a = publish(c)
    owner = store.get_meta(a["id"])["owner"]
    # F-A1: the rig publishes as the rig, whatever the list says; the list's
    # first VALID entry is who administers it
    assert owner == "rig", f"rig published as {owner!r}"
    assert store.admins() == ["max@example.com"]
    assert c.get(f"/a/{a['id']}", headers=MAX).status_code == 200
    # an all-invalid allowlist administers nothing, and must NOT turn the
    # read gate off
    c2 = make_client(operators="not-an-email")
    b = publish(c2)
    assert store.get_meta(b["id"])["owner"] == artifact_server.RIG_LOGIN
    assert c2.get("/api/artifacts",
                  headers={"Tailscale-User-Login": "stranger@example.com"}
                  ).status_code == 404, "an all-invalid allowlist failed OPEN"


def test_a_rebound_host_never_reaches_the_audit_log(make_client, tmp_path):
    """Host pinning is OUTSIDE the audit middleware, so a rebinding flood
    cannot write rows either. Ordering, asserted rather than assumed."""
    c = make_client()
    path = tmp_path / "run" / "artifact-audit.jsonl"
    before = path.stat().st_size if path.exists() else 0
    evil = TestClient(c.asgi_app, client=("127.0.0.1", 50000), base_url="http://evil.example:3004",
                      raise_server_exceptions=False)
    for _ in range(20):
        assert evil.get("/api/artifacts").status_code == 400
    after = path.stat().st_size if path.exists() else 0
    assert after == before, "a refused Host still wrote audit rows"


def test_anonymous_health_cannot_grow_the_audit_file(make_client, tmp_path,
                                                     monkeypatch):
    """The other half of D27, which D27 missed.

    `/api/artifacts/health` is deliberately exempt from the anonymity gate,
    so a health hit never sets `denied` — and the budget was keyed on
    `denied`. The row therefore took the un-budgeted branch: an
    unauthenticated, unrotated, unbounded append. This is the same assertion
    test_refusals_stop_growing_the_audit_file makes for /api/artifacts, which
    is exactly why its absence here was the signpost.
    """
    monkeypatch.setattr(artifact_server, "DENY_AUDIT_ROWS", 3)
    c = make_client()
    path = tmp_path / "run" / "artifact-audit.jsonl"
    for _ in range(40):
        assert c.get("/api/artifacts/health").status_code == 200
    settled = path.stat().st_size
    for _ in range(40):
        assert c.get("/api/artifacts/health").status_code == 200
    assert path.stat().st_size == settled, "the file is still growing"
    notes = _denied(path, "audit-budget")
    assert len(notes) == 1 and notes[0]["reason"] == "anon-success"
    # liveness is NOT what got budgeted — the probe still answers
    assert c.get("/api/artifacts/health").json()["status"] == "ok"


def test_an_audit_row_can_never_carry_an_8kb_identity(make_client, tmp_path):
    """A bounded row COUNT with an unbounded row SIZE is not a bound: an
    8 KB login header produced an 8 KB audit row, so the D27 budget still
    bought ~8 MB per reason per window. The raw path beside it was already
    capped; the login was not."""
    c = make_client()
    path = tmp_path / "run" / "artifact-audit.jsonl"
    huge = {"Tailscale-User-Login": "A" * 8000}
    c.get("/api/artifacts/health", headers=huge)
    c.get("/api/artifacts", headers=huge)          # a refusal, also capped
    rows = _rows(path)
    assert rows, "nothing was audited at all"
    assert max(len(r.get("login") or "") for r in rows) <= 128
    assert max(len(json.dumps(r)) for r in rows) < 600


def test_a_failed_mixed_patch_never_widens_visibility(make_client):
    """Three independent store writes, no rollback. With `visibility` applied
    FIRST, `{"visibility": "tailnet", "current": 999}` answered 400 *having
    already made the artifact tailnet-readable* — the caller is told the
    request failed while the page is now shared, at a pointer they were
    trying to move. The only widening write goes last."""
    c = make_client()
    a = publish(c)
    aid = a["id"]
    assert store.get_meta(aid)["visibility"] == "private"
    r = c.patch(f"/api/artifacts/{aid}",
                json={"visibility": "tailnet", "current": 999},
                headers=local(c))
    assert r.status_code == 400
    meta = store.get_meta(aid)
    assert meta["visibility"] == "private", "the failed patch widened it anyway"
    assert not store.can_view(meta, "stranger@example.com")
    # description is non-widening, so a partial there is acceptable — but the
    # valid single-field patch must still work
    assert c.patch(f"/api/artifacts/{aid}", json={"visibility": "tailnet"},
                   headers=local(c)).status_code == 200
    assert store.get_meta(aid)["visibility"] == "tailnet"


# --- the write routes, on a damaged record (review [4], [14], [15]) ---------
# The D23 sweep above walks GET routes only, so the two routes that WRITE were
# never covered: both 500'd AFTER committing. That is the worst shape a bug of
# this family can take — the caller is told the request failed while the store
# has already moved.

@pytest.mark.parametrize("corruption", sorted(CORRUPTIONS))
def test_patch_never_500s_on_a_corrupt_record(make_client, corruption):
    """PATCH's response block indexed raw meta["id"] and called artifact_url
    on it OUTSIDE the ArtifactError guard, so an id-less record answered 500
    for a visibility change that had already committed and widened the page."""
    c = make_client()
    a = publish(c)
    _corrupt(a["id"], CORRUPTIONS[corruption])
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                       base_url="http://127.0.0.1:3004")
    r = quiet.patch(f"/api/artifacts/{a['id']}",
                    json={"visibility": "tailnet"}, headers=local(c))
    assert r.status_code < 500, (corruption, r.status_code, r.text)
    if r.status_code == 200:
        # the answer must name the artifact the caller asked about, never a
        # junk id out of the damaged record
        assert r.json()["id"] == a["id"], corruption
        assert a["id"] in r.json()["url"], corruption
        # and it must report the state the store actually committed
        assert r.json()["visibility"] == "tailnet", corruption


@pytest.mark.parametrize("corruption", sorted(CORRUPTIONS))
def test_publish_never_500s_into_a_corrupt_record(make_client, corruption):
    """A republish into a record whose `versions` list contains junk used to
    commit the version (dir written, current moved, index.jsonl appended) and
    THEN raise out of the response block, so artifact.sh printed
    'publish failed (HTTP 500)' for a page that was live."""
    c = make_client()
    a = publish(c)
    _corrupt(a["id"], CORRUPTIONS[corruption])
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                       base_url="http://127.0.0.1:3004")
    r = quiet.post("/api/artifacts",
                   json={"html": PAGE, "artifact_id": a["id"]},
                   headers=local(c))
    assert r.status_code < 500, (corruption, r.status_code, r.text)
    if r.status_code == 201:
        # whatever it answered, the page it just wrote must be servable
        n = r.json()["version"]
        got = quiet.get(f"/raw/{a['id']}/v/{n}/", headers=local(c))
        assert got.status_code == 200, corruption
        assert PAGE in got.text, corruption


# --- publish-time validation (review [5], [6], [23]) ------------------------

def test_a_file_path_cannot_be_both_a_file_and_a_directory(make_client):
    """"a" + "a/b": each path is individually valid and they are not
    duplicates, but on disk "a" is a file and then makedirs(".../files/a")
    raises FileExistsError — which escaped as a 500 where the contract
    promises a 400."""
    c = make_client()
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                       base_url="http://127.0.0.1:3004")
    r = quiet.post("/api/artifacts",
                   json={"html": PAGE,
                         "files": {"a": "x", "a/b": "y"}},
                   headers=local(c))
    assert r.status_code == 400, (r.status_code, r.text)
    assert "collides" in r.text
    # order must not matter: the dict is sorted before the write loop, but the
    # validation pass has to catch it either way round
    r = quiet.post("/api/artifacts",
                   json={"html": PAGE,
                         "files": {"deep/nested/leaf": "y", "deep": "x"}},
                   headers=local(c))
    assert r.status_code == 400, (r.status_code, r.text)


def test_a_published_path_cannot_carry_a_newline(make_client):
    """_SEG_RE used `$`, which in Python also matches before a single trailing
    newline, so "dir\\n/app.js" passed a validator whose own comment promises
    no control characters — and became a directory named "dir\\n"."""
    c = make_client()
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                       base_url="http://127.0.0.1:3004")
    # An INTERIOR segment is what survived: _check_file_path strips the whole
    # path, so only a trailing newline on the LAST segment was ever normalised
    # away. "dir\n/app.js" reached disk as a directory literally named "dir\n".
    for bad in ("dir\n/app.js", "a\nb/c.js", "x/y\n/z.js", "dir\r/app.js"):
        r = quiet.post("/api/artifacts",
                       json={"html": PAGE, "files": {bad: "x"}},
                       headers=local(c))
        assert r.status_code == 400, (bad, r.status_code, r.text)
    # Trailing whitespace on the whole path is normalised, not rejected — and
    # what lands on disk must be the normalised name, with no stray byte.
    a = publish(c, files={"app.js\n": "console.log(1)"})
    got = c.get(f"/raw/{a['id']}/v/1/app.js", headers=local(c))
    assert got.status_code == 200 and "console.log(1)" in got.text
    files_dir = os.path.join(store.store_root(), a["id"], "v1", "files")
    assert sorted(os.listdir(files_dir)) == ["app.js"], os.listdir(files_dir)


def test_every_directory_in_the_store_is_0700(make_client):
    """os.makedirs applies `mode=` to the LEAF only — CPython recurses without
    it — so one deep call left <root>/<id>, vN/files and every intermediate
    files/ subdirectory at 0777 & ~umask while the module header claimed
    "0700 all the way down"."""
    # A PERMISSIVE UMASK, SET HERE. The assertion is that the code passes an
    # explicit 0700 — but a directory created with NO mode inherits
    # 0777 & ~umask, so on a runner with umask 077 it is 0700 anyway and this
    # test passed with the fix fully reverted. Measured: reverted + umask 022
    # fails, reverted + umask 077 passes. Constructing the umask is the
    # difference between testing the code and testing the machine.
    old_umask = os.umask(0o022)
    try:
        c = make_client()
        a = publish(c, files={"deep/nested/app.js": "console.log(1)",
                              "deep/other.css": "b{}"})
    finally:
        os.umask(old_umask)
    root = store.store_root()
    checked = 0
    for dirpath, dirnames, _files in os.walk(root):
        for d in dirnames:
            full = os.path.join(dirpath, d)
            mode = stat.S_IMODE(os.stat(full).st_mode)
            assert mode == 0o700, (os.path.relpath(full, root), oct(mode))
            checked += 1
    assert checked >= 5, f"walked too little to prove anything ({checked})"
    # and the page is still intact through the tightened chain
    r = c.get(f"/raw/{a['id']}/v/1/deep/nested/app.js", headers=local(c))
    assert r.status_code == 200 and "console.log(1)" in r.text


# --- removal (review [32], [18]) --------------------------------------------

def test_an_unparseable_record_can_still_be_deleted(make_client):
    """Every READ path treats a truncated meta.json as absent, but remove()
    let _read_meta's ArtifactError escape as a 400 — so the record was
    invisible, unservable AND undeletable through every API, recoverable only
    by rm -rf inside the 0700 store."""
    c = make_client()
    a = publish(c)
    with open(_meta_file(a["id"]), "w", encoding="utf-8") as fh:
        fh.write('{"id": "' + a["id"] + '", "versions": [')   # truncated
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                       base_url="http://127.0.0.1:3004")
    # it is invisible, as before
    assert quiet.get(f"/api/artifacts/{a['id']}", headers=local(c)).status_code == 404
    # ...and now it is removable
    r = quiet.delete(f"/api/artifacts/{a['id']}", headers=local(c))
    assert r.status_code == 200, (r.status_code, r.text)
    assert not os.path.isdir(os.path.join(store.store_root(), a["id"]))


def test_deleting_an_id_that_never_existed_leaves_no_lock_file(make_client):
    """remove() took the per-id lock before checking existence, so every
    DELETE of an unknown id left a permanent _ID_LOCKS entry and a zero-byte
    <root>/.locks/<id>.lock behind."""
    c = make_client()
    publish(c)                                   # a real record, so the store exists
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                       base_url="http://127.0.0.1:3004")
    locks = os.path.join(store.store_root(), ".locks")
    before = set(os.listdir(locks)) if os.path.isdir(locks) else set()
    for i in range(5):
        r = quiet.delete(f"/api/artifacts/ghost-{i}", headers=local(c))
        assert r.status_code == 404, (i, r.status_code)
    after = set(os.listdir(locks)) if os.path.isdir(locks) else set()
    assert after == before, sorted(after - before)


# --- the raw route's index.html spelling (review [26]) ----------------------

def test_a_whitespace_spelled_index_html_still_gets_the_skeleton(make_client):
    """/raw/<id>/v/<n>/%20index.html missed the raw_page delegation (which
    strips only slashes) while the store's read_file (which strips whitespace)
    matched index.html and returned the page — served with no doctype,
    charset or viewport, i.e. in quirks mode."""
    c = make_client()
    a = publish(c)
    plain = c.get(f"/raw/{a['id']}/v/1/", headers=local(c))
    assert plain.status_code == 200
    assert "<!doctype html>" in plain.text.lower()
    for spelling in ("%20index.html", "index.html%20", "%20"):
        r = c.get(f"/raw/{a['id']}/v/1/{spelling}", headers=local(c))
        assert r.status_code == 200, (spelling, r.status_code)
        assert "<!doctype html>" in r.text.lower(), spelling
        assert "viewport" in r.text, spelling
        # and the isolation policy is the same one the plain spelling gets
        assert r.headers["content-security-policy"] == EXPECTED_RAW_CSP, spelling


def test_an_UNREADABLE_record_does_not_bypass_the_ownership_check(make_client):
    """The fix for [32] (an unparseable meta.json made an artifact
    undeletable) originally caught `ArtifactError`, and _read_meta folded
    OSError and ValueError into that one class. So a transient read failure —
    EIO, a permissions accident — was treated as "no recorded owner" and the
    ownership check was SKIPPED. That is worse than the bug it closed:
    ownership is the only thing DELETE cannot guess at.

    Tested at the STORE, not through the HTTP route: DELETE is locality-gated,
    so a foreign-login request 404s before it ever reaches remove() — a route
    test here passes whether the store is right or wrong, which is exactly the
    vacuous shape this suite keeps catching. (It caught this one: the first
    version of this test passed against the reverted fix.)"""
    c = make_client()
    a = publish(c)                                    # owner: the local rig
    meta = _meta_file(a["id"])
    adir = os.path.join(store.store_root(), a["id"])

    # (1) UNPARSEABLE stays deletable — that is the [32] fix itself.
    with open(meta, "w", encoding="utf-8") as fh:
        fh.write('{"id": "' + a["id"] + '", "versions": [')
    assert store.remove(a["id"], owner="stranger@example.com") is True
    assert not os.path.isdir(adir)

    # (2) UNREADABLE must refuse, and leave the artifact alone.
    b = publish(c)
    bdir = os.path.join(store.store_root(), b["id"])
    bmeta = _meta_file(b["id"])
    os.chmod(bmeta, 0o000)
    try:
        if os.access(bmeta, os.R_OK):
            pytest.skip("cannot make a file unreadable here (running as root?)")
        with pytest.raises(store.ArtifactError) as e:
            store.remove(b["id"], owner="stranger@example.com")
        assert not isinstance(e.value, store.ArtifactMetaCorrupt), \
            "a read failure was classified as a parse failure"
        assert os.path.isdir(bdir), "the artifact was removed anyway"
    finally:
        os.chmod(bmeta, 0o600)
    # the real owner can still delete it once the record is readable
    assert store.remove(b["id"], owner=store.default_owner()) is True


def test_a_bad_visibility_value_commits_nothing(make_client):
    """The ordering comment in api_patch claimed set_current is "the only one
    that can fail after a successful sibling". It was not: a mixed body with a
    valid `current` and an INVALID visibility VALUE committed the rollback and
    then answered 400 — the caller told the request failed while the artifact
    had already moved.

    Validating the enum is safe to do FIRST, unlike pre-checking `current`:
    it tests the caller's own input and so cannot become an existence oracle
    for a non-owner."""
    c = make_client()
    a = publish(c)
    publish(c, artifact_id=a["id"])                  # now at v2
    before = store.get_meta(a["id"])
    assert before["current"] == 2
    quiet = TestClient(c.asgi_app, client=("127.0.0.1", 50000), raise_server_exceptions=False,
                       base_url="http://127.0.0.1:3004")
    r = quiet.patch(f"/api/artifacts/{a['id']}",
                    json={"current": 1, "visibility": "public-please"},
                    headers=local(c))
    assert r.status_code == 400, r.text
    after = store.get_meta(a["id"])
    assert after["current"] == 2, "the rollback committed despite the 400"
    assert after.get("visibility") == before.get("visibility")


# ---------------------------------------------------------------------------
# The capability path — supporting files have to LOAD, not merely be served
# ---------------------------------------------------------------------------
# Measured in headless Chromium against v1.4.0: a page published with
# `--file app.js --file style.css --file dot.png` rendered NONE of them. The
# sandboxed document has an opaque origin, so its own subresources are
# cross-site loads that `CORP: same-origin` refuses, and script-src/style-src
# had no 'self' at all. Every header test passed throughout, because a header
# test never asks a browser. These pin the three facts a browser needs.

def _shell_raw_url(c, a, n=1):
    import re
    html = c.get(f"/a/{a['id']}/v/{n}", headers=local(c)).text
    tag = re.search(r"<iframe[^>]*>", html).group(0)
    src = _raw_src(tag, a["id"], n)
    assert src, tag
    return src


def test_supporting_files_are_loadable_from_the_sandboxed_page(make_client):
    c = make_client()
    a = publish(c, files={"app.js": "x=1", "img/dot.png": {"b64": "iVBORw0KGgo="}})
    base = _shell_raw_url(c, a)
    page = c.get(base, headers=local(c))
    assert page.status_code == 200 and PAGE in page.text
    assert page.headers["content-security-policy"] == EXPECTED_RAW_CSP
    # the PAGE keeps same-origin: nothing legitimate embeds it cross-origin
    assert page.headers["cross-origin-resource-policy"] == "same-origin"
    for path in ("app.js", "img/dot.png"):
        r = c.get(base + path, headers=local(c))
        assert r.status_code == 200, path
        assert r.headers["cross-origin-resource-policy"] == "cross-origin", path
        assert r.headers["access-control-allow-origin"] == "*", path
        assert r.headers["content-security-policy"] == EXPECTED_RAW_CSP, path
        assert r.headers["x-content-type-options"] == "nosniff", path
    # 'self' is what lets <script src="app.js"> and <link href="x.css"> run
    for directive in ("script-src 'self'", "style-src 'self'", "font-src 'self'"):
        assert directive in EXPECTED_RAW_CSP


def test_the_untokenized_file_route_stays_same_origin(make_client):
    """Negative control: the relaxation is bought WITH the token, never
    without it — this is the route a hostile page can name."""
    c = make_client()
    a = publish(c, files={"app.js": "x=1"})
    r = c.get(f"/raw/{a['id']}/v/1/app.js", headers=local(c))
    assert r.status_code == 200
    assert r.headers["cross-origin-resource-policy"] == "same-origin"
    assert "access-control-allow-origin" not in r.headers


def test_a_wrong_token_is_the_flat_404_and_a_token_is_not_an_identity(make_client):
    c = make_client()
    a = publish(c, files={"app.js": "x=1"})
    b = publish(c, files={"app.js": "y=2"})
    base = _shell_raw_url(c, a)
    good = base.split("~")[1].strip("/")
    for bad in ("0" * 32, good[:-1], good.upper() + "x", "%ff"):
        for leaf in ("", "app.js"):
            r = c.get(f"/raw/{a['id']}/v/1/~{bad}/{leaf}", headers=local(c))
            assert r.status_code == 404 and r.json() == FLAT_404, (bad, leaf)
    # a token is scoped to ONE artifact version
    assert c.get(f"/raw/{b['id']}/v/1/~{good}/app.js",
                 headers=local(c)).status_code == 404
    # ...and it opens nothing by itself: no identity, no service (D1), and
    # someone else's private page stays 404 with a perfectly good token.
    assert c.get(base + "app.js").status_code == 404
    assert c.get(base + "app.js", headers=KID).status_code == 404


def test_the_raw_token_survives_a_restart(make_client, tmp_path, monkeypatch):
    """The key is persisted (0600): a tab left open across a stack restart
    must not lose its images."""
    c = make_client()
    a = publish(c, files={"app.js": "x=1"})
    base = _shell_raw_url(c, a)
    c2 = make_client()
    assert c2.get(base + "app.js", headers=local(c2)).status_code == 200
    key = os.path.join(os.environ["OPENBEAST_RUN_DIR"], "artifact-raw.key")
    assert stat.S_IMODE(os.stat(key).st_mode) == 0o600


def test_a_legal_binary_version_is_not_refused_as_oversize(make_client,
                                                          monkeypatch):
    """base64 inflates by 4/3. Gating the BODY at the decoded cap refused a
    version that was inside every cap."""
    import base64
    c = make_client()
    monkeypatch.setitem(store.CAPS, "version_bytes", 4096)
    blob = base64.b64encode(os.urandom(3900)).decode()      # ~5.2 KB of body
    r = c.post("/api/artifacts", headers=local(c),
               json={"html": "<p>x</p>", "files": {"b.bin": {"b64": blob}}})
    assert r.status_code == 201, r.text
    # negative control: a body past even the inflated bound still dies first
    r = c.post("/api/artifacts", headers=local(c),
               json={"html": "x" * 8000})
    assert r.status_code == 404 and r.json() == FLAT_404


@pytest.mark.parametrize("bind,host,status", [
    ("192.168.7.9", "192.168.7.9:3004", 200),    # our own LAN address: answered
    ("192.168.7.9", "evil.example:3004", 400),   # control: rebinding still refused
    ("*", "evil.example:3004", 400),             # config can never WIDEN the list
    ("not an address", "evil.example:3004", 400),
])
def test_the_bind_address_is_a_host_but_never_a_wildcard(make_client, monkeypatch,
                                                         bind, host, status):
    monkeypatch.setenv("OPENBEAST_BIND", bind)
    c = make_client()
    r = c.get(artifact_server.HEALTH_PATH, headers={"Host": host})
    assert r.status_code == status, (bind, host, r.status_code)


def test_the_token_never_reaches_the_audit_log(make_client):
    c = make_client()
    a = publish(c, files={"app.js": "x=1"})
    base = _shell_raw_url(c, a)
    token = base.split("~")[1].strip("/")
    assert c.get(base + "app.js").status_code == 404          # anonymous: refused
    assert c.post(base + "app.js", headers=MAX).status_code == 404
    log = open(os.path.join(os.environ["OPENBEAST_RUN_DIR"],
                            "artifact-audit.jsonl")).read()
    assert "/raw/" in log, "control: the refusals WERE audited"
    assert token not in log


# --- storage-04: identified callers get an audit budget too -------------------
# Every request from a tailnet login appended an uncapped row; the D27 budget
# covered only unidentified callers. A buggy client polling health in a tight
# loop grew artifact-audit.jsonl without bound between rotations.

def _login_rows(path, login):
    return [r for r in _rows(path) if r.get("login") == login
            and r.get("denied") != "audit-budget"]


def test_an_identified_login_cannot_flood_the_audit_log(make_client, tmp_path,
                                                        monkeypatch):
    monkeypatch.setattr(artifact_server, "LOGIN_AUDIT_ROWS", 3)
    c = make_client()
    path = tmp_path / "run" / "artifact-audit.jsonl"
    peer = {"tailscale-user-login": "peer@example.com"}
    for _ in range(40):
        assert c.get("/api/artifacts/health", headers=peer).status_code == 200
    assert len(_login_rows(path, "peer@example.com")) == 3
    notes = _denied(path, "audit-budget")
    assert len(notes) == 1 and notes[0]["reason"] == "login:peer@example.com"
    settled = path.stat().st_size
    for _ in range(40):
        c.get("/api/artifacts/health", headers=peer)
    assert path.stat().st_size == settled, "the file is still growing"
    # Nothing is lost from the counters.
    m = c.get("/metrics", headers=local(c)).text
    assert _metric(m, route="/api/artifacts/health", outcome="ok") >= 80, m


def test_one_logins_flood_does_not_silence_another(make_client, tmp_path,
                                                   monkeypatch):
    monkeypatch.setattr(artifact_server, "LOGIN_AUDIT_ROWS", 2)
    c = make_client()
    path = tmp_path / "run" / "artifact-audit.jsonl"
    for _ in range(20):
        c.get("/api/artifacts/health",
              headers={"tailscale-user-login": "noisy@example.com"})
    c.get("/api/artifacts/health",
          headers={"tailscale-user-login": "quiet@example.com"})
    assert len(_login_rows(path, "noisy@example.com")) == 2
    assert len(_login_rows(path, "quiet@example.com")) == 1


def test_an_operator_login_is_budgeted_but_local_is_not(make_client, tmp_path,
                                                        monkeypatch):
    monkeypatch.setattr(artifact_server, "LOGIN_AUDIT_ROWS", 2)
    c = make_client(operators="op@example.com")
    path = tmp_path / "run" / "artifact-audit.jsonl"
    op = {"tailscale-user-login": "op@example.com"}
    for _ in range(10):
        c.get("/api/artifacts/health", headers=op)
    assert len(_login_rows(path, "op@example.com")) == 2
    # Negative control: the rig's own (LOCAL) calls are never budgeted, and
    # neither is a successful write.
    before = len(_rows(path))
    for _ in range(10):
        assert c.get("/api/artifacts/health", headers=local(c)).status_code == 200
    publish(c)
    after = _rows(path)[before:]
    assert len(after) == 11, after
    assert any(r.get("outcome") == 201 for r in after)


def test_login_budget_recovers_and_buckets_are_bounded(make_client, tmp_path,
                                                       monkeypatch):
    monkeypatch.setattr(artifact_server, "LOGIN_AUDIT_ROWS", 1)
    monkeypatch.setattr(artifact_server, "LOGIN_AUDIT_BUCKETS", 2)
    clock = _FakeClock(monkeypatch)
    window = artifact_server.DENY_AUDIT_WINDOW_S
    c = make_client()
    path = tmp_path / "run" / "artifact-audit.jsonl"
    h = {"tailscale-user-login": "a@example.com"}
    for _ in range(5):
        c.get("/api/artifacts/health", headers=h)
    assert len(_login_rows(path, "a@example.com")) == 1
    clock.advance(window + 1)
    c.get("/api/artifacts/health", headers=h)
    assert len(_login_rows(path, "a@example.com")) == 2, "window never turned over"
    # Two live buckets (a, b); a third distinct login shares the overflow one.
    c.get("/api/artifacts/health", headers={"tailscale-user-login": "b@example.com"})
    for who in ("c@example.com", "d@example.com"):
        c.get("/api/artifacts/health", headers={"tailscale-user-login": who})
    assert len(_login_rows(path, "c@example.com")) == 1
    assert len(_login_rows(path, "d@example.com")) == 0
    notes = _denied(path, "audit-budget")
    assert any(n["reason"] == "login:*" for n in notes), notes
    # Once the live buckets' window has passed they are pruned, and a new
    # login gets a bucket of its own again (not the overflow).
    clock.advance(window + 1)
    c.get("/api/artifacts/health", headers={"tailscale-user-login": "e@example.com"})
    assert len(_login_rows(path, "e@example.com")) == 1


def test_login_audit_constants_are_sane():
    assert isinstance(artifact_server.LOGIN_AUDIT_ROWS, int)
    assert 0 < artifact_server.LOGIN_AUDIT_ROWS <= 10_000
    assert 0 < artifact_server.LOGIN_AUDIT_BUCKETS <= 100_000


def test_every_answer_but_the_capability_tree_is_corp_same_origin(make_client):
    """Review (spark-scale) beast-artifact sec: CORP was same-origin on the
    shell/gallery/raw 200s but absent on the flat 404 and the API JSON, so a
    cross-site `fetch(url, {mode: 'no-cors'})` REJECTED on a page that exists
    (CORP blocks the opaque answer) and RESOLVED on the 404 — the same
    existence oracle COOP was added to close. Every non-capability answer,
    200, 404 and 429 alike, must now carry the same CORP and nosniff."""
    c = make_client(operators="max@example.com,kid@example.com")
    a = publish(c, headers=local(c, MAX))
    corp, sniff = "cross-origin-resource-policy", "x-content-type-options"
    for hdrs, path in ((MAX, "/"), (KID, "/"), ({}, "/"),
                       (MAX, f"/a/{a['id']}"), (MAX, f"/a/{a['id']}/v/9"),
                       (MAX, "/a/no-such-id"), (MAX, "/api/artifacts"),
                       (MAX, f"/api/artifacts/{a['id']}"),
                       (MAX, "/api/artifacts/no-such-id"),
                       (MAX, f"/raw/{a['id']}/v/1/"),
                       (MAX, f"/raw/{a['id']}/v/9/")):
        r = c.get(path, headers=hdrs)
        assert r.headers.get(corp) == "same-origin", (path, r.status_code)
        assert r.headers.get(sniff) == "nosniff", (path, r.status_code)
    # a refusal leaves the gate middleware without passing through
    # call_next: it must be uniform too
    r = c.get(f"/a/{a['id']}", headers={"Tailscale-User-Login": "x@y"})
    assert r.status_code == 404
    assert r.headers.get(corp) == "same-origin"


# --- review 2026-11-16: beast-artifact is non-dumpable, like beast-chat -------

def test_main_hardens_the_process_before_binding(monkeypatch):
    """artifact_server never called tools.harden_process(), so on spark-1 its
    /proc/<pid>/environ (OPENBEAST_* config, a *SECRET* among it) was readable
    by any same-uid process while beast-chat's was not."""
    class Hardened(Exception):
        pass

    def harden():
        raise Hardened

    monkeypatch.setattr(artifact_server, "_harden_process", harden)
    monkeypatch.setattr(artifact_server, "create_app",
                        lambda **_: pytest.fail("built before hardening"))
    monkeypatch.setattr(artifact_server, "_mint_local_token",
                        lambda: pytest.fail("token minted before hardening"))
    with pytest.raises(Hardened):
        artifact_server.main()


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="procfs + prctl are Linux-only")
@pytest.mark.parametrize("keep", ["", "1"])
def test_a_child_cannot_read_the_artifact_server_environ(tmp_path, keep):
    import subprocess
    probe = ("import os, subprocess, sys\n"
             "sys.path.insert(0, sys.argv[1])\n"
             "import artifact_server\n"
             "artifact_server._harden_process()\n"
             "r = subprocess.run(['sh', '-c', 'cat /proc/$PPID/environ | tr \"\\\\0\" \"\\\\n\" "
             "| grep -c ART_SECRET_MARK'], capture_output=True, text=True)\n"
             "print('HITS', r.stdout.strip() or '0')\n")
    env = {k: v for k, v in os.environ.items() if k != "OPENBEAST_KEEP_DUMPABLE"}
    env.update(OPENBEAST_SEARXNG_SECRET="ART_SECRET_MARK")
    if keep:
        env["OPENBEAST_KEEP_DUMPABLE"] = keep     # negative control: the leak is visible
    r = subprocess.run([sys.executable, "-c", probe, os.path.join(REPO, "agents")],
                       env=env, capture_output=True, text=True, timeout=60,
                       cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert ("HITS 1" in r.stdout) == bool(keep), r.stdout + r.stderr


# --- review 2026-11-29 (docs/reviews/REVIEW-artifact-2026-11-29.md) -----------

OPS3 = "max@example.com,kid@example.com,eve@example.com"
EVE = {"Tailscale-User-Login": "eve@example.com"}


def test_a_write_with_no_declared_length_is_refused_unread(make_client):
    """A1. `Transfer-Encoding: chunked` with no Content-Length sailed past
    the size gate (it compares Content-Length) and the whole body was read
    into memory before any cap ran: 120 MB of chunks cost ~490 MB of RSS."""
    c = make_client()
    before = len(store.list_artifacts(limit=0))

    def chunks():
        yield b'{"html": "<p>'
        yield b"x" * 4096
        yield b'</p>"}'
    r = c.post("/api/artifacts", content=chunks(),
               headers=local(c, {"Content-Type": "application/json"}))
    assert r.status_code == 411, r.text
    assert "Content-Length" in r.json()["detail"]
    assert len(store.list_artifacts(limit=0)) == before
    # from anyone else it is the same flat 404 as every other refusal
    r = c.post("/api/artifacts", content=chunks(),
               headers=dict(MAX, **{"Content-Type": "application/json"}))
    assert r.status_code == 404 and r.json() == FLAT_404
    r = c.patch("/api/artifacts/whatever", content=chunks(), headers=local(c))
    assert r.status_code == 411
    # an ordinary sized publish is untouched, and so is a bodiless DELETE
    a = publish(c)
    assert c.delete(f"/api/artifacts/{a['id']}",
                    headers=local(c)).status_code == 200


def test_search_over_http_finds_text_and_keeps_private_pages_private(
        make_client):
    """Search on the existing origin: GET /api/artifacts?q= is full text, a
    hit carries a snippet, and a page the caller may not open contributes
    nothing — no row, no title, no snippet, no count."""
    c = make_client(OPS3)
    secret = publish(c, headers=local(c, KID),
                     html="<title>Kid diary</title><p>zanzibar secret plan</p>")
    shared = publish(c, headers=local(c, KID), visibility="tailnet",
                     html="<title>Trip</title><p>zanzibar itinerary</p>")
    r = c.get("/api/artifacts?q=zanzibar", headers=EVE)
    assert r.status_code == 200
    doc = r.json()
    assert [a["id"] for a in doc["artifacts"]] == [shared["id"]]
    assert doc["total"] == 1 and doc["search"] in ("fts5", "scan")
    assert "itinerary" in doc["artifacts"][0]["snippet"]
    assert "diary" not in r.text.lower() and "secret" not in r.text.lower()
    r = c.get("/api/artifacts?q=secret", headers=EVE).json()
    assert r["artifacts"] == [] and r["total"] == 0
    # the owner finds both; so does the rig
    mine = c.get("/api/artifacts?q=zanzibar&sort=relevance", headers=KID).json()
    assert {a["id"] for a in mine["artifacts"]} == {secret["id"], shared["id"]}
    assert c.get("/api/artifacts?q=secret", headers=local(c)).json()["total"] == 1
    # filters are validated for a caller who is allowed to hear why
    assert c.get("/api/artifacts?since=soon", headers=KID).status_code == 400
    assert c.get("/api/artifacts?visibility=tailnet",
                 headers=EVE).json()["total"] == 1
    assert c.get("/api/artifacts?q=zanzibar&snippets=0",
                 headers=KID).json()["artifacts"][0].get("snippet") is None


def test_the_gallery_escapes_a_search_snippet(make_client):
    """A snippet is text lifted out of a model-authored page and shown on
    OUR origin, next to the Manage button. Every byte of it is escaped; the
    only markup is the <mark> the server writes."""
    c = make_client("max@example.com")
    evil = ("<title>Report</title><p>zanzibar &lt;img src=x onerror=alert(1)&gt;"
            " &lt;/span&gt;&lt;script&gt;alert(2)&lt;/script&gt; {{ROWS}}</p>")
    a = publish(c, headers=local(c, MAX), html=evil)
    r = c.get("/?q=zanzibar", headers=MAX)
    assert r.status_code == 200
    page = r.text
    assert f'href="/a/{a["id"]}"' in page
    assert '<span class="row-snip">' in page and "<mark>zanzibar</mark>" in page
    assert "<img src=x" not in page and "<script>alert(2)" not in page
    assert "&lt;img src=x onerror=alert(1)&gt;" in page
    # D16 still holds for text that arrives through the snippet
    assert "{{ROWS}}" not in page
    # and the page still runs under the hash-only policy
    csp = r.headers["content-security-policy"]
    assert "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    # a search with no hit keeps the search box and says so
    miss = c.get("/?q=nosuchword", headers=MAX).text
    assert "No artifact matches that" in miss and 'id="filter"' in miss
    # filters round-trip into the form; a date that is not a date is dropped
    r = c.get("/?q=zanzibar&visibility=private&since=2020-01-01&sort=recent"
              "&tag=x%22%3E%3Cb%3E", headers=MAX)
    assert 'data-vis="private"' in r.text and 'data-since="2020-01-01"' in r.text
    assert 'data-sort="recent"' in r.text
    assert 'data-tag="x&quot;&gt;&lt;b&gt;"' in r.text
    assert 'x"><b>' not in r.text
    assert c.get("/?since=tomorrow&page=99999999999999999999",
                 headers=MAX).status_code == 200


def test_reindex_is_the_rigs_alone_and_health_reports_the_index(make_client):
    c = make_client("max@example.com")
    publish(c, html="<title>One</title><p>zanzibar</p>")
    assert c.post("/api/index", headers=MAX).status_code == 404
    assert c.post("/api/index").status_code == 404
    r = c.post("/api/index?full=1", headers=local(c))
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["complete"] is True and doc["artifacts"] == 1
    assert doc["indexed"] == 1 and doc["engine"] in ("fts5", "scan")
    detail = c.get("/api/artifacts/health", headers=local(c)).json()
    assert detail["index"]["ready"] is True
    assert detail["index"]["artifacts"] == 1 and "path" not in detail["index"]
    assert "index" not in c.get("/api/artifacts/health").json()
    assert "openbeast_artifacts_stored 1" in c.get(
        "/metrics", headers=local(c)).text


def test_old_dirty_titles_are_cleaned_wherever_they_are_shown(make_client):
    """A3. A record published before titles were cleaned keeps its bytes on
    disk; the shell, the gallery and the JSON must not pass them on."""
    c = make_client("max@example.com")
    a = publish(c, headers=local(c, MAX), label="first")
    path = os.path.join(store.store_root(), a["id"], "meta.json")
    meta = json.loads(open(path).read())
    meta["title"] = "Bill\n\x1b[2Jing ‮gnp.exe"
    meta["versions"][0]["label"] = "v\x1b[1mone\n" + "L" * 5000
    open(path, "w").write(json.dumps(meta))
    for url in (f"/a/{a['id']}", "/", f"/api/artifacts/{a['id']}",
                "/api/artifacts"):
        text = c.get(url, headers=MAX).text
        assert "\x1b" not in text and "‮" not in text, url
        assert "\\u001b" not in text and "\\u202e" not in text, url
    doc = c.get(f"/api/artifacts/{a['id']}", headers=MAX).json()
    assert doc["title"] == "Bill [2Jing gnp.exe"
    assert len(doc["versions"][0]["label"]) == store.MAX_LABEL


def test_owner_is_shown_to_admins_and_to_the_owner_only(make_client):
    """A2. The gallery hid the owner chip from non-admins while the JSON
    beside it gave every operator the login behind each shared page."""
    c = make_client(OPS3)
    a = publish(c, headers=local(c, KID), visibility="tailnet")
    def owners(h):
        return [x["owner"] for x in
                c.get("/api/artifacts", headers=h).json()["artifacts"]]
    assert owners(EVE) == [None]
    assert owners(KID) == ["kid@example.com"]
    assert owners(MAX) == ["kid@example.com"]              # the admin
    assert owners(local(c)) == ["kid@example.com"]         # the rig
    one = f"/api/artifacts/{a['id']}"
    assert c.get(one, headers=EVE).json()["owner"] is None
    assert c.get(one, headers=KID).json()["owner"] == "kid@example.com"
    assert c.get(one, headers=MAX).json()["owner"] == "kid@example.com"
    # and the owner filter cannot be used to ask the same question
    assert c.get("/api/artifacts?owner=kid@example.com",
                 headers=EVE).json()["total"] == 0
    assert c.get("/api/artifacts?owner=kid@example.com",
                 headers=MAX).json()["total"] == 1
    assert c.get("/api/artifacts?owner=Kid@Example.com",
                 headers=KID).json()["total"] == 1


IDENT = {"Accept-Encoding": "identity"}


def test_raw_pages_and_files_revalidate_instead_of_resending(make_client,
                                                             monkeypatch):
    """P2. No validator at all: every view past the 60 s freshness window
    downloaded the whole page again. Versions are immutable, so a 304 is
    always right — and it must carry the policy, and stay behind the gate."""
    c = make_client("max@example.com,kid@example.com")
    a = publish(c, headers=local(c, MAX), html="<title>T</title>" + "y" * 5000,
                files={"app.js": "let x = 1;" * 300, "pic.bin": {"b64": "AAEC"}})
    url = f"/raw/{a['id']}/v/1/"
    r = c.get(url, headers=dict(MAX, **IDENT))
    etag = r.headers["etag"]
    assert r.status_code == 200 and etag.startswith('"') and len(r.content) > 5000
    again = c.get(url, headers=dict(MAX, **IDENT, **{"If-None-Match": etag}))
    assert again.status_code == 304 and again.content == b""
    assert again.headers["content-security-policy"] == EXPECTED_RAW_CSP
    assert again.headers["etag"] == etag
    assert again.headers["cross-origin-resource-policy"] == "same-origin"
    # a validator is not a credential: someone who may not read it gets the
    # flat 404 whatever they send
    r = c.get(url, headers=dict(KID, **{"If-None-Match": etag}))
    assert r.status_code == 404 and r.json() == FLAT_404
    r = c.get(url, headers={"If-None-Match": "*"})
    assert r.status_code == 404
    # the themed page is a different representation; so is the next version
    themed = c.get(url + "?theme=dark", headers=dict(MAX, **IDENT))
    assert themed.headers["etag"] != etag
    assert c.get(url + "?theme=dark", headers=dict(
        MAX, **{"If-None-Match": etag})).status_code == 200
    publish(c, headers=local(c, MAX), artifact_id=a["id"],
            html="<title>T</title>" + "z" * 5000)
    assert c.get(f"/raw/{a['id']}/v/2/", headers=dict(
        MAX, **{"If-None-Match": etag})).status_code == 200
    # supporting files: one stat, no read
    f = c.get(url + "app.js", headers=dict(MAX, **IDENT))
    fetag = f.headers["etag"]
    reads = []
    real = store.read_file
    with monkeypatch.context() as m:
        m.setattr(store, "read_file",
                  lambda *a, **kw: (reads.append(a), real(*a, **kw))[1])
        r = c.get(url + "app.js", headers=dict(MAX, **{"If-None-Match": fetag}))
        assert r.status_code == 304 and reads == []
        r = c.get(url + "app.js", headers=dict(
            MAX, **{"If-None-Match": f'W/{fetag}, "other"'}))
        assert r.status_code == 304
        # the page too: its validator comes from meta, not from the bytes
        r = c.get(url, headers=dict(MAX, **{"If-None-Match": etag}))
        assert r.status_code == 304 and reads == []
    part = c.get(url + "app.js", headers=dict(MAX, **{"Range": "bytes=0-9"}))
    assert part.status_code == 206 and part.headers["etag"] == fetag
    assert part.content == b"let x = 1;"


def test_text_is_compressed_when_the_client_takes_it(make_client):
    """P2. `tailscale serve` does not compress, so a phone downloaded every
    page at full size."""
    import gzip as _gzip
    c = make_client("max@example.com")
    body = "<title>T</title>" + "<p>compressible words here</p>" * 400
    a = publish(c, headers=local(c, MAX), html=body,
                files={"data.json": "[" + "1," * 3000 + "1]",
                       "small.js": "1", "pic.bin": {"b64": "AAEC" * 600}})
    url = f"/raw/{a['id']}/v/1/"
    plain = c.get(url, headers=dict(MAX, **IDENT))
    assert "content-encoding" not in plain.headers
    assert plain.headers["vary"] == "Accept-Encoding"
    with c.stream("GET", url, headers=dict(MAX, **{"Accept-Encoding": "gzip"})) as r:
        raw = b"".join(r.iter_raw())
        assert r.headers["content-encoding"] == "gzip"
        assert r.headers["content-security-policy"] == EXPECTED_RAW_CSP
        gz_etag = r.headers["etag"]
    assert len(raw) < len(plain.content) // 4
    assert _gzip.decompress(raw) == plain.content
    # a different representation has a different validator, and either one
    # revalidates
    assert gz_etag != plain.headers["etag"] and gz_etag.endswith('-gz"')
    for tag in (gz_etag, plain.headers["etag"]):
        assert c.get(url, headers=dict(MAX, **{"If-None-Match": tag})
                     ).status_code == 304
    with c.stream("GET", url + "data.json",
                  headers=dict(MAX, **{"Accept-Encoding": "br, gzip;q=0.5"})) as r:
        assert r.headers["content-encoding"] == "gzip"
        assert _gzip.decompress(b"".join(r.iter_raw())).startswith(b"[1,1,")
    # not for a refusal of gzip, a small body, a binary, or a byte range
    for path, hdr in (("", {"Accept-Encoding": "gzip;q=0"}),
                      ("small.js", {"Accept-Encoding": "gzip"}),
                      ("pic.bin", {"Accept-Encoding": "gzip"}),
                      ("data.json", {"Accept-Encoding": "gzip",
                                     "Range": "bytes=0-4"})):
        with c.stream("GET", url + path, headers=dict(MAX, **hdr)) as r:
            assert "content-encoding" not in r.headers, path
            r.read()


# --- the brand kit: the icon and the two fonts the pages name -----------------
# agents/brand/, docs/BRAND.md. Public bytes, but behind the same identity gate
# as the gallery and the shell that name them: a path that answered a stranger
# would be the one thing on this origin that confirms the service exists.

BRAND_PATHS = ("/favicon.svg", "/fonts/geist.woff2", "/fonts/geist-mono.woff2")


def test_brand_files_are_the_kits_bytes_for_anyone_who_may_see_a_page(make_client):
    import brand
    c = make_client()
    want = {"/favicon.svg": (brand.FAVICON, "image/svg+xml"),
            "/fonts/geist.woff2": (brand.FONTS["geist.woff2"], "font/woff2"),
            "/fonts/geist-mono.woff2": (brand.FONTS["geist-mono.woff2"], "font/woff2")}
    assert set(want) == set(BRAND_PATHS)
    for path, (src, ctype) in want.items():
        with open(src, "rb") as fh:
            data = fh.read()
        for who in (MAX, local(c)):               # a tailnet reader, and the rig
            r = c.get(path, headers=who)
            assert r.status_code == 200, path
            assert r.content == data and len(data) > 300
            assert r.headers["content-type"].startswith(ctype)
            assert r.headers["cache-control"] == "private, max-age=604800"
            assert r.headers["x-content-type-options"] == "nosniff"
            assert r.headers["cross-origin-resource-policy"] == "same-origin"
            assert r.headers["cross-origin-opener-policy"] == "same-origin"
        h = c.head(path, headers=MAX)
        assert h.status_code == 200 and h.headers["content-type"].startswith(ctype)
    assert c.get("/fonts/geist.woff2", headers=MAX).content[:4] == b"wOF2"


def test_brand_files_are_the_flat_404_for_anyone_who_may_not(make_client):
    c = make_client(operators="max@example.com")
    miss = c.get("/no/such/route")
    assert miss.status_code == 404 and miss.json() == FLAT_404
    for path in BRAND_PATHS:
        assert c.get(path, headers=MAX).status_code == 200
        for who in ({}, {"Tailscale-User-Login": "stranger@example.com"}):
            r = c.get(path, headers=who)          # anonymous; off the allowlist
            assert r.status_code == 404 and r.content == miss.content, (path, who)
            assert "cache-control" not in r.headers
        # nothing here is writable, by anyone
        for verb in ("post", "put", "patch", "delete"):
            r = getattr(c, verb)(path, headers=local(c))
            assert r.status_code in (404, 405), (verb, path)
            assert c.get(path, headers=MAX).status_code == 200


def test_the_font_route_serves_two_names_and_nothing_else(make_client):
    c = make_client()
    for bad in ("/fonts/GEIST-OFL.txt", "/fonts/nope.woff2", "/fonts/favicon.svg",
                "/fonts/", "/fonts", "/fonts/geist.woff2/", "/fonts/a/geist.woff2",
                "/fonts/..%2Ffavicon.svg", "/fonts/%2e%2e/favicon.svg",
                "/fonts/__init__.py", "/favicon.svg/", "/tokens.css", "/brand.css"):
        r = c.get(bad, headers=MAX)
        assert r.status_code == 404 and r.json() == FLAT_404, bad


def test_the_gallery_and_the_shell_carry_the_brand_under_the_pinned_policy(make_client):
    import brand
    c = make_client()
    a = publish(c, favicon="📊")
    gallery = c.get("/", headers=MAX)
    shell = c.get(f"/a/{a['id']}", headers=local(c))
    for r in (gallery, shell):
        assert r.status_code == 200
        body = re.sub(r"<!--.*?-->", "", r.text, flags=re.S)
        assert '<span class="brand-mark" aria-hidden="true">OB</span>' in body
        assert '<span class="brand-name">OPENBEAST</span>' in body
        assert f'<meta name="theme-color" content="{brand.THEME_COLOR}"' in body
        assert 'url("/fonts/geist.woff2")' in body and 'url("/fonts/geist-mono.woff2")' in body
        assert brand.block("tokens") in body and brand.block("brand") in body
        # everything the page names is admitted by the policy it is served under
        csp = r.headers["content-security-policy"]
        assert "font-src 'self' data:;" in csp and "img-src 'self' data:;" in csp
        assert "style-src 'unsafe-inline';" in csp and "http" not in csp
        assert len(re.findall(r"<script\b", body)) == 1 and "<link rel=\"stylesheet\"" not in body
        assert len(artifact_server.inline_script_hashes(r.text)) == 1
    # the gallery's tab shows the glyph; the viewer's shows the page's own emoji
    assert '<link rel="icon" href="/favicon.svg" type="image/svg+xml">' in gallery.text
    assert "/favicon.svg" not in shell.text
    assert re.search(r'<link rel="icon" href="data:image/svg\+xml,[^"]+">', shell.text)
    # the mark is the way back to the gallery
    assert re.search(r'<a class="brand" href="/"', shell.text)


# --- review 2026-12-25 (set S4-07) --------------------------------------------

def test_the_shell_offers_manage_only_to_who_the_api_lets_manage(make_client):
    """U003-3: an owner-less page set CAN_MANAGE for every viewer, and every
    action from that sheet then got the flat 404 from _managed_meta. Since
    U078-2 such a page is the rig's: admins (and the rig) manage it, nobody
    else even reads it unless it is shared."""
    c = make_client(operators="max@example.com,kid@example.com")
    a = publish(c, headers=local(c, MAX), visibility="tailnet")
    meta = store.get_meta(a["id"])
    meta.pop("owner", None)
    store._write_meta(a["id"], meta)
    kid = c.get(f"/a/{a['id']}", headers=KID)
    assert kid.status_code == 200                    # shared: kid reads it
    assert 'data-manage=""' in kid.text              # ...but cannot manage
    admin = c.get(f"/a/{a['id']}", headers=MAX)      # max: the default admin
    assert 'data-manage="1"' in admin.text
    assert 'data-manage="1"' in c.get(f"/a/{a['id']}", headers=local(c)).text
    # private and owner-less: not kid's to read at all any more
    store.set_visibility(a["id"], "private", admin=True)
    assert c.get(f"/a/{a['id']}", headers=KID).status_code == 404
    assert c.get("/api/artifacts", headers=KID).json()["count"] == 0


def test_the_iframe_is_navigated_by_the_script_not_the_markup(make_client):
    """U012-9: src in the markup started the load before the script could
    apply a saved theme, so that case loaded and ran the artifact twice."""
    c = make_client()
    a = publish(c)
    body = c.get(f"/a/{a['id']}", headers=local(c)).text
    tag = _iframe_tag(body)
    assert not re.search(r"\ssrc=", tag), tag
    assert _raw_src(tag, a["id"], 1)
    # without script there is still a way to the page
    m = re.search(r"<noscript>.*?</noscript>", body, re.S)
    assert m and f'href="/raw/{a["id"]}/v/1/~' in m.group(0)
    shell = open(os.path.join(REPO, "agents", "artifact_ui", "shell.html")).read()
    assert 'frame.getAttribute("data-src")' in shell
    assert shell.count('frame.setAttribute("src"') == 2   # once at load, the toggle


def test_the_manage_sheet_behaves_as_a_modal(make_client):
    """U012-8: role=dialog aria-modal, but no focus move, no Escape, Tab
    walked into the page behind. Pinned at the source level here; the
    browser suite drives it."""
    shell = open(os.path.join(REPO, "agents", "artifact_ui", "shell.html")).read()
    assert 'role="dialog" aria-modal="true"' in shell
    assert '"keydown"' in shell and '"Escape"' in shell
    assert 'manageBtn.focus()' in shell
    assert 'setAttribute("inert"' in shell


def test_the_manage_sheet_reads_a_422_detail_list(make_client):
    """A trusted 422 carries FastAPI's list of {loc, msg, type}; the sheet
    shows its messages, never String(list) = "[object Object]"."""
    c = make_client()
    a = publish(c)
    r = c.patch(f"/api/artifacts/{a['id']}", json={"tags": 5}, headers=local(c))
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert isinstance(detail, list) and detail and "msg" in detail[0]
    shell = open(os.path.join(REPO, "agents", "artifact_ui", "shell.html")).read()
    assert "r.status === 422" in shell and "Array.isArray(d)" in shell
    assert "String(j.detail" not in shell


def test_the_gallery_has_no_dead_admin_placeholder(make_client):
    """U012-19: {{ADMIN}} fed a data-admin attribute nothing read."""
    gallery = open(os.path.join(REPO, "agents", "artifact_ui",
                                "gallery.html")).read()
    assert "{{ADMIN}}" not in gallery and "data-admin" not in gallery
    c = make_client()
    assert "data-admin" not in c.get("/", headers=local(c)).text


def test_the_allowlist_comes_from_the_conf_too_and_is_validated(
        make_client, env, monkeypatch, capsys):
    """U003-2: the server read the allowlist from the ENVIRONMENT only and
    accepted any string, while the store's operators()/admins() read env then
    openbeast.conf and validated. A server started without start.sh's env
    ran with no allowlist ("identified": any tailnet login reads tailnet
    pages) while admins() named the conf's first operator."""
    conf = env / "openbeast.conf"
    conf.write_text("ARTIFACT_OPERATORS=max@example.com, not-a-login\n")
    monkeypatch.setenv("OPENBEAST_CONF", str(conf))
    c = make_client()                                  # nothing in the env
    err = capsys.readouterr().err
    assert "not-a-login" in err and "ignoring 1 operator allowlist entry" in err
    a = publish(c, headers=local(c, MAX), visibility="tailnet")
    assert c.get(f"/a/{a['id']}", headers=MAX).status_code == 200
    assert c.get(f"/a/{a['id']}", headers=STRANGER).status_code == 404
    assert c.get(f"/a/{a['id']}",
                 headers={"Tailscale-User-Login": "not-a-login"}
                 ).status_code == 404
    h = c.get("/api/artifacts/health", headers=local(c)).json()
    assert h["auth"] == "allowlist"
    assert artifact_server._operators() == store.operators() \
        == ["max@example.com"]


def test_a_republish_is_checked_by_the_server_not_only_the_contextvar(
        make_client, monkeypatch):
    """U003-13: publish() authorised a republish against default_owner()
    (the ContextVar) alone. With the ContextVar gone the store falls back to
    the rig, and the rig may republish into the first operator's page — so a
    local caller naming kid could add a version to boss's page. The server's
    POST route now decides it from the principal it resolved."""
    c = make_client(operators=R2_OPERATORS)            # boss is the admin
    boss = {"Tailscale-User-Login": "boss@example.com"}
    a = publish(c, headers=local(c, boss))
    assert store.get_meta(a["id"])["owner"] == "boss@example.com"
    _drop_the_contextvar(monkeypatch)
    r = c.post("/api/artifacts", json={"html": "<p>deface</p>",
                                       "artifact_id": a["id"]},
               headers=local(c, KID))
    assert r.status_code == 404 and r.json() == FLAT_404
    assert [v["n"] for v in store.get_meta(a["id"])["versions"]] == [1]
    # control: the rig itself still updates its first operator's page in
    # place (store._rig_may_republish), and the owner still republishes
    assert c.post("/api/artifacts", json={"html": "<p>v2</p>",
                                          "artifact_id": a["id"]},
                  headers=local(c)).status_code == 201
    assert len(store.get_meta(a["id"])["versions"]) == 2


def test_unix_mode_tcp_needs_the_token_a_device_key_is_not_a_read_identity(
        make_client, monkeypatch):
    """C02-1: the docs, the docstring and main()'s warning promised that in
    unix mode a TCP caller could use an artifact-scoped device key. The code
    never did; the texts now say so, and this pins the behaviour they
    describe."""
    monkeypatch.setenv("OPENBEAST_ARTIFACT_LOGIN_FROM", "unix")
    monkeypatch.setenv("OPENBEAST_ARTIFACT_SOCKET", ART_SOCK)
    c = make_client(operators="max@example.com")
    a = publish(c, headers=local(c, MAX))
    key = enroll(c.tmp, "maxphone", login="max@example.com")
    assert c.get(f"/a/{a['id']}", headers={**MAX, **key}).status_code == 404
    assert c.get(f"/a/{a['id']}", headers=key).status_code == 404
    r = c.patch(f"/api/artifacts/{a['id']}", json={"pinned": True},
                headers={**MAX, **key})
    assert r.status_code == 404
    assert c.get(f"/a/{a['id']}", headers=local(c)).status_code == 200
    # on the socket the same key completes a write, as documented
    sock = _scoped_client(c, client=None, server=(ART_SOCK, None))
    r = sock.patch(f"/api/artifacts/{a['id']}", json={"pinned": True},
                   headers={**MAX, **key})
    assert r.status_code == 200, r.text


def test_if_range_and_gzip_never_mix_representations(make_client):
    """U003-6: a Range was answered from the identity bytes whatever
    If-Range said, while the 200 beside it was gzip with Accept-Ranges."""
    c = make_client("max@example.com")
    a = publish(c, headers=local(c, MAX),
                files={"data.json": "[" + "1," * 3000 + "1]",
                       "pic.bin": {"b64": "AAEC" * 600}})
    url = f"/raw/{a['id']}/v/1/data.json"
    with c.stream("GET", url, headers=dict(MAX, **{"Accept-Encoding": "gzip"})) as r:
        r.read()
        assert r.headers["content-encoding"] == "gzip"
        assert "accept-ranges" not in r.headers       # never beside gzip
        gz_etag = r.headers["etag"]
    plain = c.get(url, headers=dict(MAX, **IDENT))
    assert plain.headers["accept-ranges"] == "bytes"
    etag = plain.headers["etag"]
    # If-Range = the identity validator: the range is honoured, and Vary says
    # the 206 is one encoding of a negotiated resource
    part = c.get(url, headers=dict(MAX, **IDENT, Range="bytes=0-4",
                                   **{"If-Range": etag}))
    assert part.status_code == 206 and part.content == b"[1,1,"
    assert part.headers["vary"] == "Accept-Encoding"
    # the -gz validator, a weak one, a date: the whole body instead
    for stale in (gz_etag, "W/" + etag, "Wed, 21 Oct 2026 07:28:00 GMT"):
        full = c.get(url, headers=dict(MAX, **IDENT, Range="bytes=0-4",
                                       **{"If-Range": stale}))
        assert full.status_code == 200, stale
        assert full.content == plain.content
    # unsatisfiable with a stale If-Range is a 200 too; without it, a 416
    # that also names Vary for a compressible type
    r416 = c.get(url, headers=dict(MAX, Range="bytes=999999-"))
    assert r416.status_code == 416 and r416.headers["vary"] == "Accept-Encoding"
    assert c.get(url, headers=dict(MAX, Range="bytes=999999-",
                                   **{"If-Range": '"nope"'})).status_code == 200
    # a binary is not negotiated: no Vary on its range answers
    bpart = c.get(f"/raw/{a['id']}/v/1/pic.bin",
                  headers=dict(MAX, Range="bytes=0-1"))
    assert bpart.status_code == 206 and "vary" not in bpart.headers


def test_a_gzip_body_is_compressed_once(make_client, monkeypatch):
    """U003-7: every full GET of a text page re-gzipped it in the request
    thread (up to 16 MB). Bodies are kept in a byte-bounded LRU keyed by
    everything they depend on."""
    import gzip as _gzip
    c = make_client("max@example.com")
    body = "<title>T</title>" + "<p>compressible words here</p>" * 400
    a = publish(c, headers=local(c, MAX), html=body,
                files={"data.json": "[" + "1," * 3000 + "1]"})
    calls = []
    real = artifact_server.gzip.compress
    monkeypatch.setattr(artifact_server.gzip, "compress",
                        lambda *x, **k: (calls.append(1), real(*x, **k))[1])
    gz = dict(MAX, **{"Accept-Encoding": "gzip"})
    url = f"/raw/{a['id']}/v/1/"
    bodies = []
    for _ in range(3):
        with c.stream("GET", url, headers=gz) as r:
            bodies.append(b"".join(r.iter_raw()))
    assert len(calls) == 1 and len(set(bodies)) == 1
    with c.stream("GET", url + "?theme=dark", headers=gz) as r:
        dark = _gzip.decompress(b"".join(r.iter_raw()))
    assert b'data-theme="dark"' in dark and len(calls) == 2  # its own entry
    for _ in range(2):
        with c.stream("GET", url + "data.json", headers=gz) as r:
            r.read()
    assert len(calls) == 3
    # the same id published again from v1 is new bytes, not a stale hit
    assert c.delete(f"/api/artifacts/{a['id']}", headers=local(c)).status_code == 200
    publish(c, headers=local(c, MAX), artifact_id=a["id"],
            html="<title>N</title>" + "<p>new words entirely</p>" * 400)
    with c.stream("GET", url, headers=gz) as r:
        fresh = _gzip.decompress(b"".join(r.iter_raw()))
    assert b"new words entirely" in fresh


def test_the_gzip_cache_is_bounded_by_bytes():
    cache = artifact_server._GzipCache(1000)
    cache.put("a", b"x" * 200)
    cache.put("b", b"y" * 200)
    assert cache.get("a") == b"x" * 200              # a is now the newest
    cache.put("c", b"z" * 200)
    cache.put("d", b"w" * 200)
    cache.put("e", b"v" * 200)                       # 1000 > limit? no: ==
    cache.put("f", b"u" * 200)                       # evicts the oldest: b
    assert cache.get("b") is None and cache.get("a") is not None
    assert cache.used <= 1000
    cache.put("huge", b"h" * 251)                    # > a quarter: not kept
    assert cache.get("huge") is None


def test_a_tokened_raw_request_reads_the_record_once(make_client, monkeypatch):
    """U003-14: the tokened routes resolved the record, then called the plain
    route, which resolved it again (and raw_file's index.html branch a third
    time)."""
    c = make_client("max@example.com")
    a = publish(c, headers=local(c, MAX), files={"x.css": "p{color:red}"})
    base = _shell_raw_url(c, a)
    reads = []
    real = store.get_meta
    monkeypatch.setattr(store, "get_meta",
                        lambda *x, **k: (reads.append(x), real(*x, **k))[1])
    for path in ("", "index.html", "x.css"):
        reads.clear()
        r = c.get(base + path, headers=MAX)
        assert r.status_code == 200, path
        assert len(reads) == 1, (path, len(reads))


def test_health_says_whether_the_store_is_locked_across_processes(make_client):
    """U003-12: the lock degrading to in-process only was silent."""
    c = make_client()
    h = c.get("/api/artifacts/health", headers=local(c)).json()
    assert h["locking"] in ("flock", "none")
    assert "locking" not in c.get("/api/artifacts/health").json()
