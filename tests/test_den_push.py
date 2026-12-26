#!/usr/bin/env python3
"""beast-den D7: den push to iOS (agents/den_push.py).

What is pinned:

  default open   DEN_PUSH_IOS unset (or unknown) = open: every den push goes
                 through the notifier's own poster exactly as before, and no
                 poll request is ever sent
  instant        after an accepted den push, ONE poll request to the relay:
                 POST <upstream>/<sha256("<NTFY_BASE_URL>/<topic>")>, empty
                 body, X-Poll-ID = the message id the ntfy server returned;
                 no title, no body text, no click link, no token
  never offline  OFFLINE=true or beast-island offline: no poll request
  no double      the ntfy server's own NTFY_UPSTREAM_BASE_URL already
                 forwards every topic: the den sends nothing itself, and
                 doctor says the den topic rides it
  validation     the relay must be an https origin; a message id must look
                 like one; NTFY_BASE_URL is required
  wiring         den_api.mount wraps beast-chat's den notifier

Run: python3 -m pytest tests/test_den_push.py -q
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS = os.path.join(REPO, "agents")
TESTS = os.path.dirname(os.path.abspath(__file__))
for _p in (AGENTS, TESTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import chat_server  # noqa: E402
import den_api  # noqa: E402
import den_push  # noqa: E402
from test_chat_server import Rig  # noqa: E402
from test_den_api import FakeHolder  # noqa: E402

BASE = "https://rig.tailnet.example:8447"
TOPIC = "openbeast-den-0123456789abcdef"

_KEYS = ("DEN_PUSH_IOS", "DEN_PUSH_UPSTREAM", "NTFY_BASE_URL", "NTFY_UPSTREAM_BASE_URL",
         "OFFLINE", "DEN_NOTIFY_TOPIC")


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    for k in _KEYS:
        monkeypatch.delenv(k, raising=False)
        monkeypatch.delenv("OPENBEAST_" + k, raising=False)
    monkeypatch.setattr(den_push, "offline", den_push.offline)
    import island
    monkeypatch.setattr(island, "islanded", lambda path=None: False)


class Resp:
    def __init__(self, status=200, body=b""):
        self.status, self.body = status, body

    def read(self, n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeNotifier:
    def __init__(self, url=f"http://127.0.0.1:3005/{TOPIC}"):
        self.url = url
        self.calls = []
        self.poster = self._orig

    def _orig(self, body, headers):
        self.calls.append(("orig", body, dict(headers)))
        return True


def instant(monkeypatch):
    monkeypatch.setenv("DEN_PUSH_IOS", "instant")
    monkeypatch.setenv("OPENBEAST_NTFY_BASE_URL", BASE)


# ---------------------------------------------------------------------------


def test_defaults_open():
    assert den_push.ios_mode() == "open"
    assert den_push.upstream() == "https://ntfy.sh"
    plan = den_push.relay_plan(TOPIC)
    assert plan["active"] is False and "open" in plan["reason"]


def test_modes_and_bad_values(monkeypatch):
    monkeypatch.setenv("DEN_PUSH_IOS", "instant  # yes")
    assert den_push.ios_mode() == "instant"
    monkeypatch.setenv("DEN_PUSH_IOS", "always")
    assert den_push.ios_mode() == "open"
    for bad in ("http://ntfy.sh", "https://ntfy.sh/topic", "ftp://x", "https://u:p@ntfy.sh",
                "https://ntfy.sh?x=1", "ntfy.sh"):
        monkeypatch.setenv("DEN_PUSH_UPSTREAM", bad)
        assert den_push.upstream() is None, bad
    monkeypatch.setenv("DEN_PUSH_UPSTREAM", "https://relay.example:8443/")
    assert den_push.upstream() == "https://relay.example:8443"


def test_topic_hash_is_ntfys_poll_key():
    want = hashlib.sha256(f"{BASE}/{TOPIC}".encode()).hexdigest()
    assert den_push.topic_hash(BASE, TOPIC) == want
    assert den_push.topic_hash(BASE + "/", TOPIC) == want


def test_relay_plan_reasons(monkeypatch):
    monkeypatch.setenv("DEN_PUSH_IOS", "instant")
    assert "NTFY_BASE_URL" in den_push.relay_plan(TOPIC)["reason"]
    monkeypatch.setenv("OPENBEAST_NTFY_BASE_URL", BASE)
    plan = den_push.relay_plan(TOPIC)
    assert plan == {"active": True, "reason": "instant",
                    "url": "https://ntfy.sh/" + den_push.topic_hash(BASE, TOPIC)}
    assert den_push.relay_plan("bad topic/x")["active"] is False
    monkeypatch.setenv("OFFLINE", "true")
    assert "offline" in den_push.relay_plan(TOPIC)["reason"]
    monkeypatch.delenv("OFFLINE")
    import island
    monkeypatch.setattr(island, "islanded", lambda path=None: True)
    assert den_push.relay_plan(TOPIC)["active"] is False
    monkeypatch.setattr(island, "islanded", lambda path=None: False)
    monkeypatch.setenv("OPENBEAST_NTFY_UPSTREAM_BASE_URL", "https://ntfy.sh")
    assert "forwards every topic" in den_push.relay_plan(TOPIC)["reason"]


def test_open_mode_uses_the_original_poster_only():
    n = FakeNotifier()
    relayed = []
    den_push.wrap(n, opener=lambda *a: pytest.fail("no own POST in open mode"),
                  relay_opener=lambda req, t: relayed.append(req) or Resp())
    assert n.poster("den local abcd1234 blocked", {"Title": "t"}) is True
    assert [c[0] for c in n.calls] == ["orig"]
    assert relayed == [] and n.ios_relay == {"sent": 0, "last": None}


def test_instant_sends_one_id_only_poll_request(monkeypatch):
    instant(monkeypatch)
    n = FakeNotifier()
    posted, relayed = [], []

    def opener(req, timeout):
        posted.append(req)
        return Resp(200, json.dumps({"id": "Ab3dEf9h", "event": "message"}).encode())

    den_push.wrap(n, opener=opener, relay_opener=lambda req, t: relayed.append(req) or Resp())
    headers = {"Title": "den rig abcd1234 blocked", "Click": "https://x/#/den/d-1-abcd1234",
               "Authorization": "Bearer tk_secret"}
    assert n.poster("den terminal abcd1234 is blocked", headers) is True
    assert n.calls == [], "instant posts itself, to read the message id"
    assert len(posted) == 1 and posted[0].full_url == n.url
    assert posted[0].data == b"den terminal abcd1234 is blocked"
    assert len(relayed) == 1
    r = relayed[0]
    assert r.full_url == "https://ntfy.sh/" + den_push.topic_hash(BASE, TOPIC)
    assert r.get_method() == "POST" and r.data == b""
    hdrs = {k.lower(): v for k, v in r.header_items()}
    assert hdrs["x-poll-id"] == "Ab3dEf9h"
    assert set(hdrs) <= {"x-poll-id", "user-agent", "content-length", "content-type"}
    blob = json.dumps(hdrs) + r.full_url
    for leak in ("blocked", "abcd1234", "tk_secret", "rig", TOPIC):
        assert leak not in blob, leak
    assert n.ios_relay == {"sent": 1, "last": "sent"}


def test_instant_failed_push_or_bad_id_sends_no_poll(monkeypatch):
    instant(monkeypatch)
    relayed = []
    n = FakeNotifier()
    den_push.wrap(n, opener=lambda req, t: Resp(500), relay_opener=lambda req, t: relayed.append(req))
    assert n.poster("x", {}) is False and relayed == []
    n = FakeNotifier()
    den_push.wrap(n, opener=lambda req, t: Resp(200, b'{"id":"../../evil"}'),
                  relay_opener=lambda req, t: relayed.append(req))
    assert n.poster("x", {}) is True and relayed == []
    assert n.ios_relay["last"] == "failed"
    n = FakeNotifier()
    den_push.wrap(n, opener=lambda req, t: Resp(200, b"not json"),
                  relay_opener=lambda req, t: relayed.append(req))
    assert n.poster("x", {}) is True and relayed == []


def test_instant_offline_falls_back_to_the_original_poster(monkeypatch):
    instant(monkeypatch)
    monkeypatch.setenv("OFFLINE", "true")
    n = FakeNotifier()
    den_push.wrap(n, opener=lambda *a: pytest.fail("no own POST offline"),
                  relay_opener=lambda *a: pytest.fail("no poll request offline"))
    assert n.poster("x", {}) is True and [c[0] for c in n.calls] == ["orig"]


def test_poll_request_refuses_non_https_and_bad_ids():
    calls = []
    op = lambda req, t: calls.append(req) or Resp()       # noqa: E731
    assert den_push.poll_request("http://ntfy.sh/x", "abc", opener=op) is False
    assert den_push.poll_request("https://ntfy.sh/x", "", opener=op) is False
    assert den_push.poll_request("https://ntfy.sh/x", "a b", opener=op) is False
    assert calls == []
    assert den_push.poll_request("https://ntfy.sh/x", "abc", opener=op) is True


def test_doctor_rows(monkeypatch):
    assert den_push.doctor_rows("") == []
    rows = den_push.doctor_rows(TOPIC)
    assert rows[0][0] == "info" and "app open" in rows[0][1]
    instant(monkeypatch)
    rows = den_push.doctor_rows(TOPIC)
    assert rows[0][0] == "warn" and "metadata leak" in rows[0][1]
    monkeypatch.setenv("OFFLINE", "true")
    rows = den_push.doctor_rows(TOPIC)
    assert rows[0][0] == "info" and "offline" in rows[0][1]
    monkeypatch.delenv("OFFLINE")
    monkeypatch.setenv("OPENBEAST_NTFY_UPSTREAM_BASE_URL", "https://ntfy.sh")
    monkeypatch.setenv("DEN_PUSH_IOS", "open")
    rows = den_push.doctor_rows(TOPIC)
    assert rows[0][0] == "warn" and "although DEN_PUSH_IOS=open" in rows[0][1]


def test_doctor_cli(monkeypatch):
    import subprocess
    env = dict(os.environ, DEN_NOTIFY_TOPIC=TOPIC, DEN_PUSH_IOS="open")
    r = subprocess.run([sys.executable, os.path.join(AGENTS, "den_push.py"), "doctor"],
                       capture_output=True, text=True, env=env, timeout=30)
    assert r.returncode == 0 and r.stdout.startswith("info|den push to iOS: on app open")


def test_den_api_wraps_the_den_notifier(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_server, "_SCOPE_PREFIX", [])
    rig = Rig(tmp_path, monkeypatch)
    short = tempfile.mkdtemp(prefix="obdpush-", dir="/tmp")
    try:
        monkeypatch.setenv("OPENBEAST_BEAST_DEN", "true")
        monkeypatch.setenv("OPENBEAST_RUN_DIR", str(rig.run))
        monkeypatch.setenv("OPENBEAST_DEN_DIR", os.path.join(short, "den"))
        monkeypatch.setenv("OPENBEAST_CHAT_NOTIFY_URL", "http://127.0.0.1:3005/chat-topic")
        monkeypatch.setenv("OPENBEAST_DEN_NOTIFY_TOPIC", TOPIC)
        monkeypatch.setattr(den_api, "make_holder", lambda d: FakeHolder())
        rig.client
        api = rig._app.state.den
        assert api.notifier is not None and api.notifier.url.endswith("/" + TOPIC)
        assert api.notifier.ios_relay == {"sent": 0, "last": None}
        api.stop()
    finally:
        shutil.rmtree(short, ignore_errors=True)


@pytest.fixture
def redirector():
    """An origin that answers every POST 302 to a target that records hits."""
    import http.server
    import threading
    hits = []

    class Target(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            hits.append((self.command, self.path, self.headers.get("Authorization")))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST

    target = http.server.HTTPServer(("127.0.0.1", 0), Target)

    class Redirect(Target):
        def do_POST(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/stolen")
            self.send_header("Content-Length", "0")
            self.end_headers()

    origin = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
    for srv in (target, origin):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{origin.server_port}/topic", hits
    finally:
        for srv in (target, origin):
            srv.shutdown()
            srv.server_close()


# Review 2026-12-15: the den push's own POST (DEN_PUSH_IOS=instant) never
# follows a redirect; a plain urlopen would re-send the message wherever a
# Location header points.
def test_the_default_post_never_follows_a_redirect(redirector):
    import urllib.error
    import urllib.request
    url, hits = redirector
    req = urllib.request.Request(url, data=b"den local blocked", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        den_push._default_open(req, 5)
    assert e.value.code == 302
    assert hits == [], "the message was re-sent to the redirect target"


# Review C02-7 (2026-12-25): the DEFAULT den path (DEN_PUSH_IOS=open) and
# every beast-chat push go through Notifier._post, which followed a 302 as a
# GET carrying `Authorization: Bearer <ntfy token>` to the Location host.
def test_the_notifier_post_never_follows_a_redirect_with_the_token(redirector, tmp_path):
    url, hits = redirector
    n = chat_server.Notifier(url, state_path=str(tmp_path / "notify-state.json"))
    ok = n._post("den local blocked", {"Title": "den local blocked",
                                       "Authorization": "Bearer TOPSECRET"})
    assert ok is False, "a 3xx fails the push"
    assert hits == [], f"the push (and its token) followed the redirect: {hits}"
