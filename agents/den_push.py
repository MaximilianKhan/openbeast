#!/usr/bin/env python3
"""beast-den push to iOS: app-open by default, ntfy.sh relay only by choice (D7).

The den pushes (agents/den_api.py) go to the den's own ntfy topic on the
operator's ntfy server, id-only: `den <role> <tid8> <state>` and a link.
Android and desktop ntfy clients hold a connection to that server and get
them at once, over the tailnet. iOS cannot: Apple wakes an app only through
APNs, so the ntfy iOS app learns of a message only when some server sends a
"poll request" through the public ntfy.sh relay. Without one, iOS shows the
den's pushes when the app is opened.

DEN_PUSH_IOS picks:

  open     (default) nothing leaves the box. iOS sees den pushes when the
           ntfy app is opened; Android and desktop are instant.
  instant  after each den push, beast-chat itself sends the relay a poll
           request for the den topic only: POST <upstream>/<sha256 of the
           topic URL> with the header `X-Poll-ID: <message id>` and an empty
           body. The phone then fetches the message from your server over
           the tailnet. **This is a metadata leak**: the relay (and anyone
           who can watch it) learns that a den message exists, when, and a
           stable hash of the topic URL. The content (role, id, state) never
           goes to it. **No push leaves the box offline**: with OFFLINE=true,
           or while beast-island reports the internet gone, no poll request
           is sent and iOS falls back to app-open.

DEN_PUSH_UPSTREAM (default https://ntfy.sh) is the relay; https only.
NTFY_BASE_URL must be the URL the phone subscribed with (the hash is over
`<NTFY_BASE_URL>/<topic>`, exactly as the ntfy server computes it).

The ntfy server's own NTFY_UPSTREAM_BASE_URL is server-wide: it forwards
every topic, the den's included, whatever DEN_PUSH_IOS says. When it is set,
this module sends nothing itself (the server already does) and doctor says
that the den topic rides it.

Stdlib only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import urllib.parse
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import den  # noqa: E402

IOS_MODES = ("open", "instant")
DEFAULT_UPSTREAM = "https://ntfy.sh"
_MSG_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_TOPIC_RE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def _word(v: str | None) -> str:
    return (v or "").split("#", 1)[0].strip().strip("\"'")


def ios_mode() -> str:
    """DEN_PUSH_IOS: open (default) or instant. Anything else reads as open."""
    m = _word(den.conf_value("DEN_PUSH_IOS")).lower() or "open"
    return m if m in IOS_MODES else "open"


def upstream() -> str | None:
    """DEN_PUSH_UPSTREAM as `https://host[:port]`, or None when unusable."""
    raw = _word(den.conf_value("DEN_PUSH_UPSTREAM")) or DEFAULT_UPSTREAM
    try:
        u = urllib.parse.urlsplit(raw)
    except ValueError:
        return None
    if u.scheme != "https" or not u.hostname or u.path not in ("", "/") \
            or u.query or u.fragment or u.username or u.password:
        return None
    return f"https://{u.netloc}"


def public_base() -> str | None:
    """NTFY_BASE_URL: the URL the phone subscribed with."""
    raw = _word(os.environ.get("OPENBEAST_NTFY_BASE_URL") or den.conf_value("NTFY_BASE_URL"))
    if not raw.startswith(("http://", "https://")):
        return None
    return raw.rstrip("/")


def server_upstream() -> str:
    """The ntfy server's own, server-wide NTFY_UPSTREAM_BASE_URL ('' = none)."""
    return _word(os.environ.get("OPENBEAST_NTFY_UPSTREAM_BASE_URL")
                 or den.conf_value("NTFY_UPSTREAM_BASE_URL"))


def offline() -> bool:
    """OFFLINE=true, or beast-island says the internet is gone."""
    if _word(den.conf_value("OFFLINE")).lower() in ("1", "true", "yes", "on"):
        return True
    try:
        import island  # noqa: PLC0415
        return bool(island.islanded())
    except Exception:                        # noqa: BLE001  no island, no claim
        return False


def topic_hash(base: str, topic: str) -> str:
    """sha256 of `<base>/<topic>`, hex: the ntfy server's own poll key."""
    return hashlib.sha256(f"{base.rstrip('/')}/{topic}".encode()).hexdigest()


def relay_plan(topic: str) -> dict:
    """What the relay would do for `topic` right now, and why not if not.

    {"active": bool, "reason": str, "url": str | None}. Pure apart from the
    conf and island reads; doctor and tests use it."""
    mode = ios_mode()
    if mode != "instant":
        return {"active": False, "reason": "DEN_PUSH_IOS=open (iOS on app open)", "url": None}
    if server_upstream():
        return {"active": False, "reason": "the ntfy server forwards every topic itself "
                                           "(NTFY_UPSTREAM_BASE_URL)", "url": None}
    if not _TOPIC_RE.match(topic or ""):
        return {"active": False, "reason": "no den topic", "url": None}
    up = upstream()
    if up is None:
        return {"active": False, "reason": "DEN_PUSH_UPSTREAM is not an https origin", "url": None}
    base = public_base()
    if base is None:
        return {"active": False, "reason": "NTFY_BASE_URL (the URL the phone subscribed "
                                           "with) is not set", "url": None}
    if offline():
        return {"active": False, "reason": "offline: no push leaves the box", "url": None}
    return {"active": True, "reason": "instant", "url": f"{up}/{topic_hash(base, topic)}"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):      # a redirect is never followed
        return None


def _default_open(req, timeout):
    """The den push's own POST: never follows a redirect (a 3xx is an
    HTTPError, so the push fails closed), like poll_request. A plain urlopen
    would re-send the message to wherever a Location header points."""
    return urllib.request.build_opener(_NoRedirect()).open(req, timeout=timeout)


def poll_request(url: str, msg_id: str, *, opener=None, timeout: float = 8.0) -> bool:
    """Send one poll request: an empty POST with X-Poll-ID. Nothing else:
    no title, no body, no click link, no token of ours."""
    if not _MSG_ID_RE.match(msg_id or "") or not url.startswith("https://"):
        return False
    req = urllib.request.Request(url, data=b"", method="POST", headers={
        "X-Poll-ID": msg_id, "User-Agent": "openbeast-den"})
    try:
        if opener is None:
            op = urllib.request.build_opener(_NoRedirect())
            with op.open(req, timeout=timeout) as r:
                return 200 <= r.status < 300
        with opener(req, timeout) as r:
            return 200 <= r.status < 300
    except Exception:                           # noqa: BLE001  push never breaks
        return False


def wrap(notifier, *, opener=None, relay_opener=None):
    """Give the den's Notifier the iOS choice. Returns the same object.

    With DEN_PUSH_IOS=open (the default) every push goes through the
    notifier's own poster, exactly as before. With instant, every accepted den push is followed by
    one poll request for that message id (relay_plan decides, per send, so
    OFFLINE and beast-island are honoured at the moment of sending)."""
    url = getattr(notifier, "url", "") or ""
    topic = url.rstrip("/").rsplit("/", 1)[-1] if "/" in url else ""
    state = {"sent": 0, "last": None}
    lock = threading.Lock()
    orig = notifier.poster

    def post(body: str, headers: dict) -> bool:
        plan = relay_plan(topic)
        if not plan["active"]:
            return orig(body, headers)           # exactly as before D7
        req = urllib.request.Request(url, data=body.encode("utf-8"), method="POST",
                                     headers=headers)
        try:
            with (opener or _default_open)(req, 8) as r:
                ok = 200 <= r.status < 300
                raw = r.read(65536) if ok else b""
        except Exception as e:                  # noqa: BLE001
            print(f"[beast-den] den push failed ({type(e).__name__})", file=sys.stderr)
            return False
        if not ok:
            return False
        try:
            msg_id = str(json.loads(raw.decode("utf-8")).get("id") or "")
        except (ValueError, UnicodeDecodeError, AttributeError):
            msg_id = ""
        sent = poll_request(plan["url"], msg_id, opener=relay_opener)
        with lock:
            state["sent"] += int(sent)
            state["last"] = "sent" if sent else "failed"
        return True

    notifier.poster = post
    notifier.ios_relay = state
    return notifier


def doctor_rows(topic: str | None = None) -> list:
    """[(level, text, fix)] for doctor.sh's beast-den section."""
    topic = topic if topic is not None else _word(
        os.environ.get("OPENBEAST_DEN_NOTIFY_TOPIC") or den.conf_value("DEN_NOTIFY_TOPIC"))
    rows = []
    mode = ios_mode()
    if not topic:
        return rows
    if server_upstream():
        rows.append(("warn", "the ntfy server forwards EVERY topic to its upstream "
                             "(NTFY_UPSTREAM_BASE_URL), the den's included"
                             + (" although DEN_PUSH_IOS=open" if mode == "open" else ""),
                     "unset NTFY_UPSTREAM_BASE_URL and use DEN_PUSH_IOS=instant to "
                     "relay the den topic alone (docs/BEAST_DEN.md, Push)"))
        return rows
    if mode == "open":
        rows.append(("info", "den push to iOS: on app open (DEN_PUSH_IOS=open; nothing "
                             "leaves the box)", ""))
        return rows
    plan = relay_plan(topic)
    if plan["active"]:
        rows.append(("warn", "den push to iOS is instant through "
                             f"{upstream()} — a metadata leak (that a den message exists, "
                             "when, and a hash of the topic URL); no push offline",
                     "DEN_PUSH_IOS=open keeps everything on the box"))
    else:
        rows.append(("info", f"DEN_PUSH_IOS=instant but no poll request goes out: "
                             f"{plan['reason']}", ""))
    return rows


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "doctor":
        for level, text, fix in doctor_rows():
            print(f"{level}|{text}|{fix}")
        sys.exit(0)
    print("usage: den_push.py doctor", file=sys.stderr)
    sys.exit(2)
