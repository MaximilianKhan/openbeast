"""The eval seal's start-up check: no measured arm while the keyless tool server answers.

The identity tool server (agents/openapi_tools.py, 127.0.0.1:3001) runs
outside the measured agent's sandbox. With no keys (MCPO_ADMIN_KEY /
MCPO_GUEST_KEY) its /health says auth "open" and any loopback client may use
its tools, so an agent shell that can reach loopback could step around the
eval seal (review finding X03-1). Until the agent's sandbox refuses the
stack's loopback ports (scripts/eval-netlock.sh on the rig; the macOS
sandbox at the next era roll), evals/profile.py, evals/campaign.py and
evals/benchmark_all.py refuse to START a measured arm while it does.

The fix it names: stop the tool server for the arm, or give it keys. An
operator who accepts the risk sets OPENBEAST_EVAL_ALLOW_OPEN_TOOLSERVER=1.

This module is outside the eval era on purpose (it is not run_eval code and
changes nothing an agent sees): it decides only whether an arm starts.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

TOOL_SERVER_HEALTH = "http://127.0.0.1:3001/health"
ALLOW_ENV = "OPENBEAST_EVAL_ALLOW_OPEN_TOOLSERVER"


def open_tool_server(url: str = TOOL_SERVER_HEALTH, timeout: float = 2.0, opener=None) -> str | None:
    """A refusal message when the tool server answers with auth "open", else
    None (not running, keyed, unreachable, or the operator allowed it)."""
    if os.environ.get(ALLOW_ENV, "").strip() == "1":
        return None
    # no proxy: an http_proxy in the environment must not answer for loopback
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    fetch = opener or (lambda u: direct.open(u, timeout=timeout))
    try:
        with fetch(url) as resp:
            body = json.loads(resp.read(65536).decode("utf-8", "replace") or "{}")
    except (urllib.error.URLError, OSError, ValueError):
        return None                 # nothing answers (or not the tool server): nothing to reach
    if not isinstance(body, dict) or body.get("auth") != "open":
        return None
    return ("the identity tool server on 127.0.0.1:3001 answers with no keys (auth=open): it runs "
            "outside the eval sandbox, so a measured agent could use it from loopback. Give it keys "
            "(scripts/setup-mcpo-keys.sh, then restart the stack) or stop it for the arm, then "
            f"start again; {ALLOW_ENV}=1 starts anyway (evals/README.md, Residual gaps)")
