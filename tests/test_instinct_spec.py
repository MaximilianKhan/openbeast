#!/usr/bin/env python3
"""Decision spec + binding config validation (plan §5.13 test_instinct_spec).
An invalid file invalidates ONLY its own decision / binding."""
from __future__ import annotations

import pytest

import _instinct_helpers as H
from instinct.config import ConfigError, effective_chain, is_local_host, load_config
from instinct.service import Instinct
from instinct.spec import SpecError, load_registry, load_spec, parse_constraint

GOOD = H.spec_text("router.spawn_intent")


def test_shipped_specs_load():
    specs, errors = load_registry(H.DECISIONS)
    assert errors == {}
    assert set(specs) == {"router.spawn_intent", "hydra.task_class", "hydra.pool_fit"}
    s = specs["router.spawn_intent"]
    assert s.policy.act == {"inline": 0.90}          # skip-only (I4)
    assert s.policy.mode == "shadow"
    # a FULL model first: the rig's primary under either default it may serve
    assert s.chain == ["rig-qwen4", "rig-27b", "rig-cpu", "linear", "rules"]
    assert s.policy.primary_use == "substitute"
    assert s.policy.substitutes == "agents/router.py:_classify"
    t = specs["hydra.task_class"]
    assert t.mechanical == ["vision", "long_context"]
    assert [lb.text for lb in t.labels] == ["A", "B", "C", "D", "E"]
    assert specs["hydra.pool_fit"].policy.mode == "off"


def _write(tmp_path, did, text):
    (tmp_path / f"{did}.toml").write_text(text)


@pytest.mark.parametrize("bad,needle", [
    (GOOD.replace('owner       = "agents/router.py"',
                  'owner       = "agents/router.py"\ncolour = "red"'), "unknown key"),
    (GOOD.replace('act              = { inline = 0.90 }', ''), "policy"),
    (GOOD.replace('act              = { inline = 0.90 }',
                  'act              = { maybe = 0.90 }'), "not a label"),
    (GOOD.replace('truncate   = "head_tail:200:1200"', 'truncate   = "tail:5"'), "head_tail"),
    (GOOD.replace('{user_turn}\n</user_turn>', 'x\n</user_turn>'), "slots"),
    (GOOD.replace('text = "no"', 'text = "yes"'), "duplicate text"),
    (GOOD.replace('type        = "yes_no"', 'type        = "classify"'), "reserved"),
    (GOOD.replace('metric = "ece"', 'metric = "vibes"'), "unknown metric"),
    (GOOD.replace('"act_errors[inline]@test+ood+adversarial == 0"',
                  '"act_errors[inline]@test ~ 0"'), "cannot parse"),
    (GOOD.replace('mode             = "shadow"', 'mode             = "yolo"'), "policy.mode"),
    (GOOD.replace('text = "yes"', 'text = " yes"'), "whitespace"),
])
def test_invalid_spec_isolated(tmp_path, bad, needle):
    _write(tmp_path, "router.spawn_intent", bad)
    _write(tmp_path, "hydra.task_class", H.spec_text("hydra.task_class"))
    specs, errors = load_registry(tmp_path)
    assert "router.spawn_intent" in errors and needle in errors["router.spawn_intent"]
    # control: the sibling still serves
    assert "hydra.task_class" in specs and "hydra.task_class" not in errors


def test_id_must_match_filename(tmp_path):
    _write(tmp_path, "router.other", GOOD)
    specs, errors = load_registry(tmp_path)
    assert "router.other" in errors and "filename" in errors["router.other"]


def test_rank_needs_item_slot(tmp_path):
    txt = H.spec_text("hydra.pool_fit").replace("<pool>\n{item}\n</pool>", "<pool>\n</pool>")
    _write(tmp_path, "hydra.pool_fit", txt)
    _, errors = load_registry(tmp_path)
    assert "{item}" in errors["hydra.pool_fit"]


def test_constraint_parser():
    c = parse_constraint("act_errors[inline]@test+ood+adversarial == 0", ["spawn", "inline"])
    assert (c.metric, c.label, c.splits, c.op, c.value) == (
        "act_errors", "inline", ("test", "ood", "adversarial"), "==", 0.0)
    with pytest.raises(SpecError):
        parse_constraint("act_errors@test == 0", ["spawn", "inline"])     # needs a label
    with pytest.raises(SpecError):
        parse_constraint("__import__('os')@test == 0", ["a", "b"])        # no eval, ever


# --- binding config ------------------------------------------------------------

def _cfg(tmp_path, engines, env=None, service=None):
    p = H.write_config(tmp_path, engines, decisions=["router.spawn_intent"], service=service)
    return load_config(p, env=env or {})


def test_unknown_binding_key_refuses_only_that_binding(tmp_path):
    cfg = _cfg(tmp_path, {"a": H.llama_binding("http://127.0.0.1:1", colour="red"),
                          "b": H.llama_binding("http://127.0.0.1:2")})
    assert "a" in cfg.engine_errors and "unknown key" in cfg.engine_errors["a"]
    assert "b" in cfg.engines


def test_primary_url_refused_unless_allowed(tmp_path):
    env = {"INFERENCE_URL": "http://localhost:59999"}
    cfg = _cfg(tmp_path, {"p": H.llama_binding("http://127.0.0.1:59999")}, env)
    assert "p" in cfg.engine_errors and "INFERENCE_URL" in cfg.engine_errors["p"]
    cfg = _cfg(tmp_path, {"p": H.llama_binding("http://127.0.0.1:59999", allow_primary=True)},
               env)
    assert "p" in cfg.engines   # control


@pytest.mark.parametrize("url", ["http://127.0.0.1:8095", "http://localhost:8443",
                                 "http://127.0.0.1:8088"])
def test_engine_never_routes_through_hydra_gate_or_router(tmp_path, url):
    """I7: instinct's engine traffic never goes through hydra or beast-gate."""
    cfg = _cfg(tmp_path, {"x": H.llama_binding(url)})
    assert "x" in cfg.engine_errors and "I7" in cfg.engine_errors["x"]


def test_the_gate_on_its_own_port_is_refused(tmp_path):
    """beast-gate listens on EDGE_PORT (8090); :8443 is only its tailnet
    front. An engine at 127.0.0.1:8090 went through the gate's audit and
    caps and passed the lint."""
    cfg = _cfg(tmp_path, {"x": H.llama_binding("http://127.0.0.1:8090")}, env={})
    assert "x" in cfg.engine_errors and "beast-gate" in cfg.engine_errors["x"]


@pytest.mark.parametrize("key,port,who", [
    ("OPENBEAST_EDGE_PORT", 8191, "beast-gate"), ("EDGE_PORT", 8192, "beast-gate"),
    ("OPENBEAST_ROUTER_PORT", 8098, "agent router"), ("ROUTER_PORT", 8099, "agent router"),
    ("HYDRA_PORT", 8196, "hydra"), ("OPENBEAST_HYDRA_PORT", 8197, "hydra")])
def test_a_moved_gate_router_or_hydra_port_is_still_refused(tmp_path, key, port, who):
    url = f"http://127.0.0.1:{port}"
    cfg = _cfg(tmp_path, {"x": H.llama_binding(url)}, env={key: str(port)})
    assert "x" in cfg.engine_errors and who in cfg.engine_errors["x"], cfg.engine_errors
    cfg = _cfg(tmp_path, {"x": H.llama_binding(url)}, env={})
    assert "x" in cfg.engines                                     # control: nothing lives there


def test_start_hands_instinct_the_live_router_and_gate_ports():
    """conf.sh's ROUTER_PORT is a plain shell variable (never exported), so
    unless start.sh passes it, a moved router port never reaches the lint."""
    src = (H.REPO / "start.sh").read_text()
    launch = src[src.index('Starting beast-instinct'):]
    launch = launch[:launch.index('instinct.sh" up')]
    assert 'OPENBEAST_ROUTER_PORT="${ROUTER_PORT' in launch
    assert 'OPENBEAST_EDGE_PORT="${EDGE_PORT' in launch


@pytest.mark.parametrize("url", [
    "http://127.0.0.2:8443", "http://[::ffff:127.0.0.1]:8095", "http://127.1:8095",
    "http://localhost.:8443", "http://0x7f.1:8088", "http://2130706433:8095",
    "http://100.64.0.7:8443",          # the rig's gate on its tailnet address is still the gate
])
def test_forbidden_ports_cannot_be_reached_by_another_spelling(tmp_path, url):
    cfg = _cfg(tmp_path, {"x": H.llama_binding(url)})
    assert "x" in cfg.engine_errors and "I7" in cfg.engine_errors["x"]


@pytest.mark.parametrize("host,local", [
    ("127.0.0.1", True), ("127.9.9.9", True), ("127.1", True), ("localhost.", True),
    ("::1", True), ("::ffff:127.0.0.1", True), ("0.0.0.0", True), ("a.localhost", True),
    ("10.0.0.5", False), ("example.com", False), ("::ffff:10.0.0.1", False)])
def test_is_local_host(host, local):
    assert is_local_host(host) is local


def test_primary_is_linted_without_any_env(tmp_path):
    """instinct.sh never sources conf.sh: the :8080 default must still hold."""
    for url in ("http://127.0.0.1:8080", "http://localhost:8080", "http://127.1:8080"):
        cfg = _cfg(tmp_path, {"p": H.llama_binding(url)}, env={})
        assert "INFERENCE_URL" in cfg.engine_errors.get("p", ""), url
    cfg = _cfg(tmp_path, {"p": H.llama_binding("http://127.0.0.1:8082")}, env={})
    assert "p" in cfg.engines   # control: the scorer port is fine


@pytest.mark.parametrize("val", ["no", "false", 0, 1])
def test_allow_primary_must_be_a_real_bool(tmp_path, val):
    env = {"INFERENCE_URL": "http://127.0.0.1:59999"}
    cfg = _cfg(tmp_path, {"p": H.llama_binding("http://127.0.0.1:59999", allow_primary=val)},
               env)
    assert "p" not in cfg.engines and "bool" in cfg.engine_errors["p"]


def test_sis_url_is_linted_and_pinned_to_the_engine_host(tmp_path):
    ok = H.sglang_binding("http://127.0.0.1:30010", sis_url="http://localhost:30011")
    cfg = _cfg(tmp_path, {"s": ok})
    assert "s" in cfg.engines   # control: same host, another port
    for bad, why in (("http://evil.example:30011", "same scheme and host"),
                     ("http://127.0.0.1:8443", "I7"),
                     ("http://127.0.0.1:8080", "INFERENCE_URL"),
                     ("ftp://127.0.0.1:30011", "http(s)")):
        cfg = _cfg(tmp_path, {"s": H.sglang_binding("http://127.0.0.1:30010", sis_url=bad)})
        assert why in cfg.engine_errors.get("s", ""), bad


def test_sis_url_never_receives_the_key_off_host(tmp_path):
    """End to end: the only binding that could send the bearer key to a third
    party is refused before an engine is ever built."""
    cfg = _cfg(tmp_path, {"s": H.sglang_binding("http://127.0.0.1:30010",
                                                sis_url="http://evil.example/")})
    assert "s" not in cfg.engines


@pytest.mark.parametrize("bad", ["http://evil.example.com:8095/steal", "https://x/y",
                                 "//evil.example/x", "tokenize", "\\\\evil\\x",
                                 "/tok enize", "/tok\nenize"])
def test_tokenize_path_must_be_a_relative_path(tmp_path, bad):
    """tokenize_path goes to client().post(path, Authorization=key): an
    absolute URL there made httpx ignore base_url, sending the primary's
    key and the user text to any host (bypassing I7 and key_env loopback)."""
    env = {"INFERENCE_URL": "http://127.0.0.1:8080"}
    for mk in (H.llama_binding, H.sglang_binding):
        cfg = _cfg(tmp_path, {"p": mk("http://127.0.0.1:8080", allow_primary=True,
                                      key_env="LLAMA_API_KEY", tokenize_path=bad)}, env)
        assert "p" not in cfg.engines, (mk.__name__, bad)
        assert "tokenize_path" in cfg.engine_errors["p"]
    ok = _cfg(tmp_path, {"p": H.llama_binding("http://127.0.0.1:8080", allow_primary=True,
                                              key_env="LLAMA_API_KEY",
                                              tokenize_path="/v1/tokenize")}, env)
    assert "p" in ok.engines   # control


def test_hydra_url_env_refused(tmp_path):
    cfg = _cfg(tmp_path, {"x": H.llama_binding("http://10.0.0.5:9000")},
               {"HYDRA_URL": "http://10.0.0.5:9000/"})
    assert "x" in cfg.engine_errors
    cfg = _cfg(tmp_path, {"x": H.llama_binding("http://10.0.0.5:9001")},
               {"HYDRA_URL": "http://10.0.0.5:9000/"})
    assert "x" in cfg.engines   # control


def test_placeholder_pins_refused(tmp_path):
    cfg = _cfg(tmp_path, {"x": H.sglang_binding("http://127.0.0.1:30010",
                                                model_sha256="", model_revision="<hf sha>")})
    assert "placeholder" in cfg.engine_errors["x"]


def test_non_loopback_host_refused(tmp_path):
    with pytest.raises(ConfigError):
        _cfg(tmp_path, {}, service={"host": "0.0.0.0"})


def test_shipped_config_refuses_unpinned_sglang():
    cfg = load_config(env={})
    assert "rig-sglang" in cfg.engine_errors       # placeholders until R2
    assert cfg.engines["rig-cpu"].model_sha256.startswith("9465e63a")
    for name in ("rig-qwen4", "rig-27b"):          # the primary, substitute-only
        p = cfg.engines[name]
        assert p.allow_primary and p.busy_skip and p.key_env == "LLAMA_API_KEY"
    assert cfg.port == 8094 and cfg.host == "127.0.0.1"


def _registry() -> dict[str, str]:
    from instinct.engines.llamacpp import registry_shas
    return registry_shas(H.REPO / "scripts" / "weights.registry")


def _serve_args(script: str) -> tuple[str, str]:
    """(-m file basename, -a alias) of a shipped serve script."""
    import re
    text = (H.REPO / "scripts" / script).read_text()
    m = re.search(r'-m "\$WEIGHTS_DIR/([^"]+)"', text)
    a = re.search(r'-a "([^"]+)"', text)
    assert m and a, script
    return m.group(1), a.group(1)


@pytest.mark.parametrize("binding,script", [
    ("rig-qwen4", "serve-qwen4-35b-a3b-abl-mix33g.sh"),     # the 5090 default
    ("rig-27b", "serve-qwen38-27b-uncensored-mtp-q5.sh"),   # the Qwen3.8 fallback
])
def test_primary_bindings_match_their_serve_script_and_registry(binding, script):
    """Each primary binding names the alias its serve script passes (-a) and
    the sha256 scripts/weights.registry pins for the file it serves (-m) —
    not a bare prefix, so a re-pin or a renamed alias fails here."""
    cfg = load_config(env={})
    b = cfg.engines[binding]
    gguf, alias = _serve_args(script)
    assert b.model == alias
    assert b.model_sha256 == _registry()[gguf]


def test_a_primary_binding_follows_the_5090_default():
    """The serve script `engine.sh use default` writes on a 5090 has a
    primary binding in router.spawn_intent's chain: a default swap without
    one leaves the full-model tier silently inactive (U013-1)."""
    import re
    text = (H.REPO / "scripts" / "lib" / "engine.sh").read_text()
    m = re.search(r'^OB_ENGINE_5090_SERVE_SCRIPT="([^"]+)"', text, re.MULTILINE)
    assert m
    gguf, alias = _serve_args(m.group(1))
    cfg = load_config(env={})
    spec = load_spec(H.DECISIONS / "router.spawn_intent.toml")
    hits = [n for n in spec.chain if n in cfg.engines and cfg.engines[n].model == alias
            and cfg.engines[n].model_sha256 == _registry()[gguf]]
    assert hits == ["rig-qwen4"]


def test_engine_override(tmp_path):
    cfg = _cfg(tmp_path, {"stub": H.llama_binding("http://127.0.0.1:1")},
               {"INSTINCT_ENGINE_OVERRIDE": "stub"})
    assert effective_chain(["linear", "rig-cpu", "rules"], cfg) == ["linear", "stub", "rules"]
    with pytest.raises(ConfigError):
        _cfg(tmp_path, {}, {"INSTINCT_ENGINE_OVERRIDE": "linear"})


def test_allow_primary_binding_only_for_primary_use_decisions(tmp_path):
    env = {"INFERENCE_URL": "http://127.0.0.1:59999"}
    none = (GOOD.replace('"rig-qwen4", "rig-27b"', '"prim"')
            .replace('primary_use      = "substitute"', '')
            .replace('substitutes      = "agents/router.py:_classify"', ''))
    p = H.write_config(tmp_path, {"prim": H.llama_binding("http://127.0.0.1:59999",
                                                          allow_primary=True)},
                       extra_decisions={"router.spawn_intent": none})
    inst = Instinct(load_config(p, env=env))
    H.run(inst.reload())
    assert "prim" not in inst.chains["router.spawn_intent"]
    assert "primary_use is none" in inst.spec_errors["router.spawn_intent#engines"]


def test_load_spec_roundtrip():
    s = load_spec(H.DECISIONS / "hydra.task_class.toml")
    assert s.rule_set == "hydra_static" and s.rule_params["long_context_tokens"] == 32000


# ─── 2026-12-25 review (U013-*) ───────────────────────────────────────────────

def _probe_spec(known: str) -> str:
    import re
    return re.sub(r"\[probe\]\nknown = \[.*?\n\]\n", f"[probe]\nknown = [\n{known}\n]\n",
                  GOOD, count=1, flags=re.DOTALL)


@pytest.mark.parametrize("pair,needle", [
    ('{ inputs = { user_trun = "hi" }, label = "inline" }', "unknown input"),
    ('{ inputs = { }, label = "inline" }', "missing input"),
    ('{ inputs = { user_turn = 3 }, label = "inline" }', "must be a string"),
])
def test_probe_known_inputs_are_checked_at_load(tmp_path, pair, needle):
    """U013-2: a bad known pair used to load fine and fail the engine's
    probe for EVERY decision at runtime."""
    _write(tmp_path, "router.spawn_intent", _probe_spec(pair))
    specs, errors = load_registry(tmp_path)
    assert "router.spawn_intent" not in specs
    assert needle in errors["router.spawn_intent"] and "probe.known[0]" in errors[
        "router.spawn_intent"]


def test_probe_is_refused_on_rank_decisions(tmp_path):
    text = H.spec_text("hydra.pool_fit") + "\n[probe]\nknown = []\n"
    _write(tmp_path, "hydra.pool_fit", text)
    _, errors = load_registry(tmp_path)
    assert "rank" in errors["hydra.pool_fit"]


def test_forbidden_contexts_must_be_known(tmp_path):
    """U013-8: a typo ('evals') silently forbade nothing."""
    _write(tmp_path, "router.spawn_intent",
           GOOD.replace('forbidden_contexts = ["eval"]', 'forbidden_contexts = ["evals"]'))
    _, errors = load_registry(tmp_path)
    assert "unknown context 'evals'" in errors["router.spawn_intent"]


def test_int_input_min_is_enforced_at_the_boundary(tmp_path):
    """U013-5: est_prompt_tokens < 0 reached linear's log2 and surfaced as an
    engine failure (auto-demotion food); now it is the caller's 422."""
    from instinct.render import InputError, validate_inputs
    t = load_spec(H.DECISIONS / "hydra.task_class.toml")
    assert t.inputs["est_prompt_tokens"].min == 0
    ok = {"prompt_head": "x", "est_prompt_tokens": 0, "has_images": False,
          "has_tools": False, "stream": False, "client_class": "agent"}
    assert validate_inputs(t, ok)["est_prompt_tokens"] == 0
    with pytest.raises(InputError, match=">= 0"):
        validate_inputs(t, {**ok, "est_prompt_tokens": -5})
    bad = H.spec_text("hydra.task_class").replace(
        'truncate   = "head_tail:128:384"', 'truncate   = "head_tail:128:384"\nmin = 1', 1)
    _write(tmp_path, "hydra.task_class", bad)
    _, errors = load_registry(tmp_path)
    assert "only int inputs take min" in errors["hydra.task_class"]


@pytest.mark.parametrize("service,env,needle", [
    ({"port": 0}, {}, "1..65535"),
    ({"port": 70000}, {}, "1..65535"),
    ({}, {"INSTINCT_PORT": "0"}, "1..65535"),
    ({}, {"INSTINCT_PORT": "99999"}, "1..65535"),
    ({"host": "127.1"}, {}, "not loopback"),
    ({"host": "0.0.0.0"}, {}, "not loopback"),
])
def test_service_port_and_host_are_validated(tmp_path, service, env, needle):
    """U013-14."""
    with pytest.raises(ConfigError, match=needle):
        _cfg(tmp_path, {}, env, service=service)


def test_service_accepts_any_literal_127_slash_8(tmp_path):
    assert _cfg(tmp_path, {}, service={"host": "127.0.0.2"}).host == "127.0.0.2"


@pytest.mark.parametrize("kw", [{"n_probs": "100"}, {"n_probs": True}, {"n_probs": 0},
                                {"timeout_ms": -1}, {"timeout_ms": 1.5}])
def test_binding_ints_are_positive_non_bool(tmp_path, kw):
    cfg = _cfg(tmp_path, {"x": H.llama_binding("http://127.0.0.1:1", **kw)})
    assert "x" not in cfg.engines and "positive integer" in cfg.engine_errors["x"]


@pytest.mark.parametrize("key", ["HYDRA_URL", "OPENBEAST_HYDRA_URL"])
def test_hydra_url_from_either_env_spelling(tmp_path, key):
    """U013-6: conf.sh exports OPENBEAST_HYDRA_URL; only HYDRA_URL was read."""
    cfg = _cfg(tmp_path, {"x": H.llama_binding("http://127.0.0.1:9123")},
               {key: "http://127.0.0.1:9123"})
    assert "hydra endpoint" in cfg.engine_errors["x"]


def test_instinct_sh_exports_the_hydra_url():
    """instinct.sh never sources conf.sh, so it exports HYDRA_URL itself."""
    import subprocess
    sh = H.REPO / "scripts" / "instinct.sh"
    body = sh.read_text().split("\nmain() {")[0]
    for env, want in (({"OPENBEAST_HYDRA_PORT": "9300"}, "http://127.0.0.1:9300 9300"),
                      ({"OPENBEAST_HYDRA_URL": "http://127.0.0.1:9400"},
                       "http://127.0.0.1:9400 8095")):
        r = subprocess.run(["bash", "-c", body + '\necho "$HYDRA_URL $HYDRA_PORT"'],
                           capture_output=True, text=True,
                           env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", **env},
                           cwd=str(H.REPO / "scripts"))
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip().splitlines()[-1] == want, r.stdout
