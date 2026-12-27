#!/usr/bin/env python3
"""Pytest fixtures shared across the test suite."""

import os
import stat
import tempfile

import pytest

# --- host probes -------------------------------------------------------------
# Code under test asks the HOST what it is: evals/run_eval.py runs nvidia-smi
# and pgreps for a llama-server to stamp provenance, agents/artifact.py asks
# `tailscale serve status` who owns the tailnet name. Un-stubbed, a test's
# outcome depended on whether Max's stack was up while it ran, and a full run
# made real GPU queries and process-table scans on the rig. So for the whole
# session these three names resolve to stubs that answer "nothing here" (exit
# 1, no output) and record the call in $OPENBEAST_TEST_PROBE_LOG.
#
# A test that prepends its own stub dir to PATH still wins. A test that needs
# the real tool says so: @pytest.mark.host_probes.
HOST_PROBES = ("nvidia-smi", "pgrep", "tailscale")
_PROBE_DIR = tempfile.mkdtemp(prefix="ob-test-probes-")
_REAL_PATH = os.environ.get("PATH", "")


def _install_probe_stubs() -> None:
    log = os.path.join(_PROBE_DIR, "calls.log")
    for name in HOST_PROBES:
        f = os.path.join(_PROBE_DIR, "bin", name)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w") as fh:
            fh.write("#!/bin/sh\n"
                     f'echo "{name} $* [${{PYTEST_CURRENT_TEST:-?}}]" >> "${{OPENBEAST_TEST_PROBE_LOG:-/dev/null}}"\n'
                     "exit 1\n")
        os.chmod(f, os.stat(f).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    os.environ.setdefault("OPENBEAST_TEST_PROBE_LOG", log)   # a caller may keep the log
    os.environ["PATH"] = os.path.join(_PROBE_DIR, "bin") + os.pathsep + _REAL_PATH


_install_probe_stubs()

# --- eval host provisioning ----------------------------------------------------
# run_eval / profile / benchmark_all main() install missing eval toolchains
# (scripts/eval-host.sh setup: hundreds of MB into ~/.local/opt) and re-exec
# under the eval venv. A test run must never do either, so for the whole
# session provisioning is off: they only check and report. Tests of the
# provisioning itself (tests/test_eval_host.py) delete the variable and point
# the script at a temp prefix and a fake lock.
os.environ["OPENBEAST_EVAL_NO_PROVISION"] = "1"

# --- the eval-arm marker ---------------------------------------------------------
# evals/profile.py and evals/campaign.py hold agents/eval_lock.py's marker
# while an arm runs, in the checkout's .run/ and in ~/.local/state/openbeast/.
# A test run must never write either (a live den on this machine would read
# it), so for the whole session the marker goes to a temp file. Tests of the
# marker itself point OPENBEAST_EVAL_LOCK at their own paths.
_EVAL_LOCK_DIR = tempfile.mkdtemp(prefix="ob-test-evallock-")   # removed at unconfigure
os.environ["OPENBEAST_EVAL_LOCK"] = os.path.join(_EVAL_LOCK_DIR, "eval-arm.lock")

# --- the fixture locks -------------------------------------------------------------
# evals/run_eval.py's fixture_lock() keeps one flock file per /tmp/eval_* root in
# ~/.cache/openbeast/fixture-locks (or $OPENBEAST_FIXTURE_LOCK_DIR). A test of the
# lock itself must not create or hold files in the dir a live sweep uses, so for
# the session the default is a private temp dir (review U084-5). A test that runs
# a REAL unit's setup/cleanup (rm -rf /tmp/eval_<x>) must instead see a live sweep
# or prover on this host and refuse: it takes the lock in the real dir with
# live_fixture() below and is skipped while a unit holds the fixture (U084-1).
REAL_FIXTURE_LOCK_DIR = (os.environ.get("OPENBEAST_FIXTURE_LOCK_DIR")
                         or os.path.join(os.path.expanduser("~"), ".cache", "openbeast",
                                         "fixture-locks"))
_FIXTURE_LOCK_DIR = tempfile.mkdtemp(prefix="ob-test-fixturelocks-")  # 0700; removed at unconfigure
os.environ["OPENBEAST_FIXTURE_LOCK_DIR"] = _FIXTURE_LOCK_DIR


class live_fixture:
    """with live_fixture(run_eval, task): ... holds the task's fixture roots in
    the REAL lock dir, the one a sweep or prover on this host holds, without
    waiting; pytest.skip when one of them is in use. Use it around any test
    code that runs a real task's setup or cleanup."""

    def __init__(self, run_eval, task: dict):
        self.R, self.task, self.lk = run_eval, task, None

    def __enter__(self):
        saved = os.environ.get("OPENBEAST_FIXTURE_LOCK_DIR")
        os.environ["OPENBEAST_FIXTURE_LOCK_DIR"] = REAL_FIXTURE_LOCK_DIR
        try:      # the dir is read at __enter__ only; release needs only the fd
            self.lk = self.R.fixture_lock(self.task, wait=False, log=lambda *_: None)
            self.lk.__enter__()
        except self.R.FixtureBusy as e:
            pytest.skip(f"a live unit holds the fixture: {e}")
        finally:
            if saved is None:
                os.environ.pop("OPENBEAST_FIXTURE_LOCK_DIR", None)
            else:
                os.environ["OPENBEAST_FIXTURE_LOCK_DIR"] = saved
        return self.lk

    def __exit__(self, *exc):
        return self.lk.__exit__(*exc)

# --- the open tool server check ----------------------------------------------------
# evals/profile.py, campaign.py and benchmark_all.py refuse to start a measured
# arm while the host's tool server answers on 127.0.0.1:3001 with no keys
# (evals/seal_preflight.py, review X03-1). A test's outcome must not depend on
# whether that server runs on the machine, so the check is waived for the
# session; tests/test_seal_preflight.py deletes the variable.
os.environ["OPENBEAST_EVAL_ALLOW_OPEN_TOOLSERVER"] = "1"

# --- live-network tests are opt-in -------------------------------------------------
# A few tests (tests/test_tools.py's httpbin fetches, tests/test_fetch_guards.py's
# example.com pair) reach the internet. tests/run_tests.sh always defaulted
# them off, but a bare `python3 -m pytest tests/ -q` (the command AGENTS.md and
# docs/SELF_DEVELOPMENT.md give) ran them, so on an offline Spark they failed
# for reasons that are not regressions. conftest loads before any test module
# is collected, so their import-time skipIf sees this default.
# OPENBEAST_SKIP_NETWORK_TESTS=0 opts in.
os.environ.setdefault("OPENBEAST_SKIP_NETWORK_TESTS", "1")

# --- absolute wall-clock bounds are opt-in ------------------------------------------
# A bound like "all_cases() under 1.2 s" pins a speed-up on an idle host but
# fails on a loaded Mac or a rig running an arm, for reasons that are not
# regressions (review U084-6). Such checks run only with OPENBEAST_PERF_TESTS=1;
# a bound relative to another measurement taken in the same test stays on.

# --- real servers started by a test ----------------------------------------------
# A few tests start agents/chat_server.py or agents/artifact_server.py as a real
# process. Handed dict(os.environ), the child inherited the operator's live
# settings (OPENBEAST_CHAT_OPERATORS, *_NOTIFY_*, the inference URLs,
# BEAST_ARTIFACT, BEAST_DEN, DEN_*, OPENBEAST_BASH_WRAPPER...) whenever the shell
# had them exported: logins 404ed, a spawned job could reach the live
# llama-server, den expectations flipped (review U080-2). server_env() drops
# every OpenBeast setting EXCEPT the ones this file sets for the whole session,
# which a child must keep (the probe log, no provisioning, the temp eval-arm
# marker, the per-test tool audit file); the test then names what it wants.
SUITE_ENV_KEYS = frozenset({
    "OPENBEAST_TEST_PROBE_LOG", "OPENBEAST_EVAL_NO_PROVISION",
    "OPENBEAST_EVAL_LOCK", "OPENBEAST_EVAL_ALLOW_OPEN_TOOLSERVER",
    "OPENBEAST_SKIP_NETWORK_TESTS", "OPENBEAST_TOOL_AUDIT_PATH",
    "OPENBEAST_FIXTURE_LOCK_DIR",
})
_LIVE_ENV_PREFIXES = ("OPENBEAST_", "BEAST_", "DEN_")
_LIVE_ENV_NAMES = frozenset({"DASHBOARD_PORT"})


def server_env(extra=None) -> dict:
    """os.environ without the host's OpenBeast settings, plus `extra`."""
    env = {k: v for k, v in os.environ.items()
           if k in SUITE_ENV_KEYS
           or not (k.startswith(_LIVE_ENV_PREFIXES) or k in _LIVE_ENV_NAMES)}
    env.update(extra or {})
    return env


def free_port() -> int:
    """A loopback port that was free a moment ago. Bind-close-reuse can race
    another process, so a caller that starts a server on it retries once on a
    fresh port when the server never answers (review U080-14)."""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "host_probes: run with the real nvidia-smi / pgrep / tailscale "
                   "on PATH (the default is a stub that finds nothing)")
    config.addinivalue_line(
        "markers", "linux_only(reason): needs the Linux userland the rigs and Sparks run "
                   "(/proc, GNU stat/sed/grep -P, bash >= 4, ss); skipped elsewhere, so a Mac run's "
                   "baseline is 0 failed and any failure there is new")


# --- linux_only ------------------------------------------------------------------
# Some tests drive scripts written for the Linux hosts (they read /proc, call GNU
# `stat -c`, GNU sed, `grep -P`, bash 4 arrays under set -u, ss). On macOS they
# failed every run (~24 a run), so "25 failed" was the normal state and a real
# regression hid in the count (#317: 42 = 25 + 17 real). They run on Linux, in
# scripts/gate.sh --linux (on the Mac or the rig), and in tests/run_tests.sh on Linux.
_LINUX_USERLAND = None


def _linux_userland_missing() -> str:
    """'' when this host has the Linux userland, else what is missing."""
    global _LINUX_USERLAND
    if _LINUX_USERLAND is not None:
        return _LINUX_USERLAND
    import shutil
    import subprocess
    import sys
    miss = []
    if not sys.platform.startswith("linux"):
        miss.append(f"platform {sys.platform}")
    if not os.path.isdir("/proc/self"):
        miss.append("/proc")

    def ok(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
    r = ok(["stat", "--version"])
    if not r or "GNU" not in r.stdout:
        miss.append("GNU stat")
    r = ok(["sed", "--version"])
    if not r or "GNU" not in r.stdout:
        miss.append("GNU sed")
    r = ok(["grep", "-P", "x", "/dev/null"])
    if not r or r.returncode not in (0, 1):
        miss.append("grep -P")
    bash = shutil.which("bash")
    r = ok([bash, "-c", "echo ${BASH_VERSINFO[0]}"]) if bash else None
    if not r or not r.stdout.strip().isdigit() or int(r.stdout.strip()) < 4:
        miss.append("bash >= 4")
    _LINUX_USERLAND = ", ".join(miss)
    return _LINUX_USERLAND


def pytest_collection_modifyitems(config, items):
    marked = [it for it in items if it.get_closest_marker("linux_only")]
    if not marked:
        return
    missing = _linux_userland_missing()
    if not missing:
        return
    for it in marked:
        why = it.get_closest_marker("linux_only").kwargs.get("reason", "the Linux userland")
        it.add_marker(pytest.mark.skip(reason=f"linux_only ({why}): this host lacks {missing}"))


def pytest_unconfigure(config):
    import shutil
    shutil.rmtree(_PROBE_DIR, ignore_errors=True)
    shutil.rmtree(_EVAL_LOCK_DIR, ignore_errors=True)
    shutil.rmtree(_FIXTURE_LOCK_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def _host_probes(request, monkeypatch):
    """Opt out of the probe stubs for one test (@pytest.mark.host_probes)."""
    if request.node.get_closest_marker("host_probes"):
        stub = os.path.join(_PROBE_DIR, "bin")
        monkeypatch.setenv("PATH", os.pathsep.join(
            p for p in os.environ.get("PATH", "").split(os.pathsep) if p != stub))


@pytest.fixture
def cache_dir(tmp_path):
    """Provide an isolated cache directory for each test."""
    d = tmp_path / "cache"
    d.mkdir()
    return d


@pytest.fixture
def td(tmp_path):
    """Provide an isolated temp directory (alias used by health-recovery tests)."""
    return tmp_path


@pytest.fixture(autouse=True)
def _isolated_tool_audit(tmp_path, monkeypatch):
    """Every test gets its own tool-call audit file.

    agents/openapi_tools.py appends a row per call to the rig's REAL security
    audit trail (.run/tool-audit.jsonl) unless told otherwise, and the suite
    drives it with forged users, denied /bash probes and "../../etc" ids —
    thousands of fixture rows an operator could not tell from an attack. A
    test that wants to read the rows reads $OPENBEAST_TOOL_AUDIT_PATH.
    """
    monkeypatch.setenv("OPENBEAST_TOOL_AUDIT_PATH",
                       str(tmp_path / "tool-audit" / "tool-audit.jsonl"))


# --- the runner's ambient configuration ------------------------------------------
# agents/runner.py reads the checkout's openbeast.conf (_CONF_PATH: AGENT_MAX_TOKENS,
# REASONING_BUDGET, INFERENCE_THINKING) and a handful of env switches. On a
# configured rig, or from a shell that sourced conf.sh, those leaked into tests
# that assert exact request kwargs (test_runner_v2's seed tests gained an
# extra_body). Every test starts from "nothing configured": the conf points at
# an absent tmp file and the switches are unset. A test that needs one sets it
# with monkeypatch.setenv / setattr in its body (this fixture runs first).
_RUNNER_ENV = (
    "OPENBEAST_INFERENCE_THINKING", "OPENBEAST_REASONING_BUDGET", "REASONING_BUDGET",
    "OPENBEAST_AGENT_THINKING", "OPENBEAST_AGENT_SEED", "OPENBEAST_AGENT_MAX_TOKENS",
    "OPENBEAST_AGENT_FORCE_ACT", "OPENBEAST_AGENT_FORCE_ACT_AFTER",
    "OPENBEAST_AGENT_ACT_NUDGE", "OPENBEAST_AGENT_WALL_S", "OPENBEAST_AGENT_WALL_WARN",
    "OPENBEAST_AGENT_DONE_VERIFIED", "OPENBEAST_AGENT_ALGO_LINES",
    "OPENBEAST_AGENT_ENV_BLOCK",
)


@pytest.fixture(autouse=True)
def _hermetic_runner_conf(tmp_path, monkeypatch):
    import sys
    for k in _RUNNER_ENV:
        monkeypatch.delenv(k, raising=False)
    for name in ("runner", "agents.runner"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "_CONF_PATH"):
            monkeypatch.setattr(mod, "_CONF_PATH", tmp_path / "runner-conf" / "openbeast.conf")


# --- child subreaper ---------------------------------------------------------
# vlib.run_solution makes ITS CALLER a child subreaper on Linux, so a
# validator keeps its solution's orphans in view. Called in-process by the
# eval isolation tests, that turned the whole pytest process into a
# subreaper: every later test's orphaned grandchild became pytest's unreaped
# zombie, signal 0 still found it, and the reap tests in test_proc_hygiene,
# test_tools and test_steering failed only in a full, ordered run. Undo it
# after every test.
@pytest.fixture(autouse=True)
def _no_lingering_subreaper():
    yield
    import sys
    if not sys.platform.startswith("linux"):
        return
    mod = sys.modules.get("vlib")
    if mod is None or not getattr(mod, "_SUBREAPER", None):
        return
    try:
        import ctypes
        ctypes.CDLL(None).prctl(36, 0, 0, 0, 0)     # PR_SET_CHILD_SUBREAPER off
    except OSError:
        pass
    mod._SUBREAPER = None


# --- signal dispositions ----------------------------------------------------
# A handler called in-process can change the pytest process's own signal
# dispositions: the dashboard's SIGTERM handler (tests/test_dashboard_stop.py)
# sets SIGTERM to SIG_IGN, by design, before it saves and exits, and the test's
# exit_ returns. An ignored signal is inherited across fork and exec, so every
# later child the suite started ignored SIGTERM: terminate() timed out on the
# eval-arm holders (test_den_eval_interlock, test_eval_lock), stop_agent had to
# force-kill (test_hardening) and mcp_server.py kept an inherited SIG_IGN on
# purpose (test_mcp_server_stop). Twelve tests failed only in a full, ordered
# run, never alone, and looked like load. Put the dispositions back after
# every test.
_GUARDED_SIGNALS = ("SIGTERM", "SIGINT", "SIGHUP", "SIGQUIT", "SIGUSR1", "SIGUSR2",
                    "SIGCHLD", "SIGPIPE", "SIGXFSZ")   # not SIGALRM: pytest-timeout's own


@pytest.fixture(autouse=True)
def _restore_signal_dispositions():
    import signal
    import threading
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    saved = {}
    for name in _GUARDED_SIGNALS:
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                saved[sig] = signal.getsignal(sig)
            except (OSError, ValueError):
                pass
    yield
    for sig, handler in saved.items():
        if handler is None:      # installed outside Python: nothing to restore to
            continue
        try:
            if signal.getsignal(sig) is not handler:
                signal.signal(sig, handler)
        except (OSError, ValueError, TypeError):
            pass


# --- harness modules re-imported by a test ----------------------------------
# Several eval tests pop run_eval / cache from sys.modules, re-import them and
# point the fresh module at a temp tree (TASKS_DIR, RESULTS_DIR, CACHE_DIR)
# without undoing it. A later test that imports run_eval lazily then got that
# module and saw an empty task library (test_fast_suite failed in a full
# ordered run, never alone). Put the module objects back after every test.
_HARNESS_MODULES = ("run_eval", "cache", "suite_manifest", "scoring", "make_fast_suite",
                    "benchmark_all")


_HARNESS_PATHS = ("TASKS_DIR", "RESULTS_DIR", "SUITES_DIR", "CACHE_DIR", "STRIKES_DIR",
                  "REPO_DIR")


@pytest.fixture(autouse=True)
def _restore_harness_modules():
    # tests/prove_task.py --tasks-dir also sets run_eval.TASKS_DIR on the
    # shared module itself, so the path attributes are restored as well.
    import sys
    saved = {k: sys.modules.get(k) for k in _HARNESS_MODULES}
    paths = {k: {a: getattr(m, a) for a in _HARNESS_PATHS if hasattr(m, a)}
             for k, m in saved.items() if m is not None}
    yield
    for k, mod in saved.items():
        if mod is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = mod
            for a, v in paths[k].items():
                setattr(mod, a, v)
