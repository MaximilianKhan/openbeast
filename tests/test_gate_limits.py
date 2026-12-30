"""Live gate limits: agents/gate_limits.py, the gate's use of it, /api/slot,
and scripts/limits.sh (the one command that changes them with no restart)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "agents"))
import gate_limits as gl  # noqa: E402


def test_clean_keeps_only_valid_keys():
    assert gl.clean({"max_tokens_default": 16384, "thinking_default": "ON ", "x": 1}) == {
        "max_tokens_default": 16384, "thinking_default": "on"}
    assert gl.clean({"max_tokens_default": 0}) == {"max_tokens_default": 0}          # 0 = off, a real value
    for bad in (-1, True, "8192", 1.5, gl.MAX_CAP + 1, None):
        assert gl.clean({"max_tokens_default": bad}) == {}, bad
    assert gl.clean({"thinking_default": "maybe"}) == {} and gl.clean([1, 2]) == {} and gl.clean(None) == {}


def test_parse_tokens():
    p = gl.parse_tokens
    assert (p("16384"), p("16k"), p("16,384"), p(" 32K "), p("off"), p("0"), p("none")) == (
        16384, 16384, 16384, 32768, 0, 0, 0)
    for bad in ("", "lots", "-5", "1.5k", "k", str(gl.MAX_CAP + 1), "99999k"):
        assert p(bad) is None, bad


def test_write_read_and_an_empty_doc_removes_the_file(tmp_path):
    f = str(tmp_path / "run" / "gate-limits.json")
    assert gl.write(f, {"max_tokens_default": 32768, "junk": 1}) == {"max_tokens_default": 32768}
    assert gl.read(f) == {"max_tokens_default": 32768}
    assert [n for n in os.listdir(os.path.dirname(f)) if n.startswith(".gate-limits.")] == []   # no temp left
    assert gl.write(f, {}) == {} and not os.path.exists(f)
    assert gl.write(f, {}) == {}                                                     # idempotent


def test_a_missing_or_broken_file_overrides_nothing(tmp_path):
    f = tmp_path / "gate-limits.json"
    live = gl.Live(str(f))
    assert live.max_tokens(8192) == 8192 and live.thinking("on") == "on"
    f.write_text("{not json")
    assert live.max_tokens(8192) == 8192 and live.thinking("on") == "on"
    f.write_text('{"max_tokens_default": "a lot", "thinking_default": 7}')
    assert live.max_tokens(8192) == 8192 and live.thinking(None) is None


def test_live_follows_the_file_without_a_restart(tmp_path):
    f = str(tmp_path / "gate-limits.json")
    live = gl.Live(f)
    assert live.max_tokens(8192) == 8192
    gl.write(f, {"max_tokens_default": 32768})
    assert live.max_tokens(8192) == 32768 and live.thinking("on") == "on"            # an absent key: the default
    gl.write(f, {"max_tokens_default": 0, "thinking_default": "none"})
    assert live.max_tokens(8192) == 0 and live.thinking("on") is None                # off and "adds nothing"
    gl.write(f, {"thinking_default": "off"})
    assert live.max_tokens(8192) == 8192 and live.thinking("on") == "off"
    os.unlink(f)
    assert live.max_tokens(8192) == 8192 and live.thinking("on") == "on"


def test_the_gate_applies_the_live_values(tmp_path, monkeypatch):
    pytest.importorskip("starlette")
    pytest.importorskip("httpx")
    import edge
    f = str(tmp_path / "gate-limits.json")
    monkeypatch.setattr(edge, "LIVE_LIMITS", gl.Live(f))
    monkeypatch.setattr(edge, "MAX_TOKENS_DEFAULT", 8192)
    monkeypatch.setattr(edge, "THINKING_DEFAULT", "on")
    assert (edge.live_max_tokens_default(), edge.live_thinking_default()) == (8192, "on")
    gl.write(f, {"max_tokens_default": 32768, "thinking_default": "off"})
    assert (edge.live_max_tokens_default(), edge.live_thinking_default()) == (32768, "off")
    # a device's own cap still wins over the live gate-wide one
    assert edge.device_max_tokens({"max_tokens_default": 4096}, edge.live_max_tokens_default()) == 4096
    assert edge.device_max_tokens({}, edge.live_max_tokens_default()) == 32768
    body = {"messages": []}
    assert edge._apply_max_tokens_default(body, edge.live_max_tokens_default()) and body["max_tokens"] == 32768
    sent = {"messages": [], "max_completion_tokens": 100}
    assert not edge._apply_max_tokens_default(sent, edge.live_max_tokens_default()) and "max_tokens" not in sent


# ---- scripts/limits.sh, in a scratch rig --------------------------------------------

@pytest.fixture
def rig(tmp_path):
    r = tmp_path / "rig"
    (r / "scripts").mkdir(parents=True)
    (r / "agents").mkdir()
    shutil.copytree(os.path.join(REPO, "scripts", "lib"), r / "scripts" / "lib")
    for s in ("limits.sh", "clients.sh"):
        shutil.copy(os.path.join(REPO, "scripts", s), r / "scripts" / s)
    shutil.copy(os.path.join(REPO, "agents", "gate_limits.py"), r / "agents" / "gate_limits.py")
    (r / "openbeast.conf").write_text("EDGE_GATE=true\nAGENT_PROFILE=deepseek-best\nINFERENCE_THINKING=on\n")

    def run(*args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENBEAST_")}
        env["PY"] = sys.executable
        p = subprocess.run(["bash", str(r / "scripts" / "limits.sh"), *args], capture_output=True, text=True,
                           env=env, timeout=120)
        return p.returncode, p.stdout + p.stderr

    run.dir = r
    return run


def test_limits_sh_shows_the_profile_values_and_changes_them_live(rig):
    conf_before = (rig.dir / "openbeast.conf").read_text()
    rc, out = rig()
    assert rc == 0 and "8,192 tokens per model call" in out and "(openbeast.conf / profile)" in out, out
    assert "thinking default             on" in out and "per model call (reasoning included)" in out, out
    rc, out = rig("reply", "32k")
    assert rc == 0 and "32,768 tokens per model call   (live override)" in out, out
    assert "without the override         reply cap 8,192, thinking on" in out, out
    assert json.loads((rig.dir / ".run" / "gate-limits.json").read_text()) == {"max_tokens_default": 32768}
    rc, out = rig("thinking", "off")
    assert rc == 0 and "thinking default             off   (live override)" in out, out
    rc, out = rig("reply", "off")
    assert rc == 0 and "none added: the engine's own default" in out, out
    rc, out = rig("--json")
    doc = json.loads(out)
    assert (doc["reply_cap"], doc["thinking"], doc["started_with"]) == (
        0, "off", {"reply_cap": 8192, "thinking": "on"}), doc
    rc, out = rig("reply", "default")
    assert rc == 0 and "8,192 tokens per model call   (openbeast.conf / profile)" in out, out
    assert json.loads((rig.dir / ".run" / "gate-limits.json").read_text()) == {"thinking_default": "off"}
    rc, out = rig("reset")
    assert rc == 0 and not (rig.dir / ".run" / "gate-limits.json").exists() and "live override" not in out, out
    assert (rig.dir / "openbeast.conf").read_text() == conf_before                  # the conf is never edited


def test_limits_sh_refuses_what_it_does_not_understand(rig):
    for args in (("reply", "lots"), ("reply",), ("thinking", "maybe"), ("frobnicate",), ("device", "x")):
        rc, out = rig(*args)
        assert rc == 2, (args, out)
    assert not (rig.dir / ".run" / "gate-limits.json").exists()
    rc, out = rig("--help")
    assert rc == 0 and "limits.sh reply 32k" in out, out


def test_limits_sh_says_when_the_gate_is_off(rig):
    (rig.dir / "openbeast.conf").write_text("EDGE_GATE=false\n")
    rc, out = rig()
    assert rc == 0 and "beast-gate is off" in out, out


# ---- the serve declaration (.run/gate-serve.json): what the serving engine needs from the gate

def test_serve_declaration_clean_and_cli(tmp_path):
    p = str(tmp_path / ".run" / gl.SERVE_FILENAME)
    assert gl.serve_path_for(str(tmp_path / ".run")) == p
    assert gl.clean_serve({"schema_compat": "yes", "serve": 3, "x": 1}) == {}       # a bool only
    assert gl.clean_serve({"schema_compat": False, "serve": " s ", "why": "w" * 300}) == \
        {"schema_compat": False, "serve": "s", "why": "w" * 200}
    assert gl.main(["serve-set", p, "on", "dsv41-1214d", "beast-spark"]) == 0
    live = gl.Live(p, gl.clean_serve)
    assert live.schema_compat() is True and live.get()["serve"] == "dsv41-1214d"
    assert gl.main(["serve-set", p, "off"]) == 0
    assert live.schema_compat() is False and "serve" not in live.get()
    assert gl.main(["serve-set", p, "maybe"]) == 2 and live.schema_compat() is False
    assert gl.main(["serve-set", p, "clear"]) == 0
    assert not os.path.exists(p) and live.schema_compat() is None
    # the limits file and the serve file never read each other's keys
    lim = gl.Live(gl.path_for(str(tmp_path / ".run")))
    gl.write(gl.path_for(str(tmp_path / ".run")), {"max_tokens_default": 8192})
    assert gl.read(gl.path_for(str(tmp_path / ".run")), gl.clean_serve) == {} and lim.schema_compat() is None


def test_read_failure_is_not_cached_as_deletion(tmp_path, monkeypatch):
    path = str(tmp_path / "limits")
    live = gl.Live(path)
    gl.write(path, {"max_tokens_default": 1234})
    assert live.max_tokens(4096) == 1234
    gl.write(path, {"max_tokens_default": 5678})

    def fail(*a, **kw):
        raise OSError("temporary failure")

    with monkeypatch.context() as mp:
        mp.setattr(gl, "open", fail, raising=False)
        assert live.max_tokens(4096) == 1234 and live.degraded
    assert live.max_tokens(4096) == 5678 and not live.degraded
    os.unlink(path)
    assert live.max_tokens(4096) == 4096
