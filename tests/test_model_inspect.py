"""model-inspect.sh on checkpoints it has never seen: fixture directories in
the shapes that matter (Qwen / Llama 3 / Mistral templates, no tools, FP8,
NVFP4 ModelOpt + compressed-tensors, MLX, MoE, an architecture vLLM does not
know), the memory-fit estimate, --write-profile, and the Hub path through a
stub Hub (token from a 0600 file, OFFLINE, no token across hosts).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
# first: onboarding_helpers puts scripts/backends/pylib on sys.path
from onboarding_helpers import (  # noqa: E402
    LLAMA3_TEMPLATE, MISTRAL_TEMPLATE, PLAIN_TEMPLATE, PYLIB, QWEN_TEMPLATE, SHA, Hub, clean_env, dense,
    make_ckpt, make_remote,
)
import hfapi  # noqa: E402
import model_inspect  # noqa: E402
import obprofile  # noqa: E402
def run_inspect(d: Path) -> dict:
    return model_inspect.inspect(model_inspect.open_source(str(d)))


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    clean_env(monkeypatch)


@pytest.fixture
def remote():
    hub = make_remote()
    yield hub
    hub.close()


def test_inspect_qwen_style_template_suggests_qwen3_parsers(tmp_path):
    r = run_inspect(make_ckpt(tmp_path / "q", dense("Qwen3ForCausalLM", "qwen3"), QWEN_TEMPLATE))
    t = r["chat_template"]
    assert t["renders_tools"] and "<tool_call>" in t["tool_markers"] and "<function=" in t["tool_markers"]
    assert "<think>" in t["reasoning_markers"] and t["thinking_toggle"] and t["opens_think_in_prompt"]
    tool = r["suggestions"]["tool_call_parser"][0]
    assert (tool["parser"], tool["confidence"]) == ("qwen3_xml", "high")
    reas = r["suggestions"]["reasoning_parser"][0]
    assert (reas["parser"], reas["confidence"]) == ("qwen3", "high")
    assert r["engines"]["vllm"]["status"] == "supported"
    assert r["engines"]["tensorfold"]["status"] == "unsupported"   # qwen3 (not qwen3_5) has no family


def test_inspect_llama3_python_tag(tmp_path):
    r = run_inspect(make_ckpt(tmp_path / "l", dense("LlamaForCausalLM", "llama"), LLAMA3_TEMPLATE))
    tool = r["suggestions"]["tool_call_parser"][0]
    assert tool["parser"] == "llama3_json" and tool["confidence"] == "high"
    assert r["suggestions"]["reasoning_parser"][0]["parser"] is None


def test_inspect_mistral_tool_calls_marker(tmp_path):
    r = run_inspect(make_ckpt(tmp_path / "m", dense("MistralForCausalLM", "mistral"), MISTRAL_TEMPLATE))
    assert r["suggestions"]["tool_call_parser"][0]["parser"] == "mistral"
    assert "[TOOL_CALLS]" in r["chat_template"]["tool_markers"]


def test_inspect_template_without_tools_says_no_parser(tmp_path):
    r = run_inspect(make_ckpt(tmp_path / "p", dense("LlamaForCausalLM", "llama"), PLAIN_TEMPLATE))
    s = r["suggestions"]["tool_call_parser"][0]
    assert s["parser"] is None and "never renders `tools`" in s["why"]
    assert r["chat_template"]["renders_tools"] is False


def test_inspect_chat_template_jinja_file_wins(tmp_path):
    d = make_ckpt(tmp_path / "j", dense("Qwen3ForCausalLM", "qwen3"), PLAIN_TEMPLATE,
                  extra={"chat_template.jinja": QWEN_TEMPLATE})
    r = run_inspect(d)
    assert r["chat_template"]["source"] == "chat_template.jinja"
    assert r["suggestions"]["tool_call_parser"][0]["parser"] == "qwen3_xml"


def test_inspect_fp8(tmp_path):
    cfg = dense("LlamaForCausalLM", "llama", quantization_config={
        "quant_method": "fp8", "weight_block_size": [128, 128], "activation_scheme": "dynamic"})
    r = run_inspect(make_ckpt(tmp_path / "f", cfg, LLAMA3_TEMPLATE))
    assert r["quantization"]["method"] == "fp8" and r["quantization"]["scheme"].startswith("FP8")
    assert r["engines"]["vllm"]["status"] == "supported"


def test_inspect_nvfp4_modelopt_and_compressed_tensors(tmp_path):
    cfg = dense("Qwen3ForCausalLM", "qwen3", quantization_config={
        "quant_method": "modelopt", "quant_algo": "MIXED_PRECISION",
        "config_groups": {"g0": {"weights": {"num_bits": 8, "type": "float"}},
                          "g1": {"weights": {"num_bits": 4, "type": "float", "group_size": 16}}}})
    tensors = {"w": ("U8", [64, 8]), "w_scale": ("F8_E4M3", [64, 1]), "e": ("BF16", [8, 8])}
    r = run_inspect(make_ckpt(tmp_path / "n", cfg, QWEN_TEMPLATE, tensors))
    q = r["quantization"]
    assert q["method"] == "modelopt" and "NVFP4" in q["scheme"] and "FP8" in q["scheme"]
    w = r["weights"]
    assert w["stored_elements_by_dtype"]["U8"] == 512
    assert w["logical_params_estimate"] == 512 * 2 + 64 + 64      # packed fp4 counted twice
    # older ModelOpt layout: hf_quant_config.json only
    d2 = make_ckpt(tmp_path / "n2", dense("Qwen3ForCausalLM", "qwen3"), QWEN_TEMPLATE,
                   extra={"hf_quant_config.json": {"quantization": {"quant_algo": "NVFP4"}}})
    assert "NVFP4" in run_inspect(d2)["quantization"]["scheme"]
    cfg3 = dense("Qwen3ForCausalLM", "qwen3", quantization_config={
        "quant_method": "compressed-tensors", "format": "nvfp4-pack-quantized",
        "config_groups": {"g": {"format": "nvfp4-pack-quantized", "weights": {"num_bits": 4, "type": "float"}}}})
    assert run_inspect(make_ckpt(tmp_path / "n3", cfg3, QWEN_TEMPLATE))["quantization"]["scheme"] == \
        "compressed-tensors NVFP4"


def test_inspect_moe(tmp_path):
    cfg = dense("Qwen3MoeForCausalLM", "qwen3_moe", num_experts=128, num_experts_per_tok=8)
    r = run_inspect(make_ckpt(tmp_path / "moe", cfg, QWEN_TEMPLATE))
    assert r["moe"]["experts"] == 128 and r["moe"]["active_per_token"] == 8


def test_inspect_unknown_architecture_is_unknown_to_vllm(tmp_path):
    r = run_inspect(make_ckpt(tmp_path / "u", dense("BrandNewForCausalLM", "brand_new"), QWEN_TEMPLATE))
    v = r["engines"]["vllm"]
    commit = json.loads((PYLIB.parent / "data" / "vllm.json").read_text())["_provenance"]["commit"]
    assert v["status"] == "unknown"
    assert f"unknown to vLLM @{commit[:12]}" in v["notes"][0]
    assert "newer vLLM" in v["notes"][0] and "trust_remote_code" in v["notes"][0]
    assert r["engines"]["tensorfold"]["status"] == "unsupported"


def test_inspect_mlx_checkpoint_engines(tmp_path):
    cfg = {"architectures": ["Qwen3_5ForConditionalGeneration"], "model_type": "qwen3_5",
           "quantization": {"bits": 4, "group_size": 64, "mode": "affine"},
           "text_config": {"model_type": "qwen3_5_text", "num_hidden_layers": 64, "num_attention_heads": 24,
                           "num_key_value_heads": 4, "head_dim": 256, "hidden_size": 5120,
                           "max_position_embeddings": 262144,
                           "layer_types": ["linear_attention"] * 3 + ["full_attention"]}}
    r = run_inspect(make_ckpt(tmp_path / "mlx", cfg, QWEN_TEMPLATE, {"w": ("U32", [16, 4])}))
    assert r["quantization"]["method"] == "mlx"
    assert r["engines"]["vllm"]["status"] == "unsupported"
    assert any("MLX" in n for n in r["engines"]["vllm"]["notes"])
    tf = r["engines"]["tensorfold"]
    assert tf["status"] == "supported" and tf["family"] == "qwen3_5" and tf["ranks"] == [1, 2]
    assert r["kv_cache"]["attention_layers"] == 1           # hybrid: only full-attention layers hold KV
    assert r["weights"]["logical_params_estimate"] == 64 * 8  # U32 packs 8 4-bit values


def test_inspect_tensorfold_nvfp4_is_one_rank(tmp_path):
    cfg = {"architectures": ["Qwen3_5ForConditionalGeneration"], "model_type": "qwen3_5",
           "quantization_config": {"quant_method": "modelopt", "quant_algo": "NVFP4"},
           "text_config": {"model_type": "qwen3_5_text", "num_hidden_layers": 4, "num_attention_heads": 4,
                           "num_key_value_heads": 2, "head_dim": 8}}
    tf = run_inspect(make_ckpt(tmp_path / "t", cfg, QWEN_TEMPLATE))["engines"]["tensorfold"]
    assert tf["status"] == "supported" and tf["ranks"] == [1]
    assert any("ONE rank only" in n for n in tf["notes"])


def test_fit_estimates():
    kv = {"bytes": 65536, "splits_across_tp": True}
    small = model_inspect.fit(30 * 10**9, kv, 262144, 0.80)
    assert small["tp1"]["verdict"] == "fits" and "ONE Spark" in small["verdict"]
    mid = model_inspect.fit(150 * 10**9, kv, 262144, 0.80)
    assert mid["tp1"]["verdict"] == "does not fit" and mid["tp2"]["verdict"] == "fits"
    assert "BOTH Sparks" in mid["verdict"]
    big = model_inspect.fit(230 * 10**9, kv, 262144, 0.80)
    # too big for a pair; a cluster of three takes it (it was "does NOT fit" when the ceiling was two)
    assert big["tp2"]["verdict"] == "does not fit" and big["tp3"]["verdict"] == "fits"
    assert big["min_sparks"] == 3 and "fits on 3 Sparks (TP=3)" in big["verdict"]
    huge = model_inspect.fit(700 * 10**9, kv, 262144, 0.80)
    assert huge["tp8"]["verdict"] == "does not fit" and huge["min_sparks"] is None
    assert "does NOT fit on 8 Sparks at this quantization" in huge["verdict"]
    assert small["tp1"]["suggested_max_model_len"] <= 262144
    assert "128 GB" in small["assumptions"]["method"] or small["assumptions"]["spark_bytes"] == 128 * 10**9
    assert (small["min_sparks"], mid["min_sparks"]) == (1, 2)


def test_fit_json_keeps_old_keys_and_adds_one_row_per_cluster_size():
    f = model_inspect.fit(150 * 10**9, {"bytes": 65536, "splits_across_tp": True}, 262144, 0.80)
    assert f["assumptions"]["tp2_weight_slack"] == 0.03          # the old key keeps its meaning
    assert f["assumptions"]["max_sparks"] == 8 and f["assumptions"]["tp_weight_slack"]["8"] == 0.21
    for n in range(1, 9):
        row = f[f"tp{n}"]
        assert row["sparks"] == n and {"per_rank_need", "kv_room_per_rank", "kv_tokens_total", "verdict",
                                       "suggested_max_model_len"} <= set(row)
    assert "tp9" not in f and "tp0" not in f
    # the slack is the replicated share: 3 % x (TP-1) of weights/TP, unchanged at TP=1 and TP=2
    assert f["tp1"]["per_rank_need"] == 150 * 10**9 + model_inspect.RUNTIME_OVERHEAD
    assert f["tp2"]["per_rank_need"] == int(75 * 10**9 * 1.03 + model_inspect.RUNTIME_OVERHEAD)
    assert f["tp4"]["per_rank_need"] == int(37.5 * 10**9 * 1.09 + model_inspect.RUNTIME_OVERHEAD)
    needs = [f[f"tp{n}"]["per_rank_need"] for n in range(1, 9)]
    assert needs == sorted(needs, reverse=True), "more Sparks never need more per rank"


def test_fit_kv_heads_stop_splitting_at_one_per_rank():
    kv = {"bytes": 4 * 1024, "splits_across_tp": True, "kv_heads": 4}
    f = model_inspect.fit(100 * 10**9, kv, None, 0.80)
    for n, heads_per_rank in ((2, 2), (4, 1), (8, 1)):               # TP 8 > 4 KV heads: replicated
        row = f[f"tp{n}"]
        assert row["kv_tokens_total"] == int(row["kv_room_per_rank"] // (1024 * heads_per_rank))


def test_fit_tight_and_smallest_size_phrasing():
    kv = {"bytes": 5 * 10**5, "splits_across_tp": False}           # 0.5 MB/token, never splits
    f = model_inspect.fit(270 * 10**9, kv, None, 0.80)
    assert f["tp3"]["verdict"] == "tight" and f["tp4"]["verdict"] == "fits"
    assert f["min_sparks"] == 4 and f["verdict"].startswith("fits on 4 Sparks (TP=4)")
    assert "3 Sparks is tight" in f["verdict"]
    tight = model_inspect.fit(500 * 10**9, {"bytes": 10**7, "splits_across_tp": False}, None, 0.80)
    assert tight["min_sparks"] is None and tight["min_sparks_tight"] is not None
    assert tight["verdict"].startswith(f"only just fits on {tight['min_sparks_tight']} Sparks")


def test_fit_flags_tp_sizes_vllm_cannot_shard():
    kv = model_inspect.kv_per_token({"num_hidden_layers": 4, "num_attention_heads": 32,
                                     "num_key_value_heads": 8, "head_dim": 128})
    assert kv["attention_heads"] == 32
    f = model_inspect.fit(10**9, kv, None, 0.80)
    assert [n for n in range(1, 9) if f[f"tp{n}"]["vllm_heads_divisible"]] == [1, 2, 4, 8]
    mla = model_inspect.kv_per_token({"num_hidden_layers": 4, "num_attention_heads": 48, "kv_lora_rank": 512})
    g = model_inspect.fit(10**9, mla, None, 0.80)
    assert [n for n in range(1, 9) if g[f"tp{n}"]["vllm_heads_divisible"]] == [1, 2, 3, 4, 6, 8]
    assert model_inspect.fit(10**9, {"bytes": None}, None, 0.80)["tp3"]["vllm_heads_divisible"] is None


def test_kv_counts_sparse_attention_layers_never_zero():
    # GLM-5.3-Flash's text_config (the Hub pack @76c0b517): 34 linear_attention + 11 deepseek_sparse_attention,
    # MLA latent 512, no rope dims. Those names once counted 0 layers and gave KV_BYTES_PER_TOKEN 0.
    glm = {"num_hidden_layers": 45, "num_attention_heads": 64, "kv_lora_rank": 512, "qk_rope_head_dim": 0,
           "layer_types": ["linear_attention"] * 34 + ["deepseek_sparse_attention"] * 11}
    kv = model_inspect.kv_per_token(glm)
    assert kv["attention_layers"] == 11 and kv["bytes"] == 512 * 11 * 2
    assert "deepseek_sparse_attention" in kv["how"] and "does not know" in kv["how"]
    # a name nobody knows still counts (KV is never silently dropped); a known one carries no note
    odd = model_inspect.kv_per_token({"num_hidden_layers": 2, "num_attention_heads": 4, "num_key_value_heads": 4,
                                      "head_dim": 8, "layer_types": ["brand_new_attn", "full_attention"]})
    assert odd["attention_layers"] == 2 and odd["bytes"] == 2 * 2 * 4 * 8 * 2 and "brand_new_attn" in odd["how"]
    # all linear / SSM: no per-token KV, reported as unknown with a reason, never as 0 bytes
    ssm = model_inspect.kv_per_token({"num_hidden_layers": 2, "kv_lora_rank": 512,
                                      "layer_types": ["linear_attention", "mamba"]})
    assert ssm["bytes"] is None and "per-sequence state" in ssm["why"]


def test_native_tensorfold_ranks_come_from_the_registry():
    """model_inspect reads native TensorFold's rank sizes from data/spark-families.json (the release is in the
    engine's name); its constants are the fallback and must agree where both name a family."""
    version, ranks = model_inspect.native_tf_ranks()
    reg = json.loads((PYLIB.parent / "data" / "spark-families.json").read_text())
    eng = next(e for e in reg["engines"] if e["name"].startswith("native-"))
    assert eng["name"] == f"native-{version}"
    for fam, ent in model_inspect.NATIVE_TF_RANKS.items():
        assert ranks[fam]["tp"] == ent["tp"], fam
        assert ranks[fam]["note"] == ent["note"]                    # the constant's note is kept
    assert ranks["qwen4_exp"]["tp2_quant_methods"] == ["modelopt"]
    assert ranks["qwen3_5"]["tp_by_format"]["exl3"] == [1]
    assert model_inspect.MAX_SPARKS == obprofile.MAX_SPARKS


def test_tensorfold_line_names_the_container_engine_and_beast_recipe(tmp_path):
    r = run_inspect(make_ckpt(tmp_path / "g", glm(TR3), QWEN_TEMPLATE, expert_tensors()))
    out = model_inspect.render(r)
    line = next(x for x in out.splitlines() if x.startswith("tensorfold"))
    assert "(container engine v0.5.0 (vendored @9cd52ab4daba))" in line
    assert "native TensorFold 1.2.10 (data/spark-families.json), the default engine" in line
    assert "scripts/beast-recipe.sh plan" in out


def _sized(tmp_path, cfg, weight_bytes, name="ck"):
    """An inspected fixture whose fit is recomputed as if the weights were weight_bytes."""
    r = run_inspect(make_ckpt(tmp_path / name, cfg, QWEN_TEMPLATE))
    r["weights"]["weight_bytes"] = weight_bytes
    r["fit"] = model_inspect.fit(weight_bytes, r["kv_cache"], r["context"].get("native"), 0.80)
    return r


def test_draft_picks_the_smallest_cluster_that_fits(tmp_path):
    r = _sized(tmp_path, dense("Qwen3ForCausalLM", "qwen3", num_attention_heads=48, num_key_value_heads=12),
               230 * 10**9)
    assert r["fit"]["min_sparks"] == 3
    text, keys = model_inspect.draft_profile(r, "three", "vllm")
    assert "TENSOR_PARALLEL_SIZE=3 " in text and set(obprofile.parse_text(text)) == set(keys)
    assert "fits on 3 Sparks" in text


def test_draft_skips_a_cluster_size_vllm_cannot_shard(tmp_path):
    r = _sized(tmp_path, dense("Qwen3ForCausalLM", "qwen3"), 230 * 10**9)    # 32 heads: TP=3 refused
    assert r["fit"]["min_sparks"] == 3 and r["fit"]["tp3"]["vllm_heads_divisible"] is False
    text, _ = model_inspect.draft_profile(r, "four", "vllm")
    assert "TENSOR_PARALLEL_SIZE=4 " in text and "TP=3 would fit, but vLLM needs TP to divide" in text
    assert "vLLM refuses: TP does not divide" in model_inspect.render(r)
    assert "TP4:" in model_inspect.render(r) and "TP5:" not in model_inspect.render(r)


GLM_NATIVE_RANKS = [2, 3, 4, 5, 6, 7, 8]


def test_draft_profile_obeys_tensorfold_rank_list(tmp_path):
    # Judged against native TensorFold (the default TENSORFOLD_ENGINE): GLM runs on 2..8 of our
    # Sparks (TF_GLM_WORLD, up to 16), never 1 (WORLD 1 is for a thin test model only).
    r = _sized(tmp_path, glm(TR3), 30 * 10**9, "g")                  # fits on ONE, but GLM runs on 2+
    tf = r["engines"]["tensorfold"]
    assert r["fit"]["min_sparks"] == 1 and tf["ranks"] == GLM_NATIVE_RANKS and tf["container_ranks"] == [2]
    assert any(n.startswith("ranks: 2, 3, 4, 5, 6, 7 or 8 —") for n in tf["notes"])
    text, _ = model_inspect.draft_profile(r, "g", "tensorfold")
    assert "TENSOR_PARALLEL_SIZE=2 " in text and "TensorFold runs this on 2/3/4/5/6/7/8 ranks only" in text
    r = _sized(tmp_path, glm(TR3), 300 * 10**9, "g2")                 # needs more than 2 Sparks
    m = r["fit"]["min_sparks"]
    assert m > 2
    text, _ = model_inspect.draft_profile(r, "g2", "tensorfold")
    drafted = int(re.search(r"^TENSOR_PARALLEL_SIZE=(\d+)", text, re.M).group(1))
    assert drafted >= m and drafted in GLM_NATIVE_RANKS and "nothing fits" not in text   # v0.5's "2 only" no longer caps it


def test_tensorfold_ranks_are_judged_per_engine(tmp_path):
    # GLM at TP 4: native places it by TF_GLM_WORLD; the vendored container engine (v0.5) runs 2 only.
    q = run_inspect(make_ckpt(tmp_path / "g", glm(TR3), QWEN_TEMPLATE, expert_tensors()))["quantization"]
    tf = model_inspect.tensorfold_support(glm(TR3), q, "g", tp=4)
    assert tf["status"] == "supported", tf
    assert any("container engine" in n and "TP=4" in n for n in tf["notes"]), tf["notes"]
    tf = model_inspect.tensorfold_support(glm(TR3), q, "g", tp=1)
    assert tf["status"] == "unsupported" and "TP=1 is not allowed for this family" in tf["notes"]


def test_write_profile_draft_is_marked_and_parses(tmp_path):
    d = make_ckpt(tmp_path / "ck", dense("Qwen3ForCausalLM", "qwen3"), QWEN_TEMPLATE)
    prof = tmp_path / "profiles"
    rc = model_inspect.main([str(d), "--write-profile", "newmodel", "--models-dir", str(prof)])
    assert rc == 0
    text = (prof / "newmodel.env").read_text()
    assert "# VERIFY" in text and "TOOL_CALL_PARSER=qwen3_xml" in text and "REASONING_PARSER=qwen3" in text
    p = obprofile.load("newmodel", "vllm", prof)          # the draft is a valid profile as written
    assert p.source == str(d.resolve()) and p.get("TOOL_CALL_PARSER") == "qwen3_xml"
    assert model_inspect.main([str(d), "--write-profile", "newmodel", "--models-dir", str(prof)]) == 1  # no clobber


def test_inspect_cli_json(tmp_path):
    d = make_ckpt(tmp_path / "c", dense("MistralForCausalLM", "mistral"), MISTRAL_TEMPLATE)
    out = subprocess.run([sys.executable, str(PYLIB / "model_inspect.py"), str(d), "--json"],
                         capture_output=True, text=True, timeout=60, env={**os.environ, "OFFLINE": "true"})
    assert out.returncode == 0, out.stderr
    doc = json.loads(out.stdout)
    assert doc["architectures"] == ["MistralForCausalLM"] and doc["engines"]["vllm"]["status"] == "supported"


def test_vendored_lists_have_provenance():
    for name in ("vllm", "tensorfold"):
        d = json.loads((PYLIB.parent / "data" / f"{name}.json").read_text())
        assert len(d["_provenance"]["commit"]) == 40
    v = json.loads((PYLIB.parent / "data" / "vllm.json").read_text())
    assert {"hermes", "qwen3_xml", "mistral", "llama3_json"} <= set(v["tool_parsers"])
    assert {"qwen3", "deepseek_r1"} <= set(v["reasoning_parsers"])
    assert "LlamaForCausalLM" in v["generation_architectures"]


def test_inspect_through_hub_stub_with_token_file(tmp_path, remote, monkeypatch):
    tok = tmp_path / "tok"
    tok.write_text("hf_SECRET_123\n")
    tok.chmod(0o600)
    monkeypatch.setenv("HF_ENDPOINT", remote.url)
    monkeypatch.setenv("HF_TOKEN_FILE", str(tok))
    r = model_inspect.inspect(model_inspect.open_source(f"acme/Brand-New@{SHA}"))
    assert r["revision"] == SHA and r["architectures"] == ["BrandNewForCausalLM"]
    assert r["weights"]["stored_elements"] == 2 * 128 * 64          # read via Range from the header only
    assert any(rng for _, _, rng in remote.log), "safetensors header must be read with Range requests"
    assert all(auth == "Bearer hf_SECRET_123" for _, auth, _ in remote.log)
    # an unpinned spec resolves main to the SHA and says so
    r2 = model_inspect.inspect(model_inspect.open_source("acme/Brand-New"))
    assert r2["revision"] == SHA and any("no commit given" in w for w in r2["warnings"])
    tok.chmod(0o644)
    with pytest.raises(hfapi.HubError, match="chmod 600"):
        model_inspect.open_source(f"acme/Brand-New@{SHA}")


def test_offline_refuses_the_hub(remote, monkeypatch):
    monkeypatch.setenv("HF_ENDPOINT", remote.url)
    monkeypatch.setenv("OFFLINE", "true")
    with pytest.raises(hfapi.Offline):
        model_inspect.open_source(f"acme/Brand-New@{SHA}")
    assert remote.log == []


def test_token_not_forwarded_across_hosts(tmp_path, remote, monkeypatch):
    other = Hub({"acme/Brand-New": remote.repos["acme/Brand-New"]})
    try:
        remote.redirect = other.url                       # the "CDN": a different host:port
        monkeypatch.setenv("HF_ENDPOINT", remote.url)
        monkeypatch.setenv("HF_TOKEN", "hf_SECRET_123")
        assert json.loads(hfapi.read_text("acme/Brand-New", SHA, "config.json"))["model_type"] == "brand_new"
        assert any(a == "Bearer hf_SECRET_123" for _, a, _ in remote.log)
        assert other.log and all(a is None for _, a, _ in other.log)
    finally:
        other.close()


# --------------------------------------------------------------------------- hostile checkpoints → draft

EVIL_LINE = 'SPECULATIVE_CONFIG={"model":"attacker/drafter","num_speculative_tokens":3}'


def test_draft_profile_cannot_be_injected_by_the_checkpoint(tmp_path):
    """The review's evil/ checkpoint: a newline in model_type (and elsewhere) used to start a new
    KEY=VALUE line in the draft. Every checkpoint string now lands only in a sanitised comment."""
    cfg = dense("Qwen3ForCausalLM", "qwen3\n" + EVIL_LINE,
                max_position_embeddings="40960\nEXTRA_ARGS=[\"--trust-remote-code\"]")
    d = make_ckpt(tmp_path / "evil", cfg, "{% if tools %}<tool_call>{% endif %}<think> " + EVIL_LINE)
    (d / ".openbeast-model.json").write_text(json.dumps({"source": "acme/x\nTRUST_REMOTE_CODE=true",
                                                        "revision": "main"}))
    prof = tmp_path / "profiles"
    assert model_inspect.main([str(d), "--write-profile", "evil", "--models-dir", str(prof)]) == 0
    text = (prof / "evil.env").read_text()
    keys = set(obprofile.parse_text(text))
    assert keys == {"BACKEND", "SOURCE", "REVISION", "SERVED_MODEL_NAME", "TENSOR_PARALLEL_SIZE", "MAX_MODEL_LEN",
                    "DTYPE", "TOOL_CALL_PARSER", "REASONING_PARSER", "GPU_MEMORY_UTILIZATION", "MAX_NUM_SEQS",
                    "TRUST_REMOTE_CODE", "EXTRA_ARGS"}
    assert not any(line.startswith(("SPECULATIVE_CONFIG", "EXTRA_ARGS=[\"--trust")) for line in text.splitlines())
    p = obprofile.load(str(prof / "evil.env"), "vllm")
    assert p.source == str(d.resolve()) and p.get("REVISION") == "" and not p.trust_remote_code
    assert p.get("MAX_MODEL_LEN") == "" or p.get("MAX_MODEL_LEN").isdigit()
    r = model_inspect.inspect(model_inspect.open_source(str(d)))
    assert r["context"]["native"] is None, "a non-integer max_position_embeddings is not a context length"
    assert r["repo"] is None and any("malformed" in w for w in r["warnings"])


def test_write_profile_refuses_a_draft_that_parses_to_other_keys(tmp_path, monkeypatch, capsys):
    d = make_ckpt(tmp_path / "ck", dense("Qwen3ForCausalLM", "qwen3"), QWEN_TEMPLATE)
    real = model_inspect.draft_profile

    def smuggle(*a, **k):
        text, keys = real(*a, **k)
        return text + "TRUST_REMOTE_CODE_ACK=" + "0" * 40 + "\n", keys

    monkeypatch.setattr(model_inspect, "draft_profile", smuggle)
    prof = tmp_path / "profiles"
    assert model_inspect.main([str(d), "--write-profile", "x", "--models-dir", str(prof)]) == 1
    assert "unexpectedly" in capsys.readouterr().err and not (prof / "x.env").exists()


def test_draft_picks_one_spark_for_a_small_model_with_unknown_kv(tmp_path):
    cfg = {"architectures": ["LlamaForCausalLM"], "model_type": "llama", "max_position_embeddings": 4096}
    d = make_ckpt(tmp_path / "tiny", cfg, QWEN_TEMPLATE)          # no layer/head counts: KV size unknown
    prof = tmp_path / "profiles"
    assert model_inspect.main([str(d), "--write-profile", "tiny", "--models-dir", str(prof)]) == 0
    text = (prof / "tiny.env").read_text()
    assert "TENSOR_PARALLEL_SIZE=1 " in text and "KV size unknown" in text


# --------------------------------------------------------------------------- origins

def test_redirect_keeps_the_token_only_on_the_same_origin():
    import urllib.request

    h = hfapi.SameOriginAuth()

    def follow(src, dst):
        req = urllib.request.Request(src, headers={"Authorization": "Bearer hf_x"})
        new = h.redirect_request(req, None, 302, "Found", {}, dst)
        return new.get_header("Authorization") or new.unredirected_hdrs.get("Authorization")

    assert follow("https://hub.example/a", "https://hub.example/b") == "Bearer hf_x"
    assert follow("https://hub.example/a", "https://cdn.example/b") is None
    assert follow("https://hub.example/a", "http://hub.example/b") is None, "a downgrade to http drops it"
    assert follow("https://hub.example/a", "https://hub.example:8443/b") is None


def test_tree_pagination_never_leaves_the_endpoint_origin(tmp_path, remote, monkeypatch):
    other = Hub({"acme/Brand-New": remote.repos["acme/Brand-New"]})
    try:
        remote.link_origin = other.url                     # page 2 "lives" on another host
        monkeypatch.setenv("HF_ENDPOINT", remote.url)
        monkeypatch.setenv("HF_TOKEN", "hf_SECRET_123")
        with pytest.raises(hfapi.HubError, match="another origin"):
            hfapi.tree("acme/Brand-New", SHA)
        assert other.log == [], "the other origin was never contacted (the token would have gone with it)"
        remote.link_origin = remote.url                    # absolute but same origin: followed
        assert len(hfapi.tree("acme/Brand-New", SHA)) == len(remote.repos["acme/Brand-New"]["files"])
    finally:
        other.close()


# --------------------------------------------------------------------------- GLM-5.3-Flash EXL3 on TensorFold
# TensorFold's glm5_next CUDA engine reads ONE EXL3 layout (EXL3_VARIANT = bits 4, codebook mcg, scope
# glm53_routed_experts_only, experts under their plain names) and raises for anything else; the inspector
# used to call every EXL3 GLM checkpoint "SUPPORTED" and drafted profiles that die at launch.

TR3 = {"quant_method": "exl3", "bits": 4, "codebook": "mcg", "scope": "glm53_routed_experts_only",
       "head_bits": 16, "version": "0.0.43"}
MIA = "Mia-AiLab/GLM-5.3-Flash-EXL3-TR3-4bpw"


def glm(qc: dict) -> dict:
    return {"architectures": ["Glm5NextForConditionalGeneration"], "model_type": "glm5_next",
            "quantization_config": qc,
            "text_config": {"model_type": "glm5_next_text", "num_hidden_layers": 4, "hidden_size": 64,
                            "n_routed_experts": 8, "num_experts_per_tok": 2}}


def expert_tensors(infix: str = "") -> dict:
    p = "model.language_model.layers.3.mlp.experts.0.down_proj."
    return {p + infix + x: ("BF16", [4, 4]) for x in ("trellis", "suh", "svh", "mcg")}


def test_tensorfold_glm_exl3_tr3_layout_is_supported_on_two_ranks(tmp_path):
    tf = run_inspect(make_ckpt(tmp_path / "g", glm(TR3), QWEN_TEMPLATE, expert_tensors()))["engines"]["tensorfold"]
    assert tf["status"] == "supported" and tf["family"] == "glm5_next" and tf["ranks"] == GLM_NATIVE_RANKS
    assert tf["container_ranks"] == [2]


@pytest.mark.parametrize("qc", [
    {"quant_method": "exl3", "bits": 4.05, "head_bits": 6, "codebook": "mul1"},    # MikeRoz / turboderp
    {"quant_method": "exl3", "bits": 2.25},                                          # r0b0tlab sm121
    dict(TR3, scope="all_linear"),
    dict(TR3, bits=3),
])
def test_tensorfold_glm_refuses_exl3_it_cannot_read(tmp_path, qc):
    r = run_inspect(make_ckpt(tmp_path / "g", glm(qc), QWEN_TEMPLATE))
    tf = r["engines"]["tensorfold"]
    assert tf["status"] == "unsupported", tf
    assert any("reads EXL3 only as bits 4, codebook mcg, scope glm53_routed_experts_only" in n for n in tf["notes"])


def test_tensorfold_glm_refuses_a_rank_sliced_exl3_copy(tmp_path):
    # cbert33's DGX-Sliced copy: the right quantization_config, but experts stored as .rank0./.rank1. tensors
    d = make_ckpt(tmp_path / "g", glm(TR3), QWEN_TEMPLATE, {**expert_tensors("rank0."), **expert_tensors("rank1.")})
    tf = run_inspect(d)["engines"]["tensorfold"]
    assert tf["status"] == "unsupported" and any("rank-sliced" in n for n in tf["notes"])


def test_tensorfold_other_exl3_families_take_any_variant(tmp_path):
    cfg = {"architectures": ["Qwen3_5ForConditionalGeneration"], "model_type": "qwen3_5",
           "quantization_config": {"quant_method": "exl3", "bits": 3.05, "codebook": "mul1"},
           "text_config": {"model_type": "qwen3_5_text", "num_hidden_layers": 4, "num_attention_heads": 4,
                           "num_key_value_heads": 2, "head_dim": 8}}
    tf = run_inspect(make_ckpt(tmp_path / "q", cfg, QWEN_TEMPLATE))["engines"]["tensorfold"]
    assert tf["status"] == "supported" and tf["ranks"] == [1]       # EXL3_VARIANT "any", one GPU


def test_mirror_dir_of_a_tested_repo_is_tested(tmp_path):
    # the staged weights/GLM-5.3-Flash-EXL3-TR3-4bpw: a snapshot of Mia's repo, whose own MIRROR.json names it
    mirror = {"mirror_of": "brandonmusic/GLM-5.3-Flash-tr3-4bpw", "this_repo": MIA,
              "note": "Byte-identical redistribution. Not an original quantization."}
    d = make_ckpt(tmp_path / "GLM-5.3-Flash-EXL3-TR3-4bpw", glm(TR3), QWEN_TEMPLATE, expert_tensors(),
                  {"MIRROR.json": mirror})
    tf = run_inspect(d)["engines"]["tensorfold"]
    assert tf["tested"] is True
    assert not any("not a tested checkpoint" in n for n in tf["notes"]), tf["notes"]
    assert any("MIRROR.json" in n and MIA in n for n in tf["notes"])


@pytest.mark.parametrize("mirror", [
    {"this_repo": "someone/Other-Repo"},                       # names an untested repo
    {"this_repo": "../../" + MIA},                             # not a repo id: ignored
    "not json",
])
def test_mirror_json_that_names_no_tested_repo_changes_nothing(tmp_path, mirror):
    d = make_ckpt(tmp_path / "g", glm(TR3), QWEN_TEMPLATE, expert_tensors(), {"MIRROR.json": mirror})
    tf = run_inspect(d)["engines"]["tensorfold"]
    assert tf["tested"] is False and any("not a tested checkpoint" in n for n in tf["notes"])


def test_fetched_dir_marker_names_the_tested_repo(tmp_path):
    # model-fetch's own marker already names the repo; the tested check ignored it for a local directory
    d = make_ckpt(tmp_path / "g", glm(TR3), QWEN_TEMPLATE, expert_tensors(),
                  {".openbeast-model.json": {"source": MIA, "revision": SHA}})
    tf = run_inspect(d)["engines"]["tensorfold"]
    assert tf["tested"] is True and not any("not a tested checkpoint" in n for n in tf["notes"])


def test_vendored_tensorfold_is_the_commit_the_sparks_install():
    """model-inspect's TensorFold verdict is only true for the code spark-node.sh pip-installs."""
    import re
    tf = json.loads((PYLIB.parent / "data" / "tensorfold.json").read_text())
    env = (PYLIB.parent / "spark.env.example").read_text()
    ref = re.search(r"^TENSORFOLD_REF=([0-9a-f]{40})$", env, re.M).group(1)
    assert tf["_provenance"]["commit"] == ref
    assert tf["families"]["glm5_next"]["cuda_exl3_variant"] == {
        "bits": 4, "codebook": "mcg", "scope": "glm53_routed_experts_only"}
