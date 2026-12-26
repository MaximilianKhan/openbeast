#!/usr/bin/env python3
"""Where a Continue follow-up runs (owner decision D9, DEN_CONTINUE_TARGET).

  host  (the default) on this host against its own endpoint: exactly what
        Continue did before the setting existed;
  gate  on this host's disk, against another host's beast-gate (from the rig
        against spark-1's): Spark inference without Spark memory.

Pinned:
  * unset = host, and the runner's argv and env are as before;
  * gate: --base-url (and --model) on the argv, so the confirmed plan covers
    them; the remote gate's key only in the runner's environment, never in
    argv, the dry-run answer, the ledger or the audit;
  * the URL (https, or http to loopback only, no credentials) and the key
    file (0600, ours, no symlink, one key) are checked, and a setting that
    cannot work is a 409 that names the setting, never the key;
  * the profile switches match conf.sh's t2 table (parsed, so the two cannot
    drift apart silently);
  * a request may ask for `target`, and an unknown one is a 400.

Run: python3 -m pytest tests/test_den_continue_target.py -q
"""
import hashlib
import json
import os
import re
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS = os.path.join(REPO, "agents")
TESTS = os.path.dirname(os.path.abspath(__file__))
for _p in (AGENTS, TESTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import chat_continue  # noqa: E402
import chat_server  # noqa: E402
from chat_continue import Refusal  # noqa: E402
from test_chat_continue import cont, done_session, rig  # noqa: E402,F401  (fixture)

KEY = "k" * 20 + "0123456789abcdef0123456789abcdef0123456789ab"
KEYS = ("DEN_CONTINUE_TARGET", "DEN_CONTINUE_GATE_URL", "DEN_CONTINUE_GATE_KEY_FILE",
        "DEN_CONTINUE_MODEL", "DEN_CONTINUE_PROFILE")


@pytest.fixture(autouse=True)
def no_target_env(monkeypatch, tmp_path):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
        monkeypatch.delenv("OPENBEAST_" + k, raising=False)
    conf = tmp_path / "openbeast.conf"
    conf.write_text("")
    monkeypatch.setenv("OPENBEAST_CONF", str(conf))


def keyfile(tmp_path, body=KEY, mode=0o600):
    p = tmp_path / "gate.key"
    p.write_text(body + "\n")
    p.chmod(mode)
    return str(p)


def gate_conf(monkeypatch, tmp_path, **extra):
    monkeypatch.setenv("DEN_CONTINUE_TARGET", "gate")
    monkeypatch.setenv("DEN_CONTINUE_GATE_URL", "https://spark-1.tailnet.example:8443")
    monkeypatch.setenv("DEN_CONTINUE_GATE_KEY_FILE", keyfile(tmp_path))
    for k, v in extra.items():
        monkeypatch.setenv(k, v)


# ---------------------------------------------------------------------------
# the pure pieces
# ---------------------------------------------------------------------------


def test_default_is_host_and_bad_values_refuse():
    assert chat_continue.continue_target() == {"target": "host"}
    assert chat_continue.continue_target(conf=lambda k: None) == {"target": "host"}
    with pytest.raises(Refusal) as e:
        chat_continue.continue_target(conf=lambda k: "spark" if k == "DEN_CONTINUE_TARGET" else None)
    assert e.value.status == 409 and "DEN_CONTINUE_TARGET" in e.value.detail
    with pytest.raises(Refusal) as e:
        chat_continue.continue_target("elsewhere")
    assert e.value.status == 400
    # asking for gate with nothing configured names the missing setting
    with pytest.raises(Refusal) as e:
        chat_continue.continue_target("gate")
    assert "DEN_CONTINUE_GATE_URL" in e.value.detail


@pytest.mark.parametrize("raw,want", [
    ("https://spark-1.tailnet.example:8443", "https://spark-1.tailnet.example:8443/v1"),
    ("https://spark-1.tailnet.example:8443/v1/", "https://spark-1.tailnet.example:8443/v1"),
    ("http://127.0.0.1:18443/v1", "http://127.0.0.1:18443/v1"),
    ("http://localhost:18443", "http://localhost:18443/v1"),
])
def test_gate_url_normalised(raw, want):
    assert chat_continue.gate_url(raw) == want


@pytest.mark.parametrize("raw", [
    "", "spark-1:8443", "ftp://spark-1.tailnet.example/", "http://192.0.2.10:8443/v1",
    "https://user:pw@spark-1.tailnet.example:8443/v1", "https://spark-1.tailnet.example/v1?k=1",
    "https://spark-1.tailnet.example/v1#x", "https://:8443/v1", "https://h:99999/v1",
])
def test_gate_url_refused(raw):
    with pytest.raises(Refusal) as e:
        chat_continue.gate_url(raw)
    assert e.value.status == 409


def test_read_gate_key_checks_the_file(tmp_path):
    assert chat_continue.read_gate_key(keyfile(tmp_path)) == KEY
    bad = []
    p = keyfile(tmp_path, mode=0o644)
    bad.append(p)
    with pytest.raises(Refusal, match="0600"):
        chat_continue.read_gate_key(p)
    os.chmod(p, 0o600)
    link = tmp_path / "link.key"
    link.symlink_to(p)
    with pytest.raises(Refusal, match="unreadable"):
        chat_continue.read_gate_key(str(link))        # O_NOFOLLOW: never a symlink
    with pytest.raises(Refusal, match="unreadable"):
        chat_continue.read_gate_key(str(tmp_path / "missing.key"))
    for body in ("short", "two keys " + KEY, "x" * 600):
        with pytest.raises(Refusal) as e:
            chat_continue.read_gate_key(keyfile(tmp_path, body))
        assert body not in e.value.detail                  # never the content
    d = tmp_path / "dir.key"
    d.mkdir()
    with pytest.raises(Refusal):
        chat_continue.read_gate_key(str(d))


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs here")
def test_read_gate_key_refuses_a_fifo_at_once(tmp_path):
    """U003-4: without O_NONBLOCK the open of a FIFO blocked until a writer
    appeared, wedging the Continue request thread."""
    import threading
    fifo = tmp_path / "gate.key"
    os.mkfifo(fifo, 0o600)
    out = {}

    def call():
        try:
            chat_continue.read_gate_key(str(fifo))
        except Refusal as e:
            out["refusal"] = e
    t = threading.Thread(target=call, daemon=True)
    t.start()
    t.join(5)
    if t.is_alive():                       # unblock the thread before failing
        fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
        os.close(fd)
        pytest.fail("read_gate_key blocked on a FIFO")
    assert out["refusal"].status == 409
    assert "not a regular file" in out["refusal"].detail


def test_gate_target_env_and_profile(tmp_path, monkeypatch):
    gate_conf(monkeypatch, tmp_path, DEN_CONTINUE_MODEL="DeepSeek-V4.1-Flash-1017")
    t = chat_continue.continue_target()
    assert t["target"] == "gate" and t["base_url"] == "https://spark-1.tailnet.example:8443/v1"
    assert t["model"] == "DeepSeek-V4.1-Flash-1017" and t["profile"] == "deepseek-best"
    env = t["env"]
    assert env["OPENBEAST_API_KEY"] == KEY
    # the runner sends an ambient key only to an origin it was configured for
    assert env["OPENBEAST_AGENT_INFERENCE_URL"] == t["base_url"]
    assert env["OPENBEAST_INFERENCE_MODEL"] == "DeepSeek-V4.1-Flash-1017"
    for k, v in chat_continue.T2_PROFILE_ENV.items():
        assert env[k] == v
    monkeypatch.setenv("DEN_CONTINUE_PROFILE", "none")
    env = chat_continue.continue_target()["env"]
    assert set(env) == {"OPENBEAST_API_KEY", "OPENBEAST_AGENT_INFERENCE_URL",
                        "OPENBEAST_INFERENCE_MODEL"}
    monkeypatch.setenv("DEN_CONTINUE_PROFILE", "fastest")
    with pytest.raises(Refusal, match="DEN_CONTINUE_PROFILE"):
        chat_continue.continue_target()
    monkeypatch.setenv("DEN_CONTINUE_PROFILE", "deepseek-best")
    monkeypatch.setenv("DEN_CONTINUE_MODEL", "bad model; rm")
    with pytest.raises(Refusal, match="DEN_CONTINUE_MODEL"):
        chat_continue.continue_target()
    # a request may still ask for host
    assert chat_continue.continue_target("host") == {"target": "host"}


def test_profile_table_matches_conf_sh():
    """chat_continue.T2_PROFILE_ENV and AGENT_PROFILES mirror conf.sh's
    _ob_profile_value t2 table and _OB_AGENT_PROFILES. Parsed, not copied."""
    text = open(os.path.join(REPO, "scripts", "lib", "conf.sh"), encoding="utf-8").read()
    names = re.search(r'^_OB_AGENT_PROFILES="([^"]+)"', text, re.M).group(1).split()
    assert tuple(names) == chat_continue.AGENT_PROFILES
    body = text[text.index("_ob_profile_value() {"):]
    body = body[:body.index("\n}\n")]
    table = {}
    for m in re.finditer(r"t2:([A-Z_]+)\)\s+printf '([^'\\]+)\\n'", body):
        table[m.group(1)] = m.group(2)
    m = re.search(r"((?:t2:[A-Z_]+[\s|\\]*)+)\)\s*\n\s*printf '1\\n'", body)
    for k in re.findall(r"t2:([A-Z_]+)", m.group(1)):
        table[k] = "1"
    table.pop("LANG_PACK_VARIANT")          # chosen in chat_server's own process
    want = {("BEAST_ASSIST" if k == "BEAST_ASSIST" else "OPENBEAST_" + k): v
            for k, v in table.items()}
    assert want == chat_continue.T2_PROFILE_ENV


# ---------------------------------------------------------------------------
# through the route
# ---------------------------------------------------------------------------

#: A fake runner that records its argv AND the environment the gate target
#: sets (the key as a hash), then registers and finishes like the real one.
FAKE_RUNNER = """import hashlib, json, os, sys
sys.path.insert(0, {agents!r})
import sessions
argv = sys.argv[1:]
sid = argv[argv.index("--session-id") + 1]
log = argv[argv.index("--log-file") + 1]
task = argv[argv.index("--") + 1]
keys = ("OPENBEAST_AGENT_INFERENCE_URL", "OPENBEAST_INFERENCE_MODEL", "BEAST_ASSIST",
        "OPENBEAST_AGENT_MAX_TOKENS", "OPENBEAST_INFERENCE_THINKING")
seen = {{k: os.environ.get(k) for k in keys}}
seen["key_sha256"] = hashlib.sha256(os.environ.get("OPENBEAST_API_KEY", "").encode()).hexdigest()
with open(os.path.join(os.environ["FAKE_RUNNER_DIR"], sid + ".json"), "w") as f:
    f.write(json.dumps({{"argv": argv, "env": seen}}))
sessions.register(sid, kind="agent", title=task[:200], pid=os.getpid(),
                  workdir=os.getcwd(), model="m", transcript=log, meta={{}})
with open(log, "a") as f:
    f.write(json.dumps({{"type": "start", "task": task}}) + "\\n")
    f.write(json.dumps({{"type": "done", "summary": "ok"}}) + "\\n")
sessions.finalize(sid, "done", summary="ok")
"""


@pytest.fixture()
def grig(rig, tmp_path, monkeypatch):  # noqa: F811
    fake = tmp_path / "fake_runner_env.py"
    fake.write_text(FAKE_RUNNER.format(agents=AGENTS))
    monkeypatch.setattr(chat_server, "RUNNER_PATH", str(fake))
    for k in ("OPENBEAST_AGENT_INFERENCE_URL", "OPENBEAST_INFERENCE_MODEL", "BEAST_ASSIST",
              "OPENBEAST_AGENT_MAX_TOKENS", "OPENBEAST_INFERENCE_THINKING", "OPENBEAST_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    return rig


def record(rig, sid):
    import time
    p = rig.argv_dir / f"{sid}.json"
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not p.exists():
        time.sleep(0.05)
    return json.loads(p.read_text())


def test_route_host_default_is_unchanged(grig):
    src = done_session(grig)
    d = cont(grig, src, message="next", dry_run=True).json()
    assert d["target"] == "host" and d["target_url"] is None
    assert "--base-url" not in d["argv"]
    r = cont(grig, src, message="next", confirm_sha256=d["plan_sha256"])
    assert r.status_code == 201, r.text
    rec = record(grig, r.json()["session"]["id"])
    assert "--base-url" not in rec["argv"]
    assert rec["env"]["OPENBEAST_AGENT_INFERENCE_URL"] is None
    assert rec["env"]["BEAST_ASSIST"] is None


def test_route_gate_target(grig, tmp_path, monkeypatch):
    gate_conf(monkeypatch, tmp_path, DEN_CONTINUE_MODEL="DeepSeek-V4.1-Flash-1017")
    src = done_session(grig)
    dry = cont(grig, src, message="now on the spark", dry_run=True)
    assert dry.status_code == 200, dry.text
    d = dry.json()
    assert d["target"] == "gate" and d["target_profile"] == "deepseek-best"
    assert d["target_url"] == "https://spark-1.tailnet.example:8443/v1"
    argv = d["argv"]
    assert argv[argv.index("--base-url") + 1] == d["target_url"]
    assert argv[argv.index("--model") + 1] == "DeepSeek-V4.1-Flash-1017"
    assert KEY not in dry.text
    r = cont(grig, src, message="now on the spark", confirm_sha256=d["plan_sha256"])
    assert r.status_code == 201, r.text
    new = r.json()["session"]["id"]
    rec = record(grig, new)
    assert rec["env"]["key_sha256"] == hashlib.sha256(KEY.encode()).hexdigest()
    assert rec["env"]["OPENBEAST_AGENT_INFERENCE_URL"] == d["target_url"]
    assert rec["env"]["BEAST_ASSIST"] == "1" and rec["env"]["OPENBEAST_AGENT_MAX_TOKENS"] == "8192"
    assert rec["env"]["OPENBEAST_INFERENCE_THINKING"] == "on"
    assert KEY not in json.dumps(rec["argv"])
    raw = grig.audit_raw()
    assert KEY not in raw
    rows = [a for a in grig.audit_rows() if a["route"] == "POST /continue"]
    assert rows[-1]["target"] == "gate" and rows[-1]["outcome"] == "ok"
    import sessions
    assert KEY not in json.dumps(sessions.get(new))
    # the request can still ask for this host; the plan then differs
    h = cont(grig, src, message="now on the spark", dry_run=True, target="host").json()
    assert h["target"] == "host" and h["plan_sha256"] != d["plan_sha256"]
    # a confirm for the host plan does not start the gate plan
    r = cont(grig, src, message="now on the spark", confirm_sha256=h["plan_sha256"])
    assert r.status_code == 409 and "review again" in r.json()["detail"]


def test_route_gate_refusals_name_the_setting(grig, tmp_path, monkeypatch):
    src = done_session(grig)
    r = cont(grig, src, message="x", dry_run=True, target="nowhere")
    assert r.status_code == 400
    r = cont(grig, src, message="x", dry_run=True, target="gate")
    assert r.status_code == 409 and "DEN_CONTINUE_GATE_URL" in r.json()["detail"]
    gate_conf(monkeypatch, tmp_path)
    os.chmod(os.environ["DEN_CONTINUE_GATE_KEY_FILE"], 0o640)
    r = cont(grig, src, message="x", dry_run=True)
    assert r.status_code == 409 and "0600" in r.json()["detail"] and KEY not in r.text
    monkeypatch.setenv("DEN_CONTINUE_GATE_URL", "http://192.0.2.10:8443")
    os.chmod(os.environ["DEN_CONTINUE_GATE_KEY_FILE"], 0o600)
    r = cont(grig, src, message="x", dry_run=True)
    assert r.status_code == 409 and "loopback" in r.json()["detail"]
    assert not list(grig.argv_dir.iterdir()), "a refusal spawned something"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
