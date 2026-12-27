#!/usr/bin/env python3
"""beast-den registry, recipes and den logic (agents/den.py), without tmux.

A FakeHolder implements the Holder interface in memory, which also proves
the seam is implementable by something that is not tmux. Everything runs in
a throwaway run dir: the real .run/ and the real session ledger are never
read or written.

Pinned here:
  * terminal ids are unique, carry the holder epoch, and match TID_RE;
  * after a reboot (a new epoch, or no server) every live entry is `lost`,
    exactly once, and nothing is respawned;
  * the registry is 0600 in a 0700 dir, atomic, locked, corrupt-tolerant;
  * recipes resolve on the host, refuse eval entry points, keep cwd under
    DEN_WORK_ROOTS and out of the live checkout, and are confirmable by sha;
  * input is refused for read-only and eval-flagged terminals;
  * the only bytes the den ever writes on its own are PROBE_REPLY;
  * den ids never land in the beast-chat session ledger;
  * BEAST_DEN is off by default.
"""

import json
import os
import stat
import sys
import threading

import pytest

AGENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agents")
sys.path.insert(0, AGENTS)

import den  # noqa: E402
import den_status  # noqa: E402
import sessions  # noqa: E402
from den import Den, DenError, PaneInfo, Registry, reconcile_terms  # noqa: E402


class FakeHolder(den.Holder):
    name = "fake"

    def __init__(self, epoch="1700000000"):
        self._epoch = epoch
        self.panes = {}
        self.spawned = []
        self.sent = []
        self.killed = []
        self.queue = []

    def spawn(self, tid, argv, cwd, env=None, size=den.DEFAULT_SIZE):
        self.spawned.append((tid, list(argv), cwd))
        self.panes[tid] = PaneInfo(False, None, size[0], size[1], 4242)

    def snapshot(self, tid, *, joined=False):
        return b""

    def send(self, tid, data):
        self.sent.append((tid, bytes(data)))

    def resize(self, tid, cols, rows):
        pass

    def events(self, timeout=None):
        while self.queue:
            yield self.queue.pop(0)

    def start(self):
        if self._epoch is None:
            self._epoch = "1700000999"
        return self._epoch

    def epoch(self):
        return self._epoch

    def terminals(self):
        return dict(self.panes) if self._epoch else {}

    def kill(self, tid):
        self.killed.append(tid)
        return self.panes.pop(tid, None) is not None

    def reboot(self):
        self._epoch = None
        self.panes = {}


@pytest.fixture
def env(tmp_path, monkeypatch):
    run = tmp_path / "run"
    work = tmp_path / "work"
    (work / "proj").mkdir(parents=True)
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(run))
    monkeypatch.setenv("OPENBEAST_DEN_DIR", str(run / "den"))
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    monkeypatch.setenv("DEN_WORK_ROOTS", str(work))
    for k in ("BEAST_DEN", "DEN_MAX_TERMINALS", "DEN_HOST_ROLE", "OPENBEAST_CHAT_LOG_DIR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(run / "sessions"))
    return {"run": run, "work": work, "tmp": tmp_path}


@pytest.fixture
def fake(env):
    h = FakeHolder()
    return Den(holder=h), h


# --- ids ---------------------------------------------------------------------

def test_tids_unique_and_carry_epoch():
    taken = set()
    for _ in range(2000):
        tid = Registry.new_tid("1797321873", taken)
        assert den.TID_RE.match(tid) and tid.startswith("d-1797321873-")
        assert tid not in taken
        taken.add(tid)


def test_new_tid_refuses_bad_epoch():
    with pytest.raises(DenError):
        Registry.new_tid("abc", [])


def test_tid_validation_rejects_traversal_and_tmux_syntax():
    for bad in ("", "hub", "d-1-2", "../x", "d-1797321873-ABCDEF12",
                "d-1797321873-abcdef12:0", "=d-1797321873-abcdef12", "d-1797321873-abcdef1"):
        assert not den.TID_RE.match(bad), bad


# --- registry files ------------------------------------------------------------

def test_registry_modes_and_atomic_save(env):
    reg = Registry()
    with reg.edit() as terms:
        terms.append({"tid": "d-1700000000-0011aabb", "state": "live"})
    d = env["run"] / "den"
    assert stat.S_IMODE(os.stat(d).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(d / "terms.json").st_mode) == 0o600
    assert reg.get("d-1700000000-0011aabb")["state"] == "live"
    assert not [n for n in os.listdir(d) if n.startswith(".tmp-")]


def test_registry_corrupt_file_set_aside(env):
    reg = Registry()
    os.makedirs(reg.dir, mode=0o700)
    with open(reg.path, "w") as fh:
        fh.write("{not json")
    # A reader reports it and never moves it (it holds only LOCK_SH) (U004-7).
    with pytest.raises(DenError, match="corrupt"):
        reg.all()
    assert os.path.exists(reg.path)
    # A bare Registry cannot re-adopt what the holder runs, so its edit()
    # refuses too rather than writing [] over live terminals.
    with pytest.raises(DenError, match="corrupt"):
        with reg.edit():
            pass
    assert os.path.exists(reg.path)
    # A writer that can re-adopt (a Den sets recover) moves it aside, under
    # the exclusive lock.
    reg.recover = lambda terms: None
    with reg.edit() as terms:
        assert terms == []
    assert any(n.startswith("terms.json.corrupt-") for n in os.listdir(reg.dir))
    assert reg.all() == []


def test_registry_unreadable_file_raises_and_is_kept(env):
    """A transient read error (EACCES here, EIO or EMFILE in life) is not a
    corrupt registry: moving it aside would orphan every live terminal
    (U004-7)."""
    if os.geteuid() == 0:
        pytest.skip("root reads a 000 file")
    reg = Registry()
    with reg.edit() as terms:
        terms.append({"tid": "d-1700000000-0011aabb", "state": "live"})
    os.chmod(reg.path, 0)
    try:
        with pytest.raises(DenError, match="cannot read"):
            reg.all()
        with pytest.raises(DenError, match="cannot read"):
            with reg.edit():
                pass
        assert not [n for n in os.listdir(reg.dir) if ".corrupt-" in n]
    finally:
        os.chmod(reg.path, 0o600)
    assert [t["tid"] for t in reg.all()] == ["d-1700000000-0011aabb"]


def test_corrupt_registry_readopts_what_the_holder_still_runs(fake):
    """A corrupt registry used to come back empty while tmux ran on: the
    terminals left the caps, the shedder, drain and kill (C02-10). The next
    write re-adopts them, read-only, so none is uncounted or unkillable."""
    d, h = fake
    a = d.new("shell")
    b = d.new("shell")
    h.panes[b["tid"]] = PaneInfo(True, 0, 80, 24, None)       # b's program ended
    with open(d.registry.path, "w") as fh:
        fh.write('{"terms": [')
    d.reconcile()
    got = {t["tid"]: t for t in d.registry.all()}
    assert set(got) == {a["tid"]}
    t = got[a["tid"]]
    assert t["state"] == "live" and t["recipe"] == "unknown" and t["recovered"] is True
    assert t["read_only"] is True and t["epoch"] == h.epoch() and t["holder"] == "fake"
    assert any(".corrupt-" in n for n in os.listdir(d.registry.dir))
    with pytest.raises(DenError, match="no input"):
        d.send_input(a["tid"], b"x")                         # never guessed
    assert d.kill(a["tid"])["state"] == "exited"             # still killable
    assert h.killed == [a["tid"]]


def test_corrupt_registry_is_kept_when_the_holder_cannot_be_read(fake, monkeypatch):
    """Re-adoption runs BEFORE the file is moved aside: a holder that fails
    then leaves the corrupt file in place, never [] written over terminals
    that still run (review of PR 692)."""
    d, h = fake
    d.new("shell")
    with open(d.registry.path, "w") as fh:
        fh.write("garbage")

    def broken():
        raise DenError("holder unreadable")
    monkeypatch.setattr(h, "epoch", broken)
    with pytest.raises(DenError, match="holder unreadable"):
        d.reconcile()
    assert open(d.registry.path).read() == "garbage"
    assert not [n for n in os.listdir(d.registry.dir) if ".corrupt-" in n]


def test_corrupt_registry_still_counts_against_the_cap(fake, monkeypatch):
    d, h = fake
    monkeypatch.setenv("DEN_MAX_TERMINALS", "2")
    d.new("shell")
    d.new("shell")
    with open(d.registry.path, "w") as fh:
        fh.write("garbage")
    with pytest.raises(DenError, match="DEN_MAX_TERMINALS"):
        d.new("shell")


def test_unchanged_registry_is_not_rewritten(fake):
    """The pump reconciles every 2 s: an unchanged registry is not fsynced
    and replaced each time (U004-3)."""
    d, h = fake
    d.new("shell")
    ino = os.stat(d.registry.path).st_ino
    for _ in range(3):
        d.reconcile()
    assert os.stat(d.registry.path).st_ino == ino
    epoch, panes, terms = d.last_seen
    assert epoch == h.epoch() and set(panes) == {t["tid"] for t in terms}
    h.panes.clear()                                          # the pane went away
    d.reconcile()
    assert os.stat(d.registry.path).st_ino != ino
    assert d.registry.all()[0]["state"] == "exited"


def test_registry_drops_entries_with_bad_ids(env):
    reg = Registry()
    os.makedirs(reg.dir, mode=0o700)
    with open(reg.path, "w") as fh:
        json.dump({"terms": [{"tid": "../../etc"}, {"tid": "d-1700000000-0011aabb"}, 7]}, fh)
    assert [t["tid"] for t in reg.all()] == ["d-1700000000-0011aabb"]


def test_registry_concurrent_writers_lose_nothing(env):
    reg = Registry()

    def add(n):
        for i in range(15):
            with Registry().edit() as terms:
                terms.append({"tid": f"d-1700000000-{n:02x}{i:06x}", "state": "exited"})

    threads = [threading.Thread(target=add, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(reg.all()) == 90


def test_secure_dir_refuses_symlink_and_fixes_mode(tmp_path):
    real = tmp_path / "real"
    real.mkdir(mode=0o755)
    link = tmp_path / "link"
    link.symlink_to(real)
    with pytest.raises(DenError):
        den.secure_dir(str(link))
    den.secure_dir(str(real))
    assert stat.S_IMODE(os.stat(real).st_mode) == 0o700


def test_socket_path_short_and_long(tmp_path):
    short = "/tmp/x-den"
    assert den.socket_path(short) == "/tmp/x-den/tmux.sock"
    deep = str(tmp_path / ("d" * 120))
    alt = den.socket_path(deep)
    parent = os.path.dirname(alt)
    try:
        assert len(alt) <= den.MAX_SOCKET_PATH and alt.endswith("/tmux.sock")
        st = os.lstat(parent)
        assert stat.S_IMODE(st.st_mode) == 0o700 and st.st_uid == os.geteuid()
        assert den.socket_path(deep) == alt          # stable
    finally:
        os.rmdir(parent)
        # socket_path made the per-user /tmp/openbeast-den-<uid> above it
        # too. Remove it when empty; non-empty means a real den uses it.
        try:
            os.rmdir(os.path.dirname(parent))
        except OSError:
            pass


# --- reconcile: lost after reboot ----------------------------------------------

def _t(tid, epoch, state="live"):
    return {"tid": tid, "epoch": epoch, "state": state}


def test_reconcile_states():
    terms = [_t("d-1-aaaaaaaa", "1"), _t("d-2-bbbbbbbb", "2"), _t("d-2-cccccccc", "2"),
             _t("d-2-dddddddd", "2"), _t("d-1-eeeeeeee", "1", "exited")]
    panes = {"d-2-bbbbbbbb": PaneInfo(False, None, 80, 24, 1),
             "d-2-cccccccc": PaneInfo(True, 7, 80, 24, 1)}
    lost = reconcile_terms(terms, "2", panes, now="T")
    by = {t["tid"]: t for t in terms}
    assert lost == ["d-1-aaaaaaaa"]
    assert by["d-1-aaaaaaaa"]["state"] == "lost"
    assert by["d-2-bbbbbbbb"]["state"] == "live"
    assert by["d-2-cccccccc"]["state"] == "exited" and by["d-2-cccccccc"]["exit_status"] == 7
    assert by["d-2-dddddddd"]["state"] == "exited"
    assert by["d-1-eeeeeeee"]["state"] == "exited"
    assert reconcile_terms(terms, "2", panes) == []      # once only


def test_reconcile_no_server_means_all_lost():
    terms = [_t("d-1-aaaaaaaa", "1"), _t("d-1-bbbbbbbb", "1")]
    assert reconcile_terms(terms, None, {}) == ["d-1-aaaaaaaa", "d-1-bbbbbbbb"]


def test_reconcile_prunes_old_ended():
    terms = [dict(_t(f"d-1-{i:08x}", "1", "exited"), ended=f"2026-01-01T00:00:{i % 60:02d}Z")
             for i in range(den.KEEP_ENDED + 30)] + [_t("d-1-ffffffff", "1")]
    reconcile_terms(terms, "1", {"d-1-ffffffff": PaneInfo(False, None, 1, 1, 1)})
    assert len(terms) == den.KEEP_ENDED + 1
    assert any(t["tid"] == "d-1-ffffffff" for t in terms)


def test_den_reboot_marks_lost_once_and_never_respawns(fake):
    d, h = fake
    a = d.new("shell", cwd=str(os.environ["DEN_WORK_ROOTS"]))
    b = d.new("shell")
    h.reboot()
    assert sorted(d.reconcile()) == sorted([a["tid"], b["tid"]])
    assert d.reconcile() == []
    assert {t["state"] for t in d.list()} == {"lost"}
    assert len(h.spawned) == 2          # nothing respawned
    c = d.new("shell")                  # a new server gives a new epoch
    assert c["epoch"] == "1700000999" and c["tid"].startswith("d-1700000999-")


# --- recipes -------------------------------------------------------------------

def test_unknown_recipe_and_stray_argument(env):
    with pytest.raises(DenError):
        den.plan_terminal("bash")
    with pytest.raises(DenError):
        den.plan_terminal("shell", "extra")


def test_shell_plan_resolved_on_host(env):
    plan = den.plan_terminal("shell", cwd=str(env["work"] / "proj"))
    assert os.path.isabs(plan["argv"][0]) and plan["argv"][1] == "-l"
    assert plan["cwd"] == os.path.realpath(env["work"] / "proj")
    assert plan["read_only"] is False and plan["eval"] is False
    assert plan == den.plan_terminal("shell", cwd=str(env["work"] / "proj"))  # stable sha


def test_cwd_rules(env, monkeypatch):
    with pytest.raises(DenError, match="outside"):
        den.plan_terminal("shell", cwd=str(env["tmp"]))
    with pytest.raises(DenError, match="not a directory"):
        den.plan_terminal("shell", cwd=str(env["work"] / "missing"))
    # the live checkout is refused even when a work root contains it
    monkeypatch.setenv("DEN_WORK_ROOTS", os.path.dirname(den.REPO_DIR))
    with pytest.raises(DenError, match="live checkout"):
        den.plan_terminal("shell", cwd=os.path.join(den.REPO_DIR, "agents"))


def _write_recipes(env, doc, mode=0o600):
    path = env["run"] / "den-recipes.json"
    os.makedirs(env["run"], exist_ok=True)
    path.write_text(json.dumps(doc))
    os.chmod(path, mode)
    return path


def test_cli_recipe_allowlist(env):
    with pytest.raises(DenError):
        den.plan_terminal("cli", "claude")                  # no file, no recipe
    _write_recipes(env, {"cli": {"echoer": {"argv": ["echo", "hi"]},
                                 "viewer": {"argv": ["cat"], "read_only": True}}})
    plan = den.plan_terminal("cli", "echoer", cwd=str(env["work"]))
    assert os.path.isabs(plan["argv"][0]) and plan["argv"][1:] == ["hi"]
    assert den.plan_terminal("cli", "viewer")["read_only"] is True
    for bad in ("../x", "Echoer", "", "a" * 40):
        with pytest.raises(DenError):
            den.plan_terminal("cli", bad)


def test_cli_recipe_file_must_be_private(env):
    _write_recipes(env, {"cli": {"echoer": {"argv": ["echo"]}}}, mode=0o644)
    with pytest.raises(DenError, match="0600"):
        den.plan_terminal("cli", "echoer")


@pytest.mark.parametrize("entry", ["evals/profile.py", "evals/campaign.py",
                                   "evals/run_eval.py", "/x/repo/evals/benchmark_all.py"])
def test_eval_entry_points_refused(env, entry):
    _write_recipes(env, {"cli": {"bench": {"argv": ["python3", entry, "--model", "m"]}}})
    with pytest.raises(DenError, match="eval"):
        den.plan_terminal("cli", "bench")


def _job(env, sid, *, kind="job", title="t", log=True):
    os.makedirs(sessions.SESSIONS_DIR, exist_ok=True)
    sessions.register(sid, kind=kind, title=title)
    if log:
        with open(os.path.join(sessions.SESSIONS_DIR, f"{sid}.log"), "w") as fh:
            fh.write("line\n")


def test_watch_job_is_read_only_and_bounded(env):
    _job(env, "20261215-000000-aaaaaaaa")
    plan = den.plan_terminal("watch-job", "20261215-000000-aaaaaaaa")
    assert plan["read_only"] is True
    assert plan["argv"][-1] == os.path.realpath(
        os.path.join(sessions.SESSIONS_DIR, "20261215-000000-aaaaaaaa.log"))
    assert "-F" in plan["argv"]
    for bad in ("../etc/passwd", "", "nope"):
        with pytest.raises(DenError):
            den.plan_terminal("watch-job", bad)


def test_watch_job_of_an_eval_is_flagged(env):
    _job(env, "20261215-000000-bbbbbbbb", title="python3 evals/campaign.py --arm T2")
    assert den.plan_terminal("watch-job", "20261215-000000-bbbbbbbb")["eval"] is True


def test_watch_session_transcript_must_be_under_log_roots(env):
    outside = env["tmp"] / "elsewhere.jsonl"
    outside.write_text("{}\n")
    os.makedirs(sessions.SESSIONS_DIR, exist_ok=True)
    sessions.register("20261215-000000-cccccccc", kind="agent", transcript=str(outside))
    with pytest.raises(DenError, match="allowed roots"):
        den.plan_terminal("watch-session", "20261215-000000-cccccccc")
    inside = os.path.join(sessions.SESSIONS_DIR, "t.jsonl")
    with open(inside, "w") as fh:
        fh.write("{}\n")
    sessions.register("20261215-000000-dddddddd", kind="agent", transcript=inside)
    assert den.plan_terminal("watch-session", "20261215-000000-dddddddd")["read_only"]
    with pytest.raises(DenError):           # kind mismatch
        den.plan_terminal("watch-job", "20261215-000000-dddddddd")


# --- the den with a fake holder --------------------------------------------------

def test_new_registers_and_confirm(fake, env):
    d, h = fake
    plan = den.plan_terminal("shell")
    with pytest.raises(DenError, match="plan changed"):
        d.new("shell", confirm_sha256="0" * 64)
    t = d.new("shell", confirm_sha256=plan["sha256"], started_by="cli")
    assert t["state"] == "live" and t["holder"] == "fake" and t["epoch"] == "1700000000"
    assert h.spawned == [(t["tid"], plan["argv"], plan["cwd"])]
    assert d.registry.get(t["tid"])["sha256"] == plan["sha256"]


def test_max_terminals(fake, monkeypatch):
    d, _ = fake
    monkeypatch.setenv("DEN_MAX_TERMINALS", "2")
    d.new("shell")
    d.new("shell")
    with pytest.raises(DenError, match="DEN_MAX_TERMINALS"):
        d.new("shell")


def test_input_refused_for_read_only_and_eval(fake, env):
    d, h = fake
    _job(env, "20261215-000000-eeeeeeee")
    w = d.new("watch-job", "20261215-000000-eeeeeeee")
    with pytest.raises(DenError, match="no input"):
        d.send_input(w["tid"], b"q")
    with d.registry.edit() as terms:
        for t in terms:
            t["eval"] = True
    s = d.new("shell")
    d.send_input(s["tid"], b"ls\r")
    with d.registry.edit() as terms:
        for t in terms:
            if t["tid"] == s["tid"]:
                t["eval"] = True
    with pytest.raises(DenError):
        d.send_input(s["tid"], b"ls\r")
    assert h.sent == [(s["tid"], b"ls\r")]


def test_kill_marks_exited(fake):
    d, h = fake
    t = d.new("shell")
    assert d.kill(t["tid"])["state"] == "exited"
    assert h.killed == [t["tid"]]
    with pytest.raises(DenError):
        d.send_input(t["tid"], b"x")
    with pytest.raises(DenError):
        d.kill("d-1700000000-00000000")


def test_watch_writes_only_probe_replies_rate_limited(fake):
    d, h = fake
    t = d.new("shell")
    tid = t["tid"]
    probe = b"\x1b]7501;?\x1b\\"
    junk = (b"\x1b]7501;state=working\x07noise\x1b]52;c;aGk=\x07\x1b[6n\x1b]10;?\x1b\\"
            b"\x1bP+q544e\x1b\\\x05")       # OSC 52, DSR, colour query, XTGETTCAP, ENQ
    h.queue = [(tid, 0, junk), (tid, 50, probe * 10)]
    evs = list(d.watch(duration=0.3, poll=0.1))
    assert h.sent, "the probe was not answered"
    assert all(data == den_status.PROBE_REPLY for _, data in h.sent)
    assert len(h.sent) == den.PROBE_BURST            # bucket caps a flood
    assert {"tid": tid, "event": "state", "state": "working", "prev": "idle",
            "kind": None} in evs


@pytest.mark.parametrize("flag", ["read_only", "eval"])
def test_watch_never_answers_a_probe_in_a_read_only_or_eval_terminal(fake, flag):
    """Input to watch-* and eval-flagged terminals is refused for their
    whole life; the den's own probe reply is input too."""
    d, h = fake
    t = d.new("shell")
    with d.registry.edit() as terms:
        for e in terms:
            if e["tid"] == t["tid"]:
                e[flag] = True
    h.queue = [(t["tid"], 0, b"\x1b]7501;?\x1b\\")]
    list(d.watch(duration=0.3, poll=0.1))
    assert h.sent == []


def test_reconcile_racing_new_never_marks_a_fresh_terminal_exited(fake):
    """A reconcile whose pane snapshot misses a terminal that new() is
    about to append must not apply that snapshot after it lands. The
    snapshot is taken under the registry lock, so new() waits for it."""
    d, h = fake
    made = {}
    real_terminals = h.terminals

    def racing_terminals():
        snap = real_terminals()
        if not made:
            made["go"] = True
            th = threading.Thread(target=lambda: made.update(t=d.new("shell")))
            th.start()
            th.join(timeout=1.0)          # with the fix it blocks on the lock
            made["th"] = th
        return snap

    h.terminals = racing_terminals
    d.reconcile()
    made["th"].join(timeout=10)
    tid = made["t"]["tid"]
    h.terminals = real_terminals
    assert d.registry.get(tid)["state"] == "live"
    assert tid in h.panes


def test_second_watcher_does_not_answer(fake):
    d, h = fake
    t = d.new("shell")
    with d._watch_lock() as first:
        assert first
        h.queue = [(t["tid"], 0, b"\x1b]7501;?\x07")]
        list(d.watch(duration=0.2, poll=0.1))
    assert h.sent == []


def test_watch_reports_exit(fake):
    d, h = fake
    t = d.new("shell")
    h.panes[t["tid"]] = PaneInfo(True, 0, 80, 24, 1)
    evs = list(d.watch(duration=0.3, poll=0.1))
    assert evs[-1]["state"] == "exited"
    assert d.registry.get(t["tid"])["state"] == "exited"


def test_den_ids_never_enter_the_session_ledger(fake):
    d, _ = fake
    t = d.new("shell")
    assert sessions.get(t["tid"]) is None
    assert not os.path.exists(sessions.SESSIONS_DIR) or not any(
        t["tid"] in n for n in os.listdir(sessions.SESSIONS_DIR))


# --- configuration --------------------------------------------------------------

def test_off_by_default(env):
    assert den.enabled() is False


def test_enabled_from_env_and_conf(env, monkeypatch):
    conf = env["tmp"] / "openbeast.conf"
    conf.write_text('BEAST_DEN="true"   # on\n')
    monkeypatch.setenv("OPENBEAST_CONF", str(conf))
    assert den.enabled() is True
    conf.write_text("BEAST_DEN=true\nBEAST_DEN=false\n")
    assert den.enabled() is False                       # last line wins
    monkeypatch.setenv("BEAST_DEN", "true")
    assert den.enabled() is True                        # env wins


def test_conf_reads_like_conf_sh(env, monkeypatch, capsys):
    """den.conf_value reads the file through agents/obconf.py (the port of
    _ob_conf_value) and then drops a trailing ` # comment`, which is what
    conf.sh's DEN_* export loop does before den.py sees the env (X11-1);
    BEAST_DEN uses _ob_bool's rule, a typo is off with a warning (X11-4)."""
    import obconf
    monkeypatch.setattr(obconf, "_WARNED", set())
    conf = env["tmp"] / "openbeast.conf"
    monkeypatch.setenv("OPENBEAST_CONF", str(conf))
    monkeypatch.delenv("BEAST_DEN", raising=False)
    monkeypatch.delenv("OPENBEAST_DEN_MAX_TERMINALS", raising=False)
    monkeypatch.delenv("DEN_MAX_TERMINALS", raising=False)
    for k in ("OPENBEAST_BEAST_DEN", "OPENBEAST_DEN_HOST_ROLE"):
        monkeypatch.delenv(k, raising=False)
    conf.write_text('DEN_MAX_TERMINALS=4\t# small box\nDEN_HOST_ROLE="spark one"  # label\n'
                    "BEAST_DEN=ture\n")
    assert den._int_conf("DEN_MAX_TERMINALS", 8, 1, 64) == 4
    assert den.conf_value("DEN_HOST_ROLE") == "spark one"
    assert den.enabled() is False
    assert "BEAST_DEN='ture' is not a boolean" in capsys.readouterr().err


def test_cli_refuses_when_off_and_inside_a_den_terminal(env, monkeypatch, capsys):
    assert den.main(["ls"]) == 3
    assert "BEAST_DEN" in capsys.readouterr().err
    assert not os.path.exists(env["run"] / "den")      # nothing created while off
    monkeypatch.setenv("BEAST_DEN", "true")
    monkeypatch.setenv("OPENBEAST_DEN_TERMINAL", "d-1700000000-0011aabb")
    assert den.main(["ls"]) == 2


def test_server_env_is_minimal(monkeypatch):
    monkeypatch.setenv("TMUX", "/tmp/other,1,0")
    monkeypatch.setenv("OPENBEAST_CHAT_KEY", "k")
    monkeypatch.setenv("MCPO_ADMIN_KEY", "k")
    monkeypatch.setenv("PATH", "/usr/bin:" + os.path.join(den.REPO_DIR, "scripts", "den") + ":/bin")
    e = den.server_env()
    assert "TMUX" not in e and "OPENBEAST_CHAT_KEY" not in e and "MCPO_ADMIN_KEY" not in e
    assert e["PATH"] == "/usr/bin:/bin"


def test_unescape_control():
    assert den._unescape_control(b"a\\033]7501;x\\134\\007") == b"a\x1b]7501;x\\\x07"
    assert den._unescape_control(b"\\") == b"\\"
    assert den._unescape_control(b"\\08") == b"\\08"
    assert den._unescape_control("é".encode()) == "é".encode()


# Review 2026-12-15: switching DEN_BACKEND (or DEN_MODE) never orphans the
# other backend's terminals.
class OtherHolder(FakeHolder):
    name = "other"


def test_backend_switch_keeps_the_other_backends_terminals_killable(env, monkeypatch):
    a, b = FakeHolder("1700000001"), OtherHolder("1700000002")
    t = Den(holder=a).new("shell", cwd=str(env["work"]))
    d2 = Den(holder=b)                                   # the switch
    assert d2.reconcile() == []
    assert d2.registry.get(t["tid"])["state"] == "live"  # not lost: b cannot see it
    monkeypatch.setattr(den, "holder_for", lambda name, ddir=None: {"fake": a}[name])
    d2.kill(t["tid"])                                    # ended through its own holder
    assert a.killed == [t["tid"]] and b.killed == []
    assert d2.registry.get(t["tid"])["state"] == "exited"


def test_reconcile_terms_holder_filter():
    terms = [dict(_t("d-1-aaaaaaaa", "1"), holder="tmux"),
             dict(_t("d-1-bbbbbbbb", "1"), holder="herdr"), _t("d-1-cccccccc", "1")]
    assert reconcile_terms(terms, None, {}, holder="tmux") == ["d-1-aaaaaaaa", "d-1-cccccccc"]
    assert terms[1]["state"] == "live"


def test_holder_for_names(monkeypatch):
    # The name dispatch only: TmuxHolder() looks tmux up when it is built, and
    # a host without tmux (the rig's test container) raised that instead.
    monkeypatch.setattr(den, "find_tmux", lambda: "/nonexistent/tmux")
    assert isinstance(den.holder_for("tmux", "/tmp/x"), den.TmuxHolder)
    with pytest.raises(DenError):
        den.holder_for("nope")
