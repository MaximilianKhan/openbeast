#!/usr/bin/env python3
"""beast-den mode S (isolated, milestone M6): installer, templates, wrappers
and the holder, tested on this machine without root.

What runs here, on macOS or Linux, as the test user:

  * scripts/den/setup-isolated.sh: the dry run changes nothing, --run
    refuses off Linux or without root, stage-only overrides are refused
    without --stage, every value that lands in a root-owned file is
    validated, --print renders each file;
  * the sudoers template: `visudo -c -f` where visudo exists, plus a parser
    test that it allowlists exactly three commands, one per rule, and gives
    beast-den-run nothing;
  * the nftables template: a structural check (nft itself needs root and
    Linux; the installer runs `nft -c -f` before installing);
  * the unit template: the fences, and NO seccomp-based setting (each implies
    NoNewPrivileges=yes with User=, which would break sudo);
  * den-run and den-tmux, rendered into a staged tree with the test user as
    both accounts: the account check, the id check, the root-owned-binary
    rule (with and without the stage-only --trust-uid), symlink resolution,
    the environment it builds, no shell in between, and den-tmux refusing
    every global flag but -C;
  * IsolatedTmuxHolder end to end against real tmux, through a fake `sudo`
    that only drops its own options: the staged den-server-start is the
    "unit", den-tmux passes -N so a client never starts a server, and the
    holder conformance suite (tests/test_den_holder_conformance.py) runs
    against it unchanged;
  * den.py's switch: DEN_MODE=S picks the isolated holder, plans resolve
    root-owned binaries, watch-* is refused, the plan's sha moves.

What cannot run here and is a drill on the host (docs/BEAST_DEN_MODE_S.md):
the accounts, sudo itself, the nftables fence (`meta skuid`), the unit's
cgroup fences, a CUDA allocation failing as beast-den-run.
"""

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

import pytest

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
AGENTS = os.path.join(ROOT, "agents")
sys.path.insert(0, AGENTS)

import den  # noqa: E402
import den_isolated  # noqa: E402

SETUP = os.path.join(ROOT, "scripts", "den", "setup-isolated.sh")
ME = subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip()
UID = os.getuid()
BASH = "/bin/bash"

try:
    TMUX = den.find_tmux()
except den.DenError:
    TMUX = None
need_tmux = pytest.mark.skipif(TMUX is None, reason="needs tmux >= 3.2")


def _stage_tmux():
    """The tmux --stage links into the tree. Staging only checks `tmux -V`
    and links the file; den-run (the account check, the id check, the
    root-owned-binary rule, the environment) never runs it. So on a host
    without tmux (the rig's test container) those tests stage a stand-in
    that answers -V, instead of failing on "tmux not found"; the tests that
    really drive tmux keep @need_tmux."""
    if TMUX:
        return TMUX
    import atexit
    d = tempfile.mkdtemp(prefix="obs-faketmux-")
    atexit.register(shutil.rmtree, d, True)
    f = os.path.join(d, "tmux")
    with open(f, "w") as fh:
        fh.write('#!/bin/sh\n[ "$1" = "-V" ] && { echo "tmux 3.4"; exit 0; }\n'
                 'echo "stand-in tmux (tests/test_den_mode_s.py): no real tmux on this host" >&2\n'
                 'exit 1\n')
    os.chmod(f, 0o755)
    return f


STAGE_TMUX = _stage_tmux()


def setup(*args, env=None):
    e = dict(os.environ)
    e.pop("SUDO_USER", None)
    e.update(env or {})
    return subprocess.run([BASH, SETUP, *args], capture_output=True, text=True, env=e,
                          timeout=60)


def stage(root, *extra, trust=True):
    args = ["--stage", str(root), "--svc-user", ME, "--run-user", ME,
            "--operator", ME, "--socket", os.path.join(str(root), "run", "tmux.sock")]
    if trust:
        args += ["--trust-uid", str(UID)]
    args += ["--tmux", STAGE_TMUX]
    cp = setup(*args, *extra)
    assert cp.returncode == 0, cp.stderr
    return os.path.join(str(root), "opt")


@pytest.fixture(autouse=True)
def hermetic_conf(monkeypatch, tmp_path):
    """Every test starts from no openbeast.conf and no ambient den key:
    den.conf_value() reads OPENBEAST_<KEY>, then <KEY>, then the checkout's
    openbeast.conf, so a rig or Spark whose conf or shell sets DEN_S_PREFIX
    or DEN_MODE would otherwise change what these tests see. Each test sets
    only the keys it needs."""
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    for k in ("DEN_MODE", "DEN_BACKEND", "DEN_S_PREFIX"):
        monkeypatch.delenv(k, raising=False)
        monkeypatch.delenv("OPENBEAST_" + k, raising=False)


@pytest.fixture()
def short():
    d = tempfile.mkdtemp(prefix="obs-", dir="/tmp")
    yield d
    shutil.rmtree(d, ignore_errors=True)


# --- the installer -----------------------------------------------------------------

def test_dry_run_prints_every_step_and_changes_nothing(tmp_path):
    cp = setup("--operator", "alice", "--version", "v1", "--gate-port", "8090",
               env={"TMPDIR": str(tmp_path)})
    assert cp.returncode == 0, cp.stderr
    out = cp.stdout
    assert out.startswith("DRY RUN")
    for want in ("groupadd --system beast-den", "useradd --system", "passwd -l beast-den-svc",
                 "passwd -l beast-den-run", "usermod -aG beast-den alice",
                 "/opt/beast-den/v1/bin/den-run", "visudo -c -f", "/etc/sudoers.d/beast-den",
                 "nft -c -f", "beast-den-tmux.service", "systemctl daemon-reload",
                 "check sshd's configuration", "DEN_MODE=S", "(dry run: nothing was changed)"):
        assert want in out, want
    assert "systemctl enable" not in out and "systemctl start" not in out
    # the whole-config check takes a live drop-in out again on failure (C03-5)
    assert "visudo -c || { rm -f /etc/sudoers.d/beast-den; exit 1; }" in out
    assert not os.listdir(tmp_path)


def test_run_refuses_off_linux_or_without_root():
    cp = setup("--run", "--operator", "alice")
    assert cp.returncode == 2
    if sys.platform.startswith("linux") and os.geteuid() != 0:
        assert "needs root" in cp.stderr
    elif not sys.platform.startswith("linux"):
        assert "Linux" in cp.stderr


def test_uninstall_is_a_dry_run_too():
    cp = setup("--uninstall", "--purge")
    assert cp.returncode == 0
    assert cp.stdout.startswith("DRY RUN") and "nft delete table inet beast_den" in cp.stdout
    assert "userdel beast-den-run" in cp.stdout


@pytest.mark.parametrize("args,why", [
    (["--svc-user", "x"], "stage-only"),
    (["--trust-uid", "501"], "stage-only"),
    (["--prefix", "/tmp/x"], "stage-only"),
    (["--operator", "Bad;User"], "bad --operator"),
    (["--gate-port", "99999"], "port"),
    (["--ntfy-port", "x"], "port"),
    (["--mem-max", "2G"], "GiB"),
    (["--bind-allow", "any; rm"], "bind-allow"),
    (["--version", "current"], "version"),
    (["--version", "a/b"], "version"),
    (["--nope"], "unknown option"),
])
def test_bad_values_are_refused(args, why):
    cp = setup(*args)
    assert cp.returncode == 2 and why in cp.stderr, (args, cp.stderr)


def test_print_renders_each_file_without_placeholders_left():
    for what in ("sudoers", "nft", "unit", "sshd", "den-run", "den-tmux", "den-server-start"):
        cp = setup("--print", what, "--operator", "alice", "--mem-max", "2")
        assert cp.returncode == 0, (what, cp.stderr)
        left = set(re.findall(r"@[A-Z_]+@", cp.stdout))
        # The uids are only known once --run has made the accounts.
        assert left <= {"@RUN_UID@", "@SVC_UID@"}, (what, left)
    assert setup("--print", "bogus").returncode == 2


def test_stage_renders_the_install_tree(short):
    p = stage(short)
    for f in ("den-run", "den-tmux", "den-server-start"):
        st = os.stat(os.path.join(p, "bin", f))
        assert stat.S_IMODE(st.st_mode) == 0o755
    assert open(os.path.join(p, "share", "tmux.conf")).read() == \
        open(os.path.join(ROOT, "scripts", "den", "tmux.conf")).read()
    sud = os.path.join(short, "etc", "sudoers.d", "beast-den")
    assert stat.S_IMODE(os.stat(sud).st_mode) == 0o440


# --- sudoers ---------------------------------------------------------------------------

def _rules(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("Defaults"):
            continue
        m = re.match(r"^(\S+)\s+ALL=\((\S+)\)\s+NOPASSWD:\s+(.+)$", line)
        assert m, f"unexpected sudoers line: {line!r}"
        out.append(m.groups())
    return out


def test_sudoers_allowlists_one_command_per_rule():
    text = setup("--print", "sudoers", "--operator", "alice").stdout
    rules = _rules(text)
    assert rules == [
        ("alice", "beast-den-svc", "/opt/beast-den/current/bin/den-tmux"),
        ("beast-den-svc", "beast-den-run", "/opt/beast-den/current/bin/den-run"),
        ("alice", "root", "/usr/bin/systemctl start beast-den-tmux.service"),
    ]
    for _who, _as, cmd in rules:
        assert "," not in cmd and "*" not in cmd and "ALL" not in cmd
    assert not any(r[0] == "beast-den-run" for r in rules)
    assert "!requiretty" in text and "env_reset" in text


@pytest.mark.skipif(not shutil.which("visudo") and not os.path.exists("/usr/sbin/visudo"),
                    reason="no visudo on this host (the parser test above still runs)")
def test_sudoers_passes_visudo(tmp_path):
    visudo = shutil.which("visudo") or "/usr/sbin/visudo"
    f = tmp_path / "beast-den"
    f.write_text(setup("--print", "sudoers", "--operator", "alice").stdout)
    os.chmod(f, 0o440)
    cp = subprocess.run([visudo, "-c", "-f", str(f)], capture_output=True, text=True)
    assert cp.returncode == 0, cp.stdout + cp.stderr
    bad = tmp_path / "bad"
    bad.write_text("alice ALL=(x) NOPASSWD /bin/true\n")
    os.chmod(bad, 0o440)
    assert subprocess.run([visudo, "-c", "-f", str(bad)], capture_output=True).returncode != 0


# --- nftables -------------------------------------------------------------------------

def _nft(*extra):
    return setup("--print", "nft", *extra).stdout


def test_nft_fences_the_run_account_to_the_gate_port():
    text = _nft("--gate-port", "8090")
    body = "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))
    assert body.count("{") == body.count("}")
    assert "add table inet beast_den" in body and "delete table inet beast_den" in body
    assert re.search(r"type filter hook output priority filter; policy accept;", body)
    assert "meta skuid @RUN_UID@ jump den_run" in body
    assert "meta skuid @SVC_UID@ jump den_svc" in body
    accepts = [l.strip() for l in body.splitlines() if l.strip().endswith("accept")]
    assert accepts == ['oifname "lo" ip daddr 127.0.0.1 tcp dport 8090 accept']
    run_chain = body.split("chain den_run", 1)[1].split("}", 1)[0]
    assert run_chain.strip().splitlines()[-1].strip() == \
        "counter reject with icmpx type admin-prohibited"
    svc_chain = body.split("chain den_svc", 1)[1].split("}", 1)[0]
    assert "accept" not in svc_chain and "reject" in svc_chain


def test_ntfy_port_warns_that_it_allows_forged_pushes():
    # Review 2026-12-15: a loopback ntfy has no auth; the den can forge pushes.
    r = setup("--print", "nft", "--operator", "alice", "--gate-port", "8443",
              "--ntfy-port", "2586")
    assert r.returncode == 0 and "forge" in r.stderr and "DEN_NOTIFY_TOPIC" in r.stderr
    r = setup("--print", "nft", "--operator", "alice", "--gate-port", "8443")
    assert "forge" not in r.stderr


def test_nft_ntfy_port_is_the_only_extra():
    body = _nft("--gate-port", "8443", "--ntfy-port", "2586")
    accepts = [l.strip() for l in body.splitlines()
               if l.strip().endswith("accept") and not l.strip().startswith("#")]
    assert accepts == ['oifname "lo" ip daddr 127.0.0.1 tcp dport 8443 accept',
                       'oifname "lo" ip daddr 127.0.0.1 tcp dport 2586 accept']


# --- the unit --------------------------------------------------------------------------

#: Each implies NoNewPrivileges=yes under User=, which stops sudo.
NNP_IMPLYING = ("SystemCallFilter", "SystemCallArchitectures", "RestrictAddressFamilies",
                "RestrictNamespaces", "PrivateDevices", "ProtectKernelModules",
                "ProtectKernelLogs", "ProtectClock", "MemoryDenyWriteExecute",
                "RestrictRealtime", "RestrictSUIDSGID", "LockPersonality", "DynamicUser")


def _unit(*extra):
    text = setup("--print", "unit", "--operator", "alice", *extra).stdout
    kv = {}
    for line in text.splitlines():
        if line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        kv.setdefault(k, []).append(v)
    return text, kv


def test_unit_fences_and_never_breaks_sudo():
    text, kv = _unit("--mem-max", "2")
    assert kv["User"] == ["beast-den-svc"] and kv["Type"] == ["forking"]
    assert kv["ExecStartPre"] == ["+/usr/sbin/nft -f /opt/beast-den/current/etc/beast-den.nft"]
    assert kv["ExecStart"] == ["/opt/beast-den/current/bin/den-server-start"]
    assert kv["NoNewPrivileges"] == ["no"]
    for k in NNP_IMPLYING:
        assert k not in kv, f"{k} implies NoNewPrivileges and would break sudo"
    assert kv["DevicePolicy"] == ["closed"]
    assert all("nvidia" not in v and "dri" not in v for v in kv["DeviceAllow"])
    assert any("/dev/nvidiactl" in v for v in kv["InaccessiblePaths"])
    assert kv["SocketBindDeny"] == ["any"] and "SocketBindAllow" not in kv
    assert kv["IPAddressDeny"] == ["any"] and kv["IPAddressAllow"] == ["localhost"]
    assert kv["ProtectHome"] == ["yes"] and kv["ProtectSystem"] == ["strict"]
    assert kv["ProtectProc"] == ["invisible"]
    # Review 2026-12-15: /dev/shm and /dev/mqueue are not the host's
    assert kv["PrivateIPC"] == ["yes"]
    assert kv["TemporaryFileSystem"] == ["/dev/shm:size=64M,mode=1777"]
    assert any("/dev/mqueue" in v for v in kv["InaccessiblePaths"])
    # Review 2026-12-15: pathname unix sockets are not fenced by the
    # address settings; the host's control sockets are gone by path.
    paths = " ".join(kv["InaccessiblePaths"]).split()
    for sock in ("-/run/tailscale", "-/run/dbus", "-/run/docker.sock",
                 "-/run/containerd", "-/run/systemd/private"):
        assert sock in paths, sock
    assert kv["ProtectHome"] == ["yes"] and kv["PrivateTmp"] == ["yes"]   # /run/user, /tmp
    assert "/run/beast-den" not in " ".join(paths), "the den's own socket stays"
    assert kv["MemoryMax"] == ["2048M"] and kv["MemorySwapMax"] == ["0"]
    assert kv["RuntimeDirectoryMode"] == ["0700"] and kv["Restart"] == ["no"]
    assert "WantedBy" not in kv            # never at boot


def test_unit_bind_allow_only_when_asked():
    _, kv = _unit("--bind-allow", "tcp:49152-65535")
    assert kv["SocketBindAllow"] == ["tcp:49152-65535"]
    _, kv = _unit()
    assert "MemoryMax" not in kv


# --- den-run ----------------------------------------------------------------------------

TID = "d-1700000000-0123abcd"


def run_as_den_run(prefix, *argv, env=None, cwd=None):
    e = {"PATH": "/usr/bin:/bin", "TERM": "xterm-256color", "LANG": "C"}
    e.update(env or {})
    return subprocess.run([BASH, os.path.join(prefix, "bin", "den-run"), *argv],
                          capture_output=True, text=True, env=e, cwd=cwd, timeout=30)


def test_den_run_builds_its_own_environment(short):
    p = stage(short)
    cp = run_as_den_run(p, TID, "--", "/usr/bin/env",
                        env={"TMUX": "/x,1,0", "TMUX_PANE": "%1", "OPENBEAST_CHAT_KEY": "s",
                             "GATE_TOKEN": "s", "AWS_SECRET_ACCESS_KEY": "s",
                             "LD_PRELOAD": "/tmp/evil.so", "PYTHONPATH": "/tmp"})
    assert cp.returncode == 0, cp.stderr
    env = dict(l.split("=", 1) for l in cp.stdout.splitlines() if "=" in l)
    assert env["OPENBEAST_DEN_TERMINAL"] == TID
    assert env["CUDA_VISIBLE_DEVICES"] == ""
    assert env["HOME"] == os.path.join(short, "home-run")
    assert env["PATH"] == f"{p}/bin:/usr/local/bin:/usr/bin:/bin"
    for k in ("TMUX", "TMUX_PANE", "OPENBEAST_CHAT_KEY", "GATE_TOKEN",
              "AWS_SECRET_ACCESS_KEY", "LD_PRELOAD", "PYTHONPATH"):
        assert k not in env, k
    assert [k for k in env if k.startswith("OPENBEAST_")] == ["OPENBEAST_DEN_TERMINAL"]


def test_den_run_never_goes_through_a_shell(short, tmp_path):
    p = stage(short)
    cp = run_as_den_run(p, TID, "--", "/bin/echo", "$(touch pwned)", "a;b", "*",
                        cwd=str(tmp_path))
    assert cp.stdout == "$(touch pwned) a;b *\n"
    assert not (tmp_path / "pwned").exists()


@pytest.mark.parametrize("argv,why", [
    (["bad-id", "--", "/bin/echo"], "invalid terminal id"),
    ([TID, "--"], "no command"),
    ([TID, "--", "echo"], "absolute path"),
    ([TID, "--", "/no/such/bin"], "no such directory"),
    ([TID, "--", "/bin"], "not an executable file"),
])
def test_den_run_refusals(short, argv, why):
    p = stage(short)
    cp = run_as_den_run(p, *argv)
    assert cp.returncode == 64 and why in cp.stderr, cp.stderr


def test_den_run_refuses_a_binary_its_account_could_swap(short, tmp_path):
    p = stage(short, trust=False)         # only root is trusted, as on a host
    mine = tmp_path / "mybin"
    mine.write_text("#!/bin/sh\necho ran\n")
    os.chmod(mine, 0o755)
    cp = run_as_den_run(p, TID, "--", str(mine))
    assert cp.returncode == 64 and "not root-owned" in cp.stderr
    # A symlink from a root-owned-looking name still resolves to it.
    link = tmp_path / "link"
    os.symlink(str(mine), str(link))
    cp = run_as_den_run(p, TID, "--", str(link))
    assert cp.returncode == 64 and "not root-owned" in cp.stderr
    # A root-owned binary runs.
    assert run_as_den_run(p, TID, "--", "/bin/echo", "ok").stdout == "ok\n"


def test_den_run_refuses_a_root_binary_in_a_writable_directory(short, tmp_path):
    p = stage(short)                      # trusts the test user, so the DIR is the issue
    d = tmp_path / "loose"
    d.mkdir()
    shutil.copy("/bin/echo", d / "echo")
    os.chmod(d, 0o777)
    cp = run_as_den_run(p, TID, "--", str(d / "echo"), "x")
    assert cp.returncode == 64 and "others cannot write" in cp.stderr


def test_den_run_only_as_its_account(tmp_path, short):
    cp = setup("--stage", short, "--svc-user", ME, "--run-user", "nobody-else",
               "--trust-uid", str(UID), "--tmux", STAGE_TMUX)
    assert cp.returncode == 0, cp.stderr
    r = run_as_den_run(os.path.join(short, "opt"), TID, "--", "/bin/echo")
    assert r.returncode == 77 and "runs as nobody-else only" in r.stderr


# --- den-tmux ----------------------------------------------------------------------------

@need_tmux
@pytest.mark.parametrize("argv", [[], ["-S", "/tmp/x", "ls"], ["-L", "x", "ls"],
                                  ["-f", "/tmp/c", "ls"], ["-c", "touch /tmp/pwned"],
                                  ["-C", "-S", "/tmp/x", "ls"], ["-N", "ls"]])
def test_den_tmux_refuses_every_global_flag_but_C(short, argv):
    p = stage(short)
    cp = subprocess.run([BASH, os.path.join(p, "bin", "den-tmux"), *argv],
                        capture_output=True, text=True)
    assert cp.returncode == 64, (argv, cp.stderr)


@need_tmux
def test_den_tmux_only_as_its_account(short):
    setup("--stage", short, "--svc-user", "nobody-else", "--run-user", ME,
          "--tmux", TMUX)
    cp = subprocess.run([BASH, os.path.join(short, "opt", "bin", "den-tmux"), "ls"],
                        capture_output=True, text=True)
    assert cp.returncode == 77


# --- the holder, end to end ------------------------------------------------------------

FAKE_SUDO = """#!/bin/sh
# Test stand-in for sudo: drops -n, -u USER and --, then execs the rest.
while [ $# -gt 0 ]; do
  case "$1" in
    -n) shift ;;
    -u) shift 2 ;;
    --) shift; break ;;
    *) break ;;
  esac
done
exec "$@"
"""


def make_isolated(base, ddir=None, start=True):
    """An IsolatedTmuxHolder over a staged tree under `base` (short, /tmp)."""
    os.makedirs(base, exist_ok=True)
    p = os.path.join(base, "opt")
    if not os.path.exists(os.path.join(p, "bin", "den-run")):
        stage(base)
    sudo = os.path.join(base, "fake-sudo")
    if not os.path.exists(sudo):
        with open(sudo, "w") as fh:
            fh.write(FAKE_SUDO)
        os.chmod(sudo, 0o755)
    return den_isolated.IsolatedTmuxHolder(
        ddir or os.path.join(base, "den"), prefix_dir=p, sudo=sudo, server_sudo=sudo,
        socket=os.path.join(base, "run", "tmux.sock"),
        start_argv=[os.path.join(p, "bin", "den-server-start")] if start else [],
        svc_user=ME, run_user=ME)


@need_tmux
def test_isolated_holder_spawns_through_den_run(short, tmp_path):
    h = make_isolated(short)
    try:
        assert h.epoch() is None
        ep = h.start()
        assert ep and h.start() == ep
        tid = den.Registry.new_tid(ep, [])
        out = tmp_path / "env.txt"
        h.spawn(tid, ["/bin/sh", "-c", f'env > "{out}"; echo ready; sleep 30'], str(tmp_path))
        end = time.monotonic() + 10
        while not out.exists() and time.monotonic() < end:
            time.sleep(0.05)
        env = dict(l.split("=", 1) for l in out.read_text().splitlines() if "=" in l)
        assert env["OPENBEAST_DEN_TERMINAL"] == tid and env["CUDA_VISIBLE_DEVICES"] == ""
        assert "TMUX" not in env and env["HOME"].endswith("home-run")
        # The pane runs den-run's exec target, under the fake sudo: the
        # command tmux was given is sudo -u <run> den-run <tid> -- argv.
        cmd = h._run("display-message", "-p", "-t", f"={tid}:",
                     "#{pane_start_command}").stdout.decode()
        assert "den-run" in cmd and "-u" in cmd and tid in cmd
        assert b"ready" in h.snapshot(tid)
        assert tid in h.terminals()
        assert h.kill(tid) is True
    finally:
        h.close()
        h.stop_server()


@need_tmux
def test_a_client_call_never_starts_a_server(short):
    h = make_isolated(short)
    try:
        assert h.epoch() is None
        # What den.py would do without the unit: a plain new-session. -N refuses.
        cp = h._run("new-session", "-d", "-s", "x", "--", "/bin/sleep", "60", check=False)
        assert cp.returncode != 0
        assert h.epoch() is None and not os.path.exists(h.sock)
    finally:
        # Only does anything if -N regressed and a server did start.
        h.close()
        h.stop_server()


@need_tmux
def test_without_a_start_command_the_operator_is_told_how(short):
    h = make_isolated(short, start=False)
    with pytest.raises(den.DenError, match="systemctl start beast-den-tmux.service"):
        h.start()


# --- den.py's switch -----------------------------------------------------------------------

def test_mode_defaults_to_o_and_reads_s(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    for k in ("DEN_MODE", "OPENBEAST_DEN_MODE"):
        monkeypatch.delenv(k, raising=False)
    assert den.mode() == "O"
    for v, want in (("S", "S"), ("s", "S"), ("isolated", "S"), ("O", "O"), ("junk", "O")):
        monkeypatch.setenv("DEN_MODE", v)
        assert den.mode() == want, v
    conf = tmp_path / "openbeast.conf"
    conf.write_text("DEN_MODE=S  # isolated\n")
    monkeypatch.delenv("DEN_MODE")
    monkeypatch.setenv("OPENBEAST_CONF", str(conf))
    assert den.mode() == "S"


def test_default_holder_follows_the_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("DEN_MODE", "S")
    h = den.default_holder(str(tmp_path / "den"))
    assert isinstance(h, den_isolated.IsolatedTmuxHolder) and h.name == "tmux-s"
    assert h.sock == den_isolated.DEFAULT_SOCKET
    assert h.base_argv() == ["/usr/bin/sudo", "-n", "-u", "beast-den-svc", "--",
                             "/opt/beast-den/current/bin/den-tmux"]
    assert h._pane_cmd(TID, ["/bin/bash", "-l"]) == [
        "/usr/bin/sudo", "-n", "-u", "beast-den-run", "--",
        "/opt/beast-den/current/bin/den-run", TID, "--", "/bin/bash", "-l"]
    assert h.start_argv == ["/usr/bin/sudo", "-n", "/usr/bin/systemctl", "start",
                            "beast-den-tmux.service"]
    monkeypatch.setenv("DEN_S_PREFIX", "/opt/beast-den/v2")
    assert den.default_holder(str(tmp_path / "den")).prefix == "/opt/beast-den/v2"
    monkeypatch.setenv("DEN_S_PREFIX", "relative/path")
    assert den.default_holder(str(tmp_path / "den")).prefix == den_isolated.DEFAULT_PREFIX


def test_mode_s_refuses_the_herdr_backend(monkeypatch, tmp_path):
    """Mode S is built on tmux only: S with DEN_BACKEND=herdr is refused,
    never run as either one."""
    monkeypatch.setenv("DEN_MODE", "S")
    monkeypatch.setenv("DEN_BACKEND", "herdr")
    with pytest.raises(den.DenError, match="tmux only"):
        den.make_holder(str(tmp_path / "den"))
    monkeypatch.setenv("DEN_BACKEND", "tmux")
    assert isinstance(den.make_holder(str(tmp_path / "den")), den_isolated.IsolatedTmuxHolder)


@need_tmux
def test_mode_o_is_unchanged(monkeypatch, tmp_path):
    monkeypatch.delenv("DEN_MODE", raising=False)
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    h = den.default_holder(str(tmp_path / "den"))
    assert type(h) is den.TmuxHolder
    assert h._pane_cmd(TID, ["/bin/sh"]) == [den.DEN_EXEC, TID, "--", "/bin/sh"]


def test_mode_s_plans(monkeypatch, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    monkeypatch.setenv("DEN_WORK_ROOTS", str(work))
    monkeypatch.delenv("DEN_MODE", raising=False)
    o = den.plan_terminal("shell", cwd=str(work))
    monkeypatch.setenv("DEN_MODE", "S")
    s = den.plan_terminal("shell", cwd=str(work))
    assert s["argv"][0] in ("/bin/bash", "/usr/bin/bash", "/bin/sh")
    assert den_isolated.untrusted_reason(s["argv"][0]) is None
    assert s["sha256"] != o["sha256"]
    for r in ("watch-job", "watch-session"):
        with pytest.raises(den.DenError, match="mode S"):
            den.plan_terminal(r, "abc")
    # OpenCode must come from a root-owned path: the operator's ~/.opencode
    # is not one, so S says it is not installed rather than run it.
    fake = tmp_path / "bin" / "opencode"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\n")
    os.chmod(fake, 0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}:{os.environ['PATH']}")
    if not den_isolated.which("opencode"):
        with pytest.raises(den.DenError, match="not installed"):
            den.plan_terminal("opencode", cwd=str(work))
    # The work root default moves to the isolated work directory.
    monkeypatch.delenv("DEN_WORK_ROOTS")
    assert den.work_roots() == [os.path.realpath("/var/lib/beast-den/work")]


def test_untrusted_reason(tmp_path):
    assert den_isolated.untrusted_reason("/bin/sh") is None
    assert "absolute" in den_isolated.untrusted_reason("sh")
    f = tmp_path / "x"
    f.write_text("#!/bin/sh\n")
    os.chmod(f, 0o755)
    assert "root-owned" in den_isolated.untrusted_reason(str(f))
    assert "does not exist" in den_isolated.untrusted_reason(str(tmp_path / "nope"))
    assert den_isolated.which("sh") in ("/bin/sh", "/usr/bin/sh")
    assert den_isolated.which("../sh") is None


def test_problems_lists_a_missing_install(monkeypatch, tmp_path):
    monkeypatch.setenv("DEN_S_PREFIX", str(tmp_path / "nowhere"))
    probs = den_isolated.problems()
    assert any("den-tmux" in p for p in probs) and any("den-run" in p for p in probs)
