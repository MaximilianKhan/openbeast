#!/usr/bin/env python3
"""The holder conformance suite, run against mode S's IsolatedTmuxHolder.

tests/test_den_holder_conformance.py is the suite any den backend must pass.
This module runs its holder-level tests unchanged against the isolated
holder (agents/den_isolated.py), over a tree staged by
scripts/den/setup-isolated.sh --stage with the test user as both accounts
and a fake `sudo` that only drops its own options. So every tmux call goes
through den-tmux (with -N), the server is started by den-server-start (the
unit's ExecStart), and every program runs through den-run.

Left out, because they build a plain TmuxHolder or check mode O's socket
directory by design: the T1 starter test, the T2 attach test, the server
configuration test and the stale control EOF test. tests/test_den_mode_s.py
covers mode S's own lifecycle.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_den_holder_conformance as conf  # noqa: E402  (skips loudly without tmux)
from test_den_holder_conformance import ddir, progs  # noqa: E402,F401
from test_den_mode_s import make_isolated  # noqa: E402

for _name in ("test_spawn_runs_argv_in_cwd_without_a_shell",
              "test_child_env_scrubbed_t6",
              "test_snapshot_and_send_exact_bytes",
              "test_resize_and_size",
              "test_events_raw_bytes_via_hub_t3",
              "test_exit_status_kept_on_exit",
              "test_kill_removes_terminal_and_hub_link",
              "test_epoch_lifecycle",
              "test_close_never_ends_terminals",
              "test_a_failed_link_leaves_no_orphan_session",
              "test_bad_ids_refused"):
    globals()[_name] = getattr(conf, _name)


#: The tests whose program is this interpreter (conf.PY): den-run execs only
#: a binary that it and every directory above it are owned by a trusted uid
#: and writable by nobody else, so they cannot pass where the interpreter
#: lives in a group-writable tree (Homebrew's /opt/homebrew/Cellar on a Mac).
PY_TESTS = ("test_spawn_runs_argv_in_cwd_without_a_shell", "test_child_env_scrubbed_t6",
            "test_snapshot_and_send_exact_bytes", "test_events_raw_bytes_via_hub_t3")


def den_run_refuses(path: str) -> str:
    """Why den-run (scripts/den/isolated/den-run.in, staged with the test
    uid trusted) would refuse to exec `path`, or ''."""
    trust = {0, os.geteuid()}
    p = os.path.realpath(path)
    while True:
        st = os.stat(p)
        if st.st_uid not in trust:
            return f"{p} is owned by uid {st.st_uid}"
        if st.st_mode & 0o022:
            return f"{p} is writable by group or others (mode {st.st_mode & 0o777:o})"
        if p == "/":
            return ""
        p = os.path.dirname(p)


@pytest.fixture()
def holder(ddir, request):  # noqa: F811
    if request.node.name in PY_TESTS:
        why = den_run_refuses(conf.PY)
        if why:
            pytest.skip(f"den-run refuses this interpreter as a den program: {why}")
    h = make_isolated(os.path.dirname(ddir), ddir)
    yield h
    h.close()
    h.stop_server()
