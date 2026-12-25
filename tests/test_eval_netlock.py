"""scripts/eval-netlock.sh: the eval-host containers' loopback-only network rule.

No root, no nftables, no docker: fake nft / docker / systemctl / systemd-run
clients record what they are asked, and a fake /proc gives the containers'
cgroups. What is held here: the ruleset (loopback accepted, the rest refused,
only for sockets in @locked), one atomic transaction per sync with the table
when it is (re)loaded, the cgroup depth check, the status verdict, install
never locking a running arm (a transient unit waits), and the probe using the
eval-host docker flags under a label the launchers do not watch. The ruleset
itself was exercised with real nft in an isolated network namespace on the rig
(docs/MODEL_CAMPAIGN.md, "Network: loopback only").
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "eval-netlock.sh"
BASH = "/bin/bash" if os.path.exists("/bin/bash") else shutil.which("bash")

ID_A = "a" * 64
ID_B = "b" * 64


@pytest.fixture
def rig(tmp_path):
    """Fake clients and a fake /proc. Returns (env, tmp_path)."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    proc = tmp_path / "proc"
    for pid, cid in ((101, ID_A), (202, ID_B)):
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "cgroup").write_text(f"0::/system.slice/docker-{cid}.scope\n")
    # a live pid for --after-pid, starttime field 22 = 4242
    (proc / "555").mkdir()
    (proc / "555" / "stat").write_text("555 (bash) S " + " ".join(["0"] * 18) + " 4242 0 0\n")

    def tool(name, body):
        p = bin_ / name
        p.write_text("#!/bin/bash\n" + body)
        p.chmod(0o755)
        return p

    # docker: `ps` lists $FAKE_IDS for the eval-host label only; inspect maps id -> pid
    tool("docker", f"""
echo "$*" >> {tmp_path}/docker.log
case "$1" in
  ps) [[ "$*" == *"label=openbeast.eval-host=1"* ]] && for i in $FAKE_IDS; do echo $i; done; exit 0 ;;
  inspect) case "$4" in {ID_A}) echo 101 ;; {ID_B}) echo 202 ;; *) exit 1 ;; esac ;;
  images) echo openbeast-eval-host:testtag ;;
  run) exit 0 ;;
esac
""")
    tool("nft", f'echo "ARGS $*" >> {tmp_path}/nft.log; [ "$1" = -f ] && cat >> {tmp_path}/nft.log; '
                f'echo "--END--" >> {tmp_path}/nft.log; exit ${{FAKE_NFT_RC:-0}}\n')
    tool("systemctl", f'echo "$*" >> {tmp_path}/systemctl.log; '
                      f'[ "$1" = is-active ] && {{ echo ${{FAKE_ACTIVE:-active}}; exit 0; }}; exit 0\n')
    tool("systemd-run", f'echo "$*" >> {tmp_path}/systemd-run.log; exit 0\n')
    env = {
        "PATH": f"{bin_}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "NFT": str(bin_ / "nft"), "DOCKER": str(bin_ / "docker"),
        "SYSTEMCTL": str(bin_ / "systemctl"), "SYSTEMD_RUN": str(bin_ / "systemd-run"),
        "NETLOCK_PROC": str(proc), "NETLOCK_RUN_DIR": str(tmp_path / "run"),
        "NETLOCK_SBIN": str(tmp_path / "sbin" / "openbeast-eval-netlock"),
        "NETLOCK_UNIT_DIR": str(tmp_path / "units"),
        "NETLOCK_FAKE_ROOT": "1", "FAKE_IDS": "",
        "NETLOCK_MODEL_PORTS": "8091", "NETLOCK_LOOPBACK_DENY": "3000 3001 8888",
    }
    (tmp_path / "sbin").mkdir()
    (tmp_path / "units").mkdir()
    return env, tmp_path


def run(args, env, **extra):
    e = dict(env)
    e.update(extra)
    return subprocess.run([BASH, str(SCRIPT), *args], capture_output=True, text=True,
                          env=e, stdin=subprocess.DEVNULL, timeout=60)


def read(p: Path) -> str:
    return p.read_text() if p.exists() else ""


# ---- the ruleset -----------------------------------------------------------------------------

LOCK_ENV = {"PATH": "/usr/bin:/bin", "NETLOCK_MODEL_PORTS": "8091",
            "NETLOCK_LOOPBACK_DENY": "3000 3001 8888"}


def test_rules_lock_only_sockets_in_the_set_and_allow_only_loopback():
    out = subprocess.run([BASH, str(SCRIPT), "rules"], capture_output=True, text=True,
                         env=LOCK_ENV, check=True).stdout
    # replaces the table as a whole: declare, delete, define (one file = one transaction)
    assert out.splitlines()[:3] == ["table inet openbeast_evalnet",
                                    "delete table inet openbeast_evalnet",
                                    "table inet openbeast_evalnet {"]
    assert "typeof socket cgroupv2 level 2" in out
    assert "type filter hook output priority filter; policy accept;" in out
    assert "socket cgroupv2 level 2 @locked jump confine" in out
    confine = out.split("chain confine {", 1)[1]
    lines = [ln.strip() for ln in confine.splitlines() if ln.strip() and ln.strip() != "}"]
    # X03-1: the stack's own services are refused BEFORE loopback is accepted
    assert lines[0].startswith("ip daddr 127.0.0.0/8 tcp dport { 3000, 3001, 8888 } counter reject with tcp reset")
    assert lines[1].startswith("ip6 daddr ::1 tcp dport { 3000, 3001, 8888 } counter reject with tcp reset")
    assert lines[2] == 'oifname "lo" ip daddr 127.0.0.0/8 accept'
    assert lines[3] == 'oifname "lo" ip6 daddr ::1 accept'
    # refuse (fail at once), never a silent drop that hangs a call until its timeout
    assert lines[4].startswith("meta l4proto tcp counter reject with tcp reset")
    assert lines[5].startswith("counter reject with icmpx admin-prohibited")
    assert len(lines) == 6
    assert "8091" not in confine          # the model port stays open
    assert " drop" not in confine
    # no chain hooks anything but output: forwarding, docker's bridges and inbound are untouched
    assert out.count("hook ") == 1


def test_allow_pairs_go_before_the_refusals_and_are_validated(rig):
    env, _ = rig
    out = run(["rules"], env, NETLOCK_ALLOW="192.0.2.10:18080").stdout
    confine = out.split("chain confine {", 1)[1]
    assert confine.index("ip daddr 192.0.2.10 tcp dport 18080 accept") < confine.index("reject with tcp reset comment \"eval-host tcp: not loopback")
    # the stack-service refusals only match loopback addresses, so an allowed remote pair is unaffected
    assert confine.index("a stack service on loopback") < confine.index("ip daddr 192.0.2.10")
    bad = run(["rules"], env, NETLOCK_ALLOW="example.com:80")
    assert bad.returncode != 0 and "not IPv4:PORT" in bad.stderr
    assert run(["rules"], env, NETLOCK_LEVEL="x").returncode != 0


# ---- the stack's loopback services (X03-1) ---------------------------------------------------

def test_no_model_port_or_a_model_port_in_the_deny_list_refuses_to_lock(rig):
    env, _ = rig
    r = run(["rules"], env, NETLOCK_MODEL_PORTS="")
    assert r.returncode != 0 and "NETLOCK_MODEL_PORTS is empty" in r.stderr
    r = run(["rules"], env, NETLOCK_LOOPBACK_DENY="3001 8091")
    assert r.returncode != 0 and "both a model port and a refused stack port" in r.stderr
    assert run(["rules"], env, NETLOCK_LOOPBACK_DENY="3001 x").returncode != 0
    assert run(["rules"], env, NETLOCK_MODEL_PORTS="70000").returncode != 0


def test_the_deny_list_is_read_from_conf_with_the_model_port_exempt(rig):
    env, _ = rig
    e = dict(env)
    e.pop("NETLOCK_LOOPBACK_DENY")
    for k in [k for k in os.environ if k.startswith(("OPENBEAST_", "BEAST_VIDEO"))]:
        e.pop(k, None)
    r = run(["rules"], e, NETLOCK_MODEL_PORTS="8080")
    assert r.returncode == 0, r.stderr
    rule = [ln for ln in r.stdout.splitlines() if "ip daddr 127.0.0.0/8 tcp dport" in ln][0]
    ports = {int(p) for p in rule.split("{", 1)[1].split("}", 1)[0].replace(",", " ").split()}
    assert {3000, 3001, 8888, 3003} <= ports        # WebUI, the tool server, SearXNG, beast-chat
    assert 8080 not in ports                        # the model port (llama-server here)
    # a model port that is a service port: refused, never "exempted"
    r = run(["rules"], e, NETLOCK_MODEL_PORTS="3001")
    assert r.returncode != 0 and "tool_server" in r.stderr
    # no checkout to read it from (the installed copy) and no list: refused
    r = run(["rules"], e, NETLOCK_STACK_PORTS_PY="/nonexistent/stack_ports.py")
    assert r.returncode != 0 and "NETLOCK_LOOPBACK_DENY is empty" in r.stderr


# ---- apply / sync ----------------------------------------------------------------------------

def test_apply_loads_table_and_elements_in_one_transaction(rig):
    env, tmp = rig
    r = run(["apply"], env, FAKE_IDS=f"{ID_A} {ID_B}")
    assert r.returncode == 0, r.stderr
    tx = read(tmp / "nft.log").split("--END--")[0]
    assert tx.startswith("ARGS -f -")
    assert "delete table inet openbeast_evalnet" in tx
    assert tx.index("chain confine") < tx.index("flush set inet openbeast_evalnet locked")
    assert (f'add element inet openbeast_evalnet locked {{ "system.slice/docker-{ID_A}.scope", '
            f'"system.slice/docker-{ID_B}.scope" }}') in tx
    state = read(tmp / "run" / "state").split()
    assert state[1:] == [ID_A[:12], ID_B[:12]]


def test_sync_alone_does_not_reload_the_table(rig):
    env, tmp = rig
    assert run(["sync"], env, FAKE_IDS=ID_A).returncode == 0
    tx = read(tmp / "nft.log")
    assert "delete table" not in tx and "chain confine" not in tx
    assert "flush set inet openbeast_evalnet locked" in tx
    assert f"docker-{ID_A}.scope" in tx


def test_sync_with_no_container_empties_the_set(rig):
    env, tmp = rig
    assert run(["sync"], env).returncode == 0
    tx = read(tmp / "nft.log")
    assert "flush set inet openbeast_evalnet locked" in tx and "add element" not in tx


def test_wrong_cgroup_depth_is_refused_not_ignored(rig):
    env, tmp = rig
    r = run(["sync"], env, FAKE_IDS=ID_A, NETLOCK_LEVEL="3")
    assert r.returncode == 2
    assert "UNLOCKABLE" in r.stdout
    assert read(tmp / "nft.log") == ""


def test_nft_failure_is_retried_then_reported(rig):
    env, tmp = rig
    r = run(["sync"], env, FAKE_IDS=ID_A, FAKE_NFT_RC="1")
    assert r.returncode != 0
    assert "SYNC FAILED" in r.stdout and "nft refused" in r.stdout
    assert read(tmp / "nft.log").count("--END--") == 10


def test_root_is_required_for_changes(rig):
    env, _ = rig
    e = dict(env)
    e.pop("NETLOCK_FAKE_ROOT")
    if os.geteuid() == 0:
        pytest.skip("running as root")
    for cmd in (["apply"], ["sync"], ["watch"], ["revert"], ["install"], ["uninstall"]):
        r = run(cmd, e)
        assert r.returncode != 0 and "needs root" in r.stderr, cmd


# ---- install / wait-start / revert -----------------------------------------------------------

def test_install_never_starts_the_watcher_directly(rig):
    env, tmp = rig
    r = run(["install", "--after-pid", "555"], env)
    assert r.returncode == 0, r.stderr
    unit = read(tmp / "units" / "openbeast-evalnet.service")
    assert f"ExecStart={env['NETLOCK_SBIN']} watch" in unit
    assert "Restart=always" in unit and "WantedBy=multi-user.target" in unit
    # the installed copy has no checkout: the unit carries the model ports and the deny list
    env_ = unit_environment(unit)
    assert env_["NETLOCK_MODEL_PORTS"] == "8091"
    assert env_["NETLOCK_LOOPBACK_DENY"] == "3000 3001 8888"
    assert Path(env["NETLOCK_SBIN"]).is_file()
    sc = read(tmp / "systemctl.log")
    assert "enable openbeast-evalnet.service" in sc
    assert "start openbeast-evalnet.service" not in sc
    run_log = read(tmp / "systemd-run.log")
    assert "--unit=openbeast-evalnet-arm" in run_log
    assert run_log.strip().endswith("wait-start 555 4242")


def unit_environment(unit: str) -> dict[str, str]:
    """The environment systemd builds from a unit's Environment= lines: each line is a
    whitespace-separated list of assignments, double quotes group words (shlex is close
    enough for the quoted values the script writes), and a word that is not NAME=VALUE
    with a valid name is dropped, as systemd drops it with a warning."""
    out: dict[str, str] = {}
    for ln in unit.splitlines():
        if not ln.startswith("Environment="):
            continue
        for word in shlex.split(ln[len("Environment="):]):
            name, sep, value = word.partition("=")
            if sep and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                out[name] = value
    return out


def test_unit_keeps_every_label_and_allow_pair(rig):
    """U066-1 / C03-2: unquoted, systemd kept only the first label (so the probe was never
    locked by the installed unit) and only the first NETLOCK_ALLOW pair."""
    env, tmp = rig
    r = run(["install"], env, NETLOCK_ALLOW="192.0.2.10:18080 192.0.2.11:18080")
    assert r.returncode == 0, r.stderr
    unit = read(tmp / "units" / "openbeast-evalnet.service")
    env_lines = [ln for ln in unit.splitlines() if ln.startswith("Environment=")]
    assert len(env_lines) == 5
    for ln in env_lines:
        assert re.fullmatch(r'Environment="NETLOCK_[A-Z_]+=[^"\\%]*"', ln), ln
    got = unit_environment(unit)
    assert got["NETLOCK_LABELS"] == "openbeast.eval-host=1 openbeast.eval-netlock-probe=1"
    assert got["NETLOCK_ALLOW"] == "192.0.2.10:18080 192.0.2.11:18080"
    assert got["NETLOCK_LEVEL"] == "2"


@pytest.mark.parametrize("bad", ['a"b=1', "a\\b=1", "a%nb=1"])
def test_unit_refuses_values_systemd_would_rewrite(rig, bad):
    env, tmp = rig
    r = run(["install"], env, NETLOCK_LABELS=bad)
    assert r.returncode != 0 and "not writing the unit" in r.stderr
    # nothing half-installed: neither the unit nor the copy
    assert not (tmp / "units" / "openbeast-evalnet.service").exists()
    assert not Path(env["NETLOCK_SBIN"]).exists()


def test_install_reads_the_start_time_past_a_comm_with_spaces(rig):
    """U066-12: field 22 counted from the end of the comm, not awk's $22."""
    env, tmp = rig
    (tmp / "proc" / "556").mkdir()
    (tmp / "proc" / "556" / "stat").write_text(
        "556 (tmp ux: (server)) S " + " ".join(["0"] * 18) + " 4343 0 0\n")
    r = run(["install", "--after-pid", "556"], env)
    assert r.returncode == 0, r.stderr
    assert read(tmp / "systemd-run.log").strip().endswith("wait-start 556 4343")


# ---- the watcher's docker events format (U034-8, U022-15) ------------------------------------

# A container start event as Docker 29 (API 1.52) sends it: no legacy status / id / from.
DOCKER29_EVENT = json.loads("""{
  "Type": "container", "Action": "start",
  "Actor": {"ID": "%s", "Attributes": {"image": "openbeast-eval-host:t", "openbeast.eval-host": "1"}},
  "scope": "local", "time": 1766600000, "timeNano": 1766600000000000000
}""" % ID_A)


def render_go_fields(template: str, msg: dict) -> str:
    """Render a template made only of {{.Field.Sub}} actions the way text/template does
    against the message: an unknown field is an error (docker then ends the stream)."""
    def field(m):
        v = msg
        for part in m.group(1).split("."):
            if not isinstance(v, dict) or part not in v:
                raise KeyError(f"can't evaluate field {part}")
            v = v[part]
        return str(v)
    rest = re.sub(r"\{\{\s*\.([A-Za-z][A-Za-z0-9_.]*)\s*\}\}", field, template)
    assert "{{" not in rest, f"template has an action this renderer does not model: {template}"
    return rest


def events_format() -> str:
    m = re.search(r"^EVENTS_FORMAT='([^']*)'$", SCRIPT.read_text(), re.M)
    assert m, "EVENTS_FORMAT not found"
    return m.group(1)


def test_watcher_events_format_renders_against_a_docker29_event():
    fmt = events_format()
    assert render_go_fields(fmt, DOCKER29_EVENT) == f"start {ID_A}"
    # the old format is what broke: Docker 29 has no .Status (nor .ID) on an event
    with pytest.raises(KeyError):
        render_go_fields("{{.Status}} {{.ID}}", DOCKER29_EVENT)
    # the watcher really passes it to docker events
    text = SCRIPT.read_text()
    assert '--format "$EVENTS_FORMAT"' in text
    assert "{{.Status}}" not in text


def test_install_without_pid_still_waits_for_running_arms(rig):
    env, tmp = rig
    assert run(["install"], env).returncode == 0
    assert read(tmp / "systemd-run.log").strip().endswith("wait-start 0 0")
    assert run(["install", "--after-pid", "999999"], env).returncode != 0


def test_wait_start_starts_the_unit_when_nothing_runs(rig):
    env, tmp = rig
    r = run(["wait-start", "0", "0"], env)
    assert r.returncode == 0, r.stderr
    assert "start openbeast-evalnet.service" in read(tmp / "systemctl.log")


def test_wait_start_ignores_a_reused_pid(rig):
    env, tmp = rig
    # pid 555 exists but with another starttime: a different process, so not waited for
    r = run(["wait-start", "555", "1"], env)
    assert r.returncode == 0
    assert "start openbeast-evalnet.service" in read(tmp / "systemctl.log")


def test_revert_deletes_the_table_and_stops_both_units(rig):
    env, tmp = rig
    (tmp / "run").mkdir()
    (tmp / "run" / "state").write_text("1 x\n")
    assert run(["revert"], env).returncode == 0
    assert "ARGS delete table inet openbeast_evalnet" in read(tmp / "nft.log")
    sc = read(tmp / "systemctl.log")
    assert "stop openbeast-evalnet-arm.service" in sc and "stop openbeast-evalnet.service" in sc
    assert not (tmp / "run" / "state").exists()


# ---- status / probe --------------------------------------------------------------------------

def _state(tmp, ids, age=0):
    import time
    (tmp / "run").mkdir(exist_ok=True)
    (tmp / "run" / "state").write_text(f"{int(time.time()) - age} {' '.join(i[:12] for i in ids)}\n")


def test_status_ok_when_every_running_container_is_locked(rig):
    env, tmp = rig
    _state(tmp, [ID_A])
    r = run(["status"], env, FAKE_IDS=ID_A)
    assert r.returncode == 0, r.stdout
    assert f"container {ID_A[:12]}: LOCKED" in r.stdout


def test_status_flags_an_unlocked_container_a_stale_sync_and_a_stopped_unit(rig):
    env, tmp = rig
    _state(tmp, [ID_A])
    r = run(["status"], env, FAKE_IDS=f"{ID_A} {ID_B}")
    assert r.returncode == 1 and f"container {ID_B[:12]}: NOT LOCKED" in r.stdout
    _state(tmp, [ID_A], age=1000)
    r = run(["status"], env, FAKE_IDS=ID_A)
    assert r.returncode == 1 and "STALE" in r.stdout
    _state(tmp, [ID_A])
    assert run(["status"], env, FAKE_IDS=ID_A, FAKE_ACTIVE="inactive").returncode == 1
    (tmp / "run" / "state").unlink()
    r = run(["status"], env)
    assert r.returncode == 1 and "not active" in r.stdout


def test_probe_uses_the_eval_host_flags_under_its_own_label(rig):
    env, tmp = rig
    assert run(["probe", "--serve", "127.0.0.1:18080"], env).returncode == 0
    argv = [ln for ln in read(tmp / "docker.log").splitlines() if ln.startswith("run ")][0]
    for flag in ("--rm", "--init", "--network host", "--cap-drop ALL", "--security-opt no-new-privileges",
                 "--label openbeast.eval-netlock-probe=1", "openbeast-eval-host:testtag"):
        assert flag in argv, flag
    # never the launchers' label: wave/xh launchers refuse to start while one runs
    assert "openbeast.eval-host=1" not in argv
    assert read(tmp / "docker.log").rstrip().endswith("127.0.0.1:18080")  # the program spans lines


def test_the_probe_label_is_locked_by_default():
    text = SCRIPT.read_text()
    assert 'LABELS="${NETLOCK_LABELS:-openbeast.eval-host=1 openbeast.eval-netlock-probe=1}"' in text


def test_help_and_unknown_command(rig):
    env, _ = rig
    h = run(["help"], env)
    assert h.returncode == 0 and "loopback only" in h.stdout
    assert run(["bogus"], env).returncode == 2
