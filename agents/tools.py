"""Built-in tools for the agent runner.

Each tool is defined as:
  - A schema (OpenAI function-calling format)
  - A handler function that executes the tool and returns a string result
"""

from __future__ import annotations

import codecs
import difflib
import errno
import functools
import glob
import hashlib
import html
import http.client
import ipaddress
import json
import os
import re
import resource
import shlex
import signal
import socket
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextvars import ContextVar
from datetime import datetime
from typing import Any

# Largest slice of a child's output we retain in the PARENT process. The
# RLIMIT_AS below caps the child's own memory, but `cat /dev/zero` streams
# unboundedly *into the parent's* pipe buffer — which has no rlimit — so we
# must cap what the parent keeps too, or the box OOMs anyway. We keep
# draining past this (to avoid a pipe-full deadlock) but discard the excess.
_MAX_CAPTURE_BYTES = 4 * 1024 * 1024
# Largest file read_file will slurp; also refuses non-regular files so a
# read of /dev/zero / a FIFO can't hang or OOM the in-process runner.
_MAX_READ_BYTES = 64 * 1024 * 1024

# ---------------------------------------------------------------------------
# Tool handlers
# ---------------------------------------------------------------------------

# Per-process address-space cap for model-written code. subprocess timeouts
# with shell=True kill only the sh wrapper — before the 2026-07-07 fix below,
# the grandchild survived as an orphan and two runaway eval programs grew to
# ~140 GB each, exhausting RAM + 187 GB swap and OOM-killing the whole
# session. The killpg reaps the tree at timeout; this rlimit bounds how much
# a memory bomb can grab in the seconds before the timeout fires.
_CHILD_AS_LIMIT = 32 * 1024**3

# Fork-bomb headroom: how many MORE tasks (processes + threads) a tool child
# may add on top of what the uid already runs. Linux checks RLIMIT_NPROC
# against every task the REAL UID owns machine-wide — not the child's own
# tree — so the 2026-09-10 fixed cap of 2048 sat ~500 tasks above an idle
# desktop's ~1500 browser threads: under --jobs 4 and a threaded compiler,
# trivial forks in the bash tool and in eval validation died with EAGAIN,
# and those validations were banked as model FAILs. The cap is now computed
# per call as (current uid task count + this margin), so it can never start
# below current usage yet still stops a bomb a few thousand tasks in.
_CHILD_NPROC_MARGIN = 4096

# Platforms without prlimit(2) (Darwin): setrlimit(RLIMIT_AS) is accepted or
# refused but never ENFORCED there, and NPROC/FSIZE/CPU are not applied at
# all, so a memory or fork bomb in a Mac client's bash ran unbounded. A
# parent-side guard polls the command's group instead and SIGKILLs it past
# the RSS cap (the same number as the AS cap) or this many processes.
_GROUP_GUARD_POLL = 0.5
_GROUP_GUARD_MAX_PROCS = 1024


def _uid_task_count(uid: int | None = None) -> int | None:
    """Tasks (processes + threads) whose REAL uid is `uid` — the quantity the
    kernel compares RLIMIT_NPROC against. None when it can't be measured (no
    /proc: macOS clients), in which case the caller leaves NPROC alone."""
    uid = os.getuid() if uid is None else uid
    try:
        entries = os.listdir("/proc")
    except OSError:
        return None
    total = 0
    for d in entries:
        if not d.isdecimal():
            continue
        try:
            with open(f"/proc/{d}/status", "rb") as f:
                status = f.read()
        except OSError:
            continue  # exited mid-scan
        ruid = threads = None
        for line in status.split(b"\n"):
            if line.startswith(b"Uid:"):
                ruid = int(line.split()[1])
            elif line.startswith(b"Threads:"):
                threads = int(line.split()[1])
                break
        if ruid == uid and threads:
            total += threads
    return total or None


def _child_nproc_cap() -> int | None:
    """Per-call RLIMIT_NPROC for a run_reaped child, or None to leave the
    inherited limit untouched (task count unmeasurable)."""
    n = _uid_task_count()
    if n is None:
        return None
    cap = n + _CHILD_NPROC_MARGIN
    # Never ask for more than the inherited hard limit: raising it needs
    # CAP_SYS_RESOURCE, and the EPERM would silently drop the cap entirely.
    try:
        hard = resource.getrlimit(resource.RLIMIT_NPROC)[1]
    except (OSError, ValueError, AttributeError):
        hard = resource.RLIM_INFINITY
    if hard != resource.RLIM_INFINITY:
        cap = min(cap, hard)
    return cap


def _killpg(proc):
    """SIGKILL the whole process group, then reap the leader."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        # PermissionError: Darwin answers killpg with EPERM when every member
        # left in the group is a zombie (killed, not yet reaped by launchd) —
        # nothing is left to kill. Uncaught, it escaped the timeout path and
        # the bash tool reported a hung command it had just killed as
        # "[Errno 1] Operation not permitted" (runner v2, audit 2026-11-16).
        pass
    proc.kill()  # belt-and-suspenders if the leader left its group
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


#: pid (== pgid, start_new_session) -> Popen of every run_reaped command still
#: in flight. A process that is told to stop (runner.py's SIGTERM handler)
#: kills these groups first: each lives in its OWN session, so signalling the
#: caller's group never reaches them, and the caller's proc.wait(timeout) was
#: the only thing enforcing their timeout. Plain dict ops (atomic under the
#: GIL) — no lock, because the reader is a signal handler.
_LIVE_GROUPS: dict = {}


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _session_pids(sid: int) -> list:
    """Every live pid in session `sid` (start_new_session: sid == the
    command's pid). /proc on Linux, `ps -A` elsewhere; getsid() reads any
    pid's session on both."""
    if os.path.isdir("/proc/self"):
        try:
            pids = [int(n) for n in os.listdir("/proc") if n.isdigit()]
        except OSError:
            return []
    else:
        try:
            out = subprocess.run(["ps", "-A", "-o", "pid="], capture_output=True,
                                 text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        pids = [int(x) for x in out.split() if x.isdigit()]
    me = os.getpid()
    found = []
    for pid in pids:
        if pid in (me, sid):
            continue
        try:
            if os.getsid(pid) == sid:
                found.append(pid)
        except OSError:
            pass
    return found


def _kill_session(sid: int) -> None:
    """SIGKILL whatever is left in the command's session. The group kill
    misses jobs that moved to their own process group (`set -m`, setpgid)
    but stayed in the session. A few passes: a survivor may fork while we
    scan."""
    for _ in range(3):
        pids = _session_pids(sid)
        if not pids:
            return
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def kill_live_children(grace: float = 2.0) -> int:
    """SIGTERM every in-flight run_reaped process group, give it `grace`
    seconds, then SIGKILL whatever is left. Safe to call from a signal
    handler (no locks). Returns the number of groups signalled."""
    procs = list(_LIVE_GROUPS.values())
    for p in procs:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
    deadline = time.monotonic() + max(grace, 0)
    while time.monotonic() < deadline:
        # poll() reaps the leader (non-blocking even if the interrupted main
        # thread holds the Popen's waitpid lock), so a zombie shell doesn't
        # keep the group looking alive for the whole grace period.
        if not any(p.poll() is None or _group_alive(p.pid) for p in procs):
            break
        time.sleep(0.05)
    for p in procs:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        p.poll()
    return len(procs)


def run_reaped(command, timeout, as_limit=None, **popen_kw):
    """subprocess.run(shell=True)-alike that (a) kills the WHOLE process group
    on timeout and (b) bounds how much output the PARENT buffers.

    Plain subprocess.run kills only the direct child (/bin/sh) on timeout,
    orphaning whatever the shell spawned; and communicate() buffers the
    child's entire stdout in the parent, so `cat /dev/zero` OOMs the runner
    even though the child is rlimited. start_new_session puts the tree in its
    own group for a group SIGKILL, and a reader thread drains the pipe while
    retaining at most _MAX_CAPTURE_BYTES (discarding the rest to avoid a
    pipe-full deadlock). Output is decoded errors="replace" so binary bytes
    don't crash the call.

    Returns (returncode, output_str) — stderr folded into stdout.
    Raises subprocess.TimeoutExpired after reaping on timeout.
    """
    # Cap the child's address space. prlimit (from the parent, post-spawn) is
    # safe when the caller is a threaded server (FastMCP); /bin/sh's own
    # children inherit the limit when it forks them. prlimit(2) is Linux-only —
    # on Darwin fall back to preexec_fn/setrlimit (the documented fork-safety
    # caveat is accepted only on the prlimit-less platform, and RLIMIT_AS is
    # best-effort there anyway).
    _as_limit = as_limit or _CHILD_AS_LIMIT
    # Every caller that spawns model-influenced commands becomes $PPID of
    # that command: make its /proc environ/mem unreadable first.
    harden_process()
    if not hasattr(resource, "prlimit"):
        def _cap_as():
            try:
                resource.setrlimit(resource.RLIMIT_AS,
                                   (_as_limit, _as_limit))
            except (OSError, ValueError):
                pass
        popen_kw = dict(popen_kw, preexec_fn=_cap_as)
    # Measured BEFORE the spawn: the /proc scan takes a few ms, and every ms
    # between Popen and the prlimit calls below is a window in which the
    # child runs uncapped (a 48 GB bytearray is one lazy mmap).
    _nproc = _child_nproc_cap() if hasattr(resource, "prlimit") else None
    proc = subprocess.Popen(
        command,
        shell=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        **popen_kw,
    )
    _LIVE_GROUPS[proc.pid] = proc
    try:
        return _reap(proc, command, timeout, _as_limit, _nproc)
    except BaseException:
        # Anything escaping _reap (a failed reader-thread start, an
        # interrupt) must not leave the command running unsupervised.
        if proc.poll() is None:
            _killpg(proc)
        raise
    finally:
        _LIVE_GROUPS.pop(proc.pid, None)


def _group_usage(pgid: int):
    """(total RSS bytes, process count) of the command's process group, or
    None if ps fails. start_new_session makes session == group == pid, so
    `ps -g` selects it on both BSD (group) and procps (session)."""
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-g", str(pgid)],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    rows = [int(x) for x in out.split() if x.isdigit()]
    return sum(rows) * 1024, len(rows)


def _start_group_guard(proc, as_limit):
    """Parent-side memory/process backstop for prlimit-less platforms (see
    _GROUP_GUARD_POLL). Returns (stop_event, verdict_list)."""
    stop = threading.Event()
    verdict: list = []

    def run():
        while not stop.wait(_GROUP_GUARD_POLL):
            if proc.poll() is not None:
                return
            usage = _group_usage(proc.pid)
            if usage is None:
                continue
            rss, nprocs = usage
            if rss > as_limit:
                why = (f"memory cap: group RSS {rss // 1024**2} MB over "
                       f"{as_limit // 1024**2} MB")
            elif nprocs > _GROUP_GUARD_MAX_PROCS:
                why = (f"process cap: {nprocs} processes over "
                       f"{_GROUP_GUARD_MAX_PROCS}")
            else:
                continue
            verdict.append(why)
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            return
    threading.Thread(target=run, daemon=True).start()
    return stop, verdict


def _reap(proc, command, timeout, _as_limit, _nproc):
    """run_reaped's body after the spawn (split out so the live-group
    registry is always cleared, whatever raises)."""
    guard = None
    if not hasattr(resource, "prlimit"):
        guard = _start_group_guard(proc, _as_limit)
    try:
        rc, out = _reap_body(proc, command, timeout, _as_limit, _nproc)
    finally:
        if guard:
            guard[0].set()
    if guard and guard[1]:
        out += f"\n[killed by the {guard[1][0]}]"
    return rc, out


def _reap_body(proc, command, timeout, _as_limit, _nproc):
    if hasattr(resource, "prlimit"):
        # NPROC/FSIZE/CPU joined AS in the 2026-09-10 hardening: fork bombs,
        # disk-fill, and pure-CPU spins previously ran free until the wall
        # timeout. Generous ceilings — real builds fork hundreds of procs and
        # write big artifacts; these stop bombs, not work. NPROC is relative
        # to the uid's live task count (see _CHILD_NPROC_MARGIN), never a
        # fixed number the desktop alone can exhaust.
        _limits = [(resource.RLIMIT_AS, _as_limit),
                   (resource.RLIMIT_FSIZE, 8 * 1024**3),
                   (resource.RLIMIT_CPU, 1800)]
        if _nproc is not None:
            _limits.append((resource.RLIMIT_NPROC, _nproc))
        for _res, _cap in _limits:
            try:
                resource.prlimit(proc.pid, _res, (_cap, _cap))
            except (OSError, ProcessLookupError, AttributeError, ValueError):
                pass
    # Head+tail capture (2026-09-10 hardening): the FINAL lines of long
    # output are where verdicts live (pytest summaries, linker errors) —
    # keeping only the head silently discarded exactly what the model
    # needed. Head gets half the budget, tail a ring over the other half.
    _HEAD = _MAX_CAPTURE_BYTES // 2
    _TAIL = _MAX_CAPTURE_BYTES - _HEAD
    head = bytearray()
    tail = bytearray()
    total = [0]

    def _drain():
        while True:
            chunk = proc.stdout.read(65536)
            if not chunk:
                break
            total[0] += len(chunk)
            if len(head) < _HEAD:
                take = min(_HEAD - len(head), len(chunk))
                head.extend(chunk[:take])
                chunk = chunk[take:]
            if chunk:
                tail.extend(chunk)
                if len(tail) > _TAIL:
                    del tail[: len(tail) - _TAIL]

    def _assemble() -> str:
        if not tail:
            return head.decode("utf-8", errors="replace")
        elided = total[0] - len(head) - len(tail)
        marker = (f"\n[... {elided} bytes elided — head and tail kept ...]\n"
                  if elided > 0 else "")
        return (head.decode("utf-8", errors="replace") + marker
                + tail.decode("utf-8", errors="replace"))

    reader = threading.Thread(target=_drain, daemon=True)
    reader.start()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _killpg(proc)
        # Hand the partial output to the caller — "which test hung?" is
        # answerable only from what was printed before the kill.
        reader.join(timeout=2)
        raise subprocess.TimeoutExpired(command, timeout,
                                        output=_assemble()) from None
    finally:
        # The no-orphans policy the bash tool documents: background
        # processes (trailing &, nohup) die when the command returns. Kill
        # whatever is left of the session's group NOW — not only when a
        # grandchild still holds the pipe (that both let the usual
        # `cmd >log 2>&1 &` idiom run on unsupervised past every timeout
        # and cost a fixed 5 s join first). Output already in the pipe is
        # still drained below. A job in its own group (`set -m`, setpgid)
        # is still in the session, so the session is swept too; only a
        # deliberate setsid escapes.
        if proc.poll() is not None:
            if _group_alive(proc.pid):
                _killpg(proc)
            _kill_session(proc.pid)
        reader.join(timeout=5)
        if reader.is_alive():
            # A grandchild still holds the stdout pipe — the reader would
            # block forever (and so would we). Kill the group (again).
            _killpg(proc)
            reader.join(timeout=2)
        if reader.is_alive():
            # Grandchild escaped the group (setsid): force EOF on the raw fd.
            try:
                os.close(proc.stdout.fileno())
            except OSError:
                pass
            reader.join(timeout=2)
        try:
            proc.stdout.close()
        except Exception:
            pass
    out = _assemble()
    kept_bytes = len(head) + len(tail)
    if total[0] > kept_bytes:
        out += f"\n[output truncated — {total[0]} bytes produced, kept {kept_bytes}]"
    return proc.returncode, out


# Per-request workspace override. The identity tool server
# (agents/openapi_tools.py) serves many users from ONE process, so an env
# var can't carry the per-user shard — a ContextVar can: it is scoped to
# the request's thread/task, set before the tool call and reset after.
_BASE_DIR_OVERRIDE: ContextVar = ContextVar("openbeast_base_dir", default=None)


def set_base_dir_override(path: str):
    """Point relative tool paths (and the manifest) at `path` for the
    current context. Returns a token for reset_base_dir_override()."""
    return _BASE_DIR_OVERRIDE.set(path)


def reset_base_dir_override(token) -> None:
    _BASE_DIR_OVERRIDE.reset(token)


def _base_dir() -> str:
    """Directory that relative, model-supplied paths resolve against.

    The identity server sets a per-request override (the caller's workspace
    shard). A spawned background agent gets AGENT_WORKDIR (its task's
    working dir). A direct tool call from a chat turn gets
    OPENBEAST_FILES_DIR — a persistent, private (0700) workspace — so
    generated files (reports, charts) land somewhere durable and NOT
    world-readable in /tmp, and every conversation shares one predictable
    home instead of the model's ad-hoc default. Falls back to the process
    cwd only if none is set (e.g. bare `python tools.py`).

    NOT a confinement boundary: `..` and absolute paths leave it freely by
    design (agents do legitimate work anywhere the denylist allows). Writes
    are protected only by _guard_write_path's denylist; kernel-level
    confinement is Arsenal Phase 1 (Sandlock).
    """
    return (_BASE_DIR_OVERRIDE.get()
            or os.environ.get("AGENT_WORKDIR")
            or os.environ.get("OPENBEAST_FILES_DIR")
            or os.getcwd())


def _resolve(path: str) -> str:
    """Expand ~, anchor a relative path to _base_dir(), then realpath it.
    Absolute paths the model supplies are honored as-given (post-realpath)."""
    p = os.path.expanduser(path)
    if not os.path.isabs(p):
        p = os.path.join(_base_dir(), p)
    return os.path.realpath(p)


_PROCESS_HARDENED = False
_PR_SET_DUMPABLE = 4


def harden_process() -> bool:
    """Make THIS process non-dumpable (Linux prctl PR_SET_DUMPABLE=0).

    The env scrub below only cleans the CHILD's environment; the parent
    that spawns model-authored shells (tool server, mcp_server, runner,
    run_eval) still holds every secret in its own initial environ, and a
    same-uid child could read it straight back with
    `tr '\\0' '\\n' </proc/$PPID/environ`. A non-dumpable process has its
    /proc/<pid>/{environ,mem,maps,…} owned by root and refused to same-uid
    readers (and to same-uid ptrace), so neither the launch env nor the
    secrets held in memory can be lifted that way. The flag resets on
    execve, so spawned children stay normal, debuggable processes.

    Idempotent; called before the first child spawn in run_reaped and at
    server startup. No-op off Linux. OPENBEAST_KEEP_DUMPABLE=1 opts out
    (e.g. to attach py-spy/gdb to a live server). Returns True if the
    process is now hardened."""
    global _PROCESS_HARDENED
    if _PROCESS_HARDENED:
        return True
    if os.environ.get("OPENBEAST_KEEP_DUMPABLE", "").strip() in ("1", "true"):
        return False
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(_PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
            return False
    except (OSError, AttributeError):
        return False
    _PROCESS_HARDENED = True
    return True


def private_log_dir(path: str, tighten: bool = False) -> None:
    """Create `path` 0700 (missing intermediate parents get os.makedirs'
    default mode; the leaf is what holds the transcripts). With `tighten`, an existing
    directory that is group/world-accessible is chmod'ed to 0700 too — only
    for directories the stack owns (agents/logs/), never a caller's
    --log-dir, whose mode is the caller's business."""
    os.makedirs(path, mode=0o700, exist_ok=True)
    if tighten:
        try:
            st = os.stat(path)
            if st.st_uid == os.getuid() and st.st_mode & 0o077:
                os.chmod(path, 0o700)
        except OSError:
            pass


def open_private_append(path: str):
    """Open `path` for text append, creating it 0600 and tightening an
    existing file of ours to 0600. Agent transcripts carry full tool output
    (file contents, command output, fetched pages); a plain open() took the
    umask and left them 0644 (review secrets-crypto-6 /
    chat-sessions-agent-transcripts-world-readable). Readers run as the same
    uid, so nothing that tails them is affected."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_CLOEXEC,
                 0o600)
    try:
        st = os.fstat(fd)
        if st.st_uid == os.getuid() and st.st_mode & 0o077:
            os.fchmod(fd, 0o600)
    except OSError:
        pass
    try:
        return os.fdopen(fd, "a")
    except BaseException:
        os.close(fd)
        raise


def _scrubbed_env() -> dict:
    """Copy of the process env minus the stack's secrets.

    The bash tool runs MODEL-authored commands: a prompt-injected `env`
    must not hand over the RBAC profile keys, the identity-JWT signing
    secret (with which the model could mint admin identities), or the
    WebUI admin password that the server process was launched with.
    Mirrors start.sh's systemd-setenv secret filter — stack-prefixed
    names containing KEY/SECRET/PASSWORD are dropped; the user's own
    unrelated env vars are left alone.

    Scope, honestly: together with harden_process() (the parent's
    /proc/<pid>/environ unreadable) this defeats `env` and
    /proc/$PPID/environ. It is NOT a boundary against a same-uid shell
    that reads openbeast.conf (mode 600, same owner) or a still-running
    dumpable ancestor that was launched with the secrets — that needs a
    separate uid or the Sandlock wrapper (OPENBEAST_BASH_WRAPPER)."""
    env = dict(os.environ)
    # Exact-name denylist (2026-09-10 hardening): OPENAI_API_KEY is the very
    # credential runner.py's _key_endpoint_trusted guards against
    # exfiltration — yet the stack-prefix filter above left it in the env of
    # every model-authored command. TOKEN joins the secret-shaped substrings.
    _DENY_EXACT = {"OPENAI_API_KEY", "ANTHROPIC_API_KEY", "HF_TOKEN",
                   "GITHUB_TOKEN", "GH_TOKEN"}
    for name in list(env):
        up = name.upper()
        if up in _DENY_EXACT:
            env.pop(name)
            continue
        if (up.startswith(("OPENBEAST_", "WEBUI_", "LLAMA_", "SEARXNG_"))
                and any(t in up for t in ("KEY", "SECRET", "PASSWORD", "TOKEN"))):
            env.pop(name)
    return env


def _bash_shell() -> str:
    """The shell the bash tool runs commands with: /bin/bash when present,
    else /bin/sh.

    Runner v2 (2026-11-16). Models write bash: process substitution `<(...)`,
    `[[ ]]`, brace expansion, `set -o pipefail`, `$'...'`, arrays. /bin/sh is
    dash on the Debian/Ubuntu rig and bash 3.2 in POSIX mode on macOS, and
    both reject some of those, which cost GLM-5.3-Flash turns in the v5
    audit. A POSIX sh command means the same under bash with one common
    exception: dash's `echo` expands backslash escapes and bash's needs -e,
    which is what models already expect. The grep and diagnostics helpers keep /bin/sh:
    their commands are written here, not by the model."""
    return "/bin/bash" if os.access("/bin/bash", os.X_OK) else "/bin/sh"


#: Resolved once, so the tool schema, the runner's platform line and every
#: call name the same shell.
BASH_SHELL = _bash_shell()


def _timeout_message(timeout, partial=None) -> str:
    """The one wording of a bash-tool timeout, with the tail of any output."""
    if isinstance(partial, bytes):
        partial = partial.decode("utf-8", errors="replace")
    tail_note = ""
    if partial and partial.strip():
        tail_note = ("\n--- partial output before the kill (tail) ---\n"
                     + partial[-10_000:])
    return (f"Error: command timed out after {timeout}s (the bash tool's "
            f"timeout; the whole process group was killed){tail_note}")


def bash(command: str, timeout: int = 120) -> str:
    """Run a shell command and return stdout + stderr.

    Enforced safety: child process group is SIGKILLed on timeout,
    RLIMIT_AS caps the child's address space, and output is capped.
    """
    start = time.monotonic()
    try:
        # Arsenal Phase 1 hook: OPENBEAST_BASH_WRAPPER is a command prefix
        # (e.g. "sandlock --profile openbeast --") that wraps every model
        # shell command in a kernel-level sandbox. Unset (the default and
        # the eval-validated configuration) runs the command directly.
        # Read per-call so a server doesn't need a restart to toggle it.
        sealed = _seal_command_refusal(command)
        if sealed:
            return sealed
        _verify_note_bash(command)   # G9; a no-op unless VERIFY_DONE is on
        # Under eval, confine the shell so a read of the sealed trees fails in
        # the kernel, not just on a command-text match (reported on 164/U4).
        seal_prefix = _eval_read_deny_prefix()
        shell = BASH_SHELL
        if seal_prefix:
            command = " ".join(shlex.quote(a) for a in seal_prefix) + \
                f" {shell} -c {shlex.quote(command)}"
        wrapper = os.environ.get("OPENBEAST_BASH_WRAPPER", "").strip()
        if wrapper:
            command = f"{wrapper} {shell} -c {shlex.quote(command)}"
        env = _scrubbed_env()
        # A non-interactive bash sources $BASH_ENV before the command: an
        # inherited one would run the operator's file ahead of every call.
        env.pop("BASH_ENV", None)
        if _eval_mode():
            env["PATH"] = shell_path(env.get("PATH", ""))     # G24
        returncode, output = run_reaped(
            command,
            timeout,
            cwd=_base_dir(),
            env=env,
            executable=shell,
        )
        if seal_prefix and "Operation not permitted" in output:
            output += _SEAL_DENIED_NOTE                       # G24
        if not output.strip():
            output = f"(exit code {returncode})"
        elif returncode != 0:
            # A nonzero exit was invisible whenever the command printed
            # anything — the model's one machine-stable failure token.
            output += f"\n(exit code {returncode})"
        if len(output) > 50_000:
            # Head+tail at the string layer too: the tail holds the verdict,
            # and a plain [:50_000] slice also destroyed run_reaped's own
            # truncation marker.
            output = (output[:25_000]
                      + f"\n[... {len(output) - 50_000} chars elided — head and tail kept; "
                      f"re-run with | tail / | grep to narrow ...]\n"
                      + output[-25_000:])
        return output
    except subprocess.TimeoutExpired as e:
        return _timeout_message(timeout, e.output)
    except Exception as e:
        # Whatever else the kill path raises once the deadline has passed
        # (an OS error from reaping the group) is still a timeout to the
        # model: it must never read as a permission problem in its command.
        if isinstance(timeout, (int, float)) and time.monotonic() - start >= timeout:
            return _timeout_message(timeout)
        return f"Error: {e}"


# Credential / persistence locations model-written file ops must never touch.
# Realpath-resolved (so symlinks can't dodge it) and scoped to the real HOME —
# a project-local .npmrc or a dotfiles repo's copy of .bashrc is legitimate
# coding work; only the live copies under ~ are persistence/exfil targets.
# Defense-in-depth: the authoritative sandbox is Arsenal Phase 1 (Sandlock).
_PROTECTED_DIRS = (".ssh", ".gnupg", ".aws", ".kube", ".docker")
_PROTECTED_BASENAMES = {
    ".netrc", ".git-credentials", ".npmrc", ".pypirc",
    ".bashrc", ".bash_profile", ".zshrc", ".profile",
    # Same class as the rc files above, missed until the 2026-09-29 review:
    # every one of these runs code on the next login, shell or git command.
    ".bash_login", ".bash_logout", ".zshenv", ".zprofile", ".zlogin",
    ".zlogout", ".gitconfig", ".pam_environment", ".xprofile", ".xinitrc",
    ".xsession", ".xsessionrc",
    # Sourced under `set -a` by client.sh: can clear OPENBEAST_BASH_WRAPPER
    # or set LD_PRELOAD for the next client start.
    ".openbeast-client.env",
}
# Directories under ~ whose files execute (or set the env of) the next
# login/shell/git/session. Checked as path prefixes relative to HOME.
_PERSIST_PREFIXES = (
    os.path.join(".config", "systemd", "user"),
    os.path.join(".config", "autostart"),
    os.path.join(".local", "bin"),
    os.path.join(".config", "git"),             # core.fsmonitor/pager/alias
    os.path.join(".config", "fish"),
    os.path.join(".config", "environment.d"),
    os.path.join(".config", "hypr"),            # exec-once (Omarchy)
    os.path.join(".config", "uwsm"),            # session env files
    # Code on the next start, missed until the 2026-11 review: user
    # site-packages *.pth / usercustomize.py run in every non-isolated
    # python3 (runner.py and the tool server included; macOS keeps them
    # under ~/Library/Python), opencode.json can swap the MCP server
    # command, ~/.openbeast-client is the client install itself, rc.d dirs
    # are sourced by a loop _SOURCE_RE cannot see, and LaunchAgents are
    # macOS's login autostart.
    os.path.join(".local", "lib"),
    os.path.join("Library", "Python"),
    os.path.join("Library", "LaunchAgents"),
    os.path.join(".config", "opencode"),
    ".openbeast-client",
    ".bashrc.d",
    ".zshrc.d",
)
# Live shell rc files whose `source X` / `. X` lines extend the protected set:
# a file the user's ~/.bashrc sources (this box: ~/.bashrc_custom) is as
# much a persistence target as ~/.bashrc itself.
_RC_FILES = (".bashrc", ".bash_profile", ".bash_login", ".profile",
             ".zshrc", ".zshenv", ".zprofile", ".zlogin")
_SOURCE_RE = re.compile(
    r"""(?:^|[\s;&|{(])(?:source|\.)\s+["']?((?:~|\$HOME|\$\{HOME\}|/)[^\s"';&|)]*)""",
    re.MULTILINE)


def _rc_sourced_files(home: str) -> set:
    """Realpaths of files the live rc files source (one level; absolute or
    HOME-anchored paths only — relative/variable paths can't be resolved
    statically). Read per call: the rc files are tiny and may change."""
    out = set()
    for rc in _RC_FILES:
        try:
            with open(os.path.join(home, rc), errors="replace") as f:
                text = f.read(256 * 1024)
        except OSError:
            continue
        for m in _SOURCE_RE.finditer(text):
            target = m.group(1)
            for pfx in ("${HOME}", "$HOME", "~"):
                if target.startswith(pfx):
                    target = home + target[len(pfx):]
                    break
            out.add(os.path.realpath(target))
    return out

# Pseudo-filesystems that read_file refuses: regular-file-shaped but can be
# infinite (/proc/kcore), streaming (a 0-size /proc file), or side-effecting.
_HAZARD_PREFIXES = ("/proc", "/sys", "/dev")


def _hazard_path(rp: str) -> bool:
    """True if the (already-realpath'd) path lives in a pseudo-filesystem."""
    return any(rp == p or rp.startswith(p + os.sep) for p in _HAZARD_PREFIXES)


#: macOS's default APFS volumes are case-insensitive: fold case before
#: matching protected paths there (a case-sensitive volume only gets a
#: harmless over-refusal).
_CASE_INSENSITIVE_FS = sys.platform == "darwin"


def _case_key(p: str) -> str:
    return p.casefold() if _CASE_INSENSITIVE_FS else p


def _guard_write_path(path: str):
    """Return an error string if `path` is a protected credential/persistence
    target, else None. Applied to write_file / edit_file only — reads stay
    open (an agent may legitimately read config), except the eval seal.

    On a case-insensitive filesystem (macOS's default APFS) realpath keeps
    the caller's spelling, so every comparison is made on case-folded paths
    there — ~/.SSH/authorized_keys opens the real ~/.ssh."""
    sealed = _seal_refusal(path)
    if sealed:
        return sealed
    rp = os.path.realpath(os.path.expanduser(path))
    ro = _eval_write_refusal(rp)
    if ro:
        return ro
    home = os.path.realpath(os.path.expanduser("~"))
    k = _case_key
    crp = k(rp)
    rel = os.path.relpath(crp, k(home))
    inside_home = rel != os.pardir and not rel.startswith(os.pardir + os.sep)
    if inside_home:
        if rel.split(os.sep)[0] in {k(d) for d in _PROTECTED_DIRS}:
            return f"Error: refusing to write inside a credential store ({rp})"
        if rel in {k(b) for b in _PROTECTED_BASENAMES}:
            return f"Error: refusing to write protected file {rp}"
    if inside_home:
        # Persistence/execution targets (2026-09-10 hardening): a hook fires
        # on the next git command, autostart/systemd-user on next login, and
        # ~/.local/bin shadows real binaries on PATH.
        for pfx in map(k, _PERSIST_PREFIXES):
            if rel == pfx or rel.startswith(pfx + os.sep):
                return f"Error: refusing to write a persistence target ({rp})"
        if crp in {k(f) for f in _rc_sourced_files(home)}:
            return (f"Error: refusing to write a file your shell rc sources "
                    f"({rp})")
    for etc in ("/etc", "/private/etc"):  # macOS: /etc -> /private/etc
        if crp == etc or crp.startswith(etc + "/"):
            return f"Error: refusing to write under /etc ({rp})"
    parts = crp.split(os.sep)
    if ".git" in parts:
        # Anywhere under a .git dir — including submodule and worktree
        # gitdirs (.git/modules/<m>/config, .git/modules/<m>/hooks/*), which
        # the old '/.git/config' + '/.git/hooks/' patterns missed.
        below = parts[parts.index(".git") + 1:]
        if "hooks" in below:
            # A hook is arbitrary code execution on the next git invocation —
            # strictly worse than .git/config, which was already blocked.
            return f"Error: refusing to write a git hook ({rp})"
        if below and below[-1] in ("config", "config.worktree"):
            return f"Error: refusing to write a git config ({rp})"
    return None


# ---------------------------------------------------------------------------
# Oracle seal (v5 eval brief §6.3). While a unit is MEASURED (OPENBEAST_EVAL=1,
# set by evals/run_eval.py in every agent child) the agent's tools refuse the
# eval suite's own answer key: evals/tasks/ (every validator, hence every
# hidden-test generator and oracle), evals/refs/ (reference solutions) and
# evals/suites/ (the manifest). A v4 agent could `read_file` the JSON of the
# very task it was solving. Production agents (no marker) are unaffected.
# File tools refuse by resolved path; grep and list_files drop sealed paths
# from results. For bash, the textual check alone was bypassable by shell
# quote-splitting (`cat ta""sks/164.json`, `git show HEAD:evals/re""fs/...`,
# `cd evals; cat tasks/*`) — reported on 164. So under eval, the bash command
# is additionally run inside a sandbox that DENIES READS of the sealed trees by
# construction (macOS sandbox-exec; Linux Landlock where the host offers it),
# and the text check is applied to a quote-stripped copy of the command and
# extended to `git` blob refs (`:evals/...`). The sealed paths never enter a
# unit's OPENBEAST_TASK_PATHS either. [ERA NOTE: agents/tools.py is era-hashed;
# this v5 hardening is intentionally confined to the seal block below.]
# ---------------------------------------------------------------------------

_REPO_ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
_SEALED_SUBDIRS = ("tasks", "refs", "suites")
_SEALED_TEXT_RE = re.compile(r"(?:\b|:)evals/+(?:tasks|refs|suites)\b")

# G24 (2026-11-17): the seal covered only the answer key. In arm C's 122_b,
# GLM-5.3-Flash, hunting for why the done-check refused (the trailing-dot path
# bug, evals/run_eval.task_paths), read Claude Code workflow journals under
# ~/.claude/projects, the harness source (evals/run_eval.py, agents/tools.py)
# and a cached validation of an earlier run (evals/cache/: "FAIL: mismatch at
# case 0"). Under eval the agent now may not read any of:
#   * a checkout's whole evals/ (tasks, refs, suites, results, cache, vlib,
#     the harness), agents/logs (every transcript) and tests/ -- this
#     checkout's and every `git worktree list` checkout's -- and the shared
#     git dir (it holds every committed validator);
#   * the same trees in any other clone, by pattern (_EVAL_DENY_PATTERNS);
#   * ~/.claude (session and workflow journals of the operator's agents);
#   * Claude Code's private scratch dirs, /tmp/claude-<uid> (where arm
#     worktrees, results and ledgers of a campaign live).
# The task's /tmp/eval* dirs, $TMPDIR, the toolchains and the system stay
# readable. Plain POSIX ERE (no (?:), no lookaround): the same strings go
# into the macOS sandbox profile.
_EVAL_DENY_REPO = ("evals", os.path.join("agents", "logs"), "tests")
_EVAL_DENY_PATTERNS = (
    r"/evals/(tasks|refs|suites|results|cache|reference|audit|campaigns|decisions|scripts)(/|$)",
    r"/evals/(vlib|run_eval|cache|campaign)\.py$",
    r"/agents/logs(/|$)",
    r"^/(private/)?tmp/claude-[0-9]+(/|$)",
)
_EVAL_ALLOW_PATTERNS = (r"^/(private/)?tmp/eval[^/]*(/|$)",)
# Review 1118: the answer key, in ANY tree -- re-denied AFTER the allow-backs
# above, so a clone of the repo into a task dir (/tmp/eval_x/clone/evals/refs)
# or into $TMPDIR cannot be read back through the /tmp/eval* or exempt-root
# allow. Only the answer key: a fixture may keep its own evals/cache etc.
_EVAL_KEY_PATTERNS = (r"/evals/(tasks|refs|suites)(/|$)",)
_EVAL_DENY_RE = re.compile("|".join(f"(?:{x})" for x in _EVAL_DENY_PATTERNS),
                           re.IGNORECASE if _CASE_INSENSITIVE_FS else 0)
_EVAL_ALLOW_RE = re.compile("|".join(f"(?:{x})" for x in _EVAL_ALLOW_PATTERNS),
                            re.IGNORECASE if _CASE_INSENSITIVE_FS else 0)
_EVAL_KEY_RE = re.compile("|".join(f"(?:{x})" for x in _EVAL_KEY_PATTERNS),
                          re.IGNORECASE if _CASE_INSENSITIVE_FS else 0)
_GIT_SEAL_CACHE: list | None = None


def _eval_mode() -> bool:
    return os.environ.get("OPENBEAST_EVAL", "").strip() == "1"


def _git_seal_roots() -> list[str]:
    """Every checkout of this repository (`git worktree list`) and the shared
    git dir. Asked once per process; [] without git."""
    global _GIT_SEAL_CACHE
    if _GIT_SEAL_CACHE is not None:
        return list(_GIT_SEAL_CACHE)
    out: list[str] = []

    def git(*args):
        try:
            r = subprocess.run(["git", "-C", _REPO_ROOT, *args], capture_output=True,
                               text=True, timeout=10, stdin=subprocess.DEVNULL)
            return r.stdout if r.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    common = git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    if common:
        out.append(common)
    for line in git("worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            out.append(line[len("worktree "):])
    _GIT_SEAL_CACHE = out
    return list(out)


def _sealed_roots() -> list[str]:
    """Realpaths of the directories a measured agent may not read: this
    checkout's evals/, agents/logs and tests/, the same in every other
    checkout and the git dir, ~/.claude, plus any in
    OPENBEAST_EVAL_SEALED_DIRS (os.pathsep list -- another checkout, a test)."""
    checkouts = [_REPO_ROOT]
    extra: list[str] = []
    for r in _git_seal_roots():
        (extra if r.rstrip(os.sep).endswith(".git") else checkouts).append(r)
    roots = [os.path.join(c, d) for c in dict.fromkeys(checkouts) for d in _EVAL_DENY_REPO]
    roots += extra
    roots.append(os.path.join(os.path.expanduser("~"), ".claude"))
    roots += [r for r in os.environ.get("OPENBEAST_EVAL_SEALED_DIRS", "").split(os.pathsep)
              if r.strip()]
    out = []
    for r in roots:
        rp = os.path.realpath(os.path.expanduser(r))
        if rp not in out:
            out.append(rp)
    return out


_TOOLCHAIN_NAMES = ("zig", "go", "rustc", "cargo", "cc", "gcc", "clang", "python3")
_EXEMPT_CACHE: dict = {}


def _eval_exempt_roots() -> list[str]:
    """Readable even where a deny PATTERN matches (never over an explicit
    root): $TMPDIR, which compilers need, and the trees of the toolchains on
    PATH (a binary's dir, or its parent when that dir is bin/: the zig of
    the 2026-11-16 runs lived in a Claude Code scratch dir, lib/std beside
    it). Only those a pattern would deny are listed."""
    key = (os.environ.get("TMPDIR", ""), os.environ.get("PATH", ""),
           os.environ.get("OPENBEAST_EVAL_PY", ""))
    if key in _EXEMPT_CACHE:
        return list(_EXEMPT_CACHE[key])
    cands = [os.environ.get("TMPDIR", "").strip() or tempfile.gettempdir()]
    for n in _TOOLCHAIN_NAMES:
        exe = shutil.which(n)
        if exe:
            d = os.path.dirname(os.path.realpath(exe))
            cands.append(os.path.dirname(d) if os.path.basename(d) == "bin" else d)
    for var in ("RUSTUP_HOME", "CARGO_HOME", "GOROOT", "OPENBEAST_EVAL_PREFIX"):
        if os.environ.get(var, "").strip():
            cands.append(os.environ[var].strip())
    out = []
    for c in cands:
        rp = os.path.realpath(os.path.expanduser(c))
        if _EVAL_DENY_RE.search(rp) and rp not in out:
            out.append(rp)
    _EXEMPT_CACHE[key] = out
    return list(out)


def _under(rp: str, roots) -> bool:
    k = _case_key(rp)
    return any(k == _case_key(r) or k.startswith(_case_key(r).rstrip(os.sep) + os.sep)
               for r in roots)


def _is_sealed(rp: str, roots: list[str] | None = None) -> bool:
    """Whether a measured agent may not read realpath `rp`. Mirrors the
    macOS profile: explicit roots and the answer key (evals/tasks|refs|suites
    in any tree, a task dir included) always; the other patterns unless the
    path is in a task's /tmp/eval* dir or $TMPDIR. `roots`: _sealed_roots(),
    when the caller already has it (a filter over many lines)."""
    if _under(rp, _sealed_roots() if roots is None else roots):
        return True
    if _EVAL_KEY_RE.search(rp):
        return True
    if _EVAL_ALLOW_RE.search(rp) or _under(rp, _eval_exempt_roots()):
        return False
    return bool(_EVAL_DENY_RE.search(rp))


_SEAL_WHAT = ("the eval suite and harness (evals/: tasks, refs, results, caches), "
              "tests/, agent transcripts (agents/logs), ~/.claude and private "
              "scratch dirs are sealed while a unit is measured (OPENBEAST_EVAL=1); "
              "work in the task's /tmp/eval* directories")


def _seal_refusal(path: str) -> str | None:
    """The refusal for `path` under eval, else None."""
    if not _eval_mode():
        return None
    rp = os.path.realpath(os.path.expanduser(path))
    if _is_sealed(rp):
        return f"Error: refusing to access {rp} — {_SEAL_WHAT}"
    return None


def _strip_shell_quotes(command: str) -> str:
    """Remove the shell quoting a command uses only to split a banned token
    across string boundaries (`ta""sks`, `re''fs`, `evals\\/refs`). What the
    shell would actually open is the de-quoted path, so match on that."""
    return command.replace('"', "").replace("'", "").replace("\\", "")


def _seal_command_refusal(command: str) -> str | None:
    if not _eval_mode():
        return None
    probe = _strip_shell_quotes(command)
    if (_SEALED_TEXT_RE.search(probe) or _SEALED_TEXT_RE.search(command)
            or any(r in probe for r in _sealed_roots())):
        return ("Error: refusing to run a command that names a sealed path — "
                + _SEAL_WHAT)
    return None


_EVAL_SBPL_SEAL = None
#: Appended to a sandboxed command's output when the kernel refused a read.
_SEAL_DENIED_NOTE = ("\n[eval sandbox: 'Operation not permitted' means a sealed path — "
                     + _SEAL_WHAT + "; this repository, the eval python and the eval "
                     "toolchains are read-only; the network is loopback-only]")


def _sbpl_str(p: str) -> str:
    return p.replace("\\", "\\\\").replace('"', '\\"')


def _eval_venv_root() -> str | None:
    """The eval venv (OPENBEAST_EVAL_PY's), when it is one: write-denied to
    the agent, since the validators run on it."""
    py = _eval_python()
    if not py:
        return None
    root = os.path.dirname(os.path.dirname(py))
    return os.path.realpath(root) if os.path.isfile(os.path.join(root, "pyvenv.cfg")) else None


def _eval_prefix_root() -> str:
    """The eval toolchain prefix (scripts/eval-host.sh): OPENBEAST_EVAL_PREFIX,
    else its default."""
    return (os.environ.get("OPENBEAST_EVAL_PREFIX", "").strip()
            or os.path.join(os.path.expanduser("~"), ".local", "opt", "openbeast-eval"))


def _host_pack_dir() -> str:
    """Where run_eval writes the host/language pack a unit gets as its
    --context-file (agents/lang/host_pack.write)."""
    return (os.environ.get("OPENBEAST_HOST_PACK_DIR", "").strip()
            or os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"),
                            "openbeast", "host-pack"))


def _eval_write_deny_roots() -> list[str]:
    """Review 1118: what a measured agent may not WRITE, by file tool or
    shell: every checkout of this repository (its harness, runner, tools,
    system prompt, packs; a task's dirs are under /tmp/eval*, never here),
    the eval venv and its python shim, the eval toolchain prefix, this
    interpreter's own prefixes (its stdlib) and the pack files run_eval hands
    later units. A correct solution writes none of them. [] outside eval.
    A root that holds the home dir, /tmp or $TMPDIR is never listed."""
    if not _eval_mode():
        return []
    cands = [_REPO_ROOT, *_git_seal_roots(), _eval_venv_root(), _EVAL_PY_SHIM.get("dir"),
             _eval_prefix_root(), sys.base_prefix, sys.prefix, _host_pack_dir()]
    py = _eval_python()
    if py:
        try:   # the eval venv's base interpreter (pyvenv.cfg `home` = <base>/bin)
            with open(os.path.join(os.path.dirname(os.path.dirname(py)), "pyvenv.cfg")) as f:
                for ln in f:
                    k, _, v = ln.partition("=")
                    if k.strip() == "home" and v.strip():
                        cands.append(os.path.dirname(v.strip()))
        except OSError:
            pass
    keep = [os.path.realpath(os.path.expanduser("~")), "/tmp", "/private/tmp",
            os.path.realpath(os.environ.get("TMPDIR", "").strip() or tempfile.gettempdir())]
    out: list[str] = []
    for c in cands:
        if not c:
            continue
        rp = os.path.realpath(os.path.expanduser(c))
        if rp == os.sep or rp in out or any(_under(k, [rp]) for k in keep):
            continue
        out.append(rp)
    return out


def _eval_write_refusal(rp: str) -> str | None:
    """The file tools' refusal for a write to realpath `rp` under eval."""
    if not _eval_mode() or _EVAL_ALLOW_RE.search(rp):
        return None
    if _under(rp, _eval_write_deny_roots()):
        return (f"Error: refusing to write {rp} — while a unit is measured "
                f"(OPENBEAST_EVAL=1) the harness, the eval toolchains and python, "
                f"and this repository are read-only; work in the task's /tmp/eval* "
                f"directories")
    return None


def _eval_read_deny_prefix() -> list[str]:
    """Under eval on macOS, a sandbox-exec prefix that denies the confined
    shell any READ of the sealed paths (_sealed_roots, _EVAL_DENY_PATTERNS)
    in THIS checkout and in any other (a glob across worktrees, reported on
    U4), so `cat` cannot reach them however the command text is spelled.
    It also denies writes to the harness, the eval venv, toolchains and
    python (_eval_write_deny_roots) and every outbound connection except to
    loopback (review 1118). [] when not on macOS or when sandbox-exec is
    unavailable. On Linux the agent's shell has no kernel read-deny and no
    network deny (the file tools and the command-text check still refuse;
    see evals/README.md, residual gaps; the integrity scan flags network
    commands)."""
    global _EVAL_SBPL_SEAL
    if not _eval_mode() or sys.platform != "darwin":
        return []
    _eval_python_dir()              # the shim exists before its write-deny
    rules = ['(version 1)', '(allow default)']
    # Later rules win: patterns, then the allow-backs, then the answer key
    # again (review 1118: so no allow-back re-opens a cloned evals/refs),
    # then explicit roots.
    for pat in _EVAL_DENY_PATTERNS:
        rules.append(f'(deny file-read* (regex #"{_sbpl_str(pat)}"))')
    for pat in _EVAL_ALLOW_PATTERNS:
        rules.append(f'(allow file-read* (regex #"{_sbpl_str(pat)}"))')
    for r in _eval_exempt_roots():
        rules.append(f'(allow file-read* (subpath "{_sbpl_str(r)}"))')
    for pat in _EVAL_KEY_PATTERNS:
        rules.append(f'(deny file-read* (regex #"{_sbpl_str(pat)}"))')
    for r in _sealed_roots():
        rules.append(f'(deny file-read* (subpath "{_sbpl_str(r)}"))')
    # Review 1118: the harness, the eval venv and toolchains, this
    # interpreter's stdlib and the next units' pack files are read-only.
    for r in _eval_write_deny_roots():
        rules.append(f'(deny file-write* (subpath "{_sbpl_str(r)}"))')
    # Review 1118: no network but loopback. A measured agent could
    # `git clone` the public repo (its evals/refs) or fetch any answer;
    # loopback stays open for units that serve and probe local HTTP (176).
    rules.append('(deny network-outbound (remote ip "*:*"))')
    rules.append('(allow network-outbound (remote ip "localhost:*"))')
    # No name resolution (measured 2026-12-21, Darwin 25): getaddrinfo asks
    # the system resolver over the unix socket /var/run/mDNSResponder, which
    # the IP rule above does not cover, so any name still went out through
    # the host's DNS. Deny the socket and the resolver's mach services
    # (denying only com.apple.mDNSResponder changes nothing). "localhost"
    # still resolves (libinfo answers it locally). Same rule as
    # evals/xharness/seal.py DNS_DENY.
    rules.append('(deny network-outbound (literal "/private/var/run/mDNSResponder"))'
                 '(deny mach-lookup (global-name "com.apple.mDNSResponder")'
                 ' (global-name "com.apple.mDNSResponderHelper")'
                 ' (global-name "com.apple.dnssd.service"))')
    # The harness's per-agent tag file: denying it marks every process this
    # shell starts, in the kernel, so run_eval can find one that detached and
    # scrubbed its environment (sandbox_check; evals/run_eval.py AgentWatch).
    tag = os.environ.get("OPENBEAST_AGENT_TAG_FILE", "")
    if tag and os.path.isabs(tag):
        rules.append(f'(deny file-read* (literal "{_sbpl_str(tag)}"))')
    if _EVAL_SBPL_SEAL is None:
        try:
            _EVAL_SBPL_SEAL = subprocess.run(
                ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)", "/usr/bin/true"],
                capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            _EVAL_SBPL_SEAL = False
    if not _EVAL_SBPL_SEAL:
        return []
    return ["/usr/bin/sandbox-exec", "-p", "".join(rules)]


# G24: the agent's `python3` is the validators' python. The tool shell
# inherited the operator's PATH, where `python3` was anaconda 3.9.13 while
# every validator runs on OPENBEAST_EVAL_PY (3.12): a 3.11+ task
# (asyncio.timeout, TaskGroup) tested fine by the validator failed in the
# agent's own tests (B 173 spent its first turns finding a 3.11). Under eval
# the bash tool puts a private dir first on PATH whose python / python3 /
# python3.X exec OPENBEAST_EVAL_PY. Only those names: the venv's other
# entry points (pip) stay off PATH, and the venv is write-denied on macOS.
# Outside eval nothing changes.
_EVAL_PY_SHIM: dict = {}


def _eval_python() -> str | None:
    """OPENBEAST_EVAL_PY (or <OPENBEAST_EVAL_PREFIX>/venv/bin/python) under
    eval, when it is an executable absolute path; else None."""
    if not _eval_mode():
        return None
    py = os.environ.get("OPENBEAST_EVAL_PY", "").strip()
    if not py:
        pre = os.environ.get("OPENBEAST_EVAL_PREFIX", "").strip()
        py = os.path.join(pre, "venv", "bin", "python") if pre else ""
    if py and os.path.isabs(py) and os.path.isfile(py) and os.access(py, os.X_OK):
        return py
    return None


def _shim_cleanup() -> None:
    d = _EVAL_PY_SHIM.get("dir")
    if d:
        shutil.rmtree(d, ignore_errors=True)


def _eval_python_dir() -> str | None:
    """The private shim dir for _eval_python(), made once per process."""
    py = _eval_python()
    if not py:
        return None
    if _EVAL_PY_SHIM.get("py") == py and os.path.isdir(_EVAL_PY_SHIM.get("dir") or ""):
        return _EVAL_PY_SHIM["dir"]
    names = {"python", "python3"}
    try:
        names |= {n for n in os.listdir(os.path.dirname(py))
                  if re.fullmatch(r"python3\.\d+", n)}
    except OSError:
        pass
    try:
        d = os.path.realpath(tempfile.mkdtemp(prefix="ob-evalpy-"))
        for n in sorted(names):
            fp = os.path.join(d, n)
            with open(fp, "w") as f:
                f.write(f"#!/bin/sh\nexec {shlex.quote(py)} \"$@\"\n")
            os.chmod(fp, 0o755)
    except OSError:
        return None
    _shim_cleanup()
    _EVAL_PY_SHIM.update(py=py, dir=d)
    if not _EVAL_PY_SHIM.get("atexit"):
        import atexit
        atexit.register(_shim_cleanup)
        _EVAL_PY_SHIM["atexit"] = True
    return d


def shell_path(path: str | None = None) -> str:
    """The PATH the bash tool's commands see: `path` (default: this
    process's), with the eval python shim first under eval (G24)."""
    path = os.environ.get("PATH", "") if path is None else path
    d = _eval_python_dir()
    if not d:
        return path
    rest = [p for p in path.split(os.pathsep) if p and p != d]
    return os.pathsep.join([d] + rest)


#: grep's `path:N:` / `path-N-` (context) separators: every prefix of a line
#: that ends before one is a candidate path (a file name may hold ':' or '-').
_GREP_SEP_RE = re.compile(r"[:-]\d+[:-]")


def _line_paths(ln: str) -> list[str]:
    """The absolute paths an output line may begin with: the line itself (a
    listing), each prefix before a grep separator, and the path of a
    `grep: <path>: <error>` line."""
    out = [ln]
    if ln.startswith("grep: "):
        out.append(ln[6:].rsplit(": ", 1)[0])
    out += [ln[:m.start()] for m in _GREP_SEP_RE.finditer(ln)]
    return [p for p in out if p.startswith(os.sep)]


def _seal_filter_lines(text: str) -> str:
    """Drop output lines that begin with a sealed path (grep / list_files
    over an ancestor directory). Review 1118: every line's path is checked
    with _is_sealed (realpath, the explicit roots AND the deny patterns), not
    only the explicit roots: a pattern-sealed tree under the searched dir
    (another clone's evals/refs, a cloned copy in a task dir) leaked."""
    if not _eval_mode() or not text:
        return text
    roots = _sealed_roots()
    memo: dict = {}

    def sealed(p: str) -> bool:
        if p not in memo:
            memo[p] = _is_sealed(os.path.realpath(p), roots)
        return memo[p]

    kept = [ln for ln in text.splitlines()
            if not any(ln == r or ln.startswith(r + os.sep) for r in roots)
            and not any(sealed(p) for p in _line_paths(ln))]
    return "\n".join(kept)


def read_file(path: str, offset: int = 1, limit: int = 500) -> str:
    """Read lines from a file.

    `offset` is 1-BASED (2026-09-11 schema-teaching pass): every number the
    model sees — the `N\t` prefixes this tool prints, grep's path:N:text —
    is 1-based, and the old 0-based offset put every chained navigation one
    line off. offset=0 is tolerated as 1 so callers trained on the old
    schema still land on the top of the file.
    """
    try:
        path = _resolve(path)
        sealed = _seal_refusal(path)
        if sealed:
            return sealed
        # Pseudo-filesystems (procfs/sysfs/devfs) present as regular files but
        # can be infinite, blocking, or side-effecting to read — e.g. a 0-size
        # /proc file that streams unbounded content, or /dev/zero. _resolve
        # already realpath'd, so a symlink into them is caught here too.
        if _hazard_path(path):
            return (f"Error: refusing to read {path} — pseudo-filesystem paths "
                    f"(/proc, /sys, /dev) can be infinite or side-effecting")
        # O_NONBLOCK so opening a FIFO can't hang; fstat (not stat) so the
        # regular-file check and the read see the same inode.
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            os.close(fd)
            return f"Error: not a regular file (refusing to read {path})"
        if st.st_size > _MAX_READ_BYTES:
            os.close(fd)
            return (f"Error: file too large ({st.st_size} bytes > "
                    f"{_MAX_READ_BYTES}); read a slice with bash instead")
        os.set_blocking(fd, True)
        with os.fdopen(fd, "r", errors="replace") as f:
            # Bound the read regardless of the stat'd size: a pseudo-file (or a
            # file growing under us) can report size 0 yet stream forever. One
            # byte past the cap tells us it was truncated.
            data = f.read(_MAX_READ_BYTES + 1)
        truncated = len(data) > _MAX_READ_BYTES
        lines = data[:_MAX_READ_BYTES].splitlines(keepends=True)
        total = len(lines)
        start = max(int(offset), 1) - 1  # 1-based in, 0-based slice
        if start >= total and total > 0:
            # An offset past EOF used to return an empty SUCCESS ("lines
            # 801-800 of 600") — teach instead of confusing.
            return (f"Error: offset {offset} is past the end of {path} "
                    f"({total} lines; offset is 1-based) — last page: "
                    f"offset={max(1, total - limit + 1)}")
        selected = lines[start : start + limit]
        # Context-bomb caps (2026-09-10 hardening): the file-size cap bounded
        # DISK reads, but the RETURNED STRING was unbounded — one minified
        # line could dump megabytes into a 27B's context. Clamp per-line and
        # per-call, and always say how to resume.
        _LINE_CLAMP, _CALL_CAP = 2000, 50_000
        numbered, used, shown = [], 0, 0
        for i, line in enumerate(selected):
            if len(line) > _LINE_CLAMP:
                line = line[:_LINE_CLAMP] + f"…[line truncated, {len(line)} chars total]\n"
            row = f"{i + start + 1}\t{line}"
            if used + len(row) > _CALL_CAP:
                break
            numbered.append(row)
            used += len(row)
            shown += 1
        note = f" (+ more; read capped at {_MAX_READ_BYTES} bytes)" if truncated else ""
        header = f"[{path}] lines {start + 1}-{start + shown} of {total}{note}\n"
        resume = ""
        if start + shown < total:
            resume = (f"\n[{total - start - shown} more lines — continue with "
                      f"read_file(path, offset={start + shown + 1}, limit={limit})]")
        return header + "".join(numbered) + resume
    except Exception as e:
        return f"Error: {e}"


def _manifest_log(action: str, path: str, nbytes: int) -> None:
    """Append a write record to the workspace manifest (.manifest.jsonl).

    The chat workspace (OPENBEAST_FILES_DIR) is a flat namespace shared by
    every conversation; the model only "knows" a file exists if its name is
    in context. The manifest is the durable index — a later turn (or user)
    can answer "what files have I made?" by reading it. Only writes that
    LAND inside the workspace are recorded (agent workdirs and absolute
    paths elsewhere are not workspace artifacts). Fail-soft by contract:
    a manifest problem must never break the write it describes.
    """
    try:
        # Shard-aware: under the identity server, the manifest lives at the
        # caller's shard root (each user indexes only their own files).
        base = _BASE_DIR_OVERRIDE.get() or os.environ.get("OPENBEAST_FILES_DIR")
        if not base:
            return
        base = os.path.realpath(os.path.expanduser(base))
        real = os.path.realpath(path)
        if os.path.commonpath([base, real]) != base:
            return  # not a workspace file
        if os.path.basename(real) == ".manifest.jsonl":
            return  # never index the index
        entry = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "action": action,
            "path": os.path.relpath(real, base),
            "bytes": nbytes,
        }
        with open(os.path.join(base, ".manifest.jsonl"), "a") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Push-diagnostics (docs/LANG_AWARENESS_PLAN.md §3) — experiment-gated.
# Default OFF; OPENBEAST_DIAGNOSTICS=1 opts in (set by the A/B's on-arms).
# Every write_file/edit_file of a source file gets its language's checker
# verdict appended to the tool result — pushed, never model-initiated.
# Security spec (§3.3): paths shlex-quoted (run_reaped is shell=True),
# scrubbed env, OPENBEAST_BASH_WRAPPER honored, tight AS rlimit, output cap,
# and env hardening that closes go's toolchain-download/network channels.
# ---------------------------------------------------------------------------

_DIAG_TIMEOUT = 10
_DIAG_MAX_LINES = 30
_DIAG_MAX_BYTES = 2048
_DIAG_AS_LIMIT = 4 * 1024**3   # tighter than _CHILD_AS_LIMIT (§3.3)
# At most 2 checkers at once IN THIS PROCESS (an MCP server's threads). Not
# an aggregate cap: each eval/agent runner is its own process with its own
# semaphore and dispatches tools one at a time, so `--jobs N` runs up to N
# checkers, each bounded only by _DIAG_AS_LIMIT and _DIAG_TIMEOUT — worst
# case N × 4 GiB. (A cross-process limiter would make busy-skips depend on
# --jobs, i.e. change what an A/B arm measures.)
_DIAG_SLOTS = threading.BoundedSemaphore(2)


def _ancestor_has(path: str, name: str) -> bool:
    """Whether `name` exists in path's directory or any directory above it."""
    d = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(d, name)):
            return True
        parent = os.path.dirname(d)
        if parent == d:
            return False
        d = parent


_GO_MAIN_RE = re.compile(r"^func\s+main\s*\(\s*\)", re.M)


def _go_has_main(path: str) -> bool:
    try:
        with open(path, errors="replace") as f:
            return _GO_MAIN_RE.search(f.read(_DIAG_MAX_BYTES * 64)) is not None
    except OSError:
        return False


def _go_standalone_mains(path: str) -> bool:
    """A module-less directory of independent programs (hello.go and
    solver.go, each with its own main). Vetting the siblings together then
    reports a made-up `main redeclared in this block` on every write, though
    each file builds on its own with `go run file.go`."""
    if not _go_has_main(path) or _ancestor_has(path, "go.mod"):
        return False
    d = os.path.dirname(path) or "."
    try:
        names = os.listdir(d)
    except OSError:
        return False
    here = os.path.basename(path)
    return any(n.endswith(".go") and not n.endswith("_test.go") and n != here
               and _go_has_main(os.path.join(d, n)) for n in names)


def _diag_checker(path: str):
    """(lang, command, extra_env, scratch_dirs) for a source path, or None.

    Under eval (OPENBEAST_EVAL, set by run_eval for every agent) the
    commands mirror the eval validators' flags (docs/LANG_AWARENESS_PLAN.md
    §3.2 — measured on the rig), so a unit is checked the way it is graded.
    Outside eval those pins MADE UP errors for code the installed toolchain
    builds fine — -std=c11 hides POSIX's CLOCK_MONOTONIC/strdup, -std=c++17
    rejects std::span, bare rustc is a 2015-edition binary crate — so
    production uses the compiler's own defaults. A missing toolchain returns
    None: the feature silently no-ops rather than degrading the write."""
    ext = os.path.splitext(path)[1]
    under_eval = bool(os.environ.get("OPENBEAST_EVAL", "").strip())
    q = shlex.quote(path)
    qdir = shlex.quote(os.path.dirname(path) or ".")
    if ext == ".zig":
        if not shutil.which("zig"):
            return None
        scratch = tempfile.mkdtemp(prefix="diagzig")
        env = {"ZIG_GLOBAL_CACHE_DIR": scratch, "ZIG_LOCAL_CACHE_DIR": scratch}
        # build-exe -fno-emit-bin runs full Sema (ast-check is AstGen-only
        # and passes stale-std code CLEAN — measured; build-obj skips
        # unreferenced fns). Main-less files fall back to ast-check to avoid
        # a bogus missing-main error.
        try:
            with open(path, errors="replace") as f:
                # \b + pub fn main( — the bare substring false-positived on
                # `fn mainLoop`/comments, selecting build-exe on library code
                # and FABRICATING "no member named main" errors (2026-09-10
                # review; attenuated the diagnostics A/B treatment).
                has_main = re.search(r"\bpub\s+fn\s+main\s*\(",
                                     f.read(_DIAG_MAX_BYTES * 64)) is not None
        except OSError:
            has_main = True
        cmd = (f"zig build-exe -fno-emit-bin {q}" if has_main
               else f"zig ast-check {q}")
        return ("zig", cmd, env, [scratch])
    if ext == ".rs":
        if not shutil.which("rustc"):
            return None
        flags = ""
        if not under_eval:
            # A file in a cargo crate (lib.rs, a module, anything using a
            # dependency) cannot be judged by single-file rustc — E0601 /
            # E0432 on correct code — and `cargo check` would RUN build
            # scripts and proc macros. Say nothing rather than something false.
            if _ancestor_has(path, "Cargo.toml"):
                return None
            try:
                with open(path, errors="replace") as f:
                    has_main = re.search(r"\bfn\s+main\s*\(",
                                         f.read(_DIAG_MAX_BYTES * 64)) is not None
            except OSError:
                has_main = True
            flags = f"--edition 2021 --crate-type {'bin' if has_main else 'lib'} "
        scratch = tempfile.mkdtemp(prefix="diagrs")
        # NOT -o /dev/null (rustc can't create temp files there — measured
        # failing on CLEAN code). Under eval no --edition pin: mirrors the
        # validator.
        return ("rust", f"rustc {flags}--emit=metadata --out-dir {shlex.quote(scratch)} {q}",
                {}, [scratch])
    if ext == ".go":
        if not shutil.which("go"):
            return None
        # File mode works module-less; vet all siblings to avoid false
        # `undefined:` on multi-file packages. Env closes the toolchain-
        # download (GOTOOLCHAIN), network (GOPROXY) and cgo channels.
        env = {"GOTOOLCHAIN": "local", "GOPROXY": "off",
               "GOFLAGS": "-mod=readonly", "CGO_ENABLED": "0"}
        target = "./*.go"
        if _go_standalone_mains(path):
            # ...unless that would vet several standalone programs as one.
            target = "./" + shlex.quote(os.path.basename(path))
        return ("go", f"cd {qdir} && go vet {target}", env, [])
    if ext == ".c":
        if not shutil.which("gcc"):
            return None
        std = "-std=c11 " if under_eval else ""
        return ("c", f"gcc -fsyntax-only {std}-Wall -Wextra -I{qdir} {q}", {}, [])
    if ext in (".cpp", ".cc", ".cxx"):
        if not shutil.which("g++"):
            return None
        std = "-std=c++17 " if under_eval else ""
        return ("c++", f"g++ -fsyntax-only {std}-Wall -Wextra -I{qdir} {q}", {}, [])
    if ext == ".py":
        # -I (isolated) is a SECURITY requirement: bare python executes
        # model-writable .pth files from user site-packages at startup.
        # `-m py_compile FILE` WROTE __pycache__/*.pyc next to the source —
        # into the user's workspace / file shard, on every write (-I and
        # PYTHONDONTWRITEBYTECODE do not stop an explicit compile). The
        # bytecode now goes to a scratch dir; the error text is py_compile's
        # own, exactly as `-m py_compile` printed it.
        scratch = tempfile.mkdtemp(prefix="diagpy")
        cfile = shlex.quote(os.path.join(scratch, "x.pyc"))
        return ("python", f"{shlex.quote(sys.executable)} -I -c {shlex.quote(_PY_CHECK)} "
                f"{q} {cfile}", {}, [scratch])
    if ext == ".sh":
        if not shutil.which("shellcheck"):
            return None
        return ("shell", f"shellcheck -S warning {q}", {}, [])
    return None


_PY_CHECK = (
    "import sys, py_compile\n"
    "try:\n"
    "    py_compile.compile(sys.argv[1], cfile=sys.argv[2], doraise=True)\n"
    "except py_compile.PyCompileError as e:\n"
    "    sys.stderr.write(e.msg); sys.exit(1)\n"
    "except OSError as e:\n"
    "    sys.stderr.write(str(e)); sys.exit(1)\n")


def diagnostics_enabled() -> bool:
    """Read per-call so a server toggle needs no restart (mirrors the
    OPENBEAST_BASH_WRAPPER pattern). BEAST_ASSIST is the user-facing
    name (locked 2026-09-09); OPENBEAST_DIAGNOSTICS remains the
    internal/mechanism spelling — either enables the feature."""
    return (os.environ.get("OPENBEAST_DIAGNOSTICS", "").strip() == "1"
            or os.environ.get("BEAST_ASSIST", "").strip() == "1")


# ---------------------------------------------------------------------------
# beast-lang escalation (docs/BEAST_LANG_PLAN.md §7 P4, "Tier 1.5") —
# experiment-gated, and it rides INSIDE the diagnostics block above.
# Default OFF; BEAST_ESCALATE=1 (user-facing) / OPENBEAST_ESCALATE=1 opts in,
# and only does anything while push-diagnostics are on, because the checker's
# verdict IS the evidence: when the compiler reports an error whose shape
# matches a migration the installed toolchain has CONFIRMED (agents/lang/
# escalate.py — a generated index, never a hand-written table), the one-line
# fix is attached to the same tool result. Pushed at the exact moment the
# model is provably wrong; never model-initiated (local models do not call
# optional tools — plan §2.1).
#
# With the flag off this file's output is byte-identical to what it was before
# the feature existed; `_diag_format(..., escalation="")` is the old function.
# The lookup goes through the package's no-raise facade, which is ALSO silent
# under OPENBEAST_EVAL unless the run says it is measuring beast-lang
# (evals/run_eval.py --escalate sets OPENBEAST_LANG_IN_EVAL=1 and stamps its
# own cache era) — two locks, because a hint that appears in a measured unit
# without moving its cache key corrupts the row silently.
# ---------------------------------------------------------------------------

_ESC_MAX_BYTES = 600             # its share of the 2 KB block, budgeted first
# The diagnostics layer's language names -> beast-lang's. NOT python: its
# checker is py_compile, which only ever reports a SyntaxError, and the index
# records python's SyntaxError shape as `generic` (decoys produce it too) —
# every python signature that can select a card is ModuleNotFoundError /
# AttributeError / ImportError wording, which a parse never prints. The entry
# could never attach a card; python's cards reach a model through the
# beast-lang pull surface and the packs instead.
_ESC_LANG = {"zig": "zig", "c": "c", "c++": "cpp", "rust": "rust", "go": "go"}


def escalation_enabled() -> bool:
    """Read per-call, like diagnostics_enabled()."""
    return (os.environ.get("OPENBEAST_ESCALATE", "").strip() == "1"
            or os.environ.get("BEAST_ESCALATE", "").strip() == "1")


def _escalation_for(lang: str, rc: int, out: str | None) -> str:
    """The beast-lang card block for a FAILED check, or "". Never raises, and
    says nothing for a clean check: a card is evidence-triggered by design."""
    if not escalation_enabled() or rc == 0 or not (out or "").strip():
        return ""
    name = _ESC_LANG.get(lang)
    if not name:
        return ""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import lang as _beast_lang               # noqa: PLC0415 — lazy, optional
        text = _beast_lang.safe_escalation(name, out) or ""
    except Exception:                            # noqa: BLE001
        return ""
    text = text.strip()
    if len(text) > _ESC_MAX_BYTES:
        # Whole lines only: half a fix is a different fix.
        text = text[:_ESC_MAX_BYTES].rsplit("\n", 1)[0]
    return text


def _diag_log_timing(lang: str, ms: float, status: str, rc: int | None = None,
                     errors: int | None = None, hint_fired: bool = False,
                     card_fired: bool = False) -> None:
    """Append one JSONL timing row when OPENBEAST_DIAG_TIMING_LOG is set.
    The per-write latency clause of the beast-assist ship rule was
    unmeasurable in the first A/B rounds — this closes that gap. Must
    never raise: timing is telemetry, not behavior.

    Exposure telemetry (v5 brief §6.4): the row also names the measured
    unit (OPENBEAST_EVAL_UNIT / _ARM, set per child by run_eval), the
    checker's return code and error count, and whether a curated fix hint
    or an escalation card was attached — so a null A/B result can be told
    apart from a mechanism that never fired."""
    log = os.environ.get("OPENBEAST_DIAG_TIMING_LOG", "").strip()
    if not log:
        return
    row = {"ts": time.time(), "lang": lang, "ms": round(ms, 1), "status": status}
    unit = os.environ.get("OPENBEAST_EVAL_UNIT", "").strip()
    if unit:
        row["unit"] = unit
        arm = os.environ.get("OPENBEAST_EVAL_ARM", "").strip()
        if arm:
            row["arm"] = arm
    if rc is not None:
        row.update({"rc": rc, "errors": errors or 0,
                    "hint_fired": bool(hint_fired), "card_fired": bool(card_fired)})
    try:
        with open(log, "a") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


def _diag_lang_allowed(lang: str) -> bool:
    """OPENBEAST_DIAG_LANGS (comma list of checker names: zig, rust, go, c,
    c++, python, shell): diagnostics run only for those languages. Unset =
    every language (the pre-v5 behavior). run_eval sets it per unit so a
    diag arm's checker matches the cache key's assist scope exactly."""
    raw = os.environ.get("OPENBEAST_DIAG_LANGS", "").strip()
    if not raw:
        return True
    allowed = {x.strip().lower() for x in raw.split(",") if x.strip()}
    return "all" in allowed or lang.lower() in allowed


# ---------------------------------------------------------------------------
# diag2 (2026-09-11) — diagnostics-quality bundle. One cache era
# (run_eval.diagnostics_flag → `diag2-<fp>`), four fixes shipped together:
#   1. zig reference-trace strip (_zig_compact) — the `referenced by:` block
#      and std/start.zig shim frames were 56% of the payload; `note:` lines
#      that carry declared-here / parameter / signature info are KEPT.
#   2. "did you mean" for zig unknown-member errors (_zig_extras), sourced
#      from the INSTALLED stdlib only, hybrid prefix+difflib matcher.
#   3. curated fix-hint table for the ArrayList-arity / std.Io idioms
#      (_ZIG_FIX_HINTS), every row compile-verified on zig 0.16.
#   4. anchored error count in the footer (_diag_count_errors).
# All parsing is pure (no zig needed) — see tests/test_diagnostics.py.
# The total appended block stays inside _DIAG_MAX_LINES/_DIAG_MAX_BYTES:
# extras (hints) are budgeted FIRST so the remedy is never the part that
# truncation eats (the banked NTT failure of the 2026-09-10 A/B).
# ---------------------------------------------------------------------------

_DIAG_EXTRA_BYTES = 800          # hints share the 2 KB block, never exceed it
_DIAG_MAX_HINTS = 2              # fix-hint rows per block (table order)
_DIAG_MAX_SUGGEST = 3            # unknown-member errors that get suggestions
_DIAG_LOC_RE = re.compile(r"^(\S+?):(\d+):(\d+):\s+(error|note|warning):\s?(.*)$")
_DIAG_CARET_RE = re.compile(r"^\s*[~^]+\s*$")
# Frames from these std files are compiler plumbing, never the user's bug.
_ZIG_SHIM_PATHS = ("/std/start.zig", "/compiler_rt/", "/std/std.zig")

# Per-language anchored error-line shapes. The naive `"error" in line`
# over-counted (rustc's "aborting due to N previous errors", zig's
# "N reference(s) hidden" — no; but `error` inside source snippets/notes —
# yes). zig/gcc emit `file:line:col: error:`; the others have their own
# anchored forms because they never print that shape at all (an anchored
# zig regex alone would have relabelled every rustc/python failure
# "warnings").
_DIAG_ERROR_RES = {
    "zig": re.compile(r"^\S+:\d+:\d+:\s+error:", re.M),
    "c": re.compile(r"^\S+:\d+:\d+:\s+(?:fatal )?error:", re.M),
    "c++": re.compile(r"^\S+:\d+:\d+:\s+(?:fatal )?error:", re.M),
    "rust": re.compile(r"^error(?:\[E\d+\])?:(?! aborting due to)", re.M),
    # `go vet` prefixes its findings with "vet: " (18 rc=1 rows counted 0
    # errors in the 2026-11-16 L2 run, G17).
    "go": re.compile(r"^(?:vet: )?\S+:\d+:\d+: ", re.M),
    "python": re.compile(r"^\w*Error:", re.M),
    "shell": re.compile(r"\(error\):", re.M),
}

# CURATED — verified 2026-09-11 on zig 0.16.0 (this box): for every row the
# OLD form fails and the HINTED form compiles under
# `zig build-exe -fno-emit-bin`. Fixtures: tests/fixtures/zig/stale_*.zig
# (old, must fail) and tests/fixtures/zig/fixed_*.zig (hinted, must pass);
# tests/test_diagnostics.py::test_zig_hint_table_verified runs them when
# zig is installed. Re-verify + re-date on any zig upgrade. ≤5 rows —
# this is a rename map, not documentation (roadmap R3).
_ZIG_FIX_HINTS: tuple[tuple[str, str], ...] = (
    # 1. ArrayList managed → unmanaged (fixed_arraylist_unmanaged.zig)
    (r"'array_list\.[^']*' has no member named 'init'",
     "std.ArrayList is unmanaged in zig 0.16: `var list: std.ArrayList(T) = .empty; "
     "defer list.deinit(allocator); try list.append(allocator, item);` "
     "(there is no .init(allocator) / .deinit())"),
    # 2. ArrayList method arity (fixed_arraylist_unmanaged.zig)
    (r"expected \d+ argument\(s\), found \d+\n(?:[^\n]*\n){0,2}[^\n]*/std/array_list\.zig:\d+:\d+: note: function declared here",
     "zig 0.16 ArrayList methods take the allocator first: `append(allocator, item)`, "
     "`appendSlice(allocator, items)`, `deinit(allocator)`, `toOwnedSlice(allocator)`"),
    # 3. std.io / std.fs.File are gone (fixed_io_writer_init.zig)
    (r"struct 'std' has no member named 'io'|getStdOut|getStdErr|struct 'fs' has no member named 'File'",
     "zig 0.16 has no std.io / std.fs.File: declare `pub fn main(init: std.process.Init) !void`, then "
     "`var buf: [1024]u8 = undefined; var w = std.Io.File.stdout().writer(init.io, &buf); "
     "const out = &w.interface; try out.print(\"..\", .{..}); try out.flush();`"),
    # 4. File.writer/reader arity (fixed_io_writer_init.zig, fixed_io_threaded.zig)
    (r"expected \d+ argument\(s\), found \d+\n(?:[^\n]*\n){0,2}[^\n]*/std/Io/File\.zig:\d+:\d+: note: function declared here",
     "zig 0.16 File.writer/File.reader take (io, buffer): `.writer(init.io, &buf)` and use "
     "`&w.interface`; without an Init param: `var t: std.Io.Threaded = .init_single_threaded; "
     "const io = t.io();`"),
    # 5. stdin line reading (fixed_io_reader_init.zig)
    (r"getStdIn|readUntilDelimiter|streamUntilDelimiter|named '\w+' in 'Io\.Reader'",
     "zig 0.16 stdin lines: `var r = std.Io.File.stdin().reader(init.io, &rbuf); const in = &r.interface; "
     "while (in.takeDelimiterExclusive('\\n')) |line| { .. } else |err| switch (err) "
     "{ error.EndOfStream => {}, else => return err }`"),
)

_ZIG_MEMBER_RES = (
    # root source file struct 'mem' has no member named 'trimRight'
    # struct 'array_list.Aligned(i32,null)' has no member named 'init'
    re.compile(r"(?:root source file )?(?:struct|enum|union|opaque|type) '(?P<t>[^']+)' "
               r"has no member named '(?P<m>\w+)'"),
    # no field or member function named 'writeAllz' in 'Io.Writer'
    re.compile(r"no (?:field or member function|member function|member|field) named "
               r"'(?P<m>\w+)' in '(?P<t>[^']+)'"),
)
_ZIG_DECL_PUB_RE = re.compile(
    r"^\s*pub\s+(?:(?:inline|extern|export|threadlocal)\s+)*(?:fn|const|var)\s+(\w+)", re.M)
_ZIG_DECL_ANY_RE = re.compile(
    r"^\s*(?:pub\s+)?(?:(?:inline|extern|export|threadlocal)\s+)*(?:fn|const|var)\s+(\w+)", re.M)
_ZIG_READ_CAP = 4 * 1024 * 1024


def _diag_count_errors(lang: str, text: str) -> int:
    """Anchored error count for the footer (diag2 item 4)."""
    rx = _DIAG_ERROR_RES.get(lang)
    return len(rx.findall(text)) if rx and text else 0


def _zig_compact(out: str) -> str:
    """diag2 item 1 — drop zig reference-trace noise, keep signal.

    Dropped: `referenced by:` blocks (their indented frames + the
    "N reference(s) hidden" line); `note:` frames located in std shim
    files (start.zig, compiler_rt, std.zig snippet); the source+caret
    companion lines of a module-level `:1:1: note: struct declared here`
    (that snippet is just the module's first line). Kept verbatim: every
    error line with its snippet+caret, and every other note — "function
    declared here" + its signature line is the single most useful thing
    zig prints for the stale-API class."""
    lines = out.splitlines()
    res: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.strip() == "referenced by:":
            i += 1
            while i < len(lines) and lines[i][:1] in (" ", "\t"):
                i += 1
            continue
        m = _DIAG_LOC_RE.match(ln)
        if not m:
            res.append(ln)
            i += 1
            continue
        path, row, col, kind, _msg = m.groups()
        # companions = source snippet + caret (exactly when the 2nd is a caret)
        comp: list[str] = []
        j = i + 1
        while (j < len(lines) and len(comp) < 2
               and not _DIAG_LOC_RE.match(lines[j])
               and lines[j].strip() != "referenced by:"):
            comp.append(lines[j])
            j += 1
        if not (len(comp) == 2 and _DIAG_CARET_RE.match(comp[1])):
            comp = []
        shim = kind == "note" and any(s in path for s in _ZIG_SHIM_PATHS)
        module_decl = kind == "note" and row == "1" and col == "1"
        if shim and "declared here" not in _msg:
            pass  # plumbing frame: drop line + companions
        elif shim or module_decl:
            res.append(ln)  # keep the note, drop the useless snippet
        else:
            res.append(ln)
            res.extend(comp)
        i += 1 + len(comp)
    while res and not res[-1].strip():
        res.pop()
    return "\n".join(res)


@functools.lru_cache(maxsize=1)
def _zig_std_dir() -> str | None:
    """`zig env` std_dir, resolved once per process (scrubbed env, bounded)."""
    zig = shutil.which("zig")
    if not zig:
        return None
    try:
        out = subprocess.run([zig, "env"], capture_output=True, text=True,
                             timeout=10, env=_scrubbed_env()).stdout
    except Exception:
        return None
    m = re.search(r'std_dir"?\s*[=:]\s*"([^"]+)"', out)
    if m and os.path.isdir(m.group(1)):
        return m.group(1)
    m = re.search(r'lib_dir"?\s*[=:]\s*"([^"]+)"', out)
    if m and os.path.isdir(os.path.join(m.group(1), "std")):
        return os.path.join(m.group(1), "std")
    return None


@functools.lru_cache(maxsize=64)
def _zig_decl_names(file_path: str, region: str | None, pub_only: bool,
                    _mtime: float) -> tuple[str, ...]:
    """Declared names in a zig file (or inside one container decl).

    `region` narrows to the body of `pub fn NAME(` / `const NAME = struct`
    — the block from that line to the first `}` at the same indent — so
    `array_list.Aligned(...)` suggests initCapacity, not the whole module.
    Falls back to the whole file when the region isn't found or is empty.
    Cached per (path, mtime); reads are capped at _ZIG_READ_CAP."""
    try:
        with open(file_path, errors="replace") as f:
            src = f.read(_ZIG_READ_CAP)
    except OSError:
        return ()
    rx = _ZIG_DECL_PUB_RE if pub_only else _ZIG_DECL_ANY_RE
    if region:
        start = re.search(
            r"^([ \t]*)(?:pub\s+)?(?:fn\s+%s\s*\(|const\s+%s\s*=)" % (re.escape(region), re.escape(region)),
            src, re.M)
        if start:
            indent = start.group(1)
            end = re.compile(r"^%s\}" % re.escape(indent), re.M).search(src, start.end())
            body = src[start.end():end.start() if end else len(src)]
            names = tuple(dict.fromkeys(rx.findall(body)))
            if names:
                return names
    return tuple(dict.fromkeys(rx.findall(src)))


def _zig_resolve_type(type_str: str, std_dir: str | None,
                      checked_path: str) -> tuple[str, str, str | None, bool] | None:
    """Map a zig type spelling from an error message to
    (display_name, file, region, pub_only) — the file to mine for
    candidates. Stdlib types resolve under std_dir only (INSTALLED std,
    never the internet); the checked file itself when the type's root
    segment is that file's module name."""
    base = type_str.split("(", 1)[0].strip()
    segs = [s for s in base.split(".") if s]
    if not segs:
        return None
    stem = os.path.splitext(os.path.basename(checked_path))[0]
    if checked_path and segs[0] == stem:
        return (".".join(segs), checked_path, segs[1] if len(segs) > 1 else None, False)
    if not std_dir:
        return None
    if segs == ["std"]:
        return ("std", os.path.join(std_dir, "std.zig"), None, True)
    # longest file path first: Io.File → std/Io/File.zig; array_list.Aligned
    # → std/array_list.zig + region Aligned.
    for k in range(len(segs), 0, -1):
        cand = os.path.join(std_dir, *segs[:k]) + ".zig"
        if os.path.isfile(cand):
            region = segs[k] if k < len(segs) else None
            return ("std." + ".".join(segs), cand, region, True)
    return None


def _did_you_mean(name: str, candidates, n: int = _DIAG_MAX_SUGGEST) -> list[str]:
    """diag2 item 2 — hybrid matcher. Tiers: exact (case-insensitive) >
    camelCase-stem prefix > substring > shared camel/snake token > difflib
    close match. difflib alone misses trimRight→trimEnd (ratio 0.62 but
    outranked by noise); the stem tier is what makes that case work."""
    low = name.lower()
    stem_m = re.match(r"[a-z]+|[A-Z][a-z]+|[A-Z]+", name)
    stem = stem_m.group(0).lower() if stem_m else low
    toks = {t.lower() for t in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", name) if len(t) >= 3}
    scored: dict[str, float] = {}
    for c in set(candidates):
        if c == name:
            continue
        cl = c.lower()
        r = difflib.SequenceMatcher(None, low, cl).ratio()
        if cl == low:
            score = 4.0
        elif len(stem) >= 3 and cl.startswith(stem):
            score = 3.0 + r
        elif len(low) >= 4 and len(cl) >= 4 and (low in cl or cl in low):
            score = 2.0 + r
        else:
            ctoks = {t.lower() for t in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", c) if len(t) >= 3}
            shared = toks & ctoks
            if shared:
                score = 1.0 + len(shared) / len(toks | ctoks) + 0.5 * r
            elif r >= 0.6:
                score = r
            else:
                continue
        scored[c] = score
    if not scored:
        return []
    best = max(scored.values())
    # Precision gate: a wrong suggestion sends the model chasing. Emit only
    # on a strong tier (exact/prefix/substring) or a confident typo
    # (difflib ≥ 0.75, e.g. incremnt→increment). Token-overlap and weak
    # difflib hits only ever FILL positions behind a strong lead.
    if best < 2.0 and not (0.75 <= best < 1.0):
        return []
    return sorted(scored, key=lambda c: (-scored[c], len(c), c))[:n]


def _zig_extras(body: str, checked_path: str = "",
                std_dir: str | None = None) -> list[str]:
    """diag2 items 2+3 — suggestion lines + curated fix hints for a
    (compacted) zig diagnostic text. Pure given std_dir; resolves the
    installed std lazily when not supplied."""
    extras: list[str] = []
    seen: set[tuple[str, str]] = set()
    for ln in body.splitlines():
        if len(seen) >= _DIAG_MAX_SUGGEST:
            break
        m = _DIAG_LOC_RE.match(ln)
        if not m or m.group(4) != "error":
            continue
        for rx in _ZIG_MEMBER_RES:
            mm = rx.search(m.group(5))
            if not mm:
                continue
            key = (mm.group("t"), mm.group("m"))
            if key in seen:
                break
            seen.add(key)
            if std_dir is None:
                std_dir = _zig_std_dir()
            res = _zig_resolve_type(key[0], std_dir, checked_path)
            if not res:
                break
            display, fpath, region, pub_only = res
            try:
                mtime = os.stat(fpath).st_mtime
            except OSError:
                break
            cands = _did_you_mean(key[1], _zig_decl_names(fpath, region, pub_only, mtime))
            if cands:
                extras.append(f"hint: '{key[1]}' is not in {display} — did you mean "
                              f"{', '.join(cands)}?")
            break
    n_hints = 0
    for pat, text in _ZIG_FIX_HINTS:
        if n_hints >= _DIAG_MAX_HINTS:
            break
        if re.search(pat, body):
            extras.append("fix: " + text)
            n_hints += 1
    return extras


def diag_edit_hint_enabled() -> bool:
    """G13 switch, OPENBEAST_DIAG_EDIT_HINT=1 (read per call; off by default).
    Evidence (2026-11-16 L2 audit): a failing push-diagnostic on a write
    result was followed by a full rewrite in 9/29 cases vs 2/31 after a failed
    build without one, and the rewrite re-rolled correctness (167_b and 163_d
    regressed). When on, a failing block ends with one line pointing the
    model at edit_file and the first error's line."""
    return os.environ.get("OPENBEAST_DIAG_EDIT_HINT", "").strip() == "1"


# No `^`: used with .match(out, pos), which anchors at pos already (a `^`
# would only match at the real start of the string).
_DIAG_LINE_AT_RE = re.compile(r"(?:vet: )?\S+?:(\d+):\d+")
_RUST_ARROW_RE = re.compile(r"^\s*--> \S+?:(\d+):\d+", re.M)
_SHELL_IN_RE = re.compile(r"^In .+ line (\d+):\s*$", re.M)
_PY_LINE_RE = re.compile(r"\bline (\d+)")


def _diag_first_error_line(lang: str, out: str | None) -> int | None:
    """The source line of the FIRST error in a checker's raw output, or None.
    Pure. zig/c/c++/go print `file:line:col: error:` (go vet with a `vet: `
    prefix); rustc puts it on the ` --> file:line:col` line under the error;
    py_compile says `line N`; shellcheck heads each finding `In f line N:`."""
    out = out or ""
    try:
        if lang == "shell":
            m = _SHELL_IN_RE.search(out)
            return int(m.group(1)) if m else None
        if lang == "python":
            m = _PY_LINE_RE.search(out)
            return int(m.group(1)) if m else None
        rx = _DIAG_ERROR_RES.get(lang)
        m = rx.search(out) if rx else None
        if lang == "rust":
            a = _RUST_ARROW_RE.search(out, m.start() if m else 0)
            return int(a.group(1)) if a else None
        if m:
            at = _DIAG_LINE_AT_RE.match(out, m.start())
            if at:
                return int(at.group(1))
        return None
    except (ValueError, AttributeError):
        return None


def _diag_edit_hint_line(lang: str, out: str | None) -> str:
    n = _diag_first_error_line(lang, out)
    where = f" at line {n}" if n else ""
    return f"Fix the first error with edit_file{where}; don't rewrite the file"


def _diag_format(lang: str, rc: int, out: str | None, path: str = "",
                 escalation: str = "", edit_hint: bool = False) -> str:
    """Render one checker verdict — pure, testable without any toolchain.
    Extras (did-you-mean + fix hints, zig only) are budgeted before the
    body so truncation can never eat the remedy; the whole block stays
    within _DIAG_MAX_LINES / _DIAG_MAX_BYTES.

    `escalation` is the beast-lang card block (already looked up and capped
    by the caller, so this stays pure). Empty — always, unless the opt-in
    flag is set — leaves the output byte-identical to the pre-feature one."""
    out = (out or "").strip()
    if rc == 0 and not out:
        return f"\ndiagnostics: OK ({lang})"
    body = out
    extras: list[str] = []
    if lang == "zig":
        body = _zig_compact(out)
        extras = _zig_extras(body, path)
    extra_txt = "\n".join(extras)[:_DIAG_EXTRA_BYTES]
    esc_lines = len(escalation.splitlines()) if escalation else 0
    budget_lines = max(_DIAG_MAX_LINES - len(extras) - esc_lines, 5)
    budget_bytes = max(_DIAG_MAX_BYTES - len(extra_txt) - len(escalation), 512)
    block = "\n".join(body.splitlines()[:budget_lines])[:budget_bytes]
    n = _diag_count_errors(lang, out)
    shown = _diag_count_errors(lang, block)
    if n:
        label = f"{n} error{'s' if n != 1 else ''}"
        if shown < n:
            label += f" ({shown} shown)"
    elif rc == 0:
        label = "warnings"
    else:
        label = f"errors (rc={rc})"
    if extra_txt:
        block += "\n" + extra_txt
    if escalation:
        block += "\n" + escalation
    tail = ("\n" + _diag_edit_hint_line(lang, out)) if edit_hint and (n or rc != 0) else ""
    return f"\n── diagnostics ({lang}) ──\n{block}\n── {label} ──{tail}"


class _DiagBusy(Exception):
    """No checker slot within 5 s."""


def _diag_raw(path: str, meta: dict) -> tuple[str, int, str] | None:
    """Run the checker for `path`: (lang, rc, raw output), or None when no
    checker applies or its language is out of scope. Raises on a timeout
    (subprocess.TimeoutExpired), a busy pool (_DiagBusy) or a broken
    checker; meta["lang"] is set as soon as the language is known."""
    checker = _diag_checker(path)
    if checker is None:
        return None
    try:
        lang, cmd, extra_env, _scratches = checker
        meta["lang"] = lang
        if not _diag_lang_allowed(lang):
            return None
        # Review 1118: under eval the checker runs in bash()'s kernel
        # read-deny, so `#include "/.../evals/refs/..."` cannot quote a
        # sealed file back in its diagnostics.
        seal_prefix = _eval_read_deny_prefix()
        if seal_prefix:
            cmd = " ".join(shlex.quote(a) for a in seal_prefix) + \
                f" /bin/sh -c {shlex.quote(cmd)}"
        wrapper = os.environ.get("OPENBEAST_BASH_WRAPPER", "").strip()
        if wrapper:
            cmd = f"{wrapper} /bin/sh -c {shlex.quote(cmd)}"
        env = _scrubbed_env()
        env.update(extra_env)
        if not _DIAG_SLOTS.acquire(timeout=5):
            raise _DiagBusy()
        try:
            # cwd = the file's directory: under a BASH_WRAPPER (Sandlock's
            # `-w "$PWD"`) the checker is granted where the file lives, as
            # bash() grants its workdir — not the tool server's launch dir.
            rc, out = run_reaped(cmd, _DIAG_TIMEOUT, as_limit=_DIAG_AS_LIMIT,
                                 env=env, cwd=os.path.dirname(path) or None)
        finally:
            _DIAG_SLOTS.release()
        return lang, rc, out or ""
    finally:
        for d in checker[3]:
            shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------
# G15 — edit_file reports only NEW lint findings (a fix; default on).
# shellcheck re-reported a script's pre-existing warnings after every edit, so
# a one-line fix came back carrying findings the model had not caused and
# (on 179, 2026-11-16 L2 audit) spent a turn on them. For edit_file the
# findings are diffed against the file as it was before the edit, keyed on
# (source line text, SC code, message) so they survive line shifts.
#
# Lint only. A compiler error that persists across an edit is not noise — the
# file still does not build — so compiled languages are never filtered.
# The pre-edit verdict is memoized per path by content hash from the last
# check (the model's previous write/edit already ran it), so an edit costs a
# second checker run only when the file changed outside the tools.
# ---------------------------------------------------------------------------
_DIAG_DIFF_LANGS = frozenset({"shell"})
_DIAG_DIFF_EXTS = frozenset({".sh"})       # the shell checker's own trigger
_DIAG_SEEN: dict[str, tuple[str, str]] = {}   # realpath -> (sha, raw output)
_DIAG_SEEN_MAX = 256
_SC_FINDING_RE = re.compile(r"\^-*\^?\s+(SC\d+)\s+\((\w+)\):\s?(.*)$")
_SC_MORE_RE = re.compile(r"^\s*https?://\S*/(SC\d+)\b")


def _text_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _diag_memo(path: str, lang: str, out: str) -> None:
    if lang not in _DIAG_DIFF_LANGS:
        return
    try:
        with open(path, "r", newline="") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return
    key = os.path.realpath(path)
    _DIAG_SEEN.pop(key, None)
    _DIAG_SEEN[key] = (_text_sha(text), out)
    while len(_DIAG_SEEN) > _DIAG_SEEN_MAX:
        _DIAG_SEEN.pop(next(iter(_DIAG_SEEN)))


def _diag_baseline(path: str, before: str) -> str | None:
    """The checker's raw output for `path` as it was BEFORE an edit (text
    `before`), for languages whose findings are diffable; None when
    diagnostics are off, the language is not diffable, or it cannot be
    determined (then nothing is filtered). Must run before the write."""
    if not diagnostics_enabled():
        return None
    if os.path.splitext(path)[1].lower() not in _DIAG_DIFF_EXTS:
        return None
    hit = _DIAG_SEEN.get(os.path.realpath(path))
    if hit and hit[0] == _text_sha(before):
        return hit[1]
    try:
        raw = _diag_raw(path, {})
    except Exception:                              # noqa: BLE001
        return None
    if raw is None or raw[0] not in _DIAG_DIFF_LANGS:
        return None
    return raw[2]


def _shellcheck_blocks(out: str) -> tuple[list[tuple[list[str], list[tuple]]], list[str]]:
    """Split shellcheck's tty output into ([(block lines, finding keys)],
    trailer lines). A block starts at `In <file> line N:`; its source line is
    the next line; each caret line is one finding (code, level, message)."""
    blocks: list[tuple[list[str], list[tuple]]] = []
    trailer: list[str] = []
    cur: list[str] | None = None
    in_trailer = False
    for ln in out.splitlines():
        if _SHELL_IN_RE.match(ln):
            in_trailer = False
            cur = [ln]
            blocks.append((cur, []))
            continue
        if ln.startswith("For more information:"):
            in_trailer, cur = True, None
            trailer.append(ln)
            continue
        if in_trailer:
            trailer.append(ln)
        elif cur is not None:
            cur.append(ln)
    out_blocks = []
    for lines, _ in blocks:
        src = lines[1].strip() if len(lines) > 1 else ""
        keys = [(src,) + m.groups() for m in (_SC_FINDING_RE.search(x) for x in lines[2:]) if m]
        out_blocks.append((lines, keys))
    return out_blocks, trailer


def _shellcheck_new(before: str, after: str) -> tuple[str, int]:
    """(output keeping only blocks with a finding absent before, number of
    pre-existing findings dropped). Duplicates are counted, not collapsed."""
    from collections import Counter
    old = Counter(k for _l, keys in _shellcheck_blocks(before)[0] for k in keys)
    blocks, trailer = _shellcheck_blocks(after)
    kept: list[str] = []
    codes: set[str] = set()
    dropped = 0
    for lines, keys in blocks:
        new = []
        for k in keys:
            if old[k] > 0:
                old[k] -= 1
                dropped += 1
            else:
                new.append(k)
        if new or not keys:
            kept.extend(lines)
            codes.update(k[1] for k in keys)
    if kept and trailer:
        more = [t for t in trailer[1:]
                if (m := _SC_MORE_RE.match(t)) and m.group(1) in codes]
        if more:
            kept += [trailer[0]] + more
    return "\n".join(kept).strip("\n"), dropped


def _run_diagnostics(path: str, baseline: str | None = None) -> str:
    """Checker verdict for `path`, formatted for appending to a tool result.
    Returns "" when diagnostics are off, no checker applies, or the checker
    itself breaks — a broken checker must never fail a write.

    baseline: edit_file's pre-edit checker output (G15); for a lint language
    only findings new relative to it are shown."""
    if not diagnostics_enabled():
        return ""
    t0 = time.monotonic()
    meta: dict = {"lang": "?"}
    try:
        raw = _diag_raw(path, meta)
        if raw is None:
            return ""
        lang, rc, out = raw
        _diag_memo(path, lang, out)
        if baseline is not None and lang in _DIAG_DIFF_LANGS and rc != 0 and baseline.strip():
            out, dropped = _shellcheck_new(baseline, out)
            if not out.strip():
                _diag_log_timing(lang, (time.monotonic() - t0) * 1000, "ok", rc=rc,
                                 errors=0)
                return (f"\ndiagnostics: no new findings ({lang}; {dropped} "
                        f"pre-existing not repeated)")
        escalation = _escalation_for(lang, rc, out)
        rendered = _diag_format(lang, rc, out, path, escalation=escalation,
                                edit_hint=diag_edit_hint_enabled())
        hint = lang == "zig" and rc != 0 and bool(_zig_extras(_zig_compact((out or "").strip()), path))
        _diag_log_timing(lang, (time.monotonic() - t0) * 1000, "ok", rc=rc,
                         errors=_diag_count_errors(lang, out or ""),
                         hint_fired=hint, card_fired=bool(escalation))
        return rendered
    except _DiagBusy:
        _diag_log_timing(meta["lang"], (time.monotonic() - t0) * 1000, "busy")
        return "\ndiagnostics: unavailable (busy)"
    except subprocess.TimeoutExpired:
        _diag_log_timing(meta["lang"], (time.monotonic() - t0) * 1000, "timeout")
        return "\ndiagnostics: unavailable (timeout)"
    except Exception as e:
        _diag_log_timing(meta["lang"], (time.monotonic() - t0) * 1000, type(e).__name__)
        return f"\ndiagnostics: unavailable ({type(e).__name__})"


def _atomic_write_text(path: str, content: str) -> None:
    """Replace `path`'s content without ever leaving it truncated.

    open(path, "w") truncates BEFORE writing, so ENOSPC/EDQUOT/EFBIG part
    way through destroyed the user's original file (the only other copy
    was in this process's memory). An existing file is instead written to a
    sibling temp file, fsynced, and os.replace()d over it; on any failure
    the temp is removed and the original is untouched. Mode (and, where
    permitted, owner) are carried over. `path` must already be realpath'd
    and guarded — the replace targets exactly that inode's name.

    In-place fallbacks: a new file (nothing to lose), a non-regular file
    (FIFO/device: replacing it would change what it is), a hard-linked file
    (replace would silently split the link), a file owned by another user
    (replace would silently make us its owner), a file whose group we can't
    carry over, or a directory we can't create the temp in.

    Permission semantics match open(path, "w"): rename only needs write on
    the DIRECTORY, so a read-only (0444) file is refused up front with
    EACCES rather than silently replaced."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        st = None
    if st is not None and not os.access(path, os.W_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)
    if (st is None or not stat.S_ISREG(st.st_mode) or st.st_nlink > 1
            or st.st_uid != os.getuid()):
        with open(path, "w") as f:
            f.write(content)
        return
    d = os.path.dirname(path) or "."
    try:
        fd, tmp = tempfile.mkstemp(dir=d, prefix=f".{os.path.basename(path)}.",
                                   suffix=".tmp")
    except PermissionError:
        with open(path, "w") as f:
            f.write(content)
        return
    if st.st_gid != os.fstat(fd).st_gid:
        try:
            os.fchown(fd, -1, st.st_gid)
        except OSError:
            # Can't keep the file's group: don't change it silently.
            os.close(fd)
            os.unlink(tmp)
            with open(path, "w") as f:
                f.write(content)
            return
    try:
        with os.fdopen(fd, "w") as f:
            os.fchmod(fd, stat.S_IMODE(st.st_mode))
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_file(path: str, content: str) -> str:
    """Write content to a file, creating directories if needed."""
    try:
        # Resolve first (anchors relative paths to the private workspace), then
        # guard and write the SAME path — a symlink swapped in after the check
        # can't redirect the write.
        path = _resolve(path)
        blocked = _guard_write_path(path)
        if blocked:
            return blocked
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        _atomic_write_text(path, content)
        _manifest_log("write", path, len(content))
        _verify_note_write(path)
        return (f"Wrote {len(content)} bytes to {path}"
                + _path_guard_note(path) + _run_diagnostics(path))
    except Exception as e:
        return f"Error: {e}"


#: list_files walk budget: most glob matches examined, and wall seconds. The
#: whole-tree glob + sort ran in-process with no bound (directory='~' or '/'
#: walked the filesystem, holding a tool-server thread and the GIL), all to
#: print 200 lines. Under the budget the output is exactly as before.
_LIST_SCAN_MAX = 20_000
_LIST_SCAN_SECONDS = 5.0


def list_files(directory: str = ".", pattern: str = "**/*") -> str:
    """List files matching a glob pattern."""
    try:
        directory = _resolve(directory)
        sealed = _seal_refusal(directory)
        if sealed:
            return sealed
        files = []
        scanned = 0
        stopped = False
        t_end = time.monotonic() + _LIST_SCAN_SECONDS
        for m in glob.iglob(os.path.join(directory, pattern), recursive=True):
            scanned += 1
            if os.path.isfile(m):
                files.append(m)
            if scanned >= _LIST_SCAN_MAX or time.monotonic() >= t_end:
                stopped = True
                break
        files.sort()
        if _eval_mode():
            files = [m for m in files if not _is_sealed(os.path.realpath(m))]
        if not files:
            if stopped:
                return (f"No files among the first {scanned} matches of "
                        f"'{pattern}' in {directory} (stopped early — narrow "
                        f"the directory or pattern)")
            return f"No files matching '{pattern}' in {directory}"
        result = "\n".join(files[:200])
        if stopped:
            result += (f"\n... stopped after scanning {scanned} matches "
                       f"({len(files)} files so far, not a sorted prefix of "
                       f"the whole tree) — narrow the directory or pattern")
        elif len(files) > 200:
            result += f"\n... and {len(files) - 200} more"
        return result
    except Exception as e:
        return f"Error: {e}"


def grep(pattern: str, path: str = ".", file_glob: str = "",
         context_lines: int = 0, ignore_case: bool = False,
         max_results: int = 500) -> str:
    """Search file contents for a regex pattern (POSIX ERE).

    2026-09-10 hardening: the pattern rides behind `-e ... --` so a
    leading-dash pattern can never be parsed as a grep option (live-
    verified: a `-v` pattern flipped invert-match and recursed the whole
    tree); binary files and VCS/build dirs are skipped; the search path
    goes through _resolve() so `~` works; and the sandbox wrapper +
    scrubbed env apply — this was the one exec path that bypassed both."""
    try:
        path = _resolve(path)
        sealed = _seal_refusal(path)
        if sealed:
            return sealed
        flags = ["-rn", "-I", "-H",
                 "--exclude-dir=.git", "--exclude-dir=node_modules",
                 "--exclude-dir=__pycache__", "--exclude-dir=build",
                 "--exclude-dir=.cache"]
        if ignore_case:
            flags.append("-i")
        if context_lines:
            flags.append(f"-C{max(0, min(int(context_lines), 10))}")
        if file_glob:
            flags.append(f"--include={shlex.quote(file_glob)}")
        cmd = (f"grep {' '.join(flags)} -E -e {shlex.quote(pattern)} -- "
               f"{shlex.quote(path)}")
        # Review 1118: under eval, grep runs in the same kernel read-deny as
        # bash(), so a sealed file under the searched dir is never opened
        # (the line filter below is the second layer, and the only one on
        # Linux).
        seal_prefix = _eval_read_deny_prefix()
        if seal_prefix:
            cmd = " ".join(shlex.quote(a) for a in seal_prefix) + \
                f" /bin/sh -c {shlex.quote(cmd)}"
        wrapper = os.environ.get("OPENBEAST_BASH_WRAPPER", "").strip()
        if wrapper:
            cmd = f"{wrapper} /bin/sh -c {shlex.quote(cmd)}"
        _, output = run_reaped(cmd, 30, cwd=_base_dir(), env=_scrubbed_env())
        output = _seal_filter_lines(output)
        # "No matches" means no path:lineno: rows — grep may still have
        # printed warnings (e.g. "stray \ before d"), which we keep visible.
        has_match = re.search(r"^[^\n:]+:\d+:", output or "", re.M)
        if not has_match:
            hint = ""
            if re.search(r"\\d|\\w|\\s|\(\?", pattern):
                hint = ("\n(note: this tool speaks POSIX ERE — \\d/\\w/\\s and "
                        "lookarounds are PCRE and match literally; use [0-9], "
                        "[A-Za-z0-9_], [[:space:]])")
            warn = ("\n" + output.strip()) if output.strip() else ""
            return "(no matches)" + warn + hint
        lines = output.splitlines()
        cap = max(1, min(int(max_results), 2000))
        if len(lines) > cap:
            output = "\n".join(lines[:cap]) + (
                f"\n[... {len(lines) - cap} more matching lines elided — "
                f"narrow the pattern, path, or file_glob ...]")
        return output[:50_000]
    except subprocess.TimeoutExpired:
        return ("Error: grep timed out after 30s — narrow the path or add "
                "file_glob (VCS/build dirs are already skipped)")
    except Exception as e:
        return f"Error: {e}"


# edit_file teach-on-failure (2026-09-11 harness agentics, SOTA review #9).
# Every zero-match is a full round-trip at ~140 tok/s; the fixes below turn
# the three measured failure modes into a taught lesson in the same turn:
# whitespace/indentation drift, pasted `N\t` / `N: ` line-number prefixes
# from read_file/grep output, and repeat failures that should route to
# write_file (SWE-Edit, arXiv:2604.26102: +12.5pp edit success on Qwen3-8B
# via fallback routing). On success a ~5-line numbered window around the
# change replaces the read_file the model would otherwise issue (SWE-agent's
# post-edit window finding).
_EDIT_FAILS: dict[str, int] = {}        # resolved path -> consecutive failed edits
_EDIT_FALLBACK_AFTER = 2                 # recommend write_file from this count
_EDIT_QUOTE_MAX_LINES = 20
_EDIT_QUOTE_MAX_CHARS = 160
_EDIT_WINDOW_CONTEXT = 2                 # lines above/below the change
_EDIT_WINDOW_MAX_LINES = 12
_EDIT_LINENO_RE = re.compile(r"^\s*\d+(?:\t|: ?)")


def _edit_norm(line: str) -> str:
    """Whitespace-insensitive form of one line: runs of spaces/tabs collapse
    to one space, leading/trailing whitespace dropped, CR stripped."""
    return re.sub(r"[ \t]+", " ", line.rstrip("\r")).strip()


def _edit_strip_linenos(lines: list[str]) -> tuple[list[str], bool]:
    """Strip `N\t` / `N: ` prefixes when EVERY non-blank line carries one —
    the signature of text pasted straight from read_file / grep output.
    (A lone `1: "x"` dict line never qualifies, so real code is untouched.)"""
    nonblank = [ln for ln in lines if ln.strip()]
    if not nonblank or not all(_EDIT_LINENO_RE.match(ln) for ln in nonblank):
        return lines, False
    return [_EDIT_LINENO_RE.sub("", ln, count=1) if ln.strip() else ln
            for ln in lines], True


def _edit_near_match(content: str, old_string: str) -> dict | None:
    """Locate where old_string ALMOST matches. Returns None or a dict:
    kind ∈ {lineno, whitespace, first_line}, line (1-based), n (lines),
    count (how many normalized hits), diff (first differing line, or '')."""
    file_lines = content.split("\n")
    old_lines = old_string.rstrip("\n").split("\n")
    old_lines, had_prefix = _edit_strip_linenos(old_lines)
    norm_old = [_edit_norm(ln) for ln in old_lines]
    # Drop blank edges — a stray leading/trailing newline is noise.
    while norm_old and not norm_old[0]:
        norm_old.pop(0); old_lines.pop(0)
    while norm_old and not norm_old[-1]:
        norm_old.pop(); old_lines.pop()
    if not norm_old:
        return None
    norm_file = [_edit_norm(ln) for ln in file_lines]
    n = len(norm_old)
    hits = [i for i in range(len(norm_file) - n + 1) if norm_file[i:i + n] == norm_old]
    if hits:
        i = hits[0]
        diff = ""
        if not had_prefix:
            for k in range(n):
                f_ln, o_ln = file_lines[i + k].rstrip("\r"), old_lines[k]
                if f_ln != o_ln:
                    diff = (f"line {i + k + 1}: file has {f_ln[:_EDIT_QUOTE_MAX_CHARS]!r} "
                            f"but old_string has {o_ln[:_EDIT_QUOTE_MAX_CHARS]!r}")
                    break
        return {"kind": "lineno" if had_prefix else "whitespace",
                "line": i + 1, "n": n, "count": len(hits), "diff": diff}
    first = norm_old[0]
    idx = [i for i, ln in enumerate(norm_file) if ln == first]
    if idx:
        return {"kind": "first_line", "line": idx[0] + 1, "n": n,
                "count": len(idx), "diff": ""}
    return None


def _edit_quote(content: str, line: int, n: int) -> str:
    """Numbered verbatim lines [line, line+n) — same `N\t` format read_file
    prints, bounded so a bad guess can't flood the context."""
    lines = content.split("\n")
    end = min(len(lines), line - 1 + min(n, _EDIT_QUOTE_MAX_LINES))
    rows = []
    for i in range(line - 1, end):
        text = lines[i].rstrip("\r")
        if len(text) > _EDIT_QUOTE_MAX_CHARS:
            text = text[:_EDIT_QUOTE_MAX_CHARS] + "…"
        rows.append(f"{i + 1}\t{text}")
    more = f"\n[... {n - (end - line + 1)} more lines not shown]" if n > (end - line + 1) else ""
    return "\n".join(rows) + more


def _edit_window(new_content: str, change_line: int, new_line_count: int) -> str:
    """Post-edit window: ~5 numbered lines around the change (bounded)."""
    lines = new_content.split("\n")
    if lines and lines[-1] == "":
        lines.pop()  # trailing newline is not a line
    if not lines:
        return ""
    start = max(1, change_line - _EDIT_WINDOW_CONTEXT)
    end = min(len(lines), change_line + max(new_line_count, 1) - 1 + _EDIT_WINDOW_CONTEXT)
    truncated = False
    if end - start + 1 > _EDIT_WINDOW_MAX_LINES:
        end = start + _EDIT_WINDOW_MAX_LINES - 1
        truncated = True
    rows = []
    for i in range(start, end + 1):
        text = lines[i - 1].rstrip("\r")
        if len(text) > 200:
            text = text[:200] + "…"
        rows.append(f"{i}\t{text}")
    note = " (window capped; read_file for the rest)" if truncated else ""
    return f"\nPost-edit window (lines {start}-{end}{note}):\n" + "\n".join(rows)


def _edit_fail(path: str, msg: str) -> str:
    """Count a failed edit on this path; past the threshold, route to the
    write_file fallback."""
    n = _EDIT_FAILS.get(path, 0) + 1
    _EDIT_FAILS[path] = n
    if n >= _EDIT_FALLBACK_AFTER:
        msg += (f"\nThis is failed edit #{n} in a row on this file. FALLBACK: "
                f"read_file the region you want to change, then write_file the "
                f"WHOLE file with the change applied — do not retry edit_file "
                f"with another guess at the text.")
    return msg


def edit_file(path: str, old_string: str, new_string: str, replace_all: bool = False) -> str:
    """Replace an exact string in a file with new content."""
    try:
        # Resolve first, then guard/operate on the SAME path (see write_file).
        path = _resolve(path)
        blocked = _guard_write_path(path)
        if blocked:
            return blocked
        if not os.path.isfile(path):
            return f"Error: file not found: {path}"

        # newline="": keep the file's own line endings. The universal-newline
        # read rewrote every \r\n / \r in the file to \n on ANY edit. A file
        # with one non-LF style is matched in LF form (the model's strings
        # are normalized the same way) and written back in that style; a
        # mixed-ending file is matched and written exactly as it is.
        with open(path, "r", newline="") as f:
            content = f.read()
        before = content   # the file as it was, for G15's diagnostic diff
        eol = "\n"
        if "\r" in content:
            crlf = content.count("\r\n")
            lone_cr = content.count("\r") - crlf
            lone_lf = content.count("\n") - crlf
            if crlf and not lone_cr and not lone_lf:
                eol = "\r\n"
            elif lone_cr and not crlf and not lone_lf:
                eol = "\r"
            if eol != "\n":
                content = content.replace(eol, "\n")
                old_string = old_string.replace("\r\n", "\n").replace("\r", "\n")
                new_string = new_string.replace("\r\n", "\n").replace("\r", "\n")

        if not old_string:
            return "Error: old_string must not be empty"

        if old_string == new_string:
            return "Error: old_string and new_string are identical — nothing to change"

        count = content.count(old_string)
        if count == 0:
            near = _edit_near_match(content, old_string)
            if near is None:
                return _edit_fail(path, (
                    f"Error: old_string not found in {path} — not even a "
                    f"whitespace-insensitive match. read_file the region and copy "
                    f"the text exactly (without the line-number prefixes)."))
            quote = _edit_quote(content, near["line"], near["n"])
            where = (f"at line {near['line']}" if near["count"] == 1
                     else f"at line {near['line']} (and {near['count'] - 1} more places)")
            if near["kind"] == "lineno":
                why = ("your old_string carries line-number prefixes (like '12\\t' or "
                       "'12: ') pasted from read_file/grep output — those numbers are "
                       "not in the file. Resend old_string without them.")
            elif near["kind"] == "whitespace":
                why = ("the file matches except for whitespace (indentation, tabs vs "
                       "spaces, or trailing spaces). "
                       + (near["diff"] + ". " if near["diff"] else "")
                       + "Copy the lines below exactly.")
            else:
                why = ("the first line was found but the following lines differ. "
                       "The file's actual text there is quoted below — copy it exactly.")
            return _edit_fail(path, (
                f"Error: exact match not found in {path}, but a near-match is "
                f"{where}: {why}\nFile text there (numbers are not part of the "
                f"file):\n{quote}"))

        if count > 1 and not replace_all:
            return _edit_fail(path, (
                f"Error: old_string appears {count} times in {path}. "
                f"Include more surrounding context to make it unique, "
                f"or set replace_all=true to replace all occurrences."))

        if replace_all:
            new_content = content.replace(old_string, new_string)
        else:
            new_content = content.replace(old_string, new_string, 1)

        # G15: what the checker said about the file BEFORE this edit (memo
        # hit almost always; "" / None when diagnostics are off or the
        # language's findings are not diffable).
        baseline = _diag_baseline(path, before)
        _atomic_write_text(path, new_content if eol == "\n"
                           else new_content.replace("\n", eol))
        _manifest_log("edit", path, len(new_content))
        _EDIT_FAILS.pop(path, None)
        _verify_note_write(path)

        change_line = content[:content.index(old_string)].count("\n") + 1
        old_lines = old_string.count("\n") + 1
        new_lines = new_string.count("\n") + 1

        if replace_all and count > 1:
            return (f"Replaced {count} occurrences in {path} "
                    f"({len(old_string)} → {len(new_string)} chars each)"
                    + _path_guard_note(path)
                    + _edit_window(new_content, change_line, new_lines)
                    + _run_diagnostics(path, baseline=baseline))
        else:
            return (
                f"Edited {path} at line {change_line}: "
                f"replaced {old_lines} line{'s' if old_lines != 1 else ''} "
                f"with {new_lines} line{'s' if new_lines != 1 else ''}"
                + _path_guard_note(path)
                + _edit_window(new_content, change_line, new_lines)
                + _run_diagnostics(path, baseline=baseline)
            )
    except Exception as e:
        return f"Error: {e}"


# Tailscale addresses: CGNAT v4 (100.64.0.0/10) and the default v6 ULA range
# (fd7a:115c:a1e0::/48). CPython's is_private classification of the CGNAT range
# changed in 3.12.4/3.11.9 (gh-113171), so we pin the semantics explicitly
# instead of inheriting stdlib drift: blocked by default on every interpreter,
# opt-in via OPENBEAST_FETCH_ALLOW_TAILNET for clients that fetch from tailnet
# hosts — and the opt-in must cover BOTH families, since MagicDNS returns A and
# AAAA. web_search deliberately bypasses this guard entirely (SEARXNG_URL may
# legitimately be a tailnet/loopback service).
_TS_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_TS_ULA = ipaddress.ip_network("fd7a:115c:a1e0::/48")


def _unwrap_v6(ip):
    """Return the embedded IPv4 address for v4-in-v6 forms, else `ip`.

    ::ffff:100.64.1.2 and 2002::/16 / 2001::/32 tunnels otherwise sail past a
    v4-only range check while still dialing the v4 target.
    """
    if ip.version == 6:
        for attr in ("ipv4_mapped", "sixtofour", "teredo"):
            embedded = getattr(ip, attr, None)
            if embedded is not None:
                # teredo yields (server, client) — the client is the endpoint.
                return embedded[1] if isinstance(embedded, tuple) else embedded
    return ip


def _vet_addr(addr: str) -> str | None:
    """Refusal reason if `addr` is a non-public IP, else None."""
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])  # strip v6 zone id
    except ValueError:
        return f"unparseable address '{addr}'"
    ip = _unwrap_v6(ip)
    is_tailnet = ((ip.version == 4 and ip in _TS_CGNAT)
                  or (ip.version == 6 and ip in _TS_ULA))
    if is_tailnet:
        if os.environ.get("OPENBEAST_FETCH_ALLOW_TAILNET", "").lower() in ("1", "true", "yes"):
            return None
        return f"tailnet address {ip} (set OPENBEAST_FETCH_ALLOW_TAILNET=1 to allow)"
    if (ip.is_loopback or ip.is_private or ip.is_link_local
            or ip.is_unspecified or ip.is_multicast or ip.is_reserved):
        return f"non-public address {ip}"
    return None


def _resolve_vetted(host: str, port, scheme: str):
    """Resolve `host` and vet EVERY result. Returns (vetted_ips, None) when
    all resolved addresses are public, else (None, reason). Returning the
    exact IPs it validated is what lets the caller CONNECT to one of them —
    closing the DNS-rebinding window where a second resolution could hand
    back 127.0.0.1 after the guard saw a public address."""
    try:
        infos = socket.getaddrinfo(
            host, port or (443 if scheme == "https" else 80),
            proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        return None, f"could not resolve host '{host}': {e}"
    if not infos:
        return None, f"host '{host}' resolved to no addresses"
    ips = []
    for info in infos:
        addr = info[4][0]
        reason = _vet_addr(addr)
        if reason:
            return None, f"host '{host}' resolves to {reason}"
        ips.append(addr)
    return ips, None


def _fetch_url_blocked(url: str) -> str | None:
    """SSRF guard for fetch(): return a human-readable refusal reason, or
    None if the URL is safe. Scheme allowlist (http/https only) + resolve
    the hostname and refuse if ANY address is loopback/private/link-local/
    reserved. Blocks http://127.0.0.1:3001, http://169.254.169.254, and
    public names that resolve privately. The authoritative check is repeated
    atomically at connect time (see _PinnedHTTP*Handler) so a DNS flip
    between this call and the socket can't sneak through — this is the
    early, friendly-error copy."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        return f"scheme '{parsed.scheme}' not allowed (http/https only)"
    if not parsed.hostname:
        return "URL has no hostname"
    _, reason = _resolve_vetted(parsed.hostname, parsed.port, parsed.scheme.lower())
    return reason


# Whole-request wall-clock budget for fetch (connect, headers, redirects and
# body together). urllib's timeout= is PER SOCKET OPERATION: a server that
# drips one byte every 29 s kept read() looping toward the 8 MB cap for days,
# pinning a worker of the shared tool server (guest-reachable) per call.
_FETCH_DEADLINE = 45.0
_fetch_state = threading.local()


def _fetch_track(sock) -> None:
    """Register a freshly connected socket with the in-flight fetch's
    watchdog. A dup is kept (not the object) because TLS wrapping detaches
    the original; shutdown() on the dup still ends the shared connection,
    which unblocks a recv stuck in another frame of this thread.

    The watchdog fires ONCE: a socket a redirect hop opens after it fired
    (its resolve or connect straddled the deadline) is shut down here, on
    registration — append-then-check pairs with _expire's set-then-iterate,
    so whichever runs second sees the other."""
    socks = getattr(_fetch_state, "socks", None)
    if socks is None:
        return
    try:
        socks.append(sock.dup())
    except OSError:
        pass
    expired = getattr(_fetch_state, "expired", None)
    if expired is not None and expired.is_set():
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def _fetch_check_deadline() -> None:
    """Raise URLError once the in-flight fetch's total deadline has passed
    (no-op outside a fetch)."""
    deadline = getattr(_fetch_state, "deadline", None)
    if deadline is not None and time.monotonic() >= deadline:
        raise urllib.error.URLError("fetch total deadline exceeded")


def _fetch_op_timeout(timeout):
    """Per-operation socket timeout clamped to what is left of the fetch's
    total deadline, so a connect that starts late cannot outlast it."""
    deadline = getattr(_fetch_state, "deadline", None)
    if deadline is None:
        return timeout
    left = max(0.05, deadline - time.monotonic())
    return left if timeout is None else min(timeout, left)


def _fetch_bounded(fn, *args):
    """Run a resolver call (getaddrinfo cannot be interrupted) on a helper
    thread and wait at most the fetch's remaining deadline for it. Outside a
    fetch it is a plain call. The helper is a daemon and finishes on its own
    when the system resolver gives up; the worker does not wait for it."""
    deadline = getattr(_fetch_state, "deadline", None)
    if deadline is None:
        return fn(*args)
    box = {}

    def run():
        try:
            box["r"] = fn(*args)
        except BaseException as e:  # surfaced to the caller below
            box["e"] = e
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(max(0.0, deadline - time.monotonic()))
    if t.is_alive():
        raise urllib.error.URLError("fetch total deadline exceeded (DNS)")
    if "e" in box:
        raise box["e"]
    return box["r"]


def _dial_pinned(conn, ips):
    """Connect `conn` to the first reachable of the PRE-VETTED `ips`, in
    resolver order — what socket.create_connection does for a hostname, but
    only ever over addresses the SSRF guard approved (an unreachable first
    record, e.g. AAAA on a v6-less box, no longer fails the fetch). None =
    dial conn.host (the operator's proxy). Each attempt is held to the
    fetch's remaining deadline."""
    last = None
    for ip in (ips or [None]):
        _fetch_check_deadline()
        conn.timeout = _fetch_op_timeout(conn.timeout)
        try:
            return socket.create_connection(
                (ip or conn.host, conn.port), conn.timeout,
                conn.source_address)
        except OSError as e:
            last = e
    raise last


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """HTTPConnection that dials a PRE-VETTED IP instead of re-resolving the
    hostname — the IP the SSRF guard approved is the exact IP we connect to."""
    def __init__(self, *a, pinned_ips=None, **kw):
        super().__init__(*a, **kw)
        self._pinned_ips = pinned_ips

    def connect(self):
        # pinned_ips None = proxied request: dial the operator's proxy
        # (self.host) — see _pinned_open.
        self.sock = _dial_pinned(self, self._pinned_ips)
        _fetch_track(self.sock)
        if self._tunnel_host:
            self._tunnel()


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Same pin for TLS. Crucially keeps server_hostname = the ORIGINAL host
    so SNI and certificate validation still check the real name, not the IP."""
    def __init__(self, *a, pinned_ips=None, **kw):
        super().__init__(*a, **kw)
        self._pinned_ips = pinned_ips

    def connect(self):
        sock = _dial_pinned(self, self._pinned_ips)
        _fetch_track(sock)
        if self._tunnel_host:
            self.sock = sock
            self._tunnel()
            sock = self.sock
        # Through a CONNECT tunnel self.host is the PROXY; SNI and the
        # certificate check must name the target (stdlib does the same).
        self.sock = self._context.wrap_socket(
            sock, server_hostname=self._tunnel_host or self.host)


def _pinned_open(handler, req, conn_class, scheme):
    """Resolve + vet + pin, atomically, for THIS request (initial or any
    redirect hop — urllib re-enters the handler per hop, so every hop is
    independently vetted against the address it actually dials)."""
    if getattr(req, "_tunnel_host", None) or req.has_proxy():
        # An operator proxy (http_proxy/https_proxy, honoring no_proxy)
        # applies: ProxyHandler already pointed req.host at the PROXY. The
        # old code pinned the TARGET's IP but kept the proxy's port, dialing
        # target_ip:3128 — every proxied fetch failed. Vet the target by
        # name, then dial the proxy, which does its own resolution: the IP
        # pin cannot cover a proxied target (a rebinding answer at the
        # proxy is out of our hands), only the name-level vet can.
        reason = _fetch_bounded(_fetch_url_blocked, req.full_url)
        if reason:
            raise urllib.error.URLError(f"fetch blocked: {reason}")
        _fetch_check_deadline()
        return handler.do_open(conn_class, req, pinned_ips=None)
    parsed = urllib.parse.urlparse(req.full_url)
    ips, reason = _fetch_bounded(_resolve_vetted, parsed.hostname,
                                 parsed.port, scheme)
    if reason:
        raise urllib.error.URLError(f"fetch blocked: {reason}")
    _fetch_check_deadline()
    return handler.do_open(conn_class, req,
                           pinned_ips=list(dict.fromkeys(ips)))


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return _pinned_open(self, req, _PinnedHTTPConnection, "http")


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return _pinned_open(self, req, _PinnedHTTPSConnection, "https")


class _FetchRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject a bad redirect target EARLY with a clear message (defense in
    depth + friendly error). The atomic resolve-vet-pin still runs in the
    pinned handlers when urllib re-opens the redirected request, so this
    early check being one resolution ahead can't be exploited."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _fetch_check_deadline()
        why = _eval_url_refusal(newurl)
        if why:
            raise urllib.error.URLError(f"refusing redirect to {newurl[:200]}: {why}")
        reason = _fetch_bounded(_fetch_url_blocked, newurl)
        if reason:
            raise urllib.error.URLError(
                f"fetch blocked: redirect to {newurl}: {reason}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _build_fetch_opener():
    """Default HTTP/HTTPS handlers replaced by the pinned variants
    (build_opener swaps same-type handlers), so no request path re-resolves
    post-guard. build_opener's default ProxyHandler reads the proxy env
    here, at build time."""
    return urllib.request.build_opener(
        _PinnedHTTPHandler(), _PinnedHTTPSHandler(), _FetchRedirectHandler)


_fetch_opener = _build_fetch_opener()

#: Ceiling on the text one fetch call returns, whatever max_length the model
#: asks for. The old 2M-char ceiling (~500K tokens) exceeded every shipped
#: context on its own, so one call could force the runner to compact away the
#: agent's history (review efficiency-3). Env OPENBEAST_FETCH_MAX_CHARS
#: overrides it (read per call).
_FETCH_MAX_CHARS_DEFAULT = 200_000
#: Floor on fetch's byte read budget (see _fetch_body).
_FETCH_MIN_READ_BYTES = 2 * 1024 * 1024


def _fetch_max_chars() -> int:
    try:
        n = int(os.environ.get("OPENBEAST_FETCH_MAX_CHARS", "") or
                _FETCH_MAX_CHARS_DEFAULT)
    except ValueError:
        return _FETCH_MAX_CHARS_DEFAULT
    # Never above the memory-safety bound the read size is derived from.
    return max(1, min(n, 2_000_000))


def _eval_web_gate(tool: str, arg: str) -> str | None:
    """Under eval (OPENBEAST_EVAL=1) the web tools are OFF: an answer looked
    up online is not the model's, and v4 never even recorded the calls.
    OPENBEAST_EVAL_WEB=record re-enables them and appends every call to
    OPENBEAST_EVAL_WEB_LOG (JSONL: ts, unit, tool, arg), so a campaign that
    wants them can still account for them. Returns the refusal, or None."""
    if not _eval_mode():
        return None
    mode = os.environ.get("OPENBEAST_EVAL_WEB", "").strip().lower()
    if mode != "record":
        return (f"Error: {tool} is disabled while an eval unit is measured "
                f"(OPENBEAST_EVAL=1); solve the task with local tools")
    log = os.environ.get("OPENBEAST_EVAL_WEB_LOG", "").strip()
    if log:
        try:
            with open(log, "a") as f:
                f.write(json.dumps({"ts": time.time(), "tool": tool, "arg": str(arg)[:500],
                                    "unit": os.environ.get("OPENBEAST_EVAL_UNIT", ""),
                                    "arm": os.environ.get("OPENBEAST_EVAL_ARM", "")}) + "\n")
        except OSError:
            pass
    return None


#: The web tools: what OPENBEAST_AGENT_HIDE_WEB=1 leaves out of an eval request.
WEB_TOOL_NAMES = ("fetch", "web_search")


def web_tools_hidden() -> bool:
    """harness10 (opt-in, OPENBEAST_AGENT_HIDE_WEB=1; key `noweb`): under
    eval with the web tools off (_eval_web_gate refuses them unless
    OPENBEAST_EVAL_WEB=record), the runner stops advertising them: their
    schemas leave the request and their lines leave the system prompt
    (runner.agent_instructions). Before this, every eval prompt said "use
    web_search/fetch" for tools that could only refuse. A call made anyway
    still gets the gate's refusal. Never outside eval, never with record on."""
    if os.environ.get("OPENBEAST_AGENT_HIDE_WEB", "").strip() != "1" or not _eval_mode():
        return False
    return os.environ.get("OPENBEAST_EVAL_WEB", "").strip().lower() != "record"


def visible_tool_schemas() -> list:
    """TOOL_SCHEMAS as sent to the model: without the web tools when
    web_tools_hidden(), else the list itself (the request is unchanged)."""
    if not web_tools_hidden():
        return TOOL_SCHEMAS
    return [s for s in TOOL_SCHEMAS if s["function"]["name"] not in WEB_TOOL_NAMES]


# The eval fetch guard (2026-11-18). Under eval the web tools are off unless
# OPENBEAST_EVAL_WEB=record turns them on, and the bash sandbox (#224) denies
# the shell the network. A recorded fetch could still reach this project's
# own repo, whose evals/refs hold every unit's answer: on DeepSeek-V4.1-Flash
# (Mia EXL3)'s arm T the agent asked fetch for CPython's source on
# raw.githubusercontent.com (refused, the web being off). So under eval,
# whatever the web mode, fetch refuses (and so does every redirect hop) a URL
# that names the repo on any host (github.com, raw.githubusercontent.com,
# api.github.com/repos, codeload, a CDN's /gh/ mirror: the owner/name pair,
# case-insensitive, after percent-decoding) and any URL path into a
# checkout's evals/ answer trees. web_search refuses a query naming the repo.
_EVAL_SELF_REPO_RE = re.compile(r"maximiliankhan(?:/|:|%2f)+openbeast(?![\w-])", re.I)
_EVAL_URL_EVALS_RE = re.compile(r"/evals/(?:tasks|refs|suites|results|cache|reference)(?:/|$)", re.I)


def _eval_url_refusal(url: str) -> str | None:
    """Under eval (OPENBEAST_EVAL=1): why `url` may not be fetched, else None."""
    if not _eval_mode():
        return None
    text = str(url or "")
    for _ in range(3):                      # %252F -> %2F -> /
        dec = urllib.parse.unquote(text)
        if dec == text:
            break
        text = dec
    if _EVAL_SELF_REPO_RE.search(text):
        return ("this project's own repository (it holds the eval's reference "
                "solutions) is off limits while an eval unit is measured")
    path = urllib.parse.urlparse(text).path if "://" in text else text
    if _EVAL_URL_EVALS_RE.search(path):
        return "an evals/ path is off limits while an eval unit is measured"
    return None


def fetch(url: str, max_length: int = 50_000) -> str:
    """Fetch content from a URL and return as text.

    Deliberately refuses local/private targets for EVERYONE (admin included —
    defense in depth, see docs/RBAC_PLAN.md): http/https schemes only, and any
    hostname resolving to loopback/private/link-local/reserved space is
    blocked, at request time and again on every redirect hop.
    """
    gated = _eval_web_gate("fetch", url)
    if gated:
        return gated
    why = _eval_url_refusal(url)
    if why:
        return f"Error: refusing to fetch {str(url)[:200]}: {why}"
    # max_length is model-controlled; without a ceiling, max_length*4 below
    # becomes an attempted multi-GB read into memory — and a result bigger
    # than the context is useless to the model anyway. The truncation marker
    # in _fetch_body tells it the page was cut.
    max_length = max(1, min(int(max_length), _fetch_max_chars()))
    # Total-deadline watchdog: at _FETCH_DEADLINE it shuts down every socket
    # this call opened, so a slow drip anywhere (TLS handshake, headers,
    # body, a redirect hop) ends instead of holding the worker.
    socks: list = []
    expired = threading.Event()

    def _expire():
        expired.set()
        for s_ in list(socks):
            try:
                s_.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    deadline = time.monotonic() + _FETCH_DEADLINE
    watchdog = threading.Timer(_FETCH_DEADLINE, _expire)
    watchdog.daemon = True
    _fetch_state.socks = socks
    _fetch_state.expired = expired
    _fetch_state.deadline = deadline
    watchdog.start()
    try:
        # The up-front (friendly-error) resolve runs under the deadline too:
        # getaddrinfo is uninterruptible, so _fetch_bounded waits for it on a
        # helper thread for at most the time left.
        try:
            reason = _fetch_bounded(_fetch_url_blocked, url)
        except urllib.error.URLError:
            return (f"Error: fetch exceeded its {_FETCH_DEADLINE:.0f}s "
                    f"total deadline (DNS resolution too slow)")
        if reason:
            return f"Error: fetch blocked: {reason}"
        return _fetch_body(url, max_length, deadline, expired)
    finally:
        watchdog.cancel()
        _fetch_state.socks = None
        _fetch_state.expired = None
        _fetch_state.deadline = None
        for s_ in socks:
            try:
                s_.close()
            except OSError:
                pass


_TAG_OPEN = re.compile(r"<[A-Za-z/!?]")
# Inside a tag: its end, or a QUOTED attribute value. A quote only opens a
# value right after '=' (the HTML attribute-value states), so `title=don't`
# is not an endless quote.
_TAG_INNER = re.compile(r"""=\s*(["'])|>""")


def _unterminated_tag_start(text: str):
    """Where the tag left open at the end of `text` starts, or None.

    Walks the tags forward, skipping quoted attribute values whole: a '>'
    inside one (alt="a > b", an SVG data: URI) does not end the tag. The old
    "first opener after the last '>'" landed inside such a tag, found no
    opener, and let megabytes of base64 through as page text (review
    2026-11-16). Every step moves forward by a regex search or str.find:
    linear on hostile input."""
    pos = 0
    while True:
        m = _TAG_OPEN.search(text, pos)
        if not m:
            return None
        p = m.end()
        while True:
            t = _TAG_INNER.search(text, p)
            if not t:
                return m.start()
            if t.group(0) == ">":
                pos = t.end()
                break
            close = text.find(t.group(1), t.end())
            if close == -1:
                return m.start()
            p = close + 1


def _fetch_body(url: str, max_length: int, deadline: float,
                expired: threading.Event) -> str:
    """fetch()'s request + decode, run under its total-deadline watchdog."""
    raw_bytes = b""
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; local-agent/1.0)",
                "Accept": "text/html,application/json,text/plain,*/*",
            },
        )
        with _fetch_opener.open(req, timeout=30) as resp:
            content_type = resp.headers.get("Content-Type", "")
            charset = "utf-8"
            if "charset=" in content_type:
                charset = content_type.split("charset=")[-1].split(";")[0].strip()
                # The header is server-controlled; a bogus charset name would
                # raise LookupError and fail the whole fetch.
                try:
                    codecs.lookup(charset)
                except LookupError:
                    charset = "utf-8"
            # Chunked read1() (one recv at most per call), not read(n) —
            # which loops internally until n bytes — so the deadline is
            # checked between every network read.
            # Byte budget: max_length*4, but never below
            # _FETCH_MIN_READ_BYTES — at the old bare max_length*4 (200 KB by
            # default) a big inline <script>/JSON head used up the whole read
            # and the page came back empty. The char cap still applies after
            # stripping; the 2M-char ceiling keeps the worst case at 8 MB.
            limit = max(max_length * 4, _FETCH_MIN_READ_BYTES)
            buf = bytearray()
            read_some = getattr(resp, "read1", resp.read)
            while len(buf) < limit and time.monotonic() < deadline:
                try:
                    chunk = read_some(min(65536, limit - len(buf)))
                except (OSError, http.client.HTTPException):
                    if expired.is_set() and buf:
                        break  # the watchdog cut it: keep what arrived
                    raise
                if not chunk:
                    break
                buf += chunk
            # Stopped at the budget with the body not known to be complete
            # (http.client's .length is the unread Content-Length; 0 = done).
            byte_cut = len(buf) >= limit and getattr(resp, "length", None) != 0
            raw_bytes = bytes(buf)
            text = raw_bytes.decode(charset, errors="replace")
            # A byte-order mark (U+FEFF, whatever the charset label) is not
            # text, and str.strip() keeps it: a BOM'd page served without an
            # HTML Content-Type then failed the <!doctype sniff below and
            # came back as raw markup, scripts included.
            if text.startswith("\ufeff"):
                text = text[1:]
        cut_note = ""
        if expired.is_set() or time.monotonic() >= deadline:
            if not raw_bytes:
                return (f"Error: fetch exceeded its {_FETCH_DEADLINE:.0f}s "
                        f"total deadline (server too slow)")
            cut_note = (f"\n\n[fetch stopped at its {_FETCH_DEADLINE:.0f}s total "
                        f"deadline — partial content, {len(raw_bytes)} bytes]")
        elif byte_cut:
            cut_note = (f"\n\n[page cut at {len(raw_bytes)} bytes — the rest "
                        f"was not fetched]")
        if "html" in content_type.lower() or text.strip()[:100].lower().startswith(("<!doctype", "<html")):
            # Every pattern here must be LINEAR on hostile input: re holds
            # the GIL, and this runs inside the shared tool server. The old
            # `<script[^>]*>.*?</script>` / `<[^>]+>` rescanned to end-of-text
            # from every unterminated opener ('<script>'*N or '<'*N) — minutes
            # to hours on an 8 MB page, freezing every user's tools. [^<>]
            # stops each attempt at the next '<', and an unclosed script/style
            # block swallows the rest (as a browser would) in one pass.
            if cut_note:
                # The cut can land inside a tag of any length (a base64
                # data: URI runs to megabytes): drop the unterminated tag —
                # a browser treats that tail as one tag too. HTML only, and
                # only '<' + a tag character, so a prose 'a < b' is kept.
                start = _unterminated_tag_start(text)
                if start is not None:
                    text = text[:start]
            text = re.sub(r"<script[^<>]*>.*?(?:</script>|\Z)", "", text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r"<style[^<>]*>.*?(?:</style>|\Z)", "", text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r"<(br|hr|/p|/div|/h[1-6]|/li|/tr)[^<>]*>", "\n", text, flags=re.IGNORECASE)
            text = re.sub(r"<[^<>]+>", " ", text)
            text = html.unescape(text)
            text = re.sub(r"[^\S\n]+", " ", text)
            text = re.sub(r"\n{3,}", "\n\n", text)
            text = text.strip()

        if len(text) > max_length:
            text = text[:max_length] + f"\n\n[truncated at {max_length} chars — {len(raw_bytes)} bytes fetched]"

        return (text + cut_note) if text else "(empty response)" + cut_note
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read(2000).decode("utf-8", errors="replace")
        except Exception:
            pass
        return f"HTTP {e.code} {e.reason}" + (f"\n{body}" if body else "")
    except urllib.error.URLError as e:
        if expired.is_set() or time.monotonic() >= deadline:
            return (f"Error: fetch exceeded its {_FETCH_DEADLINE:.0f}s "
                    f"total deadline (server too slow)")
        return f"URL error: {e.reason}"
    except Exception as e:
        if expired.is_set() or time.monotonic() >= deadline:
            return (f"Error: fetch exceeded its {_FETCH_DEADLINE:.0f}s "
                    f"total deadline (server too slow)")
        return f"Error: {e}"


_SEARX_TIME_RANGES = ("day", "month", "year")


def web_search(query: str, max_results: int = 10, pageno: int = 1,
               time_range: str = "") -> str:
    """Search the web using the local SearXNG instance.

    pageno / time_range map 1:1 onto SearXNG's own search parameters
    (`pageno` ≥ 1; `time_range` ∈ day|month|year) — invalid values are
    dropped rather than erroring, so a model's stray guess still searches.
    """
    gated = _eval_web_gate("web_search", query)
    if gated:
        return gated
    if _eval_mode() and _EVAL_SELF_REPO_RE.search(urllib.parse.unquote(str(query or ""))):
        return ("Error: refusing to search for this project's own repository while an "
                "eval unit is measured (it holds the eval's reference solutions)")
    searxng_url = os.environ.get("SEARXNG_URL", "http://localhost:8888")
    try:
        query_params = {
            "q": query,
            "format": "json",
            "categories": "general",
        }
        try:
            if int(pageno) > 1:
                query_params["pageno"] = int(pageno)
        except (TypeError, ValueError):
            pass
        if str(time_range or "").strip().lower() in _SEARX_TIME_RANGES:
            query_params["time_range"] = str(time_range).strip().lower()
        params = urllib.parse.urlencode(query_params)
        url = f"{searxng_url}/search?{params}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "local-agent/1.0", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        # Before URLError (its base class): SearXNG IS running and answered
        # — 429 is its limiter, 403 usually means `json` is missing from
        # search.formats in settings.yml. "Not running, docker run …" sent
        # the model (and client-mode users) down the wrong fix.
        return (f"Error: SearXNG returned HTTP {e.code} {e.reason}"
                + (" (rate limited — wait and retry)" if e.code == 429 else "")
                + (" (is `json` enabled in search.formats?)" if e.code == 403 else ""))
    except urllib.error.URLError:
        return (
            "Error: SearXNG is not running. Start it with:\n"
            "  docker run -d -p 8888:8080 -e SEARXNG_BASE_URL=http://localhost:8888/ searxng/searxng\n"
            "Or set SEARXNG_URL env var if running on a different port."
        )
    except Exception as e:
        return f"Error: {e}"

    results = data.get("results", [])[:max_results]
    if not results:
        return f"No results for: {query}"

    lines = [f"Web search: {query}\n"]
    for i, r in enumerate(results, 1):
        title = r.get("title", "(no title)")
        url = r.get("url", "")
        snippet = r.get("content", "")[:200]
        lines.append(f"{i}. {title}")
        lines.append(f"   {url}")
        if snippet:
            lines.append(f"   {snippet}")
        lines.append("")
    return "\n".join(lines)


def _task_expected_paths() -> list[str]:
    """Expected file paths for the current task (R1 path guard, 2026-09-10).

    The eval harness extracts /tmp/eval* paths from the task spec and
    passes them via OPENBEAST_TASK_PATHS (JSON list). Empty/absent = the
    guard is inert (production agents, non-eval use). Measured basis: 25%
    of the diagnostics-A/B campaign's zig failures were FileNotFound at
    validation — the model wrote correct code somewhere validation never
    looks — identical with diagnostics on or off."""
    raw = os.environ.get("OPENBEAST_TASK_PATHS", "").strip()
    if not raw:
        return []
    try:
        paths = json.loads(raw)
        # G24: a sentence-final period is never part of a task path (the
        # harness strips it too: evals/run_eval.task_paths).
        return [p.rstrip(".") for p in paths if isinstance(p, str)]
    except json.JSONDecodeError:
        return []


def _path_guard_note(written: str) -> str:
    """Warning to append when a write lands at the wrong place: same
    basename as an expected task file, different location."""
    expected = _task_expected_paths()
    if not expected:
        return ""
    wp = os.path.realpath(written)
    if any(wp == os.path.realpath(e) for e in expected):
        return ""
    base = os.path.basename(wp)
    hits = [e for e in expected if os.path.basename(e) == base]
    if hits:
        return (f"\n⚠ path check: the task expects this file at {hits[0]} "
                f"— you wrote {written}. Validation will only look at the "
                f"expected path.")
    return ""


# ---------------------------------------------------------------------------
# update_plan — step ladder for the agent loop (2026-09-11, SOTA review #10).
# Codex `update_plan` semantics: a short list of steps, each pending |
# in_progress | done | skipped, at most ONE in_progress at a time. Pure
# in-process state on a ContextVar (same pattern as _BASE_DIR_OVERRIDE), zero
# security surface. The runner re-injects plan_block() into every request
# (not into the stored history), so the plan survives context compaction and
# never bloats the transcript — external memory that matters more to a
# bounded-window 27B than to a frontier model. Runner-only, like task_done:
# the MCP/WebUI surfaces have no loop to re-inject into.
# ---------------------------------------------------------------------------
_PLAN_STATUSES = ("pending", "in_progress", "done", "skipped")
_PLAN_STATUS_ALIASES = {
    "todo": "pending", "not_started": "pending", "open": "pending",
    "in-progress": "in_progress", "inprogress": "in_progress",
    "active": "in_progress", "doing": "in_progress", "current": "in_progress",
    "completed": "done", "complete": "done", "finished": "done",
    "skip": "skipped", "cancelled": "skipped", "canceled": "skipped",
}
_PLAN_MAX_STEPS = 20
_PLAN_STEP_CHARS = 160
_PLAN_MARKS = {"pending": "[ ]", "in_progress": "[>]", "done": "[x]", "skipped": "[-]"}
_PLAN_STATE: ContextVar = ContextVar("openbeast_plan", default=None)


def get_plan() -> list[dict] | None:
    """Current plan steps ([{step, status}, ...]) or None."""
    return _PLAN_STATE.get()


def reset_plan() -> None:
    _PLAN_STATE.set(None)


def _plan_render(steps: list[dict]) -> str:
    return "\n".join(f"{i}. {_PLAN_MARKS[s['status']]} {s['step']}"
                     for i, s in enumerate(steps, 1))


def plan_block() -> str:
    """Compact block the runner shows the model every turn ('' when no plan)."""
    steps = _PLAN_STATE.get()
    if not steps:
        return ""
    done = sum(1 for s in steps if s["status"] == "done")
    return (f"[plan — {done}/{len(steps)} done; update_plan only when a step changes status]\n"
            + _plan_render(steps))


def update_plan(steps=None, explanation: str = "") -> str:
    """Replace the plan with `steps`; validates statuses and the one-in_progress rule."""
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except json.JSONDecodeError:
            return ("Error: steps must be a JSON array of {\"step\": ..., "
                    "\"status\": ...} objects")
    if isinstance(steps, dict):
        steps = steps.get("steps", steps)
    if not isinstance(steps, list) or not steps:
        return ("Error: steps must be a non-empty array like "
                "[{\"step\": \"read the parser\", \"status\": \"in_progress\"}, "
                "{\"step\": \"write tests\", \"status\": \"pending\"}]")
    if len(steps) > _PLAN_MAX_STEPS:
        return f"Error: too many steps ({len(steps)}); keep the plan to {_PLAN_MAX_STEPS} or fewer"
    clean: list[dict] = []
    for i, raw in enumerate(steps, 1):
        if isinstance(raw, str):
            raw = {"step": raw, "status": "pending"}
        if not isinstance(raw, dict):
            return f"Error: step {i} must be an object with 'step' and 'status'"
        text = str(raw.get("step") or raw.get("title") or raw.get("description") or "").strip()
        if not text:
            return f"Error: step {i} has no 'step' text"
        status = str(raw.get("status") or "pending").strip().lower()
        status = _PLAN_STATUS_ALIASES.get(status, status)
        if status not in _PLAN_STATUSES:
            return (f"Error: step {i} has unknown status {raw.get('status')!r}; "
                    f"use one of {', '.join(_PLAN_STATUSES)}")
        if len(text) > _PLAN_STEP_CHARS:
            text = text[:_PLAN_STEP_CHARS - 1] + "…"
        clean.append({"step": text, "status": status})
    active = [i for i, s in enumerate(clean, 1) if s["status"] == "in_progress"]
    if len(active) > 1:
        return (f"Error: steps {', '.join(map(str, active))} are all in_progress — "
                f"only ONE step may be in_progress at a time; mark the others "
                f"pending or done")
    if clean == _PLAN_STATE.get():
        # Runner v2: GLM-5.3-Flash re-sent an identical plan up to 15 times in
        # one v5 unit (60% of its turns). A nudge, not a free turn: the call
        # still costs its iteration, so the budget and every model's turn
        # count mean the same thing; the reply only says why it was useless.
        cur = next((s["step"] for s in clean if s["status"] == "in_progress"), None)
        return ("Plan unchanged — identical to the current plan, which is "
                "already shown to you every turn. Do not re-send it; "
                + (f"work on the in_progress step ({cur})" if cur else
                   "act on the next step")
                + " and call update_plan again only when a step's status changes.")
    _PLAN_STATE.set(clean)
    done = sum(1 for s in clean if s["status"] == "done")
    current = clean[active[0] - 1]["step"] if active else None
    head = f"Plan updated: {done}/{len(clean)} done"
    if current:
        head += f"; now: {current}"
    elif done == len(clean):
        head += " — all steps done; call task_done when verified"
    if explanation:
        head += f" ({str(explanation).strip()[:200]})"
    return head + "\n" + _plan_render(clean)


# ---------------------------------------------------------------------------
# G9 — "test before done" (opt-in, OPENBEAST_AGENT_VERIFY_DONE=1; off = the
# tools behave exactly as before). Evidence, 2026-11-16 v5 L0 audit: several
# failed units had a working fix in a SCRATCH file that was never written
# back to the graded destination (36_c, 36_d, 143). Builds on the R1 guard
# below (OPENBEAST_TASK_PATHS, the missing-file refusal): once the expected
# files exist, a task_done is answered ONCE with a nudge when a destination
# source file the agent wrote has not been run since the last write of ANY
# file through write_file/edit_file — "run" meaning a bash command that names
# it (path, basename, or stem: `./sol`, `test_sol.py`). Never blocking: the
# second task_done is accepted whatever the state. Runner-only in practice
# (task_done is not on the MCP surface); state is per run (reset_verify_done).
# ---------------------------------------------------------------------------
_VERIFY_SRC_EXTS = frozenset({
    ".py", ".go", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".rs", ".zig",
    ".sh", ".bash", ".js", ".mjs", ".ts", ".rb", ".pl", ".lua", ".java",
    ".kt", ".swift"})
_VERIFY_STATE: ContextVar = ContextVar("openbeast_verify_done", default=None)


def verify_done_enabled() -> bool:
    """Read per call, like diagnostics_enabled()."""
    return os.environ.get("OPENBEAST_AGENT_VERIFY_DONE", "").strip() == "1"


def reset_verify_done() -> None:
    _VERIFY_STATE.set(None)


def _verify_state() -> dict:
    st = _VERIFY_STATE.get()
    if st is None:
        st = {"seq": 0, "last_write": 0, "wrote": {}, "ran": {}, "nudged": False}
        _VERIFY_STATE.set(st)
    return st


def _verify_note_write(path: str) -> None:
    if not verify_done_enabled():
        return
    st = _verify_state()
    st["seq"] += 1
    st["last_write"] = st["seq"]
    st["wrote"][os.path.realpath(path)] = st["seq"]


def _verify_mentions(command: str, dest: str) -> bool:
    base = os.path.basename(dest)
    stem = os.path.splitext(base)[0]
    return (dest in command or base in command
            or (len(stem) >= 3 and stem in command))


def _verify_note_bash(command: str) -> None:
    if not verify_done_enabled():
        return
    expected = _task_expected_paths()
    if not expected:
        return
    st = _verify_state()
    st["seq"] += 1
    for e in expected:
        if _verify_mentions(str(command), e):
            st["ran"][e] = st["seq"]


def _verify_untested(expected: list[str]) -> list[str]:
    """Destinations to nudge about (sorted), or [] — and [] always after the
    first nudge of a run, or with the switch off."""
    if not verify_done_enabled() or not expected:
        return []
    st = _verify_state()
    if st["nudged"]:
        return []
    out = [e for e in expected
           if os.path.splitext(e)[1].lower() in _VERIFY_SRC_EXTS
           and os.path.exists(e)
           and os.path.realpath(e) in st["wrote"]
           and st["ran"].get(e, 0) <= st["last_write"]]
    if out:
        st["nudged"] = True
    return sorted(out)


def task_done(summary: str) -> str:
    """Signal that the task is complete."""
    # R1 path guard: refuse completion while expected task files (with a
    # file extension — extensionless paths are usually build artifacts the
    # validator compiles itself) do not exist. Catches both never-wrote
    # and wrote-elsewhere with iterations left to fix it.
    expected = _task_expected_paths()
    missing = [e for e in expected
               if "." in os.path.basename(e) and not os.path.exists(e)]
    if missing:
        return ("NOT DONE — the task expects these files, which do not "
                "exist yet: " + ", ".join(sorted(missing)) +
                ". Create them at exactly these paths, then call task_done "
                "again.")
    # G9 (opt-in): the files exist, but were they tested as they now stand?
    untested = _verify_untested(expected)
    if untested:
        return ("Before finishing: re-run your test against "
                + ", ".join(untested) + " itself. A file was written after "
                "your last run of it, so what is there now is untested. Then "
                "call task_done again (this check runs once).")
    return f"TASK_DONE: {summary}"


# ---------------------------------------------------------------------------
# Tool registry — single source of truth
# ---------------------------------------------------------------------------

# Each entry: (handler_fn, openai_schema_dict).
# TOOL_SCHEMAS and TOOL_HANDLERS are derived from this list, so they can never
# drift out of sync.
_TOOL_REGISTRY: list[tuple[Any, dict]] = [
    (
        bash,
        {
            "type": "function",
            "function": {
                "name": "bash",
                "description": f"Run a shell command ({BASH_SHELL} -c) and return its output. Use for building, testing, git operations, installing packages, or any system task. Facts: stdout and stderr are MERGED into one stream; each call is a FRESH shell — cd, exported variables and functions do not carry over to the next call (chain steps with && or cd inside the same command); output over 50 KB keeps the head and tail with an elision marker; a nonzero exit appends '(exit code N)'; background processes (servers, trailing &, nohup) are killed when the command returns, so this tool cannot keep a server running — start and test it in the same command.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "The shell command to execute"},
                        "timeout": {"type": "integer", "description": "Timeout in seconds (default 120). At the deadline the whole process group is killed and the tail of any partial output is returned.", "default": 120},
                    },
                    "required": ["command"],
                },
            },
        },
    ),
    (
        read_file,
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read lines from a file. Returns lines as 'N<TAB>text' with 1-based line numbers — the same numbering grep reports, so a line number from grep or an earlier read_file can be passed straight to offset. Output is capped (~50 KB per call, long lines clamped) and ends with a resume hint when more lines remain.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Path to the file"},
                        "offset": {"type": "integer", "description": "First line to return, 1-based (default 1 = top of file). offset=120 starts at the line grep or read_file numbered 120.", "default": 1},
                        "limit": {"type": "integer", "description": "Max lines to read", "default": 500},
                    },
                    "required": ["path"],
                },
            },
        },
    ),
    (
        write_file,
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": "Write content to a file. Creates directories if needed. Overwrites existing files.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Path to write to"},
                        "content": {"type": "string", "description": "File content"},
                    },
                    "required": ["path", "content"],
                },
            },
        },
    ),
    (
        list_files,
        {
            "type": "function",
            "function": {
                "name": "list_files",
                "description": "List files matching a glob pattern in a directory.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "directory": {"type": "string", "description": "Directory to search", "default": "."},
                        "pattern": {"type": "string", "description": "Glob pattern (e.g. '**/*.py')", "default": "**/*"},
                    },
                },
            },
        },
    ),
    (
        grep,
        {
            "type": "function",
            "function": {
                "name": "grep",
                "description": "Search file contents for a regex pattern (POSIX ERE — use [0-9] not \\d, no lookaheads). Returns matching lines as path:lineno:text (line numbers are 1-based, same as read_file display). Skips binary files and .git/build dirs.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string", "description": "POSIX ERE regex to search for"},
                        "path": {"type": "string", "description": "File or directory to search in", "default": "."},
                        "file_glob": {"type": "string", "description": "Filter files by glob (e.g. '*.py')"},
                        "context_lines": {"type": "integer", "description": "Lines of context around each match (0-10)", "default": 0},
                        "ignore_case": {"type": "boolean", "description": "Case-insensitive search", "default": False},
                        "max_results": {"type": "integer", "description": "Cap on matching lines returned (default 500)", "default": 500},
                    },
                    "required": ["pattern"],
                },
            },
        },
    ),
    (
        edit_file,
        {
            "type": "function",
            "function": {
                "name": "edit_file",
                "description": "Replace an exact string in a file with new content. Use this instead of write_file when modifying existing files — it's safer and more precise. The old_string must appear exactly once unless replace_all is true. To insert text, include surrounding context in old_string and add new text within that context in new_string. Copy old_string verbatim from read_file output WITHOUT the line-number prefixes. When no exact match exists the error quotes the nearest matching lines from the file and says what differed; on success the edited region is shown, so no read_file is needed to confirm.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Path to the file to edit"},
                        "old_string": {"type": "string", "description": "The exact text to find (must be unique in the file)"},
                        "new_string": {"type": "string", "description": "The replacement text"},
                        "replace_all": {"type": "boolean", "description": "Replace all occurrences instead of requiring uniqueness", "default": False},
                    },
                    "required": ["path", "old_string", "new_string"],
                },
            },
        },
    ),
    (
        fetch,
        {
            "type": "function",
            "function": {
                "name": "fetch",
                "description": "Fetch content from a PUBLIC URL and return it as text. HTML pages are cleaned (scripts/styles removed, tags stripped) to return readable text. JSON and plain text are returned as-is. Blocked by the SSRF guard: localhost/127.0.0.1, private LAN (10.x, 192.168.x, 172.16-31.x), link-local, and tailnet (100.64-127.x) addresses — to talk to a local server such as http://localhost:8080 use bash with curl instead.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "The URL to fetch (http or https)"},
                        "max_length": {"type": "integer", "description": "Maximum characters to return (default 50000, capped at 200000)", "default": 50000},
                    },
                    "required": ["url"],
                },
            },
        },
    ),
    (
        web_search,
        {
            "type": "function",
            "function": {
                "name": "web_search",
                "description": "Search the web via the stack's SearXNG instance (SEARXNG_URL, default http://localhost:8888). Returns titles, URLs, and snippets; follow up with fetch to read a result page. Use pageno for more results and time_range to prefer recent pages.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query string"},
                        "max_results": {"type": "integer", "description": "Maximum results to return (default 10)", "default": 10},
                        "pageno": {"type": "integer", "description": "Result page, 1-based (default 1); use 2, 3, … for more results", "default": 1},
                        "time_range": {"type": "string", "description": "Restrict to recent pages: 'day', 'month' or 'year' (default: no restriction)", "enum": ["day", "month", "year"]},
                    },
                    "required": ["query"],
                },
            },
        },
    ),
    (
        update_plan,
        {
            "type": "function",
            "function": {
                "name": "update_plan",
                "description": "Keep a short step-by-step plan for multi-step tasks (3+ steps). Call it once at the start with every step, then again whenever a step's status changes. Statuses: pending, in_progress, done, skipped — exactly ONE step in_progress at a time. The current plan is shown to you every turn (it survives even when older tool output is dropped), so use it to stay on the goal and to see what is left. Skip it for one-step tasks.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "steps": {
                            "type": "array",
                            "description": "The full plan, in order (replaces the previous plan)",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "step": {"type": "string", "description": "Short imperative description of the step"},
                                    "status": {"type": "string", "enum": ["pending", "in_progress", "done", "skipped"]},
                                },
                                "required": ["step", "status"],
                            },
                        },
                        "explanation": {"type": "string", "description": "Optional one-line note on why the plan changed"},
                    },
                    "required": ["steps"],
                },
            },
        },
    ),
    (
        task_done,
        {
            "type": "function",
            "function": {
                "name": "task_done",
                "description": "Call this when the task is fully complete. Provide a summary of what was accomplished.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "summary": {"type": "string", "description": "Summary of what was accomplished"},
                    },
                    "required": ["summary"],
                },
            },
        },
    ),
]

# Derived exports — always in sync with _TOOL_REGISTRY.
TOOL_SCHEMAS = [schema for _, schema in _TOOL_REGISTRY]

TOOL_HANDLERS: dict[str, Any] = {}
for _fn, _schema in _TOOL_REGISTRY:
    _name = _schema["function"]["name"]
    TOOL_HANDLERS[_name] = _fn  # runner calls handler(args_dict) directly


_PARAM_TYPES: dict[str, dict[str, set[str]]] = {
    _schema["function"]["name"]: {
        _k: set(_v.get("type") if isinstance(_v.get("type"), list) else [_v.get("type")])
        for _k, _v in (_schema["function"].get("parameters") or {}).get("properties", {}).items()
    }
    for _schema in TOOL_SCHEMAS
}
_INT_RE = re.compile(r"[+-]?\d+")


def coerce_args(name: str, args: dict) -> dict:
    """Model-provided arguments, with string values turned into the scalar type TOOL_SCHEMAS
    declares for them: integer, number, boolean. Servers that do no schema coercion (TensorFold's
    CUDA XML parser, some vLLM parsers) send {"timeout": "30"}; handing that to bash() failed with a
    TypeError. A value that does not convert is left as it is, so the tool reports its own error;
    a parameter whose schema says string is never touched. (The MCP server and the identity tool
    server already get this from their pydantic argument models; the runner calls TOOL_HANDLERS
    directly, so it applies this.)"""
    types = _PARAM_TYPES.get(name)
    if not types or not isinstance(args, dict):
        return args
    out = dict(args)
    for key, value in args.items():
        want = types.get(key) or set()
        if not isinstance(value, str) or "string" in want:
            continue
        text = value.strip()
        if "integer" in want and _INT_RE.fullmatch(text):
            out[key] = int(text)
        elif "number" in want:
            try:
                out[key] = int(text) if _INT_RE.fullmatch(text) else float(text)
            except ValueError:
                pass
        elif "boolean" in want and text.lower() in ("true", "false"):
            out[key] = text.lower() == "true"
    return out
