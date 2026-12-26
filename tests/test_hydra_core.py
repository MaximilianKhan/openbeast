#!/usr/bin/env python3
"""beast-hydra core (agents/hydra_core.py): validation, readiness parity data,
features, resolution, rules, filters, selection, health model. Pure and fast —
no sockets, no subprocesses (docs/BEAST_HYDRA_PLAN.md §6.11).

Run: python3 -m pytest tests/test_hydra_core.py -q
"""
from __future__ import annotations

import copy
import json
import random
from pathlib import Path

import pytest

import sys

# hydra_core needs tomllib too: on Python < 3.11 skip, never break the whole
# run's collection
tomllib = pytest.importorskip("tomllib", reason="needs Python 3.11+")

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agents"))
import hydra_core as core  # noqa: E402

FIX = REPO / "tests" / "fixtures" / "hydra"


def base() -> dict:
    """A three-node fleet: the 1-slot rig, a vLLM pair, a 2-slot llama box."""
    return {
        "schema": 1,
        # A mechanism fixture: it mixes families on purpose. The default
        # family_policy (uncensored-preferred, Max 2026-11-19) admits them all
        # and tries `unc` first inside a priority group.
        "hydra": {"probe_interval_s": 1, "down_after": 2, "up_after": 2,
                  "uncensored_families": ["unc"]},
        "nodes": {
            "rig": {"url": "http://127.0.0.1:8080", "engine": "llama", "slots": 1},
            "sparks": {"url": "http://10.0.0.5:8000", "engine": "vllm", "slots": 8, "key_env": "SPARK_KEY"},
            "ti": {"url": "http://100.64.1.2:8080", "engine": "llama", "slots": 2, "key_env": "TI_KEY"},
        },
        "deployments": {
            "unc@rig": {"node": "rig", "upstream": "qwen-unc", "ctx": 262144, "family": "unc",
                        "caps": ["tools", "json_schema", "grammar", "vision", "reasoning_budget", "id_slot"]},
            "nvfp4@sparks": {"node": "sparks", "upstream": "qwen3.8-27b-nvfp4", "ctx": 262144,
                             "family": "stock", "caps": ["tools", "json_schema", "reasoning_budget"],
                             "conformance": "off"},
            "moe@ti": {"node": "ti", "upstream": "moe", "ctx": 131072, "family": "moe",
                       "caps": ["tools", "json_schema", "grammar", "id_slot"], "conformance": "off"},
        },
        "routes": {
            "beast": {"targets": [{"d": "unc@rig", "priority": 0}, {"d": "nvfp4@sparks", "priority": 1}],
                      "aliases": ["qwen-27b-q5", "default"], "affinity": "session"},
            "beast:fast": {"targets": [{"d": "moe@ti", "priority": 0}, {"d": "nvfp4@sparks", "priority": 1},
                                       {"d": "unc@rig", "priority": 2}]},
            "beast:long": {"targets": [{"d": "nvfp4@sparks", "priority": 0}, {"d": "unc@rig", "priority": 0}],
                           "min_ctx": 200000},
            "beast:vision": {"targets": [{"d": "unc@rig"}], "require": ["vision"]},
            "beast:max": {"targets": [{"d": "unc@rig"}, {"d": "nvfp4@sparks", "priority": 1}], "spill": False},
        },
        "rules": [],
    }


def cfg_of(raw=None, env=None) -> core.Config:
    return core.validate(raw or base(), env or {})


def ready_state(cfg, seed=7) -> core.FleetState:
    st = core.FleetState(cfg, random.Random(seed))
    for hs in st.health.values():
        hs.h.state = core.READY
    return st


def feats(cfg, body=None, headers=None, path="/v1/chat/completions") -> core.Features:
    body = body if body is not None else {"model": "beast", "messages": [{"role": "user", "content": "hi"}]}
    return core.extract_features(path, body, headers or {}, cfg)


def decide(cfg, st, body=None, headers=None, caller=None, **kw):
    return core.decide(cfg, st, feats(cfg, body, headers), caller or core.Caller(), 1000.0,
                       local_minutes=kw.pop("local_minutes", 600), **kw)


def ids(dec):
    return [c.d.id for c in dec.attempts]


# ───────────────────────────── validation ─────────────────────────────

def test_example_config_validates(tmp_path, monkeypatch):
    home = tmp_path / "home"
    kd = home / ".config" / "openbeast" / "hydra"
    kd.mkdir(parents=True)
    for k in ("ti", "sparks"):
        (kd / f"{k}.key").write_text("secret\n")
        (kd / f"{k}.key").chmod(0o600)
    monkeypatch.setenv("HOME", str(home))
    cfg = core.load_config(REPO / "hydra.toml.example", {})
    assert set(cfg.routes) >= {"beast", "beast:max", "beast:fast", "beast:long", "beast:vision", "classify"}
    assert cfg.nodes["rig"].gpu_lease and cfg.nodes["rig"].loopback
    # The live pair is reached through beast-gate (:8443, engine openai), never
    # its keyless engine port (review 2026-11-16).
    assert cfg.nodes["sparks"].engine == "openai" and cfg.nodes["sparks"].has_key
    assert cfg.nodes["sparks"].url.endswith(":8443") and cfg.nodes["sparks"].slots == 4
    assert cfg.route_by_id_or_alias["qwen-27b-q5"].id == "beast"
    assert cfg.settings.instinct.url == "http://127.0.0.1:8094"
    assert cfg.warnings == [], cfg.warnings            # the shipped example is clean under `check`


def test_example_instinct_deadline_lets_a_27b_answer(tmp_path, monkeypatch):
    # R-hydra-2: Max's decision (3) — routing decisions go to a FULL 27B.
    # The example shipped deadline_ms = 25, which no 27B prefill can meet,
    # so the small tiers would be hydra's real decider. The brief estimates
    # 0.2-0.6 s on the 5090; the example must leave room for that.
    raw = tomllib.loads((REPO / "hydra.toml.example").read_text())
    ms = raw["hydra"]["instinct"]["deadline_ms"]
    assert 600 <= ms <= 2000, ms
    assert "open question" not in (REPO / "hydra.toml.example").read_text().lower()
    assert "keep `linear` online" not in (REPO / "docs" / "BEAST_HYDRA_PLAN.md").read_text()


def test_example_config_is_uncensored_preferred(tmp_path, monkeypatch):
    # Max 2026-11-19: "It's uncensored-preferred" (it replaced 2026-09-30's
    # uncensored-only rule). The example ships the policy, declares only the
    # abliterated families as uncensored, and admits the pair's STOCK default
    # (DeepSeek-V4.1-Flash, Mia EXL3) without ever calling it uncensored.
    # `beast` itself stays on the uncensored 27B family (its same_family
    # anchor): the example used to ship stock NVFP4 (and the stock 35B-A3B
    # MoE) in four routes, and same_family = false.
    kd = tmp_path / ".config" / "openbeast" / "hydra"
    kd.mkdir(parents=True)
    for k in ("ti", "sparks"):
        (kd / f"{k}.key").write_text("secret\n")
        (kd / f"{k}.key").chmod(0o600)
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = core.load_config(REPO / "hydra.toml.example", {})
    assert cfg.settings.family_policy == "uncensored-preferred"
    unc = cfg.settings.uncensored_families
    assert unc and all("uncensored" in f for f in unc), unc
    ds = cfg.deployments["deepseek-v41-flash@sparks"]
    assert ds.family not in unc and "uncensored" not in ds.family and ds.upstream == "DeepSeek-V4.1-Flash-1017"
    assert {d.family for d in cfg.deployments.values()} - set(unc) == {ds.family}
    assert cfg.routes["beast"].same_family and cfg.routes["beast"].family == "qwen3.8-27b-uncensored"
    glm = cfg.deployments["glm53-flash-unc@sparks"]
    assert glm.family == "glm-5.3-flash-uncensored" and cfg.nodes[glm.node].engine == "openai"
    st = ready_state(cfg)
    for d in cfg.deployments.values():
        st.conformance[d.id] = ("pass", False)          # remote nodes need a passing report
    stock = {"qwen3.8-27b", "qwen3.6-35b-a3b"}
    # Every path the finding named: rig busy, rig drained, huge prompt,
    # guest, phone — `beast` stays on the uncensored 27B family throughout.
    st.admit("qwen38-unc-q5@rig", "rig", 1000.0)
    cases = [decide(cfg, st),
             decide(cfg, st, {"model": "beast", "messages": [{"role": "user", "content": "x " * 200_000}]}),
             decide(cfg, st, caller=core.Caller(trusted=True, role="user")),
             decide(cfg, st, caller=core.Caller(trusted=True, device="my-phone"))]
    for d in cases:
        fams = {c.d.family for c in d.attempts}
        assert d.ok and fams == {"qwen3.8-27b-uncensored"}, (d.route, ids(d), d.trace.excluded)
    assert cases[1].route == "beast:long" and "glm53-flash-unc@sparks" in cases[1].trace.excluded
    assert "same_family" in cases[1].trace.excluded["deepseek-v41-flash@sparks"]
    # beast:spark: the pair serves ONE of DERISKED / GLM / 1017. All READY (a
    # hypothetical): the two uncensored ones before the stock 1017. GLM and 1017
    # MISMATCH (DERISKED is what the pair serves, its default since 2026-12-20):
    # DERISKED answers. Only 1017 served (the rollback): the stock 1017 answers.
    sp = {"model": "beast:spark", "messages": []}
    dsd, glm_id, ds_id = "deepseek-v41-flash-1214-derisked@sparks", "glm53-flash-unc@sparks", "deepseek-v41-flash@sparks"
    assert cfg.deployments[dsd].family in unc and cfg.deployments[dsd].upstream == "DeepSeek-V4.1-Flash-1214-DERISKED"
    got = ids(decide(cfg, st, sp))
    assert set(got[:2]) == {dsd, glm_id} and got[2:] == [ds_id], got
    st.health[glm_id].h.state = core.MISMATCH
    st.health[ds_id].h.state = core.MISMATCH
    d = decide(cfg, st, sp)
    assert d.ok and ids(d) == [dsd], (ids(d), d.trace.excluded)
    st.health[ds_id].h.state = st.health[dsd].h.state
    st.health[dsd].h.state = core.MISMATCH
    d = decide(cfg, st, sp)
    assert d.ok and ids(d) == [ds_id], (ids(d), d.trace.excluded)
    st.health[glm_id].h.state = st.health[ds_id].h.state
    # beast:long reaches the pair's default too (it used to list only GLM and
    # the stock 1017, so the DERISKED default had no long-context route).
    assert dsd in {t.d for t in cfg.routes["beast:long"].targets}
    # The 5090's default since 2026-12-14 (Qwen4-35B-A3B abliterated, a ~3B
    # active MoE) is routable by name, uncensored, and in no decision route.
    q4 = cfg.deployments["qwen4-abl-mix33g@rig"]
    assert q4.family in unc and q4.node == "rig"
    assert ids(decide(cfg, st, {"model": "beast:qwen4", "messages": []})) == [q4.id]
    assert q4.id not in {t.d for t in cfg.routes["classify"].targets}
    assert q4.id not in {t.d for t in cfg.routes["beast"].targets}
    # beast:max is quality-first and no longer rewritten by the phone rule
    assert decide(cfg, st, {"model": "beast:max", "messages": []},
                  caller=core.Caller(trusted=True, device="my-phone")).route == "beast:max"
    # classify (router decisions) lands on a full 27B, never a small/MoE model
    assert {c.d.id for c in decide(cfg, st, {"model": "classify", "messages": []}).attempts} <= \
        {"qwen38-unc-q5@ti", "qwen38-unc-q5@rig"}
    for d in cfg.deployments.values():
        assert d.family not in stock


def test_example_classify_route_decides_on_a_full_uncensored_27b():
    """The router's spawn classifier is a routing decision: the example sent
    it to the 35B-A3B MoE (~3B active) first, then a STOCK Sparks model.
    Owner's rule: decisions on a full model; the example keeps them on the
    uncensored 27B (uncensored-preferred, Max 2026-11-19)."""
    raw = tomllib.loads((REPO / "hydra.toml.example").read_text())
    deps = raw["deployments"]
    targets = sorted(raw["routes"]["classify"]["targets"], key=lambda t: t.get("priority", 0))
    assert targets
    # Which uncensored 27B goes first is a placement choice (the example keeps
    # the classifier off the 1-slot 5090 when the 3090 Ti box is up); the rule
    # pinned here is what every target must be.
    for t in targets:
        fam = deps[t["d"]]["family"]
        assert "uncensored" in fam, (t["d"], fam)
        assert "a3b" not in fam.lower(), (t["d"], fam)


def test_operator_page_family_snippet_matches_the_example():
    """BEAST_HYDRA.md "Family policy" quotes the example's uncensored_families
    line; it once listed two families while the example carried three, so an
    operator copying it marked the pair's abliterated default as stock."""
    import re
    line = re.compile(r"^uncensored_families\s*=\s*\[[^\]]*\]", re.M)
    example = line.search((REPO / "hydra.toml.example").read_text())
    page = line.search((REPO / "docs" / "BEAST_HYDRA.md").read_text())
    assert example and page
    assert page.group(0) == example.group(0)


def _served_alias(script: str) -> str:
    import re
    m = re.search(r'^\s*-a "([^"]+)"', (REPO / "scripts" / script).read_text(), re.M)
    assert m, script
    return m.group(1)


def test_example_upstreams_are_the_ids_llama_server_actually_lists():
    # llama-server lists its -a alias as the /v1/models id (server-context.cpp:
    # model_name = *params_base.model_alias.begin()). An example upstream that
    # is a slug instead makes the rig MISMATCH forever once the runbook's
    # "name the rig deployment explicitly" step is followed.
    raw = tomllib.loads((REPO / "hydra.toml.example").read_text())
    deps = raw["deployments"]
    assert deps["qwen38-unc-q5@rig"]["upstream"] == _served_alias("serve-qwen38-27b-uncensored-mtp-q5.sh")
    assert deps["qwen38-unc-q5@ti"]["upstream"] == _served_alias("serve-qwen38-27b-uncensored-q5.sh")
    assert deps["qwen4-abl-mix33g@rig"]["upstream"] == _served_alias("serve-qwen4-35b-a3b-abl-mix33g.sh")
    assert all(d.get("verify_upstream", True) for d in deps.values())


def _more_sparks_block(text: str, option: str) -> str:
    """The commented "More Sparks" option of hydra.toml.example, uncommented."""
    import re
    m = re.search(rf"^# --- option {option}:[^\n]*\n(.*?)^# --- end option {option} ---$", text, re.M | re.S)
    assert m, option
    lines = m.group(1).splitlines()
    assert all(ln == "#" or ln.startswith("# ") for ln in lines), option   # every line uncomments
    return "\n".join(ln[2:] for ln in lines)


def _spark_keys(home: Path, *names: str) -> None:
    kd = home / ".config" / "openbeast" / "hydra"
    kd.mkdir(parents=True, exist_ok=True)
    for k in names:
        (kd / f"{k}.key").write_text("secret\n")
        (kd / f"{k}.key").chmod(0o600)


def test_example_more_sparks_options_load_clean(tmp_path, monkeypatch):
    # U001-21: more Sparks arrive 2026-12-26 and 2xTP2 vs 1xTP4 is undecided,
    # so the example carries both as commented blocks. Uncommented, each must
    # validate with no warning, or the first multi-pair config gets improvised.
    _spark_keys(tmp_path, "ti", "sparks", "sparks_b")
    monkeypatch.setenv("HOME", str(tmp_path))
    text = (REPO / "hydra.toml.example").read_text()
    # Option A uncomments in place: appended as it stands, the file still parses.
    a = tmp_path / "a.toml"
    a.write_text(text + "\n" + _more_sparks_block(text, "A") + "\n")
    cfg = core.load_config(a, {})
    assert cfg.warnings == [], cfg.warnings
    b = cfg.nodes["sparks_b"]
    assert b.exclusive_group != cfg.nodes["sparks"].exclusive_group and b.members == ("spark-3", "spark-4")
    pairs = cfg.routes["beast:spark-pairs"]
    assert {t.d for t in pairs.targets} == {"deepseek-v41-flash-1214-derisked@sparks",
                                           "deepseek-v41-flash-1214-derisked@sparks_b"}
    dsd_b = cfg.deployments["deepseek-v41-flash-1214-derisked@sparks_b"]
    assert dsd_b.family in cfg.settings.uncensored_families
    st = ready_state(cfg)
    for d in cfg.deployments.values():
        st.conformance[d.id] = ("pass", False)
    got = decide(cfg, st, {"model": "beast:spark-pairs", "messages": []})
    assert got.ok and set(ids(got)) == {t.d for t in pairs.targets}, ids(got)
    # Option B replaces [nodes.sparks]: one node of four ranks, every Spark
    # deployment and route unchanged.
    raw = tomllib.loads(text)
    raw["nodes"]["sparks"] = tomllib.loads(_more_sparks_block(text, "B"))["nodes"]["sparks"]
    cfg = core.validate(raw, {})
    assert cfg.warnings == [], cfg.warnings
    assert len(cfg.nodes["sparks"].members) == 4 and "tp4" in cfg.nodes["sparks"].labels


def test_implicit_config_from_env():
    cfg = core.implicit_config({"INFERENCE_URL": "http://127.0.0.1:8080", "INFERENCE_BACKEND": "llama",
                                "INFERENCE_SLOTS": "2"})
    n = cfg.nodes["rig"]
    assert (n.url, n.engine, n.slots, n.key_env) == ("http://127.0.0.1:8080", "llama", 2, "LLAMA_API_KEY")
    d = cfg.deployments["local@rig"]
    assert d.ctx == 0 and d.upstream == "local" and not d.verify_upstream
    assert set(d.caps) == set(core.CAPS)
    assert cfg.route_by_id_or_alias["qwen-27b-q5"].id == "beast"
    assert cfg.route_by_id_or_alias["local"].id == "beast"
    assert not n.gpu_lease, "implicit config must behave like today: no lease drain"


def test_implicit_vllm_has_no_llama_only_caps_and_keys_tensorfold():
    v = core.implicit_config({"INFERENCE_URL": "http://10.0.0.5:8000", "INFERENCE_BACKEND": "vllm",
                              "INFERENCE_MODEL": "qwen3.8-27b-nvfp4"})
    d = v.deployments["local@rig"]
    assert "id_slot" not in d.caps and "grammar" not in d.caps and d.upstream == "qwen3.8-27b-nvfp4"
    t = core.implicit_config({"INFERENCE_URL": "http://10.0.0.5:8000", "INFERENCE_BACKEND": "tensorfold"})
    assert t.nodes["rig"].has_key, "native TensorFold takes --api-key-file: present LLAMA_API_KEY like vLLM"


def test_implicit_ignores_route_id_in_openbeast_inference_model():
    # conf.sh points OPENBEAST_INFERENCE_MODEL at `beast` under HYDRA=true
    cfg = core.implicit_config({"OPENBEAST_INFERENCE_MODEL": "beast"})
    assert cfg.deployments["local@rig"].upstream == "local"


def test_implicit_node_waits_the_whole_budget_for_a_first_byte():
    # Review 2026-10-09 ops F3: one target means nowhere to fail over to, so
    # the 120 s per-node first-byte default only turned queueing into 504s.
    cfg = core.implicit_config({})
    n, budget = cfg.nodes["rig"], cfg.settings.pre_commit_budget_s
    assert (n.ttft_timeout_s, n.nonstream_timeout_s) == (budget, budget)
    assert core.effective_ttft(n, 0, budget) == budget
    # an explicit hydra.toml that says nothing keeps the 120 s default
    assert core.validate(base(), {}).nodes["rig"].ttft_timeout_s == 120.0


def test_implicit_node_keeps_id_slot_when_the_slot_count_was_never_stated():
    # Review 2026-10-09 ops F10: slots defaulted to 1, so the gate's id_slot=2
    # on a -np 6 rig was stripped and per-device slot affinity vanished.
    cfg = core.implicit_config({})
    d, n = cfg.deployments["local@rig"], cfg.nodes["rig"]
    assert n.slots == 1 and not n.slots_known
    for v in (0, 2, 5):
        assert core.forward_body({"model": "local", "id_slot": v}, d, n) == ({"model": "local", "id_slot": v}, [])
    for bad in (-1, True, "2"):
        assert "id_slot" not in core.forward_body({"model": "local", "id_slot": bad}, d, n)[0]
    # stated in the conf: the range check is back
    cfg = core.implicit_config({"INFERENCE_SLOTS": "2"})
    d, n = cfg.deployments["local@rig"], cfg.nodes["rig"]
    assert n.slots_known
    assert core.forward_body({"model": "local", "id_slot": 1}, d, n)[1] == []
    assert core.forward_body({"model": "local", "id_slot": 2}, d, n)[1] == ["id_slot"]
    # an explicit hydra.toml that omits `slots` means 1, as before
    raw = base()
    del raw["nodes"]["rig"]["slots"]
    cfg = core.validate(raw, {})
    assert cfg.nodes["rig"].slots_known
    assert core.forward_body({"model": "qwen-unc", "id_slot": 1}, cfg.deployments["unc@rig"],
                             cfg.nodes["rig"])[1] == ["id_slot"]
    # and an engine without the cap never sees one, known count or not
    v = core.implicit_config({"INFERENCE_BACKEND": "vllm", "INFERENCE_URL": "http://10.0.0.5:8000"})
    assert core.forward_body({"model": "local", "id_slot": 0}, v.deployments["local@rig"],
                             v.nodes["rig"])[1] == ["id_slot"]


def test_print_default_config_round_trips():
    raw = core.implicit_raw({"INFERENCE_SLOTS": "3"})
    text = core.to_toml(raw, header="# hi\n")
    assert tomllib.loads(text) == raw
    assert core.validate(tomllib.loads(text), {}).nodes["rig"].slots == 3


def _mut(fn):
    raw = base()
    fn(raw)
    return raw


REJECT = {
    "unknown_top_key": (lambda r: r.update(extra=1), "unknown top-level key"),
    "schema": (lambda r: r.update(schema=2), "schema must be 1"),
    "unknown_hydra_key": (lambda r: r["hydra"].update(bogus=1), "hydra: unknown key 'bogus'"),
    "unknown_node_key": (lambda r: r["nodes"]["rig"].update(port=1), "nodes.rig: unknown key 'port'"),
    "wrong_type": (lambda r: r["nodes"]["rig"].update(slots="1"), "nodes.rig.slots: expected int"),
    "bool_is_not_int": (lambda r: r["nodes"]["rig"].update(slots=True), "got bool"),
    "dangling_node": (lambda r: r["deployments"]["unc@rig"].update(node="nope"), "is not a configured node"),
    "dangling_target": (lambda r: r["routes"]["beast"]["targets"].append({"d": "ghost"}),
                        "is not a configured deployment"),
    "empty_targets": (lambda r: r["routes"]["beast"].update(targets=[]), "targets must be a non-empty list"),
    "missing_default_route": (lambda r: r["hydra"].update(default_route="nope"), "default_route 'nope'"),
    "alias_collides_with_deployment": (lambda r: r["routes"]["beast"]["aliases"].append("unc@rig"),
                                       "claimed by both"),
    "alias_collides_across_routes": (lambda r: r["routes"]["beast:fast"].update(aliases=["default"]),
                                     "claimed by both"),
    "id_slot_on_vllm": (lambda r: r["deployments"]["nvfp4@sparks"]["caps"].append("id_slot"), "llama.cpp-only"),
    "grammar_on_vllm": (lambda r: r["deployments"]["nvfp4@sparks"]["caps"].append("grammar"), "llama.cpp-only"),
    "unknown_cap": (lambda r: r["deployments"]["nvfp4@sparks"]["caps"].append("telepathy"), "unknown capability"),
    "exclusive_group": (lambda r: (r["nodes"]["sparks"].update(exclusive_group="pair"),
                                   r["nodes"].update(tf={"url": "http://10.0.0.5:8001", "engine": "tensorfold",
                                                         "exclusive_group": "pair"})), "at most one may be enabled"),
    "gpu_lease_remote": (lambda r: r["nodes"]["ti"].update(gpu_lease=True), "gpu_lease is only allowed"),
    "public_url": (lambda r: r["nodes"]["ti"].update(url="http://8.8.8.8:8080"), "is public"),
    "url_with_path": (lambda r: r["nodes"]["ti"].update(url="http://10.0.0.7:8080/v1"), "no path"),
    "budget_over_gate": (lambda r: r["hydra"].update(pre_commit_budget_s=600), "must be < the gate read"),
    "ttft_over_budget": (lambda r: (r["hydra"].update(pre_commit_budget_s=100),
                                    r["nodes"]["rig"].update(ttft_timeout_s=200)), "ttft_timeout_s 200"),
    "idle_over_gate": (lambda r: r["nodes"]["rig"].update(idle_timeout_s=700), "idle_timeout_s 700"),
    "rule_route_missing": (lambda r: r["rules"].append({"name": "x", "when": {"model": "beast"},
                                                         "then": {"route": "nope"}}), "then.route 'nope'"),
    "rule_bad_hours": (lambda r: r["rules"].append({"name": "x", "when": {"hours": "25:00-01:00"},
                                                     "then": {"require": ["tools"]}}), "HH:MM-HH:MM"),
    "rule_unknown_when": (lambda r: r["rules"].append({"name": "x", "when": {"weather": "sunny"},
                                                        "then": {"require": ["tools"]}}), "unknown key 'weather'"),
    "rule_dup_name": (lambda r: r["rules"].extend([{"name": "x", "when": {}, "then": {"require": ["tools"]}}] * 2),
                      "is not unique"),
    "rule_unknown_node": (lambda r: r["rules"].append({"name": "x", "when": {}, "then": {"ignore_nodes": ["zz"]}}),
                          "not a configured node"),
    "instinct_engine_role": (lambda r: r["nodes"]["ti"].update(role="instinct-engine"),
                             "refuses to route to an instinct engine"),
    "node_is_instinct_url": (lambda r: r["nodes"].update(ins={"url": "http://127.0.0.1:8094", "engine": "openai"}),
                             "is the instinct service URL"),
    "instinct_url_not_loopback": (lambda r: r["hydra"].update(instinct={"url": "http://10.0.0.1:8094"}),
                                  "must be a loopback"),
    "bad_engine": (lambda r: r["nodes"]["rig"].update(engine="ollama"), "engine must be one of"),
    "bad_affinity": (lambda r: r["routes"]["beast"].update(affinity="forever"), "affinity must be"),
    "bad_max_attempts": (lambda r: r["routes"]["beast"].update(max_attempts=9), "max_attempts must be 1..6"),
    "key_env_and_file": (lambda r: r["nodes"]["ti"].update(key_file="/nonexistent"), "not both"),
}


@pytest.mark.parametrize("name", sorted(REJECT))
def test_validation_rejects(name):
    fn, needle = REJECT[name]
    with pytest.raises(core.ConfigError) as e:
        core.validate(_mut(fn), {})
    assert any(needle in x for x in e.value.errors), e.value.errors


def _wrong_type_cases():
    wrong = {int: "2", float: "2", str: [1], bool: "yes", list: 7, dict: 7}
    tables = [(("hydra",), core._HYDRA_TYPES), (("hydra", "breaker"), core._BREAKER_TYPES),
              (("hydra", "instinct"), core._INSTINCT_TYPES), (("nodes", "rig"), core._NODE_TYPES),
              (("deployments", "unc@rig"), core._DEP_TYPES), (("routes", "beast"), core._ROUTE_TYPES)]
    out = []
    for where, types in tables:
        for k, want in types.items():
            for bad in [wrong[t] for t in want] + ["x", 1.5, [1], {"a": 1}]:
                if not isinstance(bad, want) or (isinstance(bad, bool) and bool not in want):
                    out.append((where, k, bad))
    out += [(("hydra", "instinct"), "engine_urls", [1]), (("routes", "beast"), "targets", [1]),
            (("routes", "beast"), "targets", [{"d": "unc@rig", "priority": "0"}])]
    return out


@pytest.mark.parametrize("where,key,bad", _wrong_type_cases(), ids=lambda v: repr(v)[:30])
def test_a_wrong_type_anywhere_is_a_config_error_never_a_crash(where, key, bad):
    # /hydra/reload and --check only understand ConfigError: a TypeError
    # would 500 the reload and leave last_reload_error unset.
    raw = base()
    t = raw
    for w in where:
        t = t.setdefault(w, {})
    t[key] = bad
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert e.value.errors


def test_validation_reports_every_error_at_once():
    raw = _mut(lambda r: (r.update(extra=1), r["nodes"]["rig"].update(port=1)))
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert len(e.value.errors) >= 2


def test_gate_timeout_env_moves_the_budget_bound():
    raw = _mut(lambda r: r["hydra"].update(pre_commit_budget_s=580))
    core.validate(raw, {})
    with pytest.raises(core.ConfigError, match="gate read"):
        core.validate(raw, {"OPENBEAST_EDGE_READ_TIMEOUT": "300"})


def test_key_file_mode_and_presence(tmp_path):
    kf = tmp_path / "ti.key"
    kf.write_text("k")
    kf.chmod(0o644)
    raw = _mut(lambda r: (r["nodes"]["ti"].pop("key_env"), r["nodes"]["ti"].update(key_file=str(kf))))
    with pytest.raises(core.ConfigError, match="chmod 600"):
        core.validate(raw, {})
    kf.chmod(0o600)
    core.validate(raw, {})
    kf.unlink()
    with pytest.raises(core.ConfigError, match="not readable"):
        core.validate(raw, {})


WARN = {
    "remote_no_key": (lambda r: r["nodes"]["ti"].pop("key_env"), "remote llama node with no key"),
    # supply review: the advice must not be "add a key" alone — the container
    # TensorFold engine ignores one.
    "remote_tf_no_key": (lambda r: (r["nodes"]["ti"].pop("key_env"), r["nodes"]["ti"].update(engine="tensorfold"),
                                    [d.update(caps=[c for c in d.get("caps", []) if c not in ("grammar", "id_slot")])
                                     for d in r["deployments"].values() if d.get("node") == "ti"]),
                         "container engine has no auth"),
    "allow_public": (lambda r: r["nodes"]["ti"].update(url="http://8.8.8.8:8080", allow_public=True),
                     "allow_public = true"),
    "ctx_zero": (lambda r: r["deployments"]["moe@ti"].update(ctx=0), "ctx = 0"),
    "route_rule_unscoped": (lambda r: r["rules"].append({"name": "x", "when": {"has_images": True},
                                                          "then": {"route": "beast:vision"}}), "redirects EVERY"),
    "all_targets_disabled": (lambda r: r["deployments"]["unc@rig"].update(enabled=False), "every target is disabled"),
    "budget_590": (lambda r: r["hydra"].update(pre_commit_budget_s=595), ">= 590"),
    "short_name": (lambda r: r["nodes"]["ti"].update(url="http://spark-a:8000"), "short name"),
}


@pytest.mark.parametrize("name", sorted(WARN))
def test_validation_warns(name):
    fn, needle = WARN[name]
    cfg = core.validate(_mut(fn), {})
    assert any(needle in w for w in cfg.warnings), cfg.warnings


def test_hash_stable_under_reordering_and_changes_on_meaning(tmp_path):
    a = cfg_of()
    raw = base()
    raw["nodes"] = dict(reversed(list(raw["nodes"].items())))
    raw["deployments"]["unc@rig"]["caps"] = list(reversed(raw["deployments"]["unc@rig"]["caps"]))
    assert cfg_of(raw).hash == a.hash
    raw["routes"]["beast"]["spill"] = False
    assert cfg_of(raw).hash != a.hash
    # key CONTENTS never enter the hash (the path does)
    kf = tmp_path / "k"
    kf.write_text("one")
    kf.chmod(0o600)
    r2 = _mut(lambda r: (r["nodes"]["ti"].pop("key_env"), r["nodes"]["ti"].update(key_file=str(kf))))
    h1 = cfg_of(r2).hash
    kf.write_text("two")
    assert cfg_of(r2).hash == h1


def test_profile_derivation_and_conflicts():
    raw = _mut(lambda r: r["deployments"].update({"p@sparks": {"node": "sparks",
                                                                "profile": "qwen38-27b-nvfp4-vllm"}}))
    d = cfg_of(raw).deployments["p@sparks"]
    assert (d.upstream, d.ctx, d.profile) == ("qwen3.8-27b-nvfp4", 262144, "qwen38-27b-nvfp4-vllm")
    assert d.conformance == "required"             # non-loopback default
    bad = copy.deepcopy(raw)
    bad["deployments"]["p@sparks"]["upstream"] = "something-else"
    with pytest.raises(core.ConfigError, match="conflicts with profile SERVED_MODEL_NAME"):
        cfg_of(bad)
    bad = copy.deepcopy(raw)
    bad["deployments"]["p@sparks"]["ctx"] = 4096
    with pytest.raises(core.ConfigError, match="MAX_MODEL_LEN"):
        cfg_of(bad)
    bad = copy.deepcopy(raw)
    bad["deployments"]["p@sparks"]["node"] = "ti"
    with pytest.raises(core.ConfigError, match="BACKEND=vllm but node ti is engine=llama"):
        cfg_of(bad)


def test_profile_slots_mismatch_warns_only_when_slots_implicit():
    raw = _mut(lambda r: (r["nodes"]["sparks"].pop("slots"),
                          r["deployments"].update({"p@sparks": {"node": "sparks",
                                                                "profile": "qwen38-27b-nvfp4-vllm"}})))
    assert any("MAX_NUM_SEQS=8" in w for w in cfg_of(raw).warnings)


# ───────────────────────────── readiness + conformance ─────────────────────────────

READY_FIXTURES = sorted((FIX / "ready").glob("*.json"))


# "openai" is the engine of the gate-fronted Spark node (hydra.toml.example).
# Python only: bash never probes it (ob_backend_ready has no such backend, on
# purpose), so tests/test_hydra_ready_parity.sh keeps to the other three.
@pytest.mark.parametrize("path", READY_FIXTURES, ids=lambda p: p.stem)
@pytest.mark.parametrize("engine", ["llama", "vllm", "tensorfold", "openai"])
def test_engine_ready_matrix(path, engine):
    fx = json.loads(path.read_text())
    assert core.engine_ready(engine, fx["status"], fx["body"].encode()) == fx["expect"][engine]


def test_engine_ready_unreachable_and_generic():
    assert core.engine_ready("llama", None, None) == "down"
    assert core.engine_ready("openai", 200, b"") == "ready"
    assert core.engine_ready("openai", 500, b"") == "down"


def test_conformance_verdict():
    good = {"url": "http://10.0.0.5:8000", "ok": True, "results": [{"name": "tools", "status": "pass"}]}
    assert core.conformance_verdict(good, "http://10.0.0.5:8000") == ("pass", False)
    assert core.conformance_verdict(good, "http://10.0.0.6:8000") == ("fail", False)   # another box's report
    assert core.conformance_verdict(None, "http://10.0.0.5:8000") == ("missing", False)
    bad = dict(good, ok=False, results=[{"name": "tools", "status": "fail"}])
    assert core.conformance_verdict(bad, "http://10.0.0.5:8000") == ("fail", True)


# ───────────────────────────── features ─────────────────────────────

def test_feature_extraction():
    cfg = cfg_of()
    img = {"model": "beast", "messages": [{"role": "user", "content": [
        {"type": "text", "text": "what"}, {"type": "image_url", "image_url": {"url": "data:,"}}]}]}
    assert feats(cfg, img).has_images
    assert feats(cfg, {"model": "beast", "messages": [], "tools": [{"type": "function"}]}).has_tools
    assert feats(cfg, {"model": "b", "response_format": {"type": "json_schema"}}).needs_json_schema
    assert feats(cfg, {"model": "b", "response_format": {"type": "json_object"}}).needs_json_schema
    assert not feats(cfg, {"model": "b", "response_format": {"type": "text"}}).needs_json_schema
    assert feats(cfg, {"model": "b", "grammar": "root ::= x"}).needs_grammar
    assert feats(cfg, {"model": "b", "reasoning_budget_tokens": 10}).needs_reasoning_budget
    assert feats(cfg, {"model": "b", "input": "x"}, path="/v1/embeddings").needs_embeddings
    short = feats(cfg, {"model": "b", "messages": [{"role": "user", "content": "x" * 100}]})
    long = feats(cfg, {"model": "b", "messages": [{"role": "user", "content": "x" * 1000}]})
    assert long.est_prompt_tokens > short.est_prompt_tokens >= 100 / 3
    assert feats(cfg, {"model": "b", "max_tokens": 77}).max_tokens == 77
    assert feats(cfg, {"model": "b", "max_completion_tokens": 55}).max_tokens == 55
    assert feats(cfg, {"model": "b"}).max_tokens == 4096


def test_session_key_precedence_and_prompt_head():
    cfg = cfg_of()
    body = {"model": "b", "messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]}
    assert feats(cfg, body, {"x-conversation-id": "c1", "x-hydra-session": "s1"}).session_key == "c1"
    assert feats(cfg, body, {"x-hydra-session": "s1"}).session_key == "s1"
    h = feats(cfg, body).session_key
    assert h and len(h) == 16 and h == feats(cfg, body).session_key
    assert feats(cfg, {"model": "b"}).session_key is None
    big = {"model": "b", "messages": [{"role": "user", "content": "A" * 600 + "B" * 3000}]}
    ph = feats(cfg, big).prompt_head
    assert len(ph) == 2000 and ph.startswith("A" * 500) and ph.endswith("B" * 1500)


# ───────────────────────────── resolution ─────────────────────────────

def test_resolution():
    cfg = cfg_of()
    st = ready_state(cfg)
    d = decide(cfg, st, {"model": "moe@ti"})
    assert d.strict and ids(d) == ["moe@ti"] and d.route == "pin"
    d = decide(cfg, st, {"model": "beast"}, {"x-hydra-pin": "nvfp4@sparks"})
    assert d.strict and ids(d) == ["nvfp4@sparks"]
    d = decide(cfg, st, {"model": "beast"}, pin="moe@ti")
    assert ids(d) == ["moe@ti"]
    assert decide(cfg, st, {"model": "beast"}).route == "beast"
    assert decide(cfg, st, {"model": "qwen-27b-q5"}).route == "beast"
    d = decide(cfg, st, {"model": "gpt-4o"})
    assert d.route == "beast" and any("default_route" in n for n in d.trace.notes)
    d = decide(cfg, st, {"model": "beast"}, pin="ghost@x")
    assert d.status == 404 and d.error_type == "hydra_unknown_deployment"
    raw = base()
    raw["hydra"]["unknown_model"] = "404"
    cfg4 = cfg_of(raw)
    d = decide(cfg4, ready_state(cfg4), {"model": "gpt-4o"})
    assert d.status == 404 and d.error_type == "hydra_unknown_model"


def test_strict_never_substitutes():
    cfg = cfg_of()
    st = ready_state(cfg)
    st.health["unc@rig"].h.state = core.DOWN
    d = decide(cfg, st, {"model": "unc@rig"})
    assert d.status == 503 and d.error_type == "hydra_pinned_unavailable" and d.attempts == []
    d = decide(cfg, st, {"model": "nvfp4@sparks", "grammar": "x"})
    assert d.status == 422 and d.error_type == "hydra_pin_incompatible"
    # a pin skips rules entirely
    raw = base()
    raw["rules"] = [{"name": "all-fast", "when": {}, "then": {"route": "beast:fast"}}]
    cfg2 = cfg_of(raw)
    d = decide(cfg2, ready_state(cfg2), {"model": "unc@rig"})
    assert ids(d) == ["unc@rig"] and d.trace.rules == []
    # and the ctx filter: the engine's own overflow 400 must reach the caller
    huge = {"model": "moe@ti", "messages": [{"role": "user", "content": "x" * 3_000_000}]}
    assert ids(decide(cfg, ready_state(cfg), huge)) == ["moe@ti"]


# ───────────────────────────── rules ─────────────────────────────

def _rules(*rules):
    raw = base()
    raw["rules"] = list(rules)
    cfg = cfg_of(raw)
    return cfg, ready_state(cfg)


def test_first_setter_wins_and_route_rewrite_is_one_hop():
    cfg, st = _rules(
        {"name": "a", "when": {"model": "beast"}, "then": {"route": "beast:fast", "ignore_nodes": ["ti"]}},
        {"name": "b", "when": {"model": "beast"}, "then": {"route": "beast:long", "ignore_nodes": ["sparks"]}},
        {"name": "c", "when": {"model": "beast:fast"}, "then": {"route": "beast:vision"}})
    d = decide(cfg, st)
    assert d.route == "beast:fast", "the first rule to set route wins; no chaining through rule c"
    assert "moe@ti" not in ids(d) and "moe@ti" in d.trace.excluded
    assert d.trace.rules == ["a", "b"]


def test_hours_wraps_midnight():
    assert core.in_hours("22:00-06:00", 23 * 60) and core.in_hours("22:00-06:00", 60)
    assert not core.in_hours("22:00-06:00", 12 * 60)
    assert core.in_hours("09:00-17:00", 9 * 60) and not core.in_hours("09:00-17:00", 17 * 60)
    cfg, st = _rules({"name": "night", "when": {"model": "beast", "hours": "22:00-06:00"},
                      "then": {"route": "beast:fast"}})
    assert decide(cfg, st, local_minutes=23 * 60).route == "beast:fast"
    assert decide(cfg, st, local_minutes=12 * 60).route == "beast"


def test_device_and_role_need_a_trusted_caller():
    cfg, st = _rules({"name": "phone", "when": {"device": "max-phone"}, "then": {"route": "beast:fast"}},
                     {"name": "guest", "when": {"role": "user"}, "then": {"ignore_nodes": ["rig"]}})
    spoof = core.Caller(False, "max-phone", "user")
    d = decide(cfg, st, caller=spoof)
    assert d.route == "beast"                       # the device rule did not fire
    assert "unc@rig" in ids(d) and "unc@rig" not in d.trace.excluded   # nor the role rule
    ok = core.Caller(True, "max-phone", None)
    assert decide(cfg, st, caller=ok).route == "beast:fast"
    d = decide(cfg, st, caller=core.Caller(True, None, "user"))
    assert "unc@rig" not in ids(d) and "ignore_nodes" in d.trace.excluded["unc@rig"]


def test_prefer_moves_to_priority_minus_one():
    cfg, st = _rules({"name": "p", "when": {"model": "beast"}, "then": {"prefer": ["nvfp4@sparks"]}})
    assert ids(decide(cfg, st))[0] == "nvfp4@sparks"


def test_task_class_is_false_without_an_enforced_answer():
    cfg, st = _rules({"name": "bulk", "when": {"task_class": "bulk", "model": "beast"},
                      "then": {"route": "beast:fast"}})
    assert cfg.uses_task_class()
    assert decide(cfg, st).route == "beast"
    assert decide(cfg, st, task_class="chat").route == "beast"
    assert decide(cfg, st, task_class="bulk").route == "beast:fast"


def test_instinct_worthwhile_needs_a_rule_and_two_eligible():
    cfg = cfg_of()
    st = ready_state(cfg)
    assert not core.instinct_worthwhile(cfg, st, feats(cfg), core.Caller(), 1000.0)
    cfg, st = _rules({"name": "bulk", "when": {"task_class": "bulk", "model": "beast"},
                      "then": {"route": "beast:vision"}})
    assert core.instinct_worthwhile(cfg, st, feats(cfg), core.Caller(), 1000.0)
    # a pin never asks
    assert not core.instinct_worthwhile(cfg, st, feats(cfg, {"model": "unc@rig"}), core.Caller(), 1000.0)
    # only one eligible deployment anywhere → nothing to judge
    st.health["nvfp4@sparks"].h.state = core.DOWN
    assert not core.instinct_worthwhile(cfg, st, feats(cfg), core.Caller(), 1000.0)
    # rule scoped to another model → no call
    cfg, st = _rules({"name": "bulk", "when": {"task_class": "bulk", "model": "beast:fast"},
                      "then": {"route": "beast:vision"}})
    assert not core.instinct_worthwhile(cfg, st, feats(cfg), core.Caller(), 1000.0)


# ───────────────────────────── filters ─────────────────────────────

def test_filter_reasons():
    cfg = cfg_of()
    st = ready_state(cfg)
    st.health["unc@rig"].h.state = core.DOWN
    assert "DOWN" in decide(cfg, st).trace.excluded["unc@rig"]
    st = ready_state(cfg)
    hs = st.health["unc@rig"]
    for _ in range(5):
        hs.record_failure(1000.0)
    assert "breaker OPEN" in decide(cfg, st).trace.excluded["unc@rig"]
    st = ready_state(cfg)
    st.drained["rig"] = "lease"
    assert decide(cfg, st).trace.excluded["unc@rig"] == "node rig drained (lease)"
    st = ready_state(cfg)
    d = decide(cfg, st, {"model": "beast", "messages": [], "grammar": "g"})
    assert d.trace.excluded["nvfp4@sparks"] == "missing caps grammar"
    d = decide(cfg, st, {"model": "beast:long", "messages": []})
    assert "unc@rig" not in d.trace.excluded
    assert ids(d) and set(ids(d)) == {"nvfp4@sparks", "unc@rig"}
    raw = base()
    raw["deployments"]["nvfp4@sparks"]["ctx"] = 131072
    cfg2 = cfg_of(raw)
    d = decide(cfg2, ready_state(cfg2), {"model": "beast:long", "messages": []})
    assert d.trace.excluded["nvfp4@sparks"] == "ctx 131072 < route min_ctx 200000"


def test_ctx_fit_with_margin_and_zero_skip():
    raw = base()
    raw["deployments"]["unc@rig"]["ctx"] = 10000
    raw["deployments"]["nvfp4@sparks"]["ctx"] = 0          # unknown: filter off
    cfg = cfg_of(raw)
    st = ready_state(cfg)
    body = {"model": "beast", "max_tokens": 100, "messages": [{"role": "user", "content": "x" * 29000}]}
    d = decide(cfg, st, body)
    assert d.trace.excluded["unc@rig"].startswith("ctx 10000 (usable 9500) < need ")
    assert ids(d) == ["nvfp4@sparks"]


def test_ctx_last_resort_keeps_the_engine_overflow_path():
    raw = base()
    raw["deployments"]["unc@rig"]["ctx"] = 1000
    raw["deployments"]["nvfp4@sparks"]["ctx"] = 2000
    cfg = cfg_of(raw)
    d = decide(cfg, ready_state(cfg), {"model": "beast", "messages": [{"role": "user", "content": "x" * 30000}]})
    assert d.ok and ids(d) == ["nvfp4@sparks"]
    assert any("last resort" in n for n in d.trace.notes)
    # but a DOWN target is never the last resort
    st = ready_state(cfg)
    st.health["nvfp4@sparks"].h.state = core.DOWN
    d = decide(cfg, st, {"model": "beast", "messages": [{"role": "user", "content": "x" * 30000}]})
    assert ids(d) == ["unc@rig"]


def test_conformance_required_blocks_until_a_pass():
    raw = base()
    raw["deployments"]["nvfp4@sparks"]["conformance"] = "required"
    cfg = cfg_of(raw)
    st = ready_state(cfg)
    st.drained["rig"] = "manual"
    d = decide(cfg, st)
    assert d.status == 503 and "conformance required, report missing" in d.trace.excluded["nvfp4@sparks"]
    st.conformance["nvfp4@sparks"] = ("pass", False)
    assert ids(decide(cfg, st)) == ["nvfp4@sparks"]
    st.conformance["nvfp4@sparks"] = ("pass", True)            # tools failed → cap removed
    d = decide(cfg, st, {"model": "beast", "messages": [], "tools": [{"type": "function"}]})
    assert d.trace.excluded["nvfp4@sparks"] == "missing caps tools"


def test_only_nodes_and_disabled():
    cfg, st = _rules({"name": "o", "when": {"model": "beast:fast"}, "then": {"only_nodes": ["sparks"]}})
    d = decide(cfg, st, {"model": "beast:fast"})
    assert ids(d) == ["nvfp4@sparks"] and "only_nodes" in d.trace.excluded["moe@ti"]
    raw = base()
    raw["nodes"]["ti"]["enabled"] = False
    cfg = cfg_of(raw)
    assert decide(cfg, ready_state(cfg), {"model": "beast:fast"}).trace.excluded["moe@ti"] == "node ti disabled"


# ───────────────────────────── selection ─────────────────────────────

def test_group_zero_preferred_and_spill():
    cfg = cfg_of()
    st = ready_state(cfg)
    assert ids(decide(cfg, st)) == ["unc@rig", "nvfp4@sparks"]
    st.admit("unc@rig", "rig", 1000.0)                  # the 1-slot rig is busy
    d = decide(cfg, st)
    assert ids(d)[0] == "nvfp4@sparks" and any("spill" in n for n in d.trace.notes)


def test_no_spill_queues_on_group_zero():
    cfg = cfg_of()
    st = ready_state(cfg)
    st.admit("unc@rig", "rig", 1000.0)
    d = decide(cfg, st, {"model": "beast:max"})
    assert ids(d)[0] == "unc@rig" and any("spill=false" in n for n in d.trace.notes)


def test_all_saturated_goes_to_the_preferred_group():
    cfg = cfg_of()
    st = ready_state(cfg)
    st.admit("unc@rig", "rig", 1000.0)
    for _ in range(8):
        st.admit("nvfp4@sparks", "sparks", 1000.0)
    d = decide(cfg, st)
    assert ids(d)[0] == "unc@rig" and any("all saturated" in n for n in d.trace.notes)


def _any(raw=None):
    """base() with family_policy = "any": the load mechanics alone."""
    raw = raw or base()
    raw["hydra"]["family_policy"] = "any"
    return raw


def test_weights_least_load_and_seeded_tiebreak():
    cfg = cfg_of(_any())
    st = ready_state(cfg)
    # beast:long: sparks (8 slots) vs rig (1 slot), both priority 0
    assert ids(decide(cfg, st, {"model": "beast:long"}))[0] == "nvfp4@sparks"
    raw = _any()
    raw["routes"]["twin"] = {"targets": [{"d": "moe@ti"}, {"d": "unc@rig", "weight": 2.0}]}
    raw["nodes"]["rig"]["slots"] = 2
    cfg = cfg_of(raw)
    st = ready_state(cfg)
    assert ids(decide(cfg, st, {"model": "twin"}))[0] == "unc@rig"         # weight halves its load
    firsts = {ids(decide(cfg_of(_any()), ready_state(cfg_of(_any()), seed=s),
                         {"model": "beast:long", "messages": []}))[0] for s in range(3)}
    assert firsts == {"nvfp4@sparks"}
    raw = base()
    raw["routes"]["even"] = {"targets": [{"d": "moe@ti"}, {"d": "nvfp4@sparks"}]}
    raw["nodes"]["sparks"]["slots"] = 2
    cfg = cfg_of(raw)
    seen = {ids(decide(cfg, ready_state(cfg, seed=s), {"model": "even"}))[0] for s in range(20)}
    assert seen == {"moe@ti", "nvfp4@sparks"}, "equal load must tie-break randomly"
    assert len({ids(decide(cfg, ready_state(cfg, seed=5), {"model": "even"}))[0] for _ in range(5)}) == 1


def test_affinity_session_sticky_none_and_saturation_bypass():
    raw = base()
    raw["routes"]["even"] = {"targets": [{"d": "moe@ti"}, {"d": "nvfp4@sparks"}], "affinity": "session"}
    raw["routes"]["stick"] = {"targets": [{"d": "unc@rig"}, {"d": "nvfp4@sparks", "priority": 1}],
                              "affinity": "sticky"}
    raw["routes"]["free"] = {"targets": [{"d": "moe@ti"}, {"d": "nvfp4@sparks"}], "affinity": "none"}
    cfg = cfg_of(raw)
    st = ready_state(cfg)
    h = {"x-conversation-id": "conv"}
    st.affinity.put("conv", "nvfp4@sparks", 1000.0)
    st.admit("moe@ti", "ti", 1000.0)          # would otherwise make ti less attractive... make sparks worse:
    for _ in range(3):
        st.admit("nvfp4@sparks", "sparks", 1000.0)
    assert ids(decide(cfg, st, {"model": "even"}, h))[0] == "nvfp4@sparks"      # session hit in-group
    # sticky crosses groups: the conversation spilled to sparks, stays there while the rig is free
    st2 = ready_state(cfg)
    st2.affinity.put("conv", "nvfp4@sparks", 1000.0)
    assert ids(decide(cfg, st2, {"model": "stick"}, h))[0] == "nvfp4@sparks"
    for _ in range(8):
        st2.admit("nvfp4@sparks", "sparks", 1000.0)
    assert ids(decide(cfg, st2, {"model": "stick"}, h))[0] == "unc@rig"        # bypassed when saturated
    st3 = ready_state(cfg, seed=1)
    st3.affinity.put("conv", "nvfp4@sparks", 1000.0)
    for _ in range(4):
        st3.admit("nvfp4@sparks", "sparks", 1000.0)
    assert ids(decide(cfg, st3, {"model": "free"}, h))[0] == "moe@ti"          # none ignores it


def test_affinity_lru_ttl_and_eviction():
    a = core.AffinityLRU(max_items=2, ttl_s=10)
    a.put("a", "x", 0)
    a.put("b", "y", 0)
    assert a.get("a", 5) == "x"
    a.put("c", "z", 5)                        # evicts b (a was just used)
    assert a.get("b", 5) is None and a.get("a", 5) == "x" and len(a) == 2
    assert a.get("a", 100) is None            # expired


def test_same_family_and_max_attempts():
    raw = base()
    raw["routes"]["beast"]["same_family"] = True
    cfg = cfg_of(raw)
    d = decide(cfg, ready_state(cfg))
    assert ids(d) == ["unc@rig"] and d.trace.excluded["nvfp4@sparks"].startswith("family stock != unc")
    raw = base()
    raw["routes"]["beast:fast"]["max_attempts"] = 2
    cfg = cfg_of(raw)
    assert len(ids(decide(cfg, ready_state(cfg), {"model": "beast:fast"}))) == 2
    assert len(ids(decide(cfg_of(), ready_state(cfg_of()), {"model": "beast:fast"}))) == 3


# ───────────── family policy (Max 2026-11-19: uncensored-preferred) ─────────────

def _uncensored_only(raw=None):
    """base() under the strict rule (family_policy = "uncensored-only", the
    2026-09-30 policy): only the uncensored family may serve. Routes drop the
    stock/MoE targets (validation refuses a route target outside the
    policy); those stay as pinnable deployments."""
    raw = raw or base()
    raw["hydra"].update(family_policy="uncensored-only", uncensored_families=["unc"])
    for r in raw["routes"].values():
        r["targets"] = [t for t in r["targets"] if t["d"] == "unc@rig"]
    return raw


def _with_policy(cfg, **kw):
    cfg.settings = core.Settings(**{**{k: getattr(cfg.settings, k) for k in cfg.settings.__dataclass_fields__},
                                    **kw})
    return cfg


def test_the_default_policy_is_uncensored_preferred_and_admits_stock():
    # Max 2026-11-19: "It's uncensored-preferred". base() routes stock and MoE
    # targets; under the default policy that is valid, warning-free, and stock
    # serves when the uncensored target cannot.
    assert core.Settings().family_policy == "uncensored-preferred"
    cfg = cfg_of()
    assert cfg.settings.family_policy == "uncensored-preferred" and cfg.warnings == [], cfg.warnings
    st = ready_state(cfg)
    st.admit("unc@rig", "rig", 1000.0)                   # the 1-slot rig is busy
    d = decide(cfg, st)
    assert ids(d) == ["nvfp4@sparks", "unc@rig"], ids(d)  # spill to stock; no family exclusion
    assert "nvfp4@sparks" not in d.trace.excluded
    assert core.policy_reason(cfg, cfg.deployments["nvfp4@sparks"]) is None


def test_uncensored_is_preferred_at_equal_fitness():
    # beast:long lists stock FIRST, both priority 0, and stock has 8 slots to
    # the rig's 1: least-load alone (family_policy = "any") picks stock.
    # Preferred: the uncensored rig goes first, on every seed, stock second.
    cfg = cfg_of()
    for seed in range(5):
        d = decide(cfg, ready_state(cfg, seed=seed), {"model": "beast:long", "messages": []})
        assert ids(d) == ["unc@rig", "nvfp4@sparks"], (seed, ids(d))
    assert any("uncensored-preferred" in n for n in d.trace.notes), d.trace.notes
    # equal everything (same slots, weight, priority, load): still uncensored first
    raw = base()
    raw["routes"]["twin"] = {"targets": [{"d": "moe@ti"}, {"d": "unc@rig"}, {"d": "nvfp4@sparks"}]}
    raw["nodes"]["rig"]["slots"] = raw["nodes"]["ti"]["slots"] = raw["nodes"]["sparks"]["slots"] = 2
    cfg = cfg_of(raw)
    assert {ids(decide(cfg, ready_state(cfg, seed=s), {"model": "twin"}))[0] for s in range(20)} == {"unc@rig"}
    # The preference never reorders priorities: beast:fast puts the MoE at 0.
    d = decide(cfg_of(), ready_state(cfg_of()), {"model": "beast:fast", "messages": []})
    assert ids(d) == ["moe@ti", "nvfp4@sparks", "unc@rig"], ids(d)
    # ctx last resort: equal ctx, the uncensored target is the one picked
    raw = base()
    raw["routes"]["t"] = {"targets": [{"d": "nvfp4@sparks"}, {"d": "unc@rig"}]}
    cfg = cfg_of(raw)
    big = {"model": "t", "messages": [{"role": "user", "content": "x " * 450_000}]}   # ~300K tokens
    d = decide(cfg, ready_state(cfg), big)
    assert ids(d) == ["unc@rig"] and any("last resort -> unc@rig" in n for n in d.trace.notes), d.trace.notes


def test_health_capacity_and_capability_beat_the_preference():
    cfg = cfg_of()
    long_ = {"model": "beast:long", "messages": []}
    # DOWN / breaker-open: stock serves
    st = ready_state(cfg)
    st.health["unc@rig"].h.state = core.DOWN
    d = decide(cfg, st, long_)
    assert d.ok and ids(d) == ["nvfp4@sparks"], (ids(d), d.trace.excluded)
    # a drained node (eval lease): stock serves
    st = ready_state(cfg)
    st.drained["rig"] = "lease"
    assert ids(decide(cfg, st, long_)) == ["nvfp4@sparks"]
    # saturated: the free stock target goes first, the busy uncensored one after
    st = ready_state(cfg)
    st.admit("unc@rig", "rig", 1000.0)
    assert ids(decide(cfg, st, long_)) == ["nvfp4@sparks", "unc@rig"]
    # a missing capability: the uncensored target is excluded, not preferred
    raw = base()
    raw["routes"]["t"] = {"targets": [{"d": "unc@rig"}, {"d": "nvfp4@sparks"}]}
    raw["deployments"]["unc@rig"]["caps"] = ["tools"]
    cfg = cfg_of(raw)
    body = {"model": "t", "messages": [], "response_format": {"type": "json_schema",
                                                              "json_schema": {"schema": {"type": "object"}}}}
    d = decide(cfg, ready_state(cfg), body)
    assert ids(d) == ["nvfp4@sparks"] and "missing caps" in d.trace.excluded["unc@rig"], d.trace.excluded
    # affinity (a warm cache) is fitness too: a session on stock stays there
    raw = base()
    raw["routes"]["t"] = {"targets": [{"d": "unc@rig"}, {"d": "nvfp4@sparks"}], "affinity": "sticky"}
    cfg = cfg_of(raw)
    st = ready_state(cfg)
    f = feats(cfg, {"model": "t", "messages": [{"role": "user", "content": "hi"}]})
    st.affinity.put(f.session_key, "nvfp4@sparks", 999.0)
    assert ids(decide(cfg, st, {"model": "t", "messages": [{"role": "user", "content": "hi"}]}))[0] == "nvfp4@sparks"


def test_any_policy_ignores_family():
    cfg = cfg_of(_any())
    assert cfg.warnings == [] and core.uncensored_rank(cfg, cfg.deployments["nvfp4@sparks"]) == 0
    # pure least-load: stock's 8 slots beat the rig's 1, uncensored or not
    assert ids(decide(cfg, ready_state(cfg), {"model": "beast:long", "messages": []}))[0] == "nvfp4@sparks"
    assert core.policy_reason(cfg, cfg.deployments["nvfp4@sparks"]) is None
    # nothing declared at all: no error, no warning
    raw = _any()
    del raw["hydra"]["uncensored_families"]
    assert cfg_of(raw).warnings == []


def test_preferred_with_no_declared_families_warns_that_the_preference_is_inert():
    raw = base()
    del raw["hydra"]["uncensored_families"]
    cfg = cfg_of(raw)
    assert any("hydra.uncensored_families is empty" in w for w in cfg.warnings), cfg.warnings
    # and ranks every family the same (least-load decides)
    assert ids(decide(cfg, ready_state(cfg), {"model": "beast:long", "messages": []}))[0] == "nvfp4@sparks"


def test_family_policy_bad_value_is_a_config_error():
    raw = base()
    raw["hydra"]["family_policy"] = "uncensored"
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("hydra.family_policy must be uncensored-preferred | uncensored-only | any" in x
               for x in e.value.errors), e.value.errors


def test_allowed_families_is_a_deprecated_alias_of_uncensored_families():
    raw = base()
    raw["hydra"]["allowed_families"] = raw["hydra"].pop("uncensored_families")
    cfg = cfg_of(raw)
    assert cfg.settings.uncensored_families == ("unc",) and cfg.settings.family_policy == "uncensored-preferred"
    assert any("hydra.allowed_families is deprecated" in w for w in cfg.warnings), cfg.warnings
    raw["hydra"]["uncensored_families"] = ["unc"]
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("old name of hydra.uncensored_families" in x for x in e.value.errors)
    # the old strict behaviour, spelled with the old key, is one line away
    one = _uncensored_only()
    one["hydra"]["allowed_families"] = one["hydra"].pop("uncensored_families")
    assert cfg_of(one).settings.uncensored_families == ("unc",)


def test_strict_mode_refuses_a_route_target_outside_the_policy():
    raw = base()
    raw["hydra"]["family_policy"] = "uncensored-only"
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("nvfp4@sparks is family 'stock', outside hydra.uncensored_families" in x and "uncensored-only" in x
               for x in e.value.errors), e.value.errors
    assert any("moe@ti is family 'moe'" in x for x in e.value.errors)


def test_strict_mode_leaves_strict_pins_alone_and_warns_about_them():
    cfg = cfg_of(_uncensored_only())
    st = ready_state(cfg)
    st.admit("unc@rig", "rig", 1000.0)                   # the 1-slot rig is busy
    assert ids(decide(cfg, st)) == ["unc@rig"]           # queue on the rig, never spill off-policy
    assert ids(decide(cfg, st, {"model": "nvfp4@sparks", "messages": []})) == ["nvfp4@sparks"]
    assert any("deployments.nvfp4@sparks: family 'stock' is outside hydra.uncensored_families" in w
               for w in cfg.warnings)


def test_strict_mode_is_a_hard_filter_in_decide_on_spill_and_ctx_last_resort():
    # With the rig saturated the default policy spills `beast` to stock;
    # uncensored-only filters every non-strict candidate even when a route
    # still lists a forbidden target (a Config built around validation, as a
    # hot reload racing an in-flight plan could leave it).
    cfg = _with_policy(cfg_of(), family_policy="uncensored-only")
    st = ready_state(cfg)
    st.admit("unc@rig", "rig", 1000.0)
    d = decide(cfg, st)
    assert ids(d) == ["unc@rig"], ids(d)
    assert d.trace.excluded["nvfp4@sparks"] == \
        "family stock not in hydra.uncensored_families (family_policy uncensored-only)"
    big = {"model": "beast", "messages": [{"role": "user", "content": "x " * 450_000}]}   # ~300K tokens
    d = decide(cfg, st, big)
    assert ids(d) == ["unc@rig"], (ids(d), d.trace.notes)
    # even the stock target's own health cannot route there
    st = ready_state(cfg)
    st.health["unc@rig"].h.state = core.DOWN
    d = decide(cfg, st)
    assert d.status == 503 and "uncensored-only" in d.trace.excluded["nvfp4@sparks"], d.trace.excluded


def test_same_family_anchor_is_explicit_never_list_order():
    # A-hydra-2: beast:long lists the stock target FIRST at priority 0. The old
    # anchor was min(targets) = first listed = stock, so same_family excluded
    # the UNCENSORED rig. Now a mixed top group is a config error…
    raw = base()
    raw["routes"]["beast:long"]["same_family"] = True
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("routes.beast:long: same_family, but the priority-0 targets span stock, unc" in x
               for x in e.value.errors), e.value.errors
    # …and an explicit family anchors it, whatever the order.
    raw["routes"]["beast:long"]["family"] = "unc"
    cfg = cfg_of(raw)
    assert cfg.routes["beast:long"].family == "unc"
    d = decide(cfg, ready_state(cfg), {"model": "beast:long", "messages": []})
    assert ids(d) == ["unc@rig"], ids(d)
    assert d.trace.excluded["nvfp4@sparks"].startswith("family stock != unc")


def test_family_key_rules():
    raw = base()
    raw["routes"]["beast"].update(family="unc", same_family=False)
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("family implies same_family" in x for x in e.value.errors)
    raw = base()
    raw["routes"]["beast"]["family"] = "martian"
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("no target has that family" in x for x in e.value.errors)
    raw = base()
    raw["routes"]["beast"]["family"] = "unc"            # family alone implies same_family
    cfg = cfg_of(raw)
    assert cfg.routes["beast"].same_family
    assert any("nvfp4@sparks (family stock) can never serve" in w for w in cfg.warnings)


def test_same_family_survives_a_rule_hop():
    # B-hydra-2: the guard read the route AFTER the rule rewrite, so a huge
    # `beast` prompt redirected to beast:long went to stock first.
    raw = base()
    raw["routes"]["beast"]["same_family"] = True
    raw["rules"] = [{"name": "long", "when": {"min_prompt_tokens": 1000, "model": ["beast"]},
                     "then": {"route": "beast:long"}}]
    cfg = cfg_of(raw)
    big = {"model": "beast", "messages": [{"role": "user", "content": "x " * 3000}]}
    d = decide(cfg, ready_state(cfg), big)
    assert d.route == "beast:long" and ids(d) == ["unc@rig"], (d.route, ids(d))
    assert "same_family" in d.trace.excluded["nvfp4@sparks"]


def test_a_rule_that_strands_a_same_family_route_is_a_config_error():
    raw = base()
    raw["routes"]["beast"]["same_family"] = True
    raw["routes"]["stock-only"] = {"targets": [{"d": "nvfp4@sparks"}]}
    raw["rules"] = [{"name": "strand", "when": {"device": "phone"}, "then": {"route": "stock-only"}}]
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("rules.strand: sends same_family route beast (family unc) to stock-only, which has no unc"
               in x for x in e.value.errors), e.value.errors
    raw["routes"]["stock-only"] = {"targets": [{"d": "nvfp4@sparks"}, {"d": "unc@rig", "priority": 1}],
                                   "family": "stock"}
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("anchored on stock" in x for x in e.value.errors), e.value.errors


def test_ctx_last_resort_is_chosen_among_policy_clean_targets():
    # A-hydra-3: the last resort picked max(ctx) FIRST and only then checked
    # the family, so a bigger stock target turned an overflow 400 (which the
    # runner compacts on) into a hydra 503.
    raw = base()
    raw["deployments"]["unc@rig"]["ctx"] = 131072
    raw["routes"]["t"] = {"targets": [{"d": "unc@rig", "priority": 0}, {"d": "nvfp4@sparks", "priority": 1}],
                          "same_family": True}
    cfg = cfg_of(raw)
    big = {"model": "t", "messages": [{"role": "user", "content": "x " * 400_000}]}   # ~267K tokens
    d = decide(cfg, ready_state(cfg), big)
    assert d.ok and ids(d) == ["unc@rig"], (d.status, ids(d), d.trace.excluded)
    assert any("last resort -> unc@rig" in n for n in d.trace.notes)


def test_sticky_affinity_cannot_hold_a_conversation_on_a_forbidden_family():
    # B-hydra-4: a turn that spilled to stock stayed there (sticky) after the
    # rig freed up. Under the policy a stale entry naming stock is ignored.
    cfg = _with_policy(cfg_of(), family_policy="uncensored-only")
    cfg.routes["beast"] = core.Route(**{**{k: getattr(cfg.routes["beast"], k)
                                           for k in core.Route.__dataclass_fields__}, "affinity": "sticky"})
    cfg.route_by_id_or_alias["beast"] = cfg.routes["beast"]
    st = ready_state(cfg)
    f = feats(cfg)
    st.affinity.put(f.session_key, "nvfp4@sparks", 999.0)
    d = decide(cfg, st)
    assert ids(d) == ["unc@rig"] and not any("sticky hit" in n for n in d.trace.notes), d.trace.notes


def test_rule_warnings_prefer_that_cannot_apply_and_a_model_scoped_route_rule():
    # A-hydra-5: a prefer outside every reachable route did nothing silently,
    # and the phone rule (no when.model) rewrote beast:max to beast:fast.
    raw = base()
    raw["rules"] = [{"name": "p", "when": {"model": ["beast:vision"]}, "then": {"prefer": ["moe@ti"]}},
                    {"name": "phone", "when": {"device": "phone", "model": ["beast"]},
                     "then": {"route": "beast:fast"}}]
    cfg = cfg_of(raw)
    assert any("rules.p.then.prefer: 'moe@ti' is not a target of any route" in w for w in cfg.warnings)
    assert not any("redirects EVERY route" in w for w in cfg.warnings)
    phone = core.Caller(trusted=True, device="phone")
    assert decide(cfg, ready_state(cfg), {"model": "beast:max", "messages": []}, caller=phone).route == "beast:max"


def test_instinct_engine_that_is_also_a_node_is_allowed_with_a_warning():
    # Revision 2026-09-30: the rig's own 27B may be an instinct engine (logprob
    # scoring) AND the rig node. No loop: instinct calls it directly. Only the
    # instinct SERVICE url is refused.
    raw = base()
    raw["hydra"]["instinct"] = {"engine_urls": ["http://127.0.0.1:8080/"]}
    cfg = cfg_of(raw)
    assert "rig" in cfg.nodes
    assert any("nodes.rig.url is also an instinct engine" in w for w in cfg.warnings)
    raw["nodes"]["ins"] = {"url": "http://127.0.0.1:8094/", "engine": "openai"}
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("nodes.ins.url is the instinct service URL" in x for x in e.value.errors)


def test_instinct_urls_match_across_loopback_spellings():
    # Review minor on B-hydra-5: engine_urls = ["http://localhost:8080/"] did
    # not match the rig at 127.0.0.1:8080 (no risk-13 warning), and a node at
    # localhost:8094 slipped past the instinct-service refusal.
    raw = base()
    raw["hydra"]["instinct"] = {"engine_urls": ["http://localhost:8080/"]}
    assert any("nodes.rig.url is also an instinct engine" in w for w in cfg_of(raw).warnings)
    raw["nodes"]["ins"] = {"url": "http://localhost:8094", "engine": "openai"}
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("nodes.ins.url is the instinct service URL" in x for x in e.value.errors)
    assert core._endpoint_key("http://localhost:8095") != core._endpoint_key("http://127.0.0.1:8094")  # port matters


def test_strict_mode_routes_that_mix_families_undeclared_are_a_config_error():
    # R-hydra-1: under uncensored-only an undeclared mix only warned, so
    # `beast` kept spilling to stock. Strict mode refuses the file.
    raw = base()
    del raw["hydra"]["uncensored_families"]
    raw["hydra"]["family_policy"] = "uncensored-only"
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("hydra.uncensored_families is required" in x for x in e.value.errors), e.value.errors
    # one family across every route needs no declaration
    one = _uncensored_only()
    del one["hydra"]["uncensored_families"]
    assert not any("uncensored_families" in w for w in cfg_of(one).warnings)
    # nor does the implicit single-node config
    core.implicit_config({})


def test_the_pre_policy_example_hydra_toml_loads_preferred_and_is_refused_strict(tmp_path, monkeypatch):
    # R-hydra-1: a hydra.toml copied from the template shipped before
    # 2026-09-30 (beast spills to stock NVFP4, beast:fast on the stock MoE).
    # Under the default uncensored-preferred it loads (stock is allowed) with
    # the "nothing to prefer" warning; under uncensored-only it must not load.
    kd = tmp_path / ".config" / "openbeast" / "hydra"
    kd.mkdir(parents=True)
    for k in ("sparks", "ti"):
        (kd / f"{k}.key").write_text("secret\n")
        (kd / f"{k}.key").chmod(0o600)
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = core.load_config(FIX / "pre-policy-example.toml", {})
    assert any("uncensored_families is empty" in w for w in cfg.warnings), cfg.warnings
    raw = tomllib.loads((FIX / "pre-policy-example.toml").read_text())
    raw["hydra"]["family_policy"] = "uncensored-only"
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {}, source=str(FIX / "pre-policy-example.toml"))
    assert e.value.errors == [x for x in e.value.errors if "uncensored_families is required" in x], e.value.errors
    assert len(e.value.errors) == 1


def test_uncensored_families_bad_entries_are_config_errors():
    raw = base()
    raw["hydra"]["uncensored_families"] = ["unc", ""]
    with pytest.raises(core.ConfigError) as e:
        core.validate(raw, {})
    assert any("hydra.uncensored_families" in x for x in e.value.errors)


# ───────────────────────────── health ─────────────────────────────

def _hs(**kw):
    s = core.Settings(down_after=2, up_after=2, breaker=core.Breaker(**kw) if kw else core.Breaker())
    return core.HealthState(s)


def test_hysteresis():
    hs = _hs()
    assert hs.on_probe("ready", 0) == core.UNKNOWN
    assert hs.on_probe("ready", 1) == core.READY
    assert hs.on_probe("down", 2) == core.READY
    assert hs.on_probe("ready", 3) == core.READY          # streak reset
    hs.on_probe("down", 4)
    assert hs.on_probe("down", 5) == core.DOWN
    assert hs.on_probe("ready", 6) == core.DOWN
    assert hs.on_probe("ready", 7) == core.READY


def test_loading_is_not_down_and_not_a_breaker_failure():
    hs = _hs()
    hs.on_probe("ready", 0)
    hs.on_probe("ready", 1)
    for t in range(2, 10):
        assert hs.on_probe("loading", t) == core.LOADING
    assert hs.h.breaker == core.CLOSED and hs.h.fails == 0
    assert hs.on_probe("ready", 11) == core.READY          # one ok probe ends LOADING
    assert hs.admit_reason(11) is None


def test_breaker_cycle_and_probes_never_close_it():
    hs = _hs(fail_threshold=3, open_s=30, success_threshold=2)
    hs.h.state = core.READY
    for _ in range(3):
        hs.record_failure(100)
    assert hs.breaker_state(100) == core.OPEN and "breaker OPEN" in hs.admit_reason(100)
    for t in range(101, 125):
        hs.on_probe("ready", t)                             # probes cannot close it
    assert hs.breaker_state(125) == core.OPEN
    assert hs.breaker_state(131) == core.HALF_OPEN and hs.admit_reason(131) is None
    hs.record_failure(132)                                  # trial failed → OPEN again
    assert hs.breaker_state(132) == core.OPEN
    assert hs.breaker_state(163) == core.HALF_OPEN
    hs.record_success(163)
    assert hs.breaker_state(163) == core.HALF_OPEN
    hs.record_success(164)
    assert hs.breaker_state(164) == core.CLOSED


def test_half_open_admits_exactly_one_trial():
    cfg = cfg_of()
    st = ready_state(cfg)
    hs = st.health["nvfp4@sparks"]
    for _ in range(5):
        hs.record_failure(0)
    now = 31.0
    assert hs.breaker_state(now) == core.HALF_OPEN
    adm = st.admit("nvfp4@sparks", "sparks", now)
    assert hs.admit_reason(now) == "breaker HALF_OPEN (trial in flight)"
    adm.release()
    adm.release()                                           # idempotent
    assert hs.admit_reason(now) is None and st.inflight("nvfp4@sparks") == 0


def test_try_admit_revets_a_stale_plan():
    # decide() plans failover up front; admission must re-check (plan §6.5).
    cfg = cfg_of()
    st = ready_state(cfg)
    hs = st.health["nvfp4@sparks"]
    for _ in range(5):
        hs.record_failure(0)
    now = 31.0
    first, why = st.try_admit("nvfp4@sparks", "sparks", now)
    assert first is not None and why is None and first.trial
    second, why = st.try_admit("nvfp4@sparks", "sparks", now)
    assert second is None and "HALF_OPEN" in why, "exactly one HALF_OPEN trial"
    first.release()
    assert st.try_admit("nvfp4@sparks", "sparks", now)[0] is not None
    st.health["moe@ti"].h.state = core.DOWN
    assert st.try_admit("moe@ti", "ti", now) == (None, "DOWN")
    st.drained = {"rig": "lease"}
    adm, why = st.try_admit("unc@rig", "rig", now)
    assert adm is None and "drained" in why and st.node_inflight("rig") == 0


def test_an_admission_outlives_a_reload_that_drops_its_deployment():
    cfg = cfg_of()
    st = ready_state(cfg)
    hs = st.health["nvfp4@sparks"]
    for _ in range(5):
        hs.record_failure(0)
    adm = st.admit("nvfp4@sparks", "sparks", 31.0)           # the HALF_OPEN trial
    raw = base()
    raw["deployments"]["nvfp4b@sparks"] = raw["deployments"].pop("nvfp4@sparks")
    for r in raw["routes"].values():
        r["targets"] = [dict(t, d="nvfp4b@sparks") if t["d"] == "nvfp4@sparks" else t for t in r["targets"]]
    st.adopt(cfg_of(raw))
    assert "nvfp4@sparks" not in st.health
    adm.hs.record_success(32.0)                              # no KeyError: the admission kept its state
    adm.release()
    assert st.node_inflight("sparks") == 0 and adm.hs.h.trial_inflight == 0
    orphan = st.admit("nvfp4@sparks", "sparks", 33.0)         # planned before the reload, admitted after
    orphan.release()
    assert st.node_inflight("sparks") == 0


def test_auth_and_mismatch_transitions():
    hs = _hs()
    hs.on_probe("ready", 0)
    hs.on_probe("ready", 1)
    assert hs.on_models("auth", 2) == core.AUTH_FAILED
    assert hs.on_probe("ready", 3) == core.AUTH_FAILED      # health alone cannot clear it
    assert hs.on_probe("loading", 4) == core.AUTH_FAILED
    hs.on_probe("ready", 5)                                 # models are only checked after a ready probe
    assert hs.on_models("ok", 5) == core.READY
    assert hs.on_models("mismatch", 6, "x not listed") == core.MISMATCH
    assert "MISMATCH" in hs.admit_reason(6)
    assert hs.on_models("error", 7) == core.MISMATCH        # no information, no change
    hs.request_state("auth", 8, "401")
    assert hs.h.state == core.AUTH_FAILED


def test_effective_ttft():
    n = core.Node(id="n", url="http://x:1", engine="vllm", ttft_timeout_s=60)
    assert core.effective_ttft(n, 100000, 580) == 60
    f = core.Node(id="n", url="http://x:1", engine="vllm", ttft_timeout_s=60, prefill_tps_floor=1000)
    assert core.effective_ttft(f, 100000, 580) == 160
    assert core.effective_ttft(f, 10_000_000, 580) == 580


# ───────────────────────────── body + wire ─────────────────────────────

BODIES = [
    {"model": "beast", "messages": [{"role": "user", "content": "hi"}]},
    {"model": "beast", "temperature": 0.3, "top_p": 0.9, "top_k": 20, "min_p": 0.0, "seed": 7,
     "presence_penalty": 1.5, "messages": []},
    {"model": "beast", "chat_template_kwargs": {"enable_thinking": False}, "messages": []},
    {"model": "beast", "reasoning_budget_tokens": 512, "messages": []},
    {"model": "beast", "stream": True, "stream_options": {"include_usage": True}, "messages": []},
    {"model": "beast", "max_tokens": 9, "stop": ["\n"], "n": 1, "logprobs": True, "top_logprobs": 3},
    {"model": "beast", "tools": [{"type": "function", "function": {"name": "bash", "parameters": {}}}],
     "tool_choice": "auto", "parallel_tool_calls": False, "messages": []},
    {"model": "beast", "messages": [{"role": "user", "content": [{"type": "image_url",
                                                                  "image_url": {"url": "data:image/png;base64,AA"}}]}]},
    {"model": "beast", "response_format": {"type": "json_schema", "json_schema": {"name": "x", "schema": {}}}},
    {"model": "beast", "grammar": "root ::= \"a\"", "messages": []},
    {"model": "beast", "cache_prompt": True, "samplers": ["top_k"], "messages": []},
    {"model": "beast", "messages": [{"role": "user", "content": "ünïcødé ☃"}], "user": "u1"},
]


@pytest.mark.parametrize("i", range(len(BODIES)))
@pytest.mark.parametrize("dep", ["unc@rig", "nvfp4@sparks", "moe@ti"])
def test_body_fidelity(i, dep):
    cfg = cfg_of()
    d = cfg.deployments[dep]
    body = copy.deepcopy(BODIES[i])
    before = copy.deepcopy(body)
    out, edits = core.forward_body(body, d, cfg.nodes[d.node])
    assert body == before, "the caller's body object must not be mutated"
    assert out["model"] == d.upstream and edits == ["model"]
    assert {k: v for k, v in out.items() if k != "model"} == {k: v for k, v in before.items() if k != "model"}


def test_id_slot_rule():
    cfg = cfg_of()
    rig, ti, sp = (cfg.deployments[x] for x in ("unc@rig", "moe@ti", "nvfp4@sparks"))
    out, e = core.forward_body({"model": "qwen-unc", "id_slot": 0}, rig, cfg.nodes["rig"])
    assert out["id_slot"] == 0 and e == []
    out, e = core.forward_body({"model": "moe", "id_slot": 1}, ti, cfg.nodes["ti"])
    assert out["id_slot"] == 1
    out, e = core.forward_body({"model": "qwen-unc", "id_slot": 1}, rig, cfg.nodes["rig"])  # rig has 1 slot
    assert "id_slot" not in out and e == ["id_slot"]
    out, e = core.forward_body({"model": "x", "id_slot": 0}, sp, cfg.nodes["sparks"])
    assert "id_slot" not in out and e == ["model", "id_slot"]
    out, e = core.forward_body({"model": "moe", "id_slot": True}, ti, cfg.nodes["ti"])
    assert "id_slot" not in out


def test_sse_error_event_shape():
    ev = core.sse_error_event("sparks", "nvfp4@sparks", "rid1")
    assert ev.startswith(b"data: ") and ev.endswith(b"\n\n") and b"[DONE]" not in ev
    doc = json.loads(ev[6:])
    assert doc["error"]["type"] == "hydra_upstream_error"
    assert doc["error"]["code"] == "upstream_failed_midstream"
    assert doc["error"]["hydra_deployment"] == "nvfp4@sparks" and doc["error"]["request_id"] == "rid1"


def test_host_class():
    assert core.host_class("http://127.0.0.1:8080")[1] == "loopback"
    assert core.host_class("http://localhost:8080")[1] == "loopback"
    assert core.host_class("http://[::1]:8080")[1] == "loopback"
    assert core.host_class("http://100.101.102.103:8000")[1] == "tailnet"
    assert core.host_class("http://spark-a.tail1234.ts.net:8000")[1] == "tailnet"
    assert core.host_class("http://192.168.1.4:8000")[1] == "private"
    assert core.host_class("http://example.com:80")[1] == "public"
    assert core.host_class("ftp://10.0.0.1:1")[1] == "invalid"
    assert core.host_class("http://10.0.0.1:1/v1")[1] == "invalid"


def test_unknown_served_id_is_never_judged_but_a_known_one_is():
    raw = core.implicit_raw({})
    assert raw["deployments"]["local@rig"]["verify_upstream"] is False
    cfg = core.validate(raw, {})              # the file --print-default-config writes
    assert not cfg.deployments["local@rig"].verify_upstream
    assert any("verify_upstream = false" in w for w in cfg.warnings), "a disabled check must be visible"
    named = core.implicit_raw({"INFERENCE_MODEL": "qwen38-27b-uncensored-mtp-q5"})
    assert "verify_upstream" not in named["deployments"]["local@rig"]
    assert core.validate(named, {}).deployments["local@rig"].verify_upstream
    assert not core.implicit_config({}).warnings


def test_a_stale_models_ok_does_not_clear_a_newer_auth_failure():
    """A /v1/models check SENT before a request saw a 401 must not re-admit
    the node when its 200 lands afterwards (it did: a boot-time check cleared
    a fresh AUTH_FAILED). A check sent after the failure still recovers."""
    hs = _hs()
    hs.on_probe("ready", 1.0)
    hs.on_probe("ready", 2.0)
    hs.request_state("auth", 5.0, "HTTP 401 on a request")
    assert hs.h.state == core.AUTH_FAILED
    hs.on_models("ok", 6.0, started=4.0)          # in flight before the 401
    assert hs.h.state == core.AUTH_FAILED
    hs.on_models("ok", 7.0, started=5.5)          # sent after it: real recovery
    assert hs.h.state == core.READY


# ───────────────────────── review 2026-11 (beast-hydra sysfix) ─────────────────────────


def test_a_half_open_trial_can_end_before_its_unit_is_released():
    # Review 2026-11 F3/F7: a committed stream holds its in-flight unit to the
    # end, but the trial slot only until the commit point — otherwise one long
    # generation 503s every other caller for its whole length.
    cfg = cfg_of()
    st = ready_state(cfg)
    hs = st.health["nvfp4@sparks"]
    for _ in range(5):
        hs.record_failure(0)
    now = 31.0
    adm = st.admit("nvfp4@sparks", "sparks", now)
    assert adm.trial and hs.admit_reason(now) == "breaker HALF_OPEN (trial in flight)"
    adm.end_trial()
    assert hs.h.trial_inflight == 0 and hs.admit_reason(now) is None
    assert st.inflight("nvfp4@sparks") == 1, "the unit is still held"
    adm.end_trial()                                          # idempotent
    adm.release()
    assert hs.h.trial_inflight == 0 and st.inflight("nvfp4@sparks") == 0
    assert hs.breaker_state(now) == core.HALF_OPEN, "only a recorded success closes it"


def test_an_inline_image_is_not_counted_as_prompt_text():
    # Review 2026-11 F8: a 1 MB JPEG as a data: URI is ~1.33 M base64 chars —
    # ~445 K "tokens" — which excluded every 262 K deployment on ctx.
    cfg = cfg_of()
    uri = "data:image/jpeg;base64," + "A" * 1_400_000
    body = {"model": "beast", "messages": [{"role": "user", "content": [
        {"type": "text", "text": "what is this?"},
        {"type": "image_url", "image_url": {"url": uri}}]}]}
    f = feats(cfg, body)
    assert f.has_images
    assert 0 < f.est_prompt_tokens < 10_000, f.est_prompt_tokens
    two = {"model": "beast", "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": uri}}, {"type": "input_image", "image_url": uri}]}]}
    assert feats(cfg, two).est_prompt_tokens >= 2 * core.IMAGE_TOKEN_ESTIMATE
    # the caller's body is untouched (it is forwarded as is)
    assert body["messages"][0]["content"][1]["image_url"]["url"] == uri


def test_the_requested_model_is_bounded_and_encodable():
    # Review 2026-11 F4: the caller's `model` lands in Trace.requested, a note,
    # the decision ring and the audit row — unbounded, it pinned GBs of RAM.
    cfg = cfg_of()
    f = feats(cfg, {"model": "x" * 1_000_000, "messages": [{"role": "user", "content": "hi"}]})
    assert len(f.model) <= core.MAX_ID_CHARS + 16
    f = feats(cfg, {"model": "beast", "messages": []}, headers={"x-hydra-pin": "p" * 100_000})
    assert len(f.pin) <= core.MAX_ID_CHARS + 16
    f = feats(cfg, {"model": "be\ud800ast", "messages": []})
    f.model.encode("utf-8")                                   # no lone surrogate survives
    assert feats(cfg).model == "beast"


@pytest.mark.parametrize("mt", [float("inf"), float("-inf"), float("nan"), "Infinity", [1]])
def test_a_non_finite_max_tokens_falls_back_to_the_default(mt):
    # Review 2026-11 F5: int(inf) raised OverflowError — a bare 500, no audit.
    cfg = cfg_of()
    f = feats(cfg, {"model": "beast", "max_tokens": mt, "messages": [{"role": "user", "content": "hi"}]})
    assert f.max_tokens == cfg.settings.default_max_tokens


def test_a_lone_surrogate_in_the_prompt_still_yields_a_session_key():
    cfg = cfg_of()
    f = feats(cfg, {"model": "beast", "messages": [{"role": "user", "content": "x\ud800y"}]})
    assert f.session_key and len(f.session_key) == 16


def test_release_hooks_run_once():
    cfg = cfg_of()
    st = ready_state(cfg)
    seen = []
    adm = st.admit("nvfp4@sparks", "sparks", 0.0)
    adm.on_release.append(lambda: seen.append(1))
    adm.release()
    adm.release()
    assert seen == [1]
