"""The integrity seal for a foreign harness: the SAME macOS sandbox-exec
profile our runner's bash tool runs under (agents/tools.py
_eval_read_deny_prefix, imported read-only), applied to the whole harness
process, plus three additions:

  * read allow-backs for the harness's own install dir and per-unit state
    dir, when a deny pattern would hide them (a harness installed under a
    /tmp/claude-<uid> scratch dir matches one). An allow-back may never
    cover a sealed root, and the answer-key patterns and sealed roots are
    denied again AFTER it (in SBPL the later rule wins);
  * write denies for the harness install dir (a model must not rewrite the
    harness that measures it, as it may not rewrite runner.py);
  * the per-agent tag file deny (run_eval AgentWatch), per unit.

  * no name resolution (DNS_DENY): the runner's rule denies outbound IP
    connections but loopback, yet on macOS getaddrinfo() asks the system
    resolver over the unix socket /var/run/mDNSResponder (measured on
    Darwin 25: denying only the com.apple.mDNSResponder mach service
    changes nothing; denying the socket makes every public name fail), so
    a sealed harness could still send names out through the host's DNS.
    The socket and the resolver's mach services are denied. "localhost"
    still resolves (libinfo answers it locally) and the relay and canary
    are reached by literal 127.0.0.1 anyway. A direct DNS query to a
    server is an IP connection, which the network rule already denies.

The network rule is otherwise unchanged: outbound only to loopback, so the
harness can reach the relay and nothing else. [] on Linux (no kernel seal
there; the same residual gap as the runner's, evals/README.md). The
runner's own seal (agents/tools.py, an era file) has the DNS gap; the fix
there is a next-era item (docs/TODO.md).
"""
from __future__ import annotations

import os
import sys
import threading

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(REPO, "agents"), os.path.join(REPO, "evals")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools as _tools  # noqa: E402  (read-only use)

_MU = threading.Lock()


class SealError(RuntimeError):
    pass


#: The system resolver, closed to the harness (module docstring).
DNS_DENY = ('(deny network-outbound (literal "/private/var/run/mDNSResponder"))'
            '(deny mach-lookup (global-name "com.apple.mDNSResponder")'
            ' (global-name "com.apple.mDNSResponderHelper")'
            ' (global-name "com.apple.dnssd.service"))')


def _base_profile() -> list[str]:
    """tools._eval_read_deny_prefix() as the runner gets it, computed with the
    eval marker set and no tag (the tag is added per unit)."""
    with _MU:
        saved = {k: os.environ.get(k) for k in ("OPENBEAST_EVAL", "OPENBEAST_AGENT_TAG_FILE")}
        os.environ["OPENBEAST_EVAL"] = "1"
        os.environ.pop("OPENBEAST_AGENT_TAG_FILE", None)
        try:
            return _tools._eval_read_deny_prefix()
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def sealed_roots() -> list[str]:
    with _MU:
        saved = os.environ.get("OPENBEAST_EVAL")
        os.environ["OPENBEAST_EVAL"] = "1"
        try:
            return _tools._sealed_roots()
        finally:
            if saved is None:
                os.environ.pop("OPENBEAST_EVAL", None)
            else:
                os.environ["OPENBEAST_EVAL"] = saved


def seal_prefix(read_roots=(), write_deny_roots=(), tag_file: str | None = None) -> list[str]:
    """argv prefix that runs a command under the seal, or [] where there is
    none (Linux, or sandbox-exec unusable)."""
    read_roots = list(read_roots)
    base = _base_profile()
    if not base:
        return []
    if len(base) != 3 or base[1] != "-p":
        raise SealError(f"unexpected seal prefix shape: {base[:2]}")
    sealed = sealed_roots()
    sb = _tools._sbpl_str
    add: list[str] = [DNS_DENY]
    for r in read_roots:
        rp = os.path.realpath(r)
        for s in sealed:
            if _inside(rp, s) or _inside(s, rp):
                raise SealError(f"allow-back {rp} overlaps the sealed root {s}")
        add.append(f'(allow file-read* (subpath "{sb(rp)}"))')
    if read_roots:                      # re-deny after the allow-backs
        for pat in _tools._EVAL_KEY_PATTERNS:
            add.append(f'(deny file-read* (regex #"{sb(pat)}"))')
        for s in sealed:
            add.append(f'(deny file-read* (subpath "{sb(s)}"))')
    for r in write_deny_roots:
        add.append(f'(deny file-write* (subpath "{sb(os.path.realpath(r))}"))')
    if tag_file and os.path.isabs(tag_file):
        add.append(f'(deny file-read* (literal "{sb(tag_file)}"))')
    return [base[0], "-p", base[2] + "".join(add)]
