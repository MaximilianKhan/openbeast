#!/usr/bin/env python3
"""beast-den M4, Spark enablement (agents/den_spark.py, scripts/den-spark.sh,
scripts/den/den-exec, scripts/den/systemd/).

Nothing here touches a real Spark, a real systemd or the real memory of this
Mac: MemAvailable comes from fake /proc/meminfo files, time from a fake
clock, signals go to a recording signaller, `ps` and `systemd-run` are
fakes. Pinned:

  * the budget and every threshold derive from memguard's floor
    (recipe-engines.json, 2.5 GiB): spawn +2, stop +1.5, kill +1;
  * the spawn gate refuses below the gate and past DEN_MAX_AGENT_TERMINALS,
    in Den.new BEFORE any tmux server starts;
  * the shedder stops agent terminals first, newest first, one per step;
    kills every non-pinned terminal at floor + 1; never touches a pinned
    one; resumes only after memory holds above the resume line;
  * the boot gate (uptime, a ready URL, memory) and the server's own unit;
  * per-terminal scopes and oom_score_adj through den-exec, with a plain
    exec as the portable fallback;
  * drain: DEN_DRAIN all / agents / off, pins kept unless --include-pinned,
    a hook that never fails, nothing at all with the den off;
  * the unit templates: no [Install], no respawn for the tmux server;
  * with every M4 key unset, the den behaves exactly as before.

Run: python3 -m pytest tests/test_den_spark.py -q
"""
from __future__ import annotations

import json
import re
import os
import signal
import stat
import subprocess
import sys
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS = os.path.join(REPO, "agents")
if AGENTS not in sys.path:
    sys.path.insert(0, AGENTS)

import den  # noqa: E402
import den_spark as ds  # noqa: E402
from den import PaneInfo  # noqa: E402

M4_KEYS = ("DEN_SPARK", "DEN_SHED", "DEN_SCOPES", "DEN_SERVER_UNIT", "DEN_BOOT_GATE",
           "DEN_BOOT_GRACE_S", "DEN_BOOT_READY_URL", "DEN_DRAIN", "DEN_MAX_AGENT_TERMINALS",
           "DEN_MEM_MAX", "DEN_SPAWN_FLOOR_GIB", "BEAST_DEN")


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    """A throwaway den: its own conf (empty), run dir and den dir; no M4 key
    from the environment."""
    for k in M4_KEYS:
        monkeypatch.delenv(k, raising=False)
        monkeypatch.delenv("OPENBEAST_" + k, raising=False)
    for k in ("OPENBEAST_DEN_MEMINFO", "OPENBEAST_DEN_UPTIME", "OPENBEAST_DEN_TERMINAL"):
        monkeypatch.delenv(k, raising=False)
    conf = tmp_path / "openbeast.conf"
    conf.write_text("")
    monkeypatch.setenv("OPENBEAST_CONF", str(conf))
    monkeypatch.setenv("OPENBEAST_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("OPENBEAST_DEN_DIR", str(tmp_path / "run" / "den"))
    (tmp_path / "run").mkdir()
    return tmp_path


def den_on(monkeypatch, **keys):
    monkeypatch.setenv("BEAST_DEN", "true")
    for k, v in keys.items():
        monkeypatch.setenv(k, str(v))


def meminfo(path, gib: float):
    kb = int(gib * 1024 * 1024)
    path.write_text(f"MemTotal:       127598412 kB\nMemFree:          100000 kB\n"
                    f"MemAvailable:   {kb} kB\nBuffers:            0 kB\n")
    return str(path)


# ---------------------------------------------------------------------------
# budget and thresholds
# ---------------------------------------------------------------------------


def test_floor_comes_from_recipe_engines_and_falls_back(tmp_path):
    assert ds.memguard_floor_gib() == 2.5          # the repository's file
    good = tmp_path / "re.json"
    good.write_text(json.dumps({"hardware": {"spark": {"memguard_floor_gib": 3.0}}}))
    assert ds.memguard_floor_gib(str(good)) == 3.0
    for junk in ("{", json.dumps({"hardware": {}}),
                 json.dumps({"hardware": {"spark": {"memguard_floor_gib": 900}}}),
                 json.dumps({"hardware": {"spark": {"memguard_floor_gib": "x"}}})):
        good.write_text(junk)
        assert ds.memguard_floor_gib(str(good)) == ds.MEMGUARD_FLOOR_DEFAULT_GIB
    assert ds.memguard_floor_gib(str(tmp_path / "missing")) == 2.5


def test_one_floor_for_den_api_den_spark_and_the_conf_lint():
    """Review 2026-12-25 (U004-10): the floor is read from recipe-engines.json
    by one reader; den_api's spawn gate and conf.sh's lint text agree."""
    import den_api
    with open(den.RECIPE_ENGINES) as fh:
        floor = json.load(fh)["hardware"]["spark"]["memguard_floor_gib"]
    assert den_api.MEMGUARD_FLOOR_GIB == ds.memguard_floor_gib() == floor
    assert den_api.SPAWN_FLOOR_DEFAULT_GIB == ds.thresholds().spawn == floor + 2
    conf_sh = open(os.path.join(den.REPO_DIR, "scripts", "lib", "conf.sh")).read()
    assert f"memguard's {floor} GiB floor" in conf_sh
    assert f"below {floor + 2} (memguard's floor + 2)" in conf_sh


def test_the_kill_line_is_never_closer_than_1_gib_to_memguards_floor(monkeypatch):
    """The lint (U005-1): no setting may move the kill line toward the floor,
    whatever DEN_SPAWN_FLOOR_GIB says."""
    assert ds.KILL_MARGIN_GIB >= 1.0 and ds.STOP_MARGIN_GIB > ds.KILL_MARGIN_GIB
    for v in (None, "2.6", "4.5", "9"):
        if v is None:
            monkeypatch.delenv("DEN_SPAWN_FLOOR_GIB", raising=False)
        else:
            monkeypatch.setenv("DEN_SPAWN_FLOOR_GIB", v)
        for floor in (2.5, 3.0):
            th = ds.thresholds(floor)
            assert th.kill >= floor + 1.0 and th.stop > th.kill
    # No DEN_* key names the kill or stop margin.
    src = open(ds.__file__).read()
    assert not [k for k in ("DEN_KILL", "DEN_STOP", "DEN_SHED_MARGIN") if k in src]


def test_headroom_warnings_name_the_line_a_reading_sits_on(monkeypatch, tmp_path, capsys):
    """U005-1: on the 1214 family's accepted 3.5 GiB floor the den has no
    headroom; status and budget say so."""
    monkeypatch.delenv("DEN_SPAWN_FLOOR_GIB", raising=False)
    th = ds.thresholds(2.5)
    assert ds.headroom_warnings(None, th) == []
    assert ds.headroom_warnings(6.1, th) == []
    assert "spawn gate" in ds.headroom_warnings(4.4, th)[0]
    assert "stop line" in ds.headroom_warnings(4.0, th)[0]
    assert "kill line" in ds.headroom_warnings(3.5, th)[0]     # the accepted floor
    assert ds.main(["budget", "--low", "3.5"]) == 0
    out = capsys.readouterr()
    assert "DEN_MEM_MAX=0.0" in out.out and "WARNING: the measured low 3.5 GiB" in out.err
    assert ds.main(["budget", "--low", "6.1"]) == 0
    assert "WARNING" not in capsys.readouterr().err


def test_thresholds_and_budget_follow_the_floor(monkeypatch):
    th = ds.thresholds(2.5)
    assert (th.floor, th.spawn, th.stop, th.kill, th.resume) == (2.5, 4.5, 4.0, 3.5, 4.5)
    th = ds.thresholds(3.0)
    assert (th.spawn, th.stop, th.kill) == (5.0, 4.5, 4.0)
    # the plan's formula: lowest MemAvailable - floor - 1 GiB safety - drift
    assert ds.budget_gib(5.1, floor=2.5) == 1.6
    assert ds.budget_gib(5.1, floor=2.5, drift=1.1) == 0.5
    assert ds.budget_gib(3.0, floor=2.5) == 0.0           # never negative
    # DEN_SPAWN_FLOOR_GIB moves the spawn gate (as den_api does) but never at
    # or below the floor, and resume never drops under floor + 2
    monkeypatch.setenv("DEN_SPAWN_FLOOR_GIB", "6")
    assert ds.thresholds(2.5).spawn == 6.0 and ds.thresholds(2.5).resume == 6.0
    # Review 2026-12-15: a gate below floor + 2 sat inside the stop/kill zone
    for low in ("3.2", "3.0", "4.4"):
        monkeypatch.setenv("DEN_SPAWN_FLOOR_GIB", low)
        th = ds.thresholds(2.5)
        assert th.spawn == 4.5 and th.resume == 4.5 and th.spawn > th.stop > th.kill
        assert ds.spawn_refusal("shell", [], avail=3.2, th=th)
    for bad in ("2.5", "1", "x", "nan"):
        monkeypatch.setenv("DEN_SPAWN_FLOOR_GIB", bad)
        assert ds.thresholds(2.5).spawn == 4.5


def test_meminfo_reader(tmp_path, monkeypatch):
    p = meminfo(tmp_path / "mi", 5.25)
    assert abs(ds.read_meminfo_gib(p) - 5.25) < 1e-3
    (tmp_path / "bad").write_text("MemTotal: 1 kB\n")
    assert ds.read_meminfo_gib(str(tmp_path / "bad")) is None
    assert ds.read_meminfo_gib(str(tmp_path / "missing")) is None
    monkeypatch.setenv("OPENBEAST_DEN_MEMINFO", p)
    assert abs(ds.available_gib() - 5.25) < 1e-3

    # macOS has no MemAvailable: the shedder and the gate read nothing there
    monkeypatch.delenv("OPENBEAST_DEN_MEMINFO")
    if sys.platform == "darwin":
        assert ds.available_gib() is None


# ---------------------------------------------------------------------------
# the spawn gate
# ---------------------------------------------------------------------------


def test_spawn_refusal_memory_and_agent_cap(monkeypatch):
    th = ds.thresholds(2.5)
    assert ds.spawn_refusal("shell", [], avail=4.6, th=th) is None
    why = ds.spawn_refusal("shell", [], avail=4.4, th=th)
    assert "4.4 GiB available" in why and "4.5" in why
    live = [{"tid": "d-1700000000-0000000a", "recipe": "opencode"}]
    assert ds.spawn_refusal("opencode", live, avail=9, th=th) is None    # no cap set
    monkeypatch.setenv("DEN_MAX_AGENT_TERMINALS", "1")
    assert "DEN_MAX_AGENT_TERMINALS=1" in ds.spawn_refusal("cli", live, avail=9, th=th)
    assert ds.spawn_refusal("shell", live, avail=9, th=th) is None       # shells pass
    monkeypatch.setenv("DEN_MAX_AGENT_TERMINALS", "0")
    assert ds.spawn_refusal("opencode", [], avail=9, th=th)


class RecHolder(den.Holder):
    """An in-memory holder that records spawns, their env, and starts."""
    name = "rec"

    def __init__(self, epoch=None):
        self._epoch = epoch
        self.panes = {}
        self.spawned = []
        self.starts = 0

    def spawn(self, tid, argv, cwd, env=None, size=den.DEFAULT_SIZE):
        self.spawned.append((tid, list(argv), cwd, env))
        self.panes[tid] = PaneInfo(False, None, size[0], size[1], 4242)

    def snapshot(self, tid, *, joined=False):
        return b""

    def send(self, tid, data):
        pass

    def resize(self, tid, cols, rows):
        pass

    def events(self, timeout=None):
        return iter(())

    def start(self):
        self.starts += 1
        if self._epoch is None:
            self._epoch = "1700000999"
        return self._epoch

    def epoch(self):
        return self._epoch

    def terminals(self):
        return dict(self.panes) if self._epoch else {}

    def kill(self, tid):
        return self.panes.pop(tid, None) is not None


def _den(tmp_path, monkeypatch, holder=None):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    monkeypatch.setenv("DEN_WORK_ROOTS", str(work))
    h = holder or RecHolder()
    return den.Den(holder=h, ddir=str(tmp_path / "run" / "den")), h, str(work)


def test_den_new_refuses_below_the_gate_before_any_server_starts(clean, monkeypatch):
    den_on(monkeypatch)
    d, h, work = _den(clean, monkeypatch)
    monkeypatch.setenv("OPENBEAST_DEN_MEMINFO", meminfo(clean / "mi", 3.9))
    with pytest.raises(den.DenError, match="not enough memory"):
        d.new("shell", cwd=work)
    assert h.starts == 0 and not h.spawned and h.epoch() is None
    monkeypatch.setenv("OPENBEAST_DEN_MEMINFO", meminfo(clean / "mi", 8.0))
    t = d.new("shell", cwd=work)
    assert t["state"] == "live" and h.starts == 1
    # every M4 key unset: the spawn carries no env at all (exactly as before)
    assert h.spawned[0][3] is None


def test_den_new_agent_cap(clean, monkeypatch):
    den_on(monkeypatch, DEN_MAX_AGENT_TERMINALS=1)
    d, h, work = _den(clean, monkeypatch)
    real = den.plan_terminal

    def plan(recipe, arg=None, *, cwd=None, title=None):
        p = real("shell", None, cwd=cwd, title=title)
        return dict(p, recipe=recipe)

    monkeypatch.setattr(den, "plan_terminal", plan)
    d.new("opencode", cwd=work)
    with pytest.raises(den.DenError, match="agent terminal"):
        d.new("cli", cwd=work)
    d.new("shell", cwd=work)          # shells are not capped by it
    assert len(h.spawned) == 2


def test_exec_env_only_with_scopes(clean, monkeypatch):
    assert ds.exec_env({"recipe": "opencode"}) == {}
    den_on(monkeypatch, DEN_SCOPES="true", DEN_MEM_MAX="0.5")
    env = ds.exec_env({"recipe": "opencode"})
    assert env["DEN_EXEC_SCOPE"] == "systemd" and env["DEN_EXEC_KIND"] == "agent"
    assert env["DEN_EXEC_OOM"] == "1000" and env["DEN_EXEC_SLICE"] == "beast-den.slice"
    assert env["DEN_EXEC_MEM_MAX"] == str(512 * 1024 ** 2)
    assert int(env["DEN_EXEC_MEM_HIGH"]) == int(512 * 1024 ** 2 * 0.9)
    assert ds.exec_env({"recipe": "watch-job"})["DEN_EXEC_KIND"] == "watch"
    assert ds.exec_env({"recipe": "shell"})["DEN_EXEC_KIND"] == "shell"
    # the names pass den.TmuxHolder.spawn's env-name rule
    assert all(re.match(r"[A-Z_][A-Z0-9_]*\Z", k) and not k.startswith(("TMUX", "OPENBEAST_"))
               for k in env)
    # and Den.new hands them to the holder
    monkeypatch.setenv("OPENBEAST_DEN_MEMINFO", meminfo(clean / "mi", 8.0))
    d, h, work = _den(clean, monkeypatch)
    d.new("shell", cwd=work)
    assert h.spawned[0][3]["DEN_EXEC_SCOPE"] == "systemd"
    # DEN_SPARK alone turns it on too; an explicit DEN_SCOPES=false wins
    monkeypatch.delenv("DEN_SCOPES")
    monkeypatch.setenv("DEN_SPARK", "true")
    assert ds.exec_env({"recipe": "shell"})
    monkeypatch.setenv("DEN_SCOPES", "false")
    assert ds.exec_env({"recipe": "shell"}) == {}


# ---------------------------------------------------------------------------
# the boot gate and the server's own unit
# ---------------------------------------------------------------------------


def test_boot_refusal(clean, monkeypatch):
    den_on(monkeypatch)
    up = clean / "uptime"
    up.write_text("120.5 400.0\n")
    monkeypatch.setenv("OPENBEAST_DEN_UPTIME", str(up))
    th = ds.thresholds(2.5)
    why = ds.boot_refusal(avail=9, th=th)
    assert "booted 120 s ago" in why and "300" in why
    monkeypatch.setenv("DEN_BOOT_GRACE_S", "60")
    assert ds.boot_refusal(avail=9, th=th) is None
    monkeypatch.setenv("DEN_BOOT_READY_URL", "http://127.0.0.1:9/api/slot")
    asked = []
    assert "not ready" in ds.boot_refusal(avail=9, th=th,
                                          url_ok=lambda u: asked.append(u) or False)
    assert asked == ["http://127.0.0.1:9/api/slot"]
    assert ds.boot_refusal(avail=9, th=th, url_ok=lambda u: True) is None
    assert "not enough memory" in ds.boot_refusal(avail=4.0, th=th, url_ok=lambda u: True)
    monkeypatch.setenv("DEN_BOOT_READY_URL", "file:///etc/passwd")
    assert "not an http" in ds.boot_refusal(avail=9, th=th)


def test_server_start_prefix_and_env(clean, monkeypatch):
    assert ds.server_start_prefix() == [] and ds.server_env_extra() == {}
    den_on(monkeypatch, DEN_SERVER_UNIT="true")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    monkeypatch.setattr(ds, "_has_systemd_run", lambda: True)
    pre = ds.server_start_prefix()
    assert pre[:3] == ["systemd-run", "--user", "--scope"]
    assert "--unit=beast-den-tmux" in pre and "--slice=beast-den.slice" in pre
    assert pre[-1] == "--"
    assert ds.server_env_extra() == {"XDG_RUNTIME_DIR": "/run/user/1000"}
    # the den's server env gets the bus, nothing else new
    assert den.server_env().get("XDG_RUNTIME_DIR") == "/run/user/1000"
    monkeypatch.setattr(ds, "_has_systemd_run", lambda: False)      # macOS
    assert ds.server_start_prefix() == []
    # the boot gate refuses a new server with a reason
    monkeypatch.setenv("DEN_BOOT_GATE", "true")
    up = clean / "uptime"
    up.write_text("5.0 1.0\n")
    monkeypatch.setenv("OPENBEAST_DEN_UPTIME", str(up))
    with pytest.raises(den.DenError, match="booted 5 s ago"):
        ds.server_start_prefix()


def _tmux_or_skip():
    try:
        return den.find_tmux()
    except den.DenError:
        pytest.skip("SKIPPED LOUDLY: no tmux >= 3.2 on this host")


def test_tmux_holder_start_honours_the_boot_gate_and_falls_back(clean, monkeypatch, capsys):
    """Real tmux: a refused boot gate starts no server; a server-unit prefix
    that cannot run (no systemd here) falls back to a plain start, saying so."""
    _tmux_or_skip()
    ddir = str(clean / "run" / "den")
    h = den.TmuxHolder(ddir)
    try:
        den_on(monkeypatch, DEN_BOOT_GATE="true", DEN_BOOT_GRACE_S="3600")
        up = clean / "uptime"
        up.write_text("10.0 1.0\n")
        monkeypatch.setenv("OPENBEAST_DEN_UPTIME", str(up))
        with pytest.raises(den.DenError, match="booted 10 s ago"):
            h.start()
        assert h.epoch() is None
        monkeypatch.setenv("DEN_BOOT_GATE", "false")
        monkeypatch.setattr(ds, "server_start_prefix", lambda: ["/nonexistent-systemd-run", "--"])
        ep = h.start()
        assert ep and ep.isdigit()
        assert "could not start the tmux server in its own unit" in capsys.readouterr().err
    finally:
        h.stop_server()


# ---------------------------------------------------------------------------
# the shedder
# ---------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class RecSignaller:
    def __init__(self):
        self.sent = []

    def signal(self, tid, pid, sig):
        self.sent.append((tid, pid, sig))
        return "rec"


def _terms():
    # created stamps: older first. Two shells, two agents.
    return [
        {"tid": "d-1700000000-0000000a", "recipe": "shell", "state": "live", "created": "2026-12-15T10:00:00Z"},
        {"tid": "d-1700000000-0000000b", "recipe": "opencode", "state": "live", "created": "2026-12-15T10:01:00Z"},
        {"tid": "d-1700000000-0000000c", "recipe": "shell", "state": "live", "created": "2026-12-15T10:02:00Z"},
        {"tid": "d-1700000000-0000000d", "recipe": "cli", "state": "live", "created": "2026-12-15T10:03:00Z"},
        {"tid": "d-1700000000-0000000e", "recipe": "shell", "state": "exited", "created": "2026-12-15T10:04:00Z"},
    ]


def _shedder(tmp_path, mem, terms, pins=(), **kw):
    clock = Clock()
    sig = RecSignaller()
    path = tmp_path / "meminfo"
    meminfo(path, mem[0])
    actions = []
    sh = ds.Shedder(read_mem=lambda: ds.read_meminfo_gib(str(path)), terms=lambda: terms,
                    pid_of=lambda tid: int(tid[-2:], 16) + 100, signaller=sig, clock=clock,
                    pins=lambda: set(pins), on_action=actions.append,
                    th=ds.thresholds(2.5), **kw)
    return sh, clock, sig, path, actions


def test_shed_order_agents_first_newest_first():
    order = [t["tid"][-1] for t in ds.shed_order(_terms(), {"d-1700000000-0000000c"})]
    assert order == ["d", "b", "a"]      # agents newest first, then shells; pinned c and exited e out


def test_shedder_stops_one_per_step_then_resumes_after_a_hold(tmp_path):
    terms = _terms()
    sh, clock, sig, path, actions = _shedder(tmp_path, [6.0], terms)
    assert sh.tick() == []                               # 6.0: nothing to do
    meminfo(path, 3.9)                                   # under floor + 1.5
    a = sh.tick()
    assert [(x.action, x.tid[-1]) for x in a] == [("stop", "d")]
    assert sig.sent[-1] == ("d-1700000000-0000000d", 0x0d + 100, signal.SIGSTOP)
    clock.t += 0.25
    assert sh.tick() == []                               # one step per STEP_S
    clock.t += 1.0
    assert [x.tid[-1] for x in sh.tick()] == ["b"]       # the next agent
    clock.t += 1.0
    assert [x.tid[-1] for x in sh.tick()] == ["c"]       # then the newest shell
    clock.t += 1.0
    assert [x.tid[-1] for x in sh.tick()] == ["a"]
    clock.t += 1.0
    assert sh.tick() == []                               # nothing left to stop
    assert sh.stopped == ["d-1700000000-0000000d", "d-1700000000-0000000b",
                          "d-1700000000-0000000c", "d-1700000000-0000000a"]
    # between the stop line and resume: hold, never resume
    meminfo(path, 4.3)
    for _ in range(40):
        clock.t += 0.25
        assert sh.tick() == []
    # above resume: only after RESUME_HOLD_S, then one per step, last stopped first
    meminfo(path, 4.6)
    assert sh.tick() == []
    clock.t += ds.RESUME_HOLD_S - 0.5
    assert sh.tick() == []
    clock.t += 0.5
    r = sh.tick()
    assert [(x.action, x.tid[-1]) for x in r] == [("resume", "a")]
    assert sig.sent[-1][2] == signal.SIGCONT
    clock.t += 0.5
    assert sh.tick() == []
    clock.t += 0.5
    assert [x.tid[-1] for x in sh.tick()] == ["c"]
    # a dip below resume restarts the hold
    meminfo(path, 4.4)
    clock.t += 1
    sh.tick()
    meminfo(path, 4.6)
    clock.t += 1
    assert sh.tick() == []
    assert len(actions) == 6


def test_shedder_kills_every_non_pinned_terminal_at_floor_plus_one(tmp_path):
    terms = _terms()
    sh, clock, sig, path, actions = _shedder(tmp_path, [3.9], terms,
                                             pins={"d-1700000000-0000000a"})
    sh.tick()                                            # stop d
    meminfo(path, 3.5)                                   # floor + 1: kill, all at once
    a = sh.tick()
    assert [(x.action, x.tid[-1]) for x in a] == [("kill", "d"), ("kill", "b"), ("kill", "c")]
    assert all(s[2] == signal.SIGKILL for s in sig.sent[1:])
    assert not any(s[0].endswith("a") for s in sig.sent)        # pinned: never
    assert sh.stopped == []
    clock.t += 5
    assert sh.tick() == []                                # killed once, not again
    # a killed terminal that the registry shows ended is forgotten
    for t in terms:
        if t["tid"][-1] in "dbc":
            t["state"] = "exited"
    sh.tick()
    assert sh.killed == set()


def test_shedder_dry_run_and_unreadable_memory(tmp_path):
    sh, clock, sig, path, actions = _shedder(tmp_path, [3.0], _terms(), dry_run=True)
    a = sh.tick()
    assert a and all(x.how == "dry-run" for x in a) and sig.sent == []
    sh2, _c, sig2, path2, _a = _shedder(tmp_path, [9], _terms())
    path2.write_text("garbage\n")
    assert sh2.tick() == [] and sig2.sent == []


def test_signaller_tree_fallback_and_scope(monkeypatch):
    class CP:
        def __init__(self, rc=0, out=""):
            self.returncode, self.stdout = rc, out
    ps = "  100     1\n  101   100\n  102   101\n  103   100\n  200     1\n"
    calls, killed = [], []

    def run(argv, **kw):
        calls.append(argv)
        if argv[0] == "ps":
            return CP(0, ps)
        return CP(1)                       # systemctl: no such scope
    s = ds.Signaller(run=run, kill=lambda p, sig: killed.append((p, sig)), use_scopes=False)
    assert s.signal("d-1700000000-0000000a", 100, signal.SIGSTOP) == "tree"
    assert sorted(p for p, _ in killed) == [100, 101, 102, 103]
    assert 200 not in [p for p, _ in killed]
    assert s.signal("d-1700000000-0000000a", None, signal.SIGSTOP) == "none"
    # with scopes and systemctl: the scope is signalled, the tree is not
    monkeypatch.setattr(ds.shutil, "which", lambda n: "/usr/bin/" + n)
    killed.clear()
    s2 = ds.Signaller(run=lambda argv, **kw: calls.append(argv) or CP(0),
                      kill=lambda p, sig: killed.append(p), use_scopes=True)
    assert s2.signal("d-1700000000-0000000a", 100, signal.SIGKILL) == "scope"
    assert calls[-1] == ["systemctl", "--user", "kill", "--signal=SIGKILL",
                         "beast-den-d-1700000000-0000000a.scope"]
    assert killed == []


def _until(pred, timeout=5.0):
    """Poll pred() until it is true or `timeout` s pass; its last value.
    A deadline, not a fixed sleep, so a loaded host is slower, not red."""
    end = time.monotonic() + timeout
    while True:
        v = pred()
        if v or time.monotonic() >= end:
            return v
        time.sleep(0.02)


def _gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_signaller_tree_on_real_processes():
    """The portable fallback on this host: a real process tree is stopped,
    continued and killed through ps."""
    p = subprocess.Popen(["/bin/sh", "-c", "sleep 30 & sleep 30 & wait"])
    try:
        s = ds.Signaller(use_scopes=False)

        def forked():                       # sh and both sleeps
            t = ds.process_tree(p.pid)
            return t if len(t) >= 3 else None

        tree = _until(forked) or ds.process_tree(p.pid)
        assert p.pid in tree and len(tree) >= 3, tree
        assert s.signal("d-1700000000-0000000a", p.pid, signal.SIGKILL) == "tree"
        p.wait(timeout=5)
        for child in tree:
            if child != p.pid:
                assert _until(lambda c=child: _gone(c)), f"child {child} survived"
    finally:
        if p.poll() is None:
            p.kill()


def test_shed_thread_one_per_host(clean):
    ddir = str(clean / "run" / "den")
    ticks = {"a": 0, "b": 0}

    class S:
        def __init__(self, k):
            self.k = k

        def tick(self):
            ticks[self.k] += 1
            return []
    a = ds.ShedThread(S("a"), ddir, sample_s=0.01)
    b = ds.ShedThread(S("b"), ddir, sample_s=0.01)
    a.start()
    try:
        assert _until(lambda: ticks["a"] > 5), ticks
        b.start()
        time.sleep(0.2)        # a fixed window in which b must never tick
    finally:
        a.stop()
        b.stop()
    assert ticks["b"] == 0


def test_attach_shedder_only_when_enabled(clean, monkeypatch):
    class Api:
        ddir = str(clean / "run" / "den")
        den = type("D", (), {"holder": RecHolder("1700000000")})()
        sent = []

        def _send(self, t, b, c):
            self.sent.append(t)

        def _role(self):
            return "spark-1"

        def _link(self, tid=""):
            return ""
    api = Api()
    ds.attach_shedder(api)
    assert getattr(api, "_den_shed", None) is None          # off by default
    den_on(monkeypatch, DEN_SHED="true")
    ds.attach_shedder(api)
    try:
        assert api._den_shed.alive
    finally:
        ds.detach_shedder(api)
    assert api._den_shed is None


# ---------------------------------------------------------------------------
# pins and drain
# ---------------------------------------------------------------------------


def _seed(d, h, recipes):
    """Live registry entries the RecHolder holds, oldest first."""
    with d.registry.edit() as terms:
        for i, r in enumerate(recipes):
            tid = f"d-1700000000-{i:08x}"
            terms.append({"tid": tid, "recipe": r, "state": "live", "epoch": "1700000000",
                          "created": f"2026-12-15T10:0{i}:00Z"})
            h.panes[tid] = PaneInfo(False, None, 80, 24, 500 + i)
    return [f"d-1700000000-{i:08x}" for i in range(len(recipes))]


def test_pins(clean, monkeypatch):
    p = ds.Pins(str(clean / "run" / "den"))
    assert p.all() == set()
    p.set("d-1700000000-0000000a", True)
    p.set("d-1700000000-0000000b", True)
    p.set("d-1700000000-0000000a", False)
    assert p.all() == {"d-1700000000-0000000b"}
    assert stat.S_IMODE(os.stat(p.path).st_mode) == 0o600
    with pytest.raises(den.DenError):
        p.set("../etc", True)


def test_drain_modes_pins_and_off(clean, monkeypatch):
    # den off: nothing at all, not even a den dir
    r = ds.drain("beast-spark down", mode="all")
    assert r["skipped"] == "beast-den is off" and not (clean / "run" / "den").exists()
    den_on(monkeypatch)
    d, h, _ = _den(clean, monkeypatch, RecHolder("1700000000"))
    shell, agent, shell2 = _seed(d, h, ["shell", "opencode", "shell"])
    # default DEN_DRAIN is off (no DEN_SPARK)
    assert ds.drain("x", d=d)["skipped"] == "DEN_DRAIN=off"
    ds.Pins(d.dir).set(shell2, True)
    r = ds.drain("engine.sh use vllm", mode="agents", d=d)
    assert r["drained"] == [agent] and sorted(r["kept"]) == sorted([shell, shell2])
    r = ds.drain("beast-spark down", mode="all", dry_run=True, d=d)
    assert r["drained"] == [shell] and r["kept"] == [shell2]
    assert shell in h.panes                                   # dry run ended nothing
    monkeypatch.setenv("DEN_SPARK", "true")                   # DEN_DRAIN defaults to all
    r = ds.drain("beast-spark down", d=d)
    assert r["mode"] == "all" and r["drained"] == [shell] and r["kept"] == [shell2]
    entry = d.registry.get(shell)
    assert entry["state"] == "exited" and entry["drained"] == "beast-spark down"
    r = ds.drain("spark-os-update reboot", include_pinned=True, d=d)
    assert r["drained"] == [shell2]
    rows = [json.loads(x) for x in open(clean / "run" / "den-audit.jsonl")]
    assert [x["route"] for x in rows] == ["den-drain"] * 3
    assert all("reason" in x and x["outcome"] == "ok" and x["login"] == "den-drain"
               for x in rows)
    assert stat.S_IMODE(os.stat(clean / "run" / "den-audit.jsonl").st_mode) == 0o600
    monkeypatch.setenv("DEN_DRAIN", "agents")
    assert ds.drain_mode() == "agents"
    monkeypatch.setenv("DEN_DRAIN", "everything")              # unknown: the default
    assert ds.drain_mode() == "all"


def _cli(args, env, cwd=REPO):
    return subprocess.run(["bash", os.path.join(REPO, "scripts", "den-spark.sh")] + args,
                          capture_output=True, text=True, env=env, cwd=cwd, timeout=60)


def _env(clean, **extra):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("OPENBEAST_", "DEN_", "BEAST_"))}
    env.update(OPENBEAST_CONF=str(clean / "openbeast.conf"),
               OPENBEAST_RUN_DIR=str(clean / "run"),
               OPENBEAST_DEN_DIR=str(clean / "run" / "den"),
               OPENBEAST_PYTHON=sys.executable)
    env.update({k: str(v) for k, v in extra.items()})
    return env


def test_cli_off_hook_and_budget(clean):
    env = _env(clean)
    r = _cli(["status"], env)
    assert r.returncode == 3 and "beast-den is off" in r.stderr
    r = _cli(["drain", "--hook", "--reason", "beast-spark down"], env)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    r = _cli(["budget", "--low", "5.1", "--drift", "1.1"], env)
    assert r.returncode == 0 and r.stdout.strip() == "DEN_MEM_MAX=0.5"
    # a hook never fails, even when python is missing
    r = _cli(["drain", "--hook"], dict(env, OPENBEAST_PYTHON="/nonexistent/python3"))
    assert r.returncode == 0
    r = _cli(["--help"], env)
    assert r.returncode == 0 and "den-spark.sh drain" in r.stdout


def test_cli_on_with_real_tmux(clean):
    """End to end on this Mac with real tmux: two shells, a pin, a drain
    through the hook, and the gate against a fake meminfo."""
    _tmux_or_skip()
    work = clean / "work"
    work.mkdir()
    env = _env(clean, BEAST_DEN="true", DEN_WORK_ROOTS=str(work),
               OPENBEAST_DEN_MEMINFO=meminfo(clean / "mi", 3.0))
    den_sh = os.path.join(REPO, "scripts", "den.sh")
    r = subprocess.run(["bash", den_sh, "new", "shell", "--cwd", str(work)], env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "not enough memory" in r.stderr
    assert "Traceback" not in r.stderr
    assert _cli(["gate"], env).returncode == 1
    env["OPENBEAST_DEN_MEMINFO"] = meminfo(clean / "mi", 9.0)
    assert _cli(["gate", "opencode"], env).stdout.strip() == "ok"
    tids = []
    try:
        for _ in range(2):
            r = subprocess.run(["bash", den_sh, "new", "shell", "--cwd", str(work)], env=env,
                               capture_output=True, text=True, timeout=60)
            assert r.returncode == 0, r.stderr
            tids.append(r.stdout.strip())
        assert _cli(["pin", tids[0]], env).returncode == 0
        assert _cli(["pins"], env).stdout.split() == [tids[0]]
        r = _cli(["drain", "--hook", "--reason", "beast-spark down"], env)
        assert r.returncode == 0 and r.stderr == ""            # DEN_DRAIN off: silent
        r = _cli(["drain", "--hook", "--reason", "beast-spark down"], dict(env, DEN_DRAIN="all"))
        assert r.returncode == 0 and "ended 1, kept 1" in r.stderr
        ls = json.loads(subprocess.run(["bash", den_sh, "ls", "--all", "--json"], env=env,
                                       capture_output=True, text=True, timeout=60).stdout)
        state = {t["tid"]: t for t in ls}
        assert state[tids[1]]["state"] == "exited" and state[tids[1]]["drained"] == "beast-spark down"
        assert state[tids[0]]["state"] == "live"
        r = _cli(["status", "--json"], env)
        st = json.loads(r.stdout)
        assert st["thresholds"]["spawn"] == 4.5 and st["pinned"] == [tids[0]]
    finally:
        sock = subprocess.run(["bash", den_sh, "socket"], env=env, capture_output=True,
                              text=True).stdout.strip()
        if sock:
            subprocess.run([den.find_tmux(), "-S", sock, "kill-server"], capture_output=True)


# ---------------------------------------------------------------------------
# den-exec: scopes, oom_score_adj, the portable fallback
# ---------------------------------------------------------------------------


def _den_exec(tmp_path, extra_env, argv):
    env = {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "HOME": str(tmp_path)}
    env.update(extra_env)
    return subprocess.run(["bash", os.path.join(REPO, "scripts", "den", "den-exec"),
                           "d-1700000000-0badcafe", "--"] + argv,
                          capture_output=True, text=True, env=env, timeout=30)


def test_den_exec_scope_and_oom(tmp_path):
    (tmp_path / "bin").mkdir()
    log = tmp_path / "sdrun.log"
    fake = tmp_path / "bin" / "systemd-run"
    fake.write_text("#!/bin/bash\necho \"$*\" >> %s\n"
                    "while [[ $# -gt 0 && $1 != -- ]]; do shift; done; shift; exec \"$@\"\n" % log)
    fake.chmod(0o755)
    oom = tmp_path / "oom_score_adj"
    oom.write_text("0\n")
    r = _den_exec(tmp_path, {"DEN_EXEC_SCOPE": "systemd", "DEN_EXEC_OOM": "1000",
                             "DEN_EXEC_SLICE": "beast-den.slice",
                             "DEN_EXEC_MEM_MAX": "536870912", "DEN_EXEC_MEM_HIGH": "483183820",
                             "DEN_EXEC_OOM_PATH": str(oom), "DEN_EXEC_KIND": "agent",
                             "SOME_API_KEY": "s3cret"}, ["/usr/bin/env"])
    assert r.returncode == 0, r.stderr
    assert oom.read_text().strip() == "1000"
    calls = log.read_text().splitlines()
    assert calls[0] == "--user --scope --quiet --collect -- true"       # the probe
    assert calls[1].startswith("--user --scope --quiet --collect "
                               "--unit=beast-den-d-1700000000-0badcafe --slice=beast-den.slice ")
    assert "-p MemorySwapMax=0 -p MemoryMax=536870912 -p MemoryHigh=483183820 -- /usr/bin/env" in calls[1]
    out = r.stdout
    assert "OPENBEAST_DEN_TERMINAL=d-1700000000-0badcafe" in out
    assert "DEN_EXEC_" not in out and "SOME_API_KEY" not in out


def test_den_exec_fallbacks(tmp_path):
    (tmp_path / "bin").mkdir()
    # no systemd-run at all (macOS): a plain exec, the program still runs
    r = _den_exec(tmp_path, {"DEN_EXEC_SCOPE": "systemd", "DEN_EXEC_OOM": "1000",
                             "DEN_EXEC_OOM_PATH": str(tmp_path / "absent")}, ["/bin/echo", "hi"])
    assert r.returncode == 0 and r.stdout.strip() == "hi"
    assert not (tmp_path / "absent").exists()
    # a systemd-run whose user bus is down: the probe fails, plain exec
    fake = tmp_path / "bin" / "systemd-run"
    fake.write_text("#!/bin/bash\nexit 1\n")
    fake.chmod(0o755)
    r = _den_exec(tmp_path, {"DEN_EXEC_SCOPE": "systemd"}, ["/bin/echo", "ok"])
    assert r.returncode == 0 and r.stdout.strip() == "ok"
    # a bad slice name is never handed to systemd-run
    fake.write_text("#!/bin/bash\necho CALLED >&2; while [[ $1 != -- ]]; do shift; done; shift; exec \"$@\"\n")
    r = _den_exec(tmp_path, {"DEN_EXEC_SCOPE": "systemd", "DEN_EXEC_SLICE": "x;rm -rf /"},
                  ["/bin/echo", "safe"])
    assert r.stdout.strip() == "safe" and "CALLED" not in r.stderr
    # nothing set: exactly as before
    r = _den_exec(tmp_path, {}, ["/bin/echo", "plain"])
    assert r.returncode == 0 and r.stdout.strip() == "plain"


# ---------------------------------------------------------------------------
# the unit templates
# ---------------------------------------------------------------------------


def test_units_render_and_never_enable(tmp_path, monkeypatch):
    units = ds.render_units(python="/usr/bin/python3", mem_max=0.5)
    assert set(units) == {"beast-den.slice", "beast-den-tmux.service", "beast-den-shed.service"}
    for name, text in units.items():
        assert not re.search(r"^\[Install\]", text, re.M), name
        assert "@REPO@" not in text and "@PY@" not in text and "@MEMORY@" not in text
    tmux = units["beast-den-tmux.service"]
    assert "Restart=no" in tmux and "Slice=beast-den.slice" in tmux
    assert "ExecStartPre=/usr/bin/python3 %s/agents/den_spark.py boot-gate" % den.REPO_DIR in tmux
    assert "server-start" in tmux
    sl = units["beast-den.slice"]
    assert "MemoryMax=536870912" in sl and "MemorySwapMax=0" in sl
    assert "CPUWeight=20" in sl and "TasksMax=256" in sl
    shed = units["beast-den-shed.service"]
    assert "StartLimitBurst=3" in shed and "OOMScoreAdjust=-" not in shed
    # no DEN_MEM_MAX: the slice says how to get one rather than inventing it
    monkeypatch.delenv("DEN_MEM_MAX", raising=False)
    assert "MemoryMax=" not in ds.render_units(mem_max=0)["beast-den.slice"].replace(
        "# MemoryMax", "")
    paths = ds.install_units(str(tmp_path / "u"), python="/usr/bin/python3", mem_max=0.5)
    assert sorted(os.path.basename(p) for p in paths) == sorted(units)
    assert all(stat.S_IMODE(os.stat(p).st_mode) == 0o644 for p in paths)
    assert sorted(os.listdir(tmp_path / "u")) == sorted(units)     # nothing else written


# Review 2026-12-15: one agent-recipe list; OpenCode's recipes are agents.
def test_opencode_recipes_are_agents_everywhere(monkeypatch):
    import den_api
    for r in den.OPENCODE_RECIPES:
        assert r in den.AGENT_RECIPES and ds.is_agent(r) and r in den_api.AGENT_RECIPES
    assert ds.AGENT_RECIPES is den.AGENT_RECIPES is den_api.AGENT_RECIPES
    th = ds.thresholds(2.5)
    monkeypatch.setenv("DEN_MAX_AGENT_TERMINALS", "1")
    live = [{"tid": "d-1700000000-0000000a", "recipe": "opencode"}]
    assert ds.spawn_refusal("opencode-service", live, avail=9, th=th)
    terms = [{"tid": "d-1700000001-0000000a", "recipe": "shell", "state": "live", "created": "2"},
             {"tid": "d-1700000000-0000000b", "recipe": "opencode-service", "state": "live",
              "created": "1"}]
    assert ds.shed_order(terms, set())[0]["recipe"] == "opencode-service"
    monkeypatch.setattr(ds, "scopes_enabled", lambda: True)
    assert ds.exec_env({"recipe": "opencode-attach"})["DEN_EXEC_KIND"] == "agent"


# Review 2026-12-15: a signal that reaches nothing is a failure, never "done".
class NoneSignaller(RecSignaller):
    def signal(self, tid, pid, sig):
        self.sent.append((tid, pid, sig))
        return "none"


def test_shedder_never_records_an_unreached_terminal_as_shed(tmp_path):
    terms = _terms()
    sh, clock, sig, path, actions = _shedder(tmp_path, [3.9], terms)
    sh.signaller = NoneSignaller()
    a = sh.tick()
    # A failed stop freed nothing: the same step moves on to the next one
    # (review 2026-12-25, U005-15), never recording any as stopped.
    assert [(x.action, x.tid[-1], x.how) for x in a] == \
        [("stop", t, "none") for t in "dbca"]
    assert sh.stopped == [] and "d-1700000000-0000000d" in sh.unstoppable
    clock.t += 0.25
    assert sh.tick() == []                                # once a step, not 4 Hz
    meminfo(path, 3.4)
    clock.t += 1.0
    a = sh.tick()
    assert a and all(x.how == "none" for x in a) and sh.killed == set()
    clock.t += 0.25
    assert sh.tick() == []                                # retried once a step, not 4 Hz
    clock.t += 1.0
    assert len(sh.tick()) == 4                            # and retried, never forgotten


class FlakySignaller(RecSignaller):
    """SIGSTOP never reaches the tids in `fail` (until they are removed)."""

    def __init__(self, fail):
        super().__init__()
        self.fail = set(fail)

    def signal(self, tid, pid, sig):
        self.sent.append((tid, pid, sig))
        return "none" if tid in self.fail else "tree"


def test_a_stop_that_failed_once_is_retried_not_exempt_for_life(tmp_path):
    """Review 2026-12-25 (U005-15): one briefly unreadable pid used to exempt
    a terminal from the stop level until it ended."""
    terms = _terms()
    sh, clock, sig, path, actions = _shedder(tmp_path, [3.9], terms)
    sh.signaller = FlakySignaller({"d-1700000000-0000000d"})
    a = sh.tick()
    assert [(x.tid[-1], x.how) for x in a] == [("d", "none"), ("b", "tree")]
    assert sh.stopped == ["d-1700000000-0000000b"]
    sh.signaller.fail.clear()                             # the pid is readable again
    clock.t += 1.0
    a = sh.tick()                                         # not yet: c is next, d waits
    assert [(x.tid[-1], x.how) for x in a] == [("c", "tree")]
    clock.t += ds.STOP_RETRY_S
    a = sh.tick()
    assert [(x.tid[-1], x.how) for x in a] == [("d", "tree")]
    assert sh.stopped == ["d-1700000000-0000000b", "d-1700000000-0000000c",
                          "d-1700000000-0000000d"]
    assert not sh.unstoppable


def test_memory_back_at_the_resume_line_forgets_failed_stops(tmp_path):
    terms = _terms()
    sh, clock, sig, path, actions = _shedder(tmp_path, [3.9], terms)
    sh.signaller = FlakySignaller({"d-1700000000-0000000d"})
    sh.tick()
    assert "d-1700000000-0000000d" in sh.unstoppable
    meminfo(path, 4.6)
    clock.t += 0.25
    sh.tick()
    assert sh.unstoppable == {}


def test_shedder_kill_falls_back_to_the_holder(tmp_path):
    terms = _terms()
    ended = []
    sh, clock, sig, path, actions = _shedder(tmp_path, [3.4], terms,
                                             hard_kill=lambda tid: ended.append(tid) or True)
    sh.signaller = NoneSignaller()
    a = sh.tick()
    assert {x.how for x in a} == {"holder"} and len(ended) == 4
    assert sh.killed == {x.tid for x in a}


def test_term_source_uses_the_hosts_holder(tmp_path, monkeypatch):
    made = []

    class H:
        def terminals(self):
            return {"d-1700000000-0000000a": den.PaneInfo(False, None, 80, 24, 4242)}

        def kill(self, tid):
            made.append(("kill", tid))
            return True

    monkeypatch.setattr(den, "make_holder", lambda d=None: made.append(d) or H())
    src = ds.TermSource(str(tmp_path))
    assert src.pid_of("d-1700000000-0000000a") == 4242
    assert src.kill("d-1700000000-0000000a") is True
    assert made[0] == str(tmp_path)


def test_audit_marks_an_unreached_signal_as_a_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(den, "run_dir", lambda: str(tmp_path))
    monkeypatch.setattr(den, "make_holder", lambda d=None: None)
    sh = ds.make_shedder(str(tmp_path / "den"))
    sh.on_action(ds.Action("kill", "d-1700000000-0000000a", 3.0, "kill", "none"))
    row = json.loads((tmp_path / "den-audit.jsonl").read_text().splitlines()[-1])
    assert row["outcome"] == "failed" and row["how"] == "none"
    sh.on_action(ds.Action("stop", "d-1700000000-0000000a", 3.9, "stop", "tree"))
    row = json.loads((tmp_path / "den-audit.jsonl").read_text().splitlines()[-1])
    assert row["outcome"] == "ok" and row["action"] == "stop" and row["avail_gib"] == 3.9


# Review 2026-12-25 (C02-8): shed and drain rows are den_api's schema, through
# the one rotating writer.
DEN_API_AUDIT_KEYS = {"ts", "login", "device", "verified", "peer", "route", "term",
                      "outcome", "ms"}


def test_shed_and_drain_rows_share_den_apis_schema_and_rotation(tmp_path, monkeypatch):
    monkeypatch.setattr(den, "run_dir", lambda: str(tmp_path))
    monkeypatch.setattr(den, "make_holder", lambda d=None: None)
    sh = ds.make_shedder(str(tmp_path / "den"))
    sh.on_action(ds.Action("kill", "d-1700000000-0000000a", 3.0, "kill", "tree"))
    ds._audit_row(str(tmp_path), "den-drain", None, "ok",
                  {"reason": "x", "mode": "all", "drained": 1, "kept": 0})
    rows = [json.loads(x) for x in (tmp_path / "den-audit.jsonl").read_text().splitlines()]
    assert [r["login"] for r in rows] == ["den-shed", "den-drain"]
    for r in rows:
        assert DEN_API_AUDIT_KEYS <= set(r), r
        assert r["device"] == r["route"] == r["login"] and r["verified"] is True
    # The same writer as den_api: rotated at the cap.
    path = tmp_path / "den-audit.jsonl"
    den.write_audit({"x": 1}, path=str(path), max_bytes=10)
    assert (tmp_path / "den-audit.jsonl.1").exists()
    assert [json.loads(x) for x in path.read_text().splitlines()][0]["x"] == 1
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


# Review 2026-12-15: stopped terminals are resumed when the shedder leaves,
# and handed on (on disk) when it dies without leaving.
def test_shed_thread_resumes_what_it_stopped_on_exit(tmp_path):
    terms = _terms()
    state = str(tmp_path / "den" / ds.STOPPED_FILE)
    sh, clock, sig, path, actions = _shedder(tmp_path, [3.9], terms, state_path=state)
    t = ds.ShedThread(sh, str(tmp_path / "den"), sample_s=0.01)
    t.run(duration=0.05)
    stops = [s for s in sig.sent if s[2] == signal.SIGSTOP]
    conts = [s for s in sig.sent if s[2] == signal.SIGCONT]
    assert stops and sorted(c[0] for c in conts) == sorted(s[0] for s in stops)
    assert sh.stopped == [] and ds.load_stopped(state) == []


def test_stopped_tids_survive_a_dead_shedder(tmp_path):
    terms = _terms()
    state = str(tmp_path / "den" / ds.STOPPED_FILE)
    sh, clock, sig, path, actions = _shedder(tmp_path, [3.9], terms, state_path=state)
    sh.tick()                                   # stops d, then the process "dies"
    assert ds.load_stopped(state) == ["d-1700000000-0000000d"]
    sh2, clock2, sig2, path2, _a = _shedder(tmp_path, [6.0], terms, state_path=state)
    assert sh2.stopped == ["d-1700000000-0000000d"]
    sh2.tick()
    clock2.t += ds.RESUME_HOLD_S + 1
    r = sh2.tick()
    assert [(x.action, x.tid[-1]) for x in r] == [("resume", "d")]
    assert ds.load_stopped(state) == []


def test_drain_resumes_a_stopped_terminal_before_ending_it(tmp_path, monkeypatch):
    tid = "d-1700000000-0000000d"
    ddir = tmp_path / "den"
    ddir.mkdir(mode=0o700)
    ds.save_stopped(str(ddir / ds.STOPPED_FILE), [tid])
    order = []

    class D:
        dir = str(ddir)

        class holder:
            @staticmethod
            def terminals():
                return {tid: den.PaneInfo(False, None, 80, 24, 4321)}

        class registry:
            @staticmethod
            @__import__("contextlib").contextmanager
            def edit():
                yield []

        def list(self):
            return [{"tid": tid, "state": "live", "recipe": "shell"}]

        def kill(self, t):
            order.append(("kill", t))

    class S:
        def signal(self, t, pid, sig):
            order.append(("sig", t, pid, sig))
            return "tree"

    monkeypatch.setattr(den, "enabled", lambda: True)
    monkeypatch.setattr(den, "run_dir", lambda: str(tmp_path))
    monkeypatch.setattr(ds, "Signaller", S)
    out = ds.drain("test", mode="all", d=D())
    assert out["drained"] == [tid]
    assert order == [("sig", tid, 4321, signal.SIGCONT), ("kill", tid)]


def test_term_source_kills_a_pre_switch_terminal_through_its_own_holder(tmp_path, monkeypatch):
    used = []

    class H:
        def __init__(self, name):
            self.name = name

        def kill(self, tid):
            used.append(self.name)
            return True

    monkeypatch.setattr(den, "make_holder", lambda d=None: H("tmux"))
    monkeypatch.setattr(den, "holder_for", lambda name, d=None: H(name))
    src = ds.TermSource(str(tmp_path))
    src._terms = [{"tid": "d-1700000000-0000000a", "holder": "herdr"}]
    assert src.kill("d-1700000000-0000000a") and used == ["herdr"]


# Review 2026-12-15: den.py run as a script raised den_spark's den.DenError,
# a different class from __main__.DenError: a traceback, not a refusal.
def test_den_py_cli_refusal_from_m4_is_a_message_not_a_traceback(clean):
    work = clean / "work"
    work.mkdir()
    fake_tmux = clean / "tmux"           # -V only: the gate refuses before any server
    fake_tmux.write_text("#!/bin/sh\necho 'tmux 3.4'\n")
    fake_tmux.chmod(0o755)
    env = _env(clean, BEAST_DEN="true", DEN_WORK_ROOTS=str(work),
               OPENBEAST_DEN_MEMINFO=meminfo(clean / "mi", 1.0),
               OPENBEAST_DEN_TMUX=str(fake_tmux))
    r = subprocess.run([sys.executable, os.path.join(REPO, "agents", "den.py"), "new", "shell",
                        "--cwd", str(work)], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1, r.stderr
    assert "not enough memory" in r.stderr and "Traceback" not in r.stderr


def test_a_boolean_typo_reads_as_off_like_the_shell(clean, monkeypatch, capsys):
    """X11-4: _bool returned the caller's DEFAULT for a non-boolean, so
    `DEN_SHED=ture` on a DEN_SPARK host (default on) stayed ON in silence,
    where scripts/lib/conf.sh _ob_bool reads every boolean typo as false.
    The rule is shared now (agents/obconf.py): false, with a warning; and a
    trailing comment, quoted or not, is not part of the word."""
    import obconf
    monkeypatch.setattr(obconf, "_WARNED", set())
    den_on(monkeypatch, DEN_SPARK="true")
    assert ds.shed_enabled() is True                  # unset: DEN_SPARK's default
    (clean / "openbeast.conf").write_text("DEN_SHED=ture\nDEN_SCOPES=\"off\"  # not here\n"
                                          "DEN_SERVER_UNIT=yes  # on\n")
    assert ds.shed_enabled() is False
    assert "DEN_SHED='ture' is not a boolean" in capsys.readouterr().err
    assert ds.scopes_enabled() is False and ds.server_unit_enabled() is True


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
