"""noredirect — a urllib opener that never follows an HTTP redirect.

urllib's default HTTPRedirectHandler turns a POST answered 301/302/303 into
a GET to the Location and keeps every header but Content-Length and
Content-Type, an `Authorization: Bearer <ntfy token>` included, even from
https to plain http. A push carries that token, so every push (beast-chat's
Notifier and the den's own path, agents/den_push.py) opens through here: a
3xx is an HTTPError and the push fails closed (review C02-7, 2026-12-25).

Stdlib only; shipped to clients with the rest of agents/.
"""

from __future__ import annotations

import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect handler that refuses every redirect (the 3xx surfaces as
    urllib.error.HTTPError)."""

    def redirect_request(self, *a, **kw):      # a redirect is never followed
        return None


def opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(NoRedirect())


def urlopen(req, timeout: float):
    """urllib.request.urlopen, minus redirects."""
    return opener().open(req, timeout=timeout)
