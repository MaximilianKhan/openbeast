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
harness can reach the relay and nothing else. seal_prefix() is [] on Linux;
there the harness runs under linux_prefix() instead (linux_seal.py: a
Landlock allow-list that leaves the run tree out entirely; the network stays
the container's rule). The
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


# --- Linux: a Landlock allow-list (linux_seal.py) ----------------------------------
LINUX_SEAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "linux_seal.py")
#: What every harness may read and execute on Linux: the system, the image's
#: pinned toolchains (/opt) and /proc, /sys. NOT /home, /mnt, /root or the
#: run tree: the tree holds the grader and the answer key.
LINUX_RO = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/etc", "/opt",
            "/var", "/proc", "/sys")
#: Where every harness may write: the task's /tmp (fixtures, the per-unit
#: state dir and the eval-python shim all live there, as for the runner) and
#: the devices.
LINUX_RW = ("/tmp", "/var/tmp", "/dev")


def linux_abi() -> int:
    if not sys.platform.startswith("linux"):
        return 0
    import importlib.util
    spec = importlib.util.spec_from_file_location("_xh_linux_seal", LINUX_SEAL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.abi()


def linux_grants(read_roots=(), rw_roots=()) -> tuple[list[str], list[str]]:
    """(ro, rw) realpaths for linux_seal.py. Refuses (SealError) any grant
    that contains or sits inside a sealed root: the allow-list must never
    reach the tree. Refuses a write grant inside the eval toolchain prefix
    (scripts/eval-host.sh: the rustc, cargo, go and zig the validators run):
    the harness must not rewrite the tools that grade it (review U052-7)."""
    sealed = sealed_roots()
    prefix = os.path.realpath(_tools._eval_prefix_root())
    for r in rw_roots:
        rp = os.path.realpath(r)
        if _inside(rp, prefix):
            raise SealError(f"Linux write grant {rp} is inside the eval toolchain prefix {prefix}")
    ro, rw = [], []
    for src, dst in ((list(LINUX_RO) + list(read_roots), ro), (list(LINUX_RW) + list(rw_roots), rw)):
        for r in src:
            rp = os.path.realpath(r)
            for s in sealed:
                if _inside(rp, s) or _inside(s, rp):
                    raise SealError(f"Linux grant {rp} overlaps the sealed root {s}")
            if _tools._EVAL_DENY_RE.search(rp + os.sep):
                raise SealError(f"Linux grant {rp} matches a sealed pattern")
            if rp not in dst:
                dst.append(rp)
    return ro, rw


def linux_prefix(read_roots=(), rw_roots=(), python: str | None = None) -> list[str]:
    """argv prefix that runs a command under the Linux seal, or [] where
    Landlock is unavailable (the caller decides whether to refuse)."""
    if linux_abi() < 1:
        return []
    ro, rw = linux_grants(read_roots, rw_roots)
    argv = [python or sys.executable, "-I", LINUX_SEAL]
    for p in ro:
        argv += ["--ro", p]
    for p in rw:
        argv += ["--rw", p]
    return argv + ["--"]


def seal_kind() -> str | None:
    """'sandbox-exec' on macOS, 'landlock abi N' on Linux, None when neither."""
    if sys.platform == "darwin":
        return "sandbox-exec" if _base_profile() else None
    v = linux_abi()
    return f"landlock abi {v}" if v >= 1 else None
