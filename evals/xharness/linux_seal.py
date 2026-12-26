#!/usr/bin/env python3
"""The Linux integrity seal for a foreign harness: a Landlock allow-list
around the whole harness process tree, then exec.

    linux_seal.py [--ro PATH]... [--rw PATH]... [--oom-score-adj N] -- CMD...

macOS seals a harness with sandbox-exec (seal.py), a DENY-list: everything
is readable except the sealed roots. Landlock is an ALLOW-list, so here the
harness gets the system (read + execute), the task's /tmp and its own
install and state, and nothing else. The run tree (evals/tasks, refs,
suites, results...) is not on the list at all, so `find /` cannot list a
sealed name and `cat` cannot read one. Why it is needed at all: drive.py,
the grader, must see the tree in the same container (setup and validation
read it), so no mount layout can hide the tree from the harness alone; a
Landlock domain on the harness process can (docs/TODO.md, the rig XH
container fix).

What it does, in order:
  * oom_score_adj := N (default 1000): under the container's memory cap the
    kernel picks the harness tree first, never the driver that must grade
    the unit and write the row (raising one's own score needs no privilege);
  * a Landlock ruleset handling every filesystem right the kernel knows
    (ABI-dependent), --ro paths granted read + list + execute, --rw paths
    every right; with ABI >= 6 signals and abstract unix sockets are scoped
    to the domain (the harness cannot signal the driver);
  * no_new_privs, restrict_self, exec.

The network is NOT handled here: it stays the container's policy (the
air-gapped arm runs with --network none; host-network arms sit under the
eval network lock). Landlock does not cover stat(2), so a name that is
already known can be probed for existence; it cannot be listed or read.
/proc is granted read (seal.py LINUX_RO). Landlock's ptrace restriction
hides only the /proc/<pid> files of a process outside the domain (the
driver) that need ptrace access (environ, mem, fd, maps, cwd, root);
/proc/<pid>/cmdline, stat and status stay readable, so the harness can read
the driver's argv (unit ids, task paths, flags; no key, which never reaches
argv). Hiding them needs the harness in its own PID namespace (docs/TODO.md;
hidepid does not help, driver and harness share a uid). Below ABI 6 signals
and abstract unix sockets are not scoped either: the harness (same uid) can
signal the driver. drive.py records which (harness.seal_signals_scoped) and
the board flags a row without it; neither is refused.

Fails closed: exit 125 with a message when Landlock is unavailable or a
rule cannot be added. Stdlib only, no repo imports (it runs with -I).
"""
from __future__ import annotations

import ctypes
import os
import sys

SYS = {"create": 444, "add": 445, "restrict": 446}      # the same on every arch
FS = {"exec": 1 << 0, "write": 1 << 1, "read": 1 << 2, "readdir": 1 << 3,
      "rmdir": 1 << 4, "rmfile": 1 << 5, "mkchar": 1 << 6, "mkdir": 1 << 7,
      "mkreg": 1 << 8, "mksock": 1 << 9, "mkfifo": 1 << 10, "mkblock": 1 << 11,
      "mksym": 1 << 12, "refer": 1 << 13, "truncate": 1 << 14, "ioctl": 1 << 15}
FILE_BITS = FS["exec"] | FS["write"] | FS["read"] | FS["truncate"] | FS["ioctl"]
RO_BITS = FS["exec"] | FS["read"] | FS["readdir"]
SCOPE_ABSTRACT_UNIX, SCOPE_SIGNAL = 1, 2


def abi(libc=None) -> int:
    if not sys.platform.startswith("linux"):
        return 0
    try:
        libc = libc or ctypes.CDLL(None, use_errno=True)
        v = libc.syscall(SYS["create"], None, ctypes.c_size_t(0), ctypes.c_uint32(1))
    except (OSError, AttributeError):
        return 0
    return v if v > 0 else 0


def handled_fs(v: int) -> int:
    h = 0
    for k in ("exec", "write", "read", "readdir", "rmdir", "rmfile", "mkchar", "mkdir",
              "mkreg", "mksock", "mkfifo", "mkblock", "mksym"):
        h |= FS[k]
    if v >= 2:
        h |= FS["refer"]
    if v >= 3:
        h |= FS["truncate"]
    if v >= 5:
        h |= FS["ioctl"]
    return h


def parse(argv: list[str]):
    ro, rw, adj, i = [], [], 1000, 0
    while i < len(argv):
        x = argv[i]
        if x == "--":
            return ro, rw, adj, argv[i + 1:]
        if x in ("--ro", "--rw", "--oom-score-adj") and i + 1 < len(argv):
            if x == "--ro":
                ro.append(argv[i + 1])
            elif x == "--rw":
                rw.append(argv[i + 1])
            else:
                adj = int(argv[i + 1])
            i += 2
            continue
        raise SystemExit(f"linux_seal: unexpected argument {x!r} (usage: [--ro P]... [--rw P]... -- CMD...)")
    raise SystemExit("linux_seal: no command (missing --)")


def die(msg: str) -> int:
    print(f"linux_seal: {msg}; refusing to run the harness unsealed", file=sys.stderr, flush=True)
    return 125


def main(argv: list[str]) -> int:
    ro, rw, adj, cmd = parse(argv)
    if not cmd:
        return die("empty command")
    libc = ctypes.CDLL(None, use_errno=True)
    v = abi(libc)
    if v < 1:
        return die("Landlock is unavailable on this kernel or blocked by seccomp")
    try:
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write(str(adj))
    except OSError as e:
        print(f"linux_seal: oom_score_adj not set ({e})", file=sys.stderr)
    handled = handled_fs(v)

    class Attr(ctypes.Structure):
        _fields_ = [("fs", ctypes.c_uint64), ("net", ctypes.c_uint64), ("scoped", ctypes.c_uint64)]

    class Beneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed", ctypes.c_uint64), ("fd", ctypes.c_int32)]

    attr, size = Attr(handled, 0, 0), 8
    if v >= 4:
        size = 16                      # net left 0: the container owns the network rule
    if v >= 6:
        attr.scoped = SCOPE_ABSTRACT_UNIX | SCOPE_SIGNAL
        size = 24
    rfd = libc.syscall(SYS["create"], ctypes.byref(attr), ctypes.c_size_t(size), ctypes.c_uint32(0))
    if rfd < 0:
        return die(f"landlock_create_ruleset: {os.strerror(ctypes.get_errno())}")
    o_path = getattr(os, "O_PATH", 0o10000000)
    rule = Beneath(0, -1)
    for paths, acc in ((ro, RO_BITS), (rw, handled)):
        for p in paths:
            try:
                fd = os.open(p, o_path | os.O_CLOEXEC)
            except OSError:
                continue                    # absent on this host: nothing to grant
            try:
                isdir = os.path.isdir(p)
                rule.allowed = (acc & handled) if isdir else (acc & handled & FILE_BITS)
                rule.fd = fd
                if libc.syscall(SYS["add"], ctypes.c_int(rfd), ctypes.c_int(1),
                                ctypes.byref(rule), ctypes.c_uint32(0)) != 0:
                    return die(f"landlock_add_rule {p!r}: {os.strerror(ctypes.get_errno())}")
            finally:
                os.close(fd)
    if libc.prctl(38, 1, 0, 0, 0) != 0:                     # PR_SET_NO_NEW_PRIVS
        return die(f"no_new_privs: {os.strerror(ctypes.get_errno())}")
    if libc.syscall(SYS["restrict"], ctypes.c_int(rfd), ctypes.c_uint32(0)) != 0:
        return die(f"landlock_restrict_self: {os.strerror(ctypes.get_errno())}")
    os.close(rfd)
    try:
        os.execvp(cmd[0], cmd)
    except OSError as e:
        print(f"linux_seal: exec {cmd[0]!r}: {e}", file=sys.stderr, flush=True)
        return 127
    return 0  # not reached


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
