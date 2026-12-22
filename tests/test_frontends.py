"""scripts/frontends: config generators for Goose, Qwen Code, omp and Aider.

Offline: a scripted fake rig (tests/fakes/fake_agent_engine.py) plays
beast-gate + beast-slot. The unit tests need no frontend installed. The e2e
test runs each installed frontend through one tool-calling task when
OB_FRONTEND_E2E_APPS names a directory holding <name>/ installs (the layout
`frontend.sh <name> install` makes with OB_FRONTEND_APP=<dir>/<name>), and
OB_FRONTEND_E2E_PY names a python with the mcp module.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "frontends"))
sys.path.insert(0, os.path.join(ROOT, "tests", "fakes"))

import fake_agent_engine  # noqa: E402
import frontends  # noqa: E402

FE_SH = os.path.join(ROOT, "scripts", "frontends", "frontend.sh")
KEY = "ob-test-device-key-7f3a9c"


@pytest.fixture
def rig(tmp_path):
    keyf = tmp_path / "device.key"
    keyf.write_text(KEY + "\n")
    os.chmod(keyf, 0o600)
    fake_agent_engine.REQUESTS.clear()
    srv = fake_agent_engine.serve(0, model="fake-qwen4-35b-a3b", ctx=65536, key=KEY,
                                  tool_re=r"openbeast.{0,10}bash$",
                                  tool_args={"command": "echo FRONTEND_OK > proof.txt && cat proof.txt"})
    port = srv.server_address[1]
    envf = tmp_path / "client.env"
    envf.write_text("OPENBEAST_AGENT_INFERENCE_URL='http://127.0.0.1:%d/v1'\n"
                    "OPENBEAST_SLOT_URL='http://127.0.0.1:%d/api/slot'\n" % (port, port))
    yield {"port": port, "key_file": str(keyf), "env_file": str(envf), "tmp": tmp_path}
    srv.shutdown()


def configure(rig, name, *extra):
    home = rig["tmp"] / ("home-" + name)
    rc = frontends.main(["configure", name, "--home", str(home), "--env-file", rig["env_file"],
                         "--key-file", rig["key_file"], "--mcp-python", sys.executable,
                         "--repo", ROOT, *extra])
    assert rc == 0
    return home, json.loads((home / "frontend.json").read_text())


# ── the fake rig itself ──────────────────────────────────────────────────────

def test_fake_rig_requires_the_device_key(rig):
    base = "http://127.0.0.1:%d" % rig["port"]
    assert frontends.http_json(base + "/v1/models")[0] == 401
    code, body = frontends.http_json(base + "/v1/models", KEY)
    assert code == 200 and body["data"][0]["id"] == "fake-qwen4-35b-a3b"
    code, slot = frontends.http_json(base + "/api/slot")      # public, like the rig's
    assert code == 200 and slot["auth"] == "device" and slot["model"]["ctx"] == 65536


def test_fake_rig_policy_tool_then_answer():
    tools = [{"type": "function", "function": {"name": n}} for n in ("read", "openbeast-tools__bash")]
    kind, p = fake_agent_engine.decide({"messages": [{"role": "user", "content": "x"}], "tools": tools},
                                       r"openbeast.{0,10}bash$", {"command": "true"})
    assert kind == "tool" and p["name"] == "openbeast-tools__bash"
    msgs = [{"role": "user", "content": "x"}, {"role": "tool", "content": "OUT\nmore"}]
    assert fake_agent_engine.decide({"messages": msgs, "tools": tools}, "bash", {}) == ("text", "DONE OUT")
    assert fake_agent_engine.decide({"messages": msgs}, "bash", {}) == ("text", "ok")


# ── configure ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", frontends.FRONTENDS)
def test_configure_reads_the_rig_and_never_writes_the_key(rig, name):
    home, st = configure(rig, name)
    assert st["model"] == "fake-qwen4-35b-a3b"
    assert st["ctx"] == 65536                       # beast-slot model.ctx
    assert st["output_limit"] == 8192               # the gate's admission default
    assert st["auth"] == "device"
    for f in st["files"]:
        assert os.path.isfile(f)
    for p in home.rglob("*"):
        if p.is_file():
            assert KEY not in p.read_text(errors="replace"), p
    # key.sh hands the key over at run time
    out = subprocess.run([str(home / "key.sh")], capture_output=True, text=True).stdout
    assert out.strip() == KEY
    assert st["mcp"] is frontends.MCP_CAPABLE[name]


def test_goose_config_shape(rig):
    home, st = configure(rig, "goose")
    cfg = json.loads((home / "goose-root/config/config.yaml").read_text())   # JSON is YAML
    prov = json.loads((home / "goose-root/config/custom_providers/openbeast.json").read_text())
    assert cfg["GOOSE_PROVIDER"] == "openbeast" and cfg["GOOSE_TELEMETRY_ENABLED"] is False
    assert cfg["extensions"]["openbeast-tools"]["cmd"] == str(home / "mcp-openbeast.sh")
    assert prov["base_url"].endswith("/v1/chat/completions")
    assert prov["auth"]["command"] == str(home / "key.sh") and "api_key_env" not in prov
    assert st["env"]["GOOSE_PATH_ROOT"] == str(home / "goose-root")
    assert st["env"]["GOOSE_TELEMETRY_OFF"] == "1"


def test_qwen_config_turns_off_every_phone_home_switch(rig):
    home, st = configure(rig, "qwen-code")
    s = json.loads((home / "qwen-home/settings.json").read_text())
    assert s["privacy"]["usageStatisticsEnabled"] is False
    assert s["model"]["catalogRefresh"] is False
    assert s["general"]["enableAutoUpdate"] is False
    assert s["telemetry"]["enabled"] is False
    mp = s["modelProviders"]["openai"][0]
    assert mp["envKey"] == "OPENBEAST_API_KEY" and mp["baseUrl"].endswith("/v1")
    assert s["mcpServers"]["openbeast-tools"]["alwaysLoadTools"] is True
    assert st["env"]["QWEN_CODE_MODELS_DEV_REFRESH"] == "off"


def test_omp_config_is_airgapped_by_default(rig):
    home, st = configure(rig, "omp")
    c = json.loads((home / "omp-agent/config.yml").read_text())
    assert c["startup"]["checkUpdate"] is False and c["models"]["offline"] is True
    assert c["providers"]["webKeyless"] is False and c["dev"]["autoqa"] is False
    assert "huggingface" in c["disabledProviders"]
    assert c["mcp"]["shared"] is False
    m = json.loads((home / "omp-agent/models.yml").read_text())["providers"]["openbeast"]
    assert m["apiKey"] == "OPENBEAST_API_KEY"           # an env var NAME, not the key
    assert m["models"][0]["reasoning"] is True          # no first-use thinking probe
    assert st["airgap"] is True and st["env"]["HTTPS_PROXY"] == frontends.AIRGAP_PROXY
    assert "127.0.0.1" in st["env"]["NO_PROXY"]
    assert st["default_args"][:2] == ["--model", "openbeast/fake-qwen4-35b-a3b"]
    _, st2 = configure(rig, "omp", "--no-airgap")
    assert st2["airgap"] is False and "HTTPS_PROXY" not in st2["env"]


def test_aider_metadata_avoids_the_price_map_fetch(rig):
    home, st = configure(rig, "aider")
    conf = json.loads((home / "aider/aider.conf.yml").read_text())
    meta = json.loads((home / "aider/model-metadata.json").read_text())
    assert conf["analytics-disable"] is True and conf["check-update"] is False
    assert conf["model"] in meta                          # aider/models.py returns early
    assert st["env"]["LITELLM_LOCAL_MODEL_COST_MAP"] == "True"
    assert st["mcp"] is False


def test_mcp_wrapper_drops_only_the_airgap_proxy(rig):
    home, _ = configure(rig, "goose", "--airgap", "--spill")
    text = (home / "mcp-openbeast.sh").read_text()
    assert "OPENBEAST_MCP_SPILL" in text
    probe = text.replace('exec ', 'env | grep -i _proxy; : ', 1)
    p = home / "probe.sh"
    p.write_text(probe)
    os.chmod(p, 0o700)
    env = dict(os.environ, HTTPS_PROXY=frontends.AIRGAP_PROXY, HTTP_PROXY=frontends.AIRGAP_PROXY)
    assert "127.0.0.1:9" not in subprocess.run([str(p)], env=env, capture_output=True, text=True).stdout
    env = dict(os.environ, HTTPS_PROXY="http://corp-proxy.example:3128")
    assert "corp-proxy" in subprocess.run([str(p)], env=env, capture_output=True, text=True).stdout


def test_key_from_env_file_when_no_key_file(rig, tmp_path, monkeypatch):
    envf = tmp_path / "keyed.env"
    envf.write_text(open(rig["env_file"]).read() + "OPENBEAST_API_KEY='%s'\n" % KEY)
    home = tmp_path / "h"
    monkeypatch.setattr(frontends, "REGISTRY", str(tmp_path / "no-registry.json"))
    assert frontends.main(["configure", "qwen-code", "--home", str(home), "--env-file", str(envf),
                           "--mcp-python", sys.executable, "--repo", ROOT]) == 0
    assert subprocess.run([str(home / "key.sh")], capture_output=True, text=True).stdout.strip() == KEY
    assert KEY not in (home / "key.sh").read_text()


def test_configure_offline_needs_a_model(tmp_path):
    envf = tmp_path / "e.env"
    envf.write_text("OPENBEAST_AGENT_INFERENCE_URL='http://127.0.0.1:9/v1'\n")
    with pytest.raises(SystemExit):
        frontends.main(["configure", "goose", "--home", str(tmp_path / "h"), "--env-file", str(envf)])
    assert frontends.main(["configure", "goose", "--home", str(tmp_path / "h"), "--env-file", str(envf),
                           "--model", "m", "--ctx", "4096", "--mcp-python", sys.executable,
                           "--repo", ROOT]) == 0


def test_every_phone_home_row_names_its_source_and_switch():
    for name in frontends.FRONTENDS:
        assert frontends.PHONE_HOME[name]
        for r in frontends.PHONE_HOME[name]:
            assert r["what"] and r["how"] and r["source"] and r["default"]


def test_pins_are_hash_pinned():
    p = frontends.PINS
    assert all(len(h) == 64 for h in p["goose"]["sha256"].values())
    assert all(len(h) == 64 for h in p["omp"]["sha256"].values())
    assert p["qwen-code"]["integrity"].startswith("sha512-")
    assert p["aider"]["version"] == "0.86.2"


def test_frontend_sh_scrubs_inherited_credentials(rig, tmp_path):
    """run/oneshot start from env -i + an allowlist: a provider key in the
    shell (HF_TOKEN here) never reaches the frontend."""
    home, _ = configure(rig, "aider")
    app = tmp_path / "app"
    (app / "bin").mkdir(parents=True)
    fake = app / "bin" / "aider"
    dump = tmp_path / "env.txt"
    # the dump path is baked into the fake: the scrub would drop an env var
    fake.write_text("#!/bin/sh\nenv > %s\n" % dump)
    env = dict(os.environ, OB_FRONTEND_APP=str(app), OB_FRONTEND_HOME=str(home),
               HF_TOKEN="hf_should_not_pass", OPENAI_API_KEY="sk-should-not-pass")
    os.chmod(fake, 0o700)
    subprocess.run(["bash", FE_SH, "aider", "run"], env=env, check=True, timeout=60)
    seen = dump.read_text()
    assert "hf_should_not_pass" not in seen and "sk-should-not-pass" not in seen
    assert "OPENAI_API_KEY=" + KEY in seen                # the rig's key, from key.sh
    assert "LITELLM_LOCAL_MODEL_COST_MAP=True" in seen


# ── e2e: the real frontends, one tool-calling task each ─────────────────────

E2E_APPS = os.environ.get("OB_FRONTEND_E2E_APPS", "")
E2E_PY = os.environ.get("OB_FRONTEND_E2E_PY", "")
BINS = {"goose": "bin/goose", "qwen-code": "node_modules/.bin/qwen", "omp": "bin/omp", "aider": "bin/aider"}


@pytest.mark.parametrize("name", frontends.FRONTENDS)
def test_e2e_one_tool_call(tmp_path, name):
    app = os.path.join(E2E_APPS, name)
    if not (E2E_APPS and E2E_PY and os.access(os.path.join(app, BINS[name]), os.X_OK)):
        pytest.skip("set OB_FRONTEND_E2E_APPS and OB_FRONTEND_E2E_PY to run the installed frontends")
    keyf = tmp_path / "k"
    keyf.write_text(KEY)
    fake_agent_engine.REQUESTS.clear()
    marker = "FRONTEND_OK_" + name.replace("-", "_")
    kw = dict(model="fake-qwen4-35b-a3b", ctx=65536, key=KEY,
              tool_re=r"^bash$" if name == "omp" else r"openbeast.{0,10}bash$",
              tool_args={"command": "echo %s > proof.txt && cat proof.txt" % marker})
    if name == "aider":
        kw.update(edit_mode="whole", edit_file="proof.txt", edit_text=marker)
    srv = fake_agent_engine.serve(0, **kw)
    try:
        port = srv.server_address[1]
        envf = tmp_path / "c.env"
        envf.write_text("OPENBEAST_AGENT_INFERENCE_URL='http://127.0.0.1:%d/v1'\n"
                        "OPENBEAST_SLOT_URL='http://127.0.0.1:%d/api/slot'\n" % (port, port))
        home = tmp_path / "fhome"
        work = tmp_path / "work"
        work.mkdir()
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        if name == "aider":
            subprocess.run(["git", "init", "-q", str(work)], check=True)
        env = dict(os.environ, OB_FRONTEND_APP=app, OB_FRONTEND_HOME=str(home), HOME=str(fake_home))
        subprocess.run(["bash", FE_SH, name, "configure", "--env-file", str(envf), "--key-file",
                        str(keyf), "--mcp-python", E2E_PY, "--repo", ROOT], env=env, check=True)
        r = subprocess.run(["bash", FE_SH, name, "verify"], env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        r = subprocess.run(["bash", FE_SH, name, "oneshot", "Write the marker to proof.txt."],
                           env=env, cwd=work, capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stdout + r.stderr
        assert (work / "proof.txt").read_text().strip() == marker
        reqs = [q for q in fake_agent_engine.REQUESTS if q.get("status") == 200]
        if name != "aider":
            assert any(q["reply"] == "tool" for q in reqs), reqs
            assert any(marker in (q.get("tool_result") or "") for q in reqs), reqs
        assert not [q for q in fake_agent_engine.REQUESTS if q.get("status") == 401]
    finally:
        srv.shutdown()
