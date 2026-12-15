#!/usr/bin/env python3
"""beast-den mode S (isolated): the holder side (milestone M6, optional).

Mode O (the default) runs the den's tmux server and every terminal's program
as the operator account. Mode S, chosen with `DEN_MODE=S` after the owner
has run `scripts/den/setup-isolated.sh --run` on the host, splits that into
two accounts the installer creates:

  beast-den-svc   owns the tmux server, its socket (/run/beast-den/, 0700)
                  and the den's control client. The server runs in the
                  system unit beast-den-tmux.service, which loads the
                  nftables fence before it starts and holds every program
                  under cgroup device, bind and address fences.
  beast-den-run   runs the programs. The server starts each one through
                  `sudo -n -u beast-den-run <prefix>/bin/den-run <tid> -- argv`,
                  the ONE command sudoers allows beast-den-svc to run as it.
                  nftables `meta skuid` lets it reach the loopback gate port
                  (and the ntfy port, if configured) and nothing else.

The operator's beast-chat (and scripts/den.sh) drive the server through
`sudo -n -u beast-den-svc <prefix>/bin/den-tmux <tmux args>`, a root-owned
wrapper that pins the tmux binary, the socket and the configuration and
passes `-N`, so a client call can never start an unfenced server. The
server itself is started only by the unit (`sudo -n systemctl start
beast-den-tmux.service`, the third and last sudoers line), never at boot.

Everything the programs run comes from root-owned paths: <prefix>
(/opt/beast-den/current, a root-owned read-only install) first, then
/usr/local/bin, /usr/bin and /bin. den-run checks that again, as
beast-den-run, before it execs anything.

What mode S does not cover (docs/BEAST_DEN_MODE_S.md): abstract unix
sockets, a disk quota (a manual step), and the watch-* recipes, which read
the operator's ledger and are refused in mode S.

Nothing here runs unless DEN_MODE=S. Stdlib only.
"""

from __future__ import annotations

import os
import stat
import subprocess
import time

import den

SVC_USER = "beast-den-svc"
RUN_USER = "beast-den-run"
DEFAULT_PREFIX = "/opt/beast-den/current"
DEFAULT_SOCKET = "/run/beast-den/tmux.sock"
DEFAULT_WORK = "/var/lib/beast-den/work"
UNIT = "beast-den-tmux.service"
SUDO = "/usr/bin/sudo"
SYSTEMCTL = "/usr/bin/systemctl"


def prefix() -> str:
    p = den.conf_value("DEN_S_PREFIX") or DEFAULT_PREFIX
    return p if os.path.isabs(p) else DEFAULT_PREFIX


def search_path() -> list:
    return [os.path.join(prefix(), "bin"), "/usr/local/bin", "/usr/bin", "/bin"]


def _trusted_uids() -> set:
    return {0}


def untrusted_reason(path: str, uids: set | None = None) -> str | None:
    """Why `path` may not be exec'd in mode S, or None.

    It must resolve to a regular executable file owned by root (uids), not
    writable by group or other, in directories that are all owned by root
    and not group- or other-writable: beast-den-run must not be able to swap
    what it runs. The same rule den-run applies, as beast-den-run."""
    uids = _trusted_uids() if uids is None else uids
    if not os.path.isabs(path or ""):
        return f"{path!r} is not an absolute path"
    real = os.path.realpath(path)
    try:
        st = os.stat(real)
    except OSError:
        return f"{path} does not exist"
    if not stat.S_ISREG(st.st_mode) or not os.access(real, os.X_OK):
        return f"{path} is not an executable file"
    if st.st_uid not in uids or st.st_mode & 0o022:
        return f"{real} is not root-owned and read-only"
    d = os.path.dirname(real)
    while True:
        try:
            dst = os.stat(d)
        except OSError:
            return f"{d} is unreadable"
        if dst.st_uid not in uids or dst.st_mode & 0o022:
            return f"{d} is not a root-owned directory others cannot write"
        if d == "/":
            return None
        d = os.path.dirname(d)


def which(name: str) -> str | None:
    """`name` on mode S's root-owned search path, or None."""
    if os.path.isabs(name):
        return name if untrusted_reason(name) is None else None
    if "/" in name:
        return None
    for d in search_path():
        cand = os.path.join(d, name)
        if os.path.isfile(cand) and untrusted_reason(cand) is None:
            return cand
    return None


def shell_argv() -> list:
    for sh in ("/bin/bash", "/usr/bin/bash", "/bin/sh"):
        if untrusted_reason(sh) is None:
            return [sh, "-l"] if sh.endswith("bash") else [sh]
    raise den.DenError("mode S: no root-owned shell found")


class IsolatedTmuxHolder(den.TmuxHolder):
    """The tmux backend in mode S: every tmux call goes through sudo to
    beast-den-svc's den-tmux wrapper, and every program starts as
    beast-den-run through den-run. The data path, the hub and the control
    client are the parent's, unchanged."""

    name = "tmux-s"

    def __init__(self, ddir: str | None = None, *, prefix_dir: str | None = None,
                 sudo: str = SUDO, server_sudo: str = SUDO,
                 socket: str | None = None, start_argv: list | None = None,
                 svc_user: str = SVC_USER, run_user: str = RUN_USER,
                 pause_after: int = 30) -> None:
        self.prefix = prefix_dir or prefix()
        self.sudo = sudo
        self.server_sudo = server_sudo
        self.svc_user = svc_user
        self.run_user = run_user
        self.start_argv = (list(start_argv) if start_argv is not None
                           else [sudo, "-n", SYSTEMCTL, "start", UNIT])
        super().__init__(ddir, tmux=os.path.join(self.prefix, "bin", "den-tmux"),
                         conf="(den-tmux pins it)", den_exec=os.path.join(
                             self.prefix, "bin", "den-run"),
                         pause_after=pause_after)
        self._sock = socket or DEFAULT_SOCKET

    @property
    def sock(self) -> str:                  # beast-den-svc's; never ours to check
        return self._sock

    def base_argv(self) -> list:
        return [self.sudo, "-n", "-u", self.svc_user, "--", self.tmux]

    def _pane_cmd(self, tid: str, argv: list) -> list:
        return [self.server_sudo, "-n", "-u", self.run_user, "--",
                self.den_exec, tid, "--"] + list(argv)

    def epoch(self) -> str | None:
        # The socket sits in beast-den-svc's 0700 directory: ask the server.
        cp = self._run("display-message", "-p", "-t", f"={den.HUB}:",
                       "#{start_time}", check=False)
        out = cp.stdout.decode().strip()
        return out if cp.returncode == 0 and out.isdigit() else None

    def start(self) -> str:
        """The server starts only inside its fenced unit, never from here:
        ask systemd (one fixed sudoers line) and wait for the hub."""
        ep = self.epoch()
        if ep:
            return ep
        if not self.start_argv:
            raise den.DenError(f"the isolated den is not running; start it with "
                               f"`sudo systemctl start {UNIT}`")
        try:
            cp = subprocess.run(self.start_argv, capture_output=True, timeout=30,
                                stdin=subprocess.DEVNULL, env=den.server_env(), cwd="/")
        except (OSError, subprocess.SubprocessError) as exc:
            raise den.DenError(f"could not start {UNIT}: {exc}") from exc
        end = time.monotonic() + 10
        while time.monotonic() < end:
            ep = self.epoch()
            if ep:
                return ep
            time.sleep(0.1)
        err = cp.stderr.decode("utf-8", "replace").strip()
        raise den.DenError(f"the isolated den did not start ({UNIT}): "
                           f"{err or cp.returncode}")


def problems() -> list:
    """What is missing for mode S on this host (doctor, and the den's own
    refusal message). [] when the install looks complete."""
    out = []
    p = prefix()
    for name in ("den-tmux", "den-run", "den-server-start"):
        why = untrusted_reason(os.path.join(p, "bin", name))
        if why:
            out.append(f"{name}: {why}")
    for f in ("/etc/sudoers.d/beast-den", f"/etc/systemd/system/{UNIT}"):
        if not os.path.exists(f):
            out.append(f"{f} is missing")
    return out
