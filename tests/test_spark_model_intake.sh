#!/bin/bash
# spark-model-intake.sh: the offline intake preflight. Hermetic: fixture
# checkpoints (tiny safetensors with real headers) and a fixture registry in a
# scratch dir; no Spark, network, docker or GPU. The run against the real
# folders on spark-1 is recorded in docs/EXL3_PLAYBOOK.md "Intake on the real
# folders".
set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "$REPO_DIR/tests/lib/skip.sh"   # ob_skip / ob_skip_env / ob_skip_suite (CI=true, --strict)
SMI="$REPO_DIR/scripts/backends/spark-model-intake.sh"
SDP="$REPO_DIR/scripts/backends/spark-deepseek-pack.sh"
PASS=0 FAIL=0 SKIP=0
pass() { echo "  PASS: $*"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $*"; FAIL=$((FAIL + 1)); }
# skip: a missing dependency (a failure under CI=true / --strict);
# skip_env: what this host IS (never a failure). tests/lib/skip.sh.
skip() { ob_skip "$*"; SKIP=$((SKIP + 1)); }
skip_env() { ob_skip_env "$*"; SKIP=$((SKIP + 1)); }
echo "=== spark-model-intake tests ==="

T="$(cd "$(mktemp -d)" && pwd -P)"; trap 'rm -rf "$T"' EXIT
export INTAKE_HOME="$T/home"

# --- fixtures: mk DIR MODEL_TYPE QUANT_JSON KEY... (two shards, keys split between them)
python3 -I - "$T" <<'PY'
import hashlib, json, os, struct, sys
T = sys.argv[1]
def shard(path, keys):
    h = {k: {"dtype": "F16", "shape": [2], "data_offsets": [4 * i, 4 * i + 4]} for i, k in enumerate(keys)}
    raw = json.dumps(h).encode()
    with open(path, "wb") as f:
        f.write(struct.pack("<Q", len(raw))); f.write(raw); f.write(b"\0" * 4 * len(keys))
def mk(d, mt, arch, q, keys, extra_cfg=None):
    os.makedirs(d, exist_ok=True)
    cfg = {"architectures": [arch], "model_type": mt, "quantization_config": q,
           "text_config": {"num_hidden_layers": 2, "hidden_size": 8, "num_attention_heads": 2,
                           "num_key_value_heads": 2, "max_position_embeddings": 4096}}
    cfg.update(extra_cfg or {})
    json.dump(cfg, open(f"{d}/config.json", "w"))
    half = len(keys) // 2
    parts = {"model-00001-of-00002.safetensors": keys[:half], "model-00002-of-00002.safetensors": keys[half:]}
    wm = {}
    for name, ks in parts.items():
        shard(f"{d}/{name}", ks); wm.update({k: name for k in ks})
    json.dump({"metadata": {"total_size": 0}, "weight_map": wm}, open(f"{d}/model.safetensors.index.json", "w"))
    open(f"{d}/tokenizer.json", "w").write("{}")
    open(f"{d}/chat_template.jinja", "w").write("{% for m in messages %}{{ m.content }}{% endfor %}{% if tools %}{{ tools }}{% endif %}")
    lines = []
    for n in sorted(os.listdir(d)):
        if n.endswith(".safetensors"):
            lines.append(hashlib.sha256(open(f"{d}/{n}", "rb").read()).hexdigest() + "  " + n)
    open(f"{d}/SHA256SUMS", "w").write("\n".join(lines) + "\n")
ds_keys = [f"layers.{i}.attn.wq_a.{s}" for i in range(3) for s in ("trellis", "suh", "svh", "mul1")] + ["embed.weight"]
ds_q = {"quant_method": "exl3", "avg_bits": 2.9, "codebook": "mul1"}
glm_keys = [f"model.layers.{i}.mlp.experts.0.up_proj.{s}" for i in range(2) for s in ("trellis", "suh", "svh", "mcg")] + ["lm_head.weight"]
glm_q = {"quant_method": "exl3", "bits": 4, "codebook": "mcg", "scope": "glm53_routed_experts_only"}
mk(f"{T}/home/ref-ds", "deepseek_v41", "DeepseekV41ForCausalLM", ds_q, ds_keys)
mk(f"{T}/ds-pack", "deepseek_v41", "DeepseekV41ForCausalLM", dict(ds_q, avg_bits=2.8), ds_keys)
mk(f"{T}/ds-v11", "deepseek_v41", "DeepseekV41ForCausalLM", ds_q,
   [k.replace("layers.1.attn.wq_a.trellis", "layers.1.attn.wq_a.weight") for k in ds_keys])
# DeepSeek-V4.1-Flash-1214: the model_type of 1017, another tensor index (a second deepseek_v41 family). The
# second reference copy sits where the SHIPPED registry looks for the DERISKED pack (under INTAKE_HOME)
ds1214_keys = ds_keys + [f"layers.{i}.attn.indexer.wq_b.{s}" for i in range(3) for s in ("trellis", "suh", "svh", "mul1")]
for name in ("home/ref-ds1214", "home/Documents/weights/Mia-AiLab/DeepSeek-V4.1-Flash-1214-DERISKED-EXL3-v3-2.9bpw",
             "ds1214-pack"):
    mk(f"{T}/{name}", "deepseek_v41", "DeepseekV41ForCausalLM", dict(ds_q, avg_bits=2.92), ds1214_keys)
mk(f"{T}/home/ref-glm", "glm5_next", "Glm5NextForConditionalGeneration", glm_q, glm_keys)
mk(f"{T}/glm-pack", "glm5_next", "Glm5NextForConditionalGeneration", glm_q, glm_keys)
mk(f"{T}/glm-3bit", "glm5_next", "Glm5NextForConditionalGeneration", dict(glm_q, bits=3), glm_keys)
mk(f"{T}/qwen-exl3", "qwen3_5", "Qwen3_5ForCausalLM", {"quant_method": "exl3", "bits": 4}, ["a.trellis", "b.weight"])
hy4_keys = [f"model.layers.{i}.mlp.experts.0.up_proj.{s}" for i in range(2) for s in ("weight", "weight_scale", "weight_scale_2")] + ["model.dfly_layers.0.mlp.up_proj.weight"]
for name in ("home/ref-hy4", "hy4-nvfp4", "hy4-fp8"):
    mk(f"{T}/{name}", "hy_v4_flash", "HYV4FlashForConditionalGeneration", None, hy4_keys)
    algo = "FP8" if name == "hy4-fp8" else "NVFP4"
    json.dump({"producer": {"name": "modelopt", "version": "0.48.0"}, "quantization": {"quant_algo": algo, "group_size": 16}},
              open(f"{T}/{name}/hf_quant_config.json", "w"))
mk(f"{T}/hy4-exl3", "hy_v4_flash", "HYV4FlashForCausalLM",
   {"quant_method": "exl3", "bits": 4, "codebook": "mul1", "scope": "hy4flash-routed-k4"}, ["a.trellis", "b.weight"])
mk(f"{T}/mystery", "llama9", "Llama9ForCausalLM", {"quant_method": "exl3", "bits": 4}, ["a.trellis", "b.weight"])
mk(f"{T}/broken", "deepseek_v41", "DeepseekV41ForCausalLM", ds_q, ds_keys)
os.remove(f"{T}/broken/model-00002-of-00002.safetensors")
mk(f"{T}/badsum", "deepseek_v41", "DeepseekV41ForCausalLM", ds_q, ds_keys)
s = open(f"{T}/badsum/SHA256SUMS").read().splitlines()
s[0] = "0" * 64 + s[0][64:]
open(f"{T}/badsum/SHA256SUMS", "w").write("\n".join(s) + "\n")
os.makedirs(f"{T}/recipe/scripts"); open(f"{T}/recipe/start.sh", "w").write("#!/bin/bash\n")
os.makedirs(f"{T}/kit"); open(f"{T}/kit/apply.py", "w").write(""); shard(f"{T}/kit/overlay.safetensors", ["x"])
def sig(keys): return hashlib.sha256(("\n".join(sorted(keys)) + "\n").encode()).hexdigest()
reg = json.load(open(os.environ.get("REG_SRC", "/dev/null"))) if os.environ.get("REG_SRC") else None
fam = lambda name, mt, arch, q, keys, ref, swap, rank_files: {
    "name": name, "title": name, "model_types": [mt], "architectures": [arch], "quant": q, "index_keys": len(keys),
    "index_sha256": sig(keys), "reference_dirs": [ref], "known_packs": {}, "tp": 2, "swap": swap,
    "rank_files": rank_files, "hf_cache": "~/hf", "served_name": name}
registry = {
    "pair": {"mem_total_gib": 121.69, "rank_weight_comfortable_gib": 92, "rank_weight_limit_gib": 100,
             "rank_weight_factor": 1.008},
    "families": [
        # first, as in the shipped registry: tried before the 1017 family of the same model_type
        dict(fam("deepseek-v41-1214", "deepseek_v41", "DeepseekV41ForCausalLM",
                 {"quant_method": "exl3", "codebook": "mul1"}, ds1214_keys, "~/ref-ds1214",
                 "beast-recipe.sh plan recipes/1214d; beast-spark dsd", False),
             index_sha256=None, index_keys=None, index_status="VERIFY: measured on spark-1"),
        fam("deepseek-v41", "deepseek_v41", "DeepseekV41ForCausalLM", {"quant_method": "exl3"}, ds_keys, "~/ref-ds",
            "spark-deepseek-pack.sh use {dir} --dry-run", True),
        fam("glm53", "glm5_next", "Glm5NextForConditionalGeneration", glm_q, glm_keys, "~/ref-glm",
            "manual: GLM pack by hand", False),
        dict(fam("hy4-vllm", "hy_v4_flash", "HYV4FlashForConditionalGeneration", {}, hy4_keys, "~/ref-hy4",
                 "beast-spark hy4", False),
             formats=["modelopt-nvfp4"], fit_note="CLAIMED ~82 GiB a Spark",
             formats_not_servable={"exl3": "Hy4-flash EXL3 is single-host only: not servable at TP2"})],
    "engines": [{"name": "native-1.2.7", "title": "native TensorFold 1.2.7", "launch": "spark-node.sh",
                 "families": {"glm5_next": ["exl3"], "qwen3_5": ["mlx-q4g64", "exl3"]},
                 "ranks": {"glm5_next": [2], "qwen3_5/exl3": [1]},
                 "exl3_variants": {"glm5_next": {"bits": 4, "codebook": "mcg", "scope": "glm53_routed_experts_only"}},
                 "refuses": {"deepseek_v41": "no Zig family serves deepseek_v41",
                             "hy_v4_flash": "no Zig family serves hy_v4_flash"}},
                {"name": "vllm-hy4", "title": "vLLM hy4", "launch": "hy4-vllm/start.sh", "profile_backend": "vllm",
                 "families": {"hy_v4_flash": ["modelopt-nvfp4"]}, "ranks": {"hy_v4_flash": [2]}}]}
json.dump(registry, open(f"{T}/registry.json", "w"))
nohost = json.loads(json.dumps(registry))          # the 1214 reference folder is not on this host
nohost["families"][0]["reference_dirs"] = ["~/not-here"]
json.dump(nohost, open(f"{T}/nohost.json", "w"))
# four Sparks: a model only TP4 fits (a per-rank limit of 0.30 x its safetensors bytes, what intake weighs)
w = sum(os.path.getsize(f"{T}/mystery/{n}") for n in os.listdir(f"{T}/mystery") if n.endswith(".safetensors")) / 1024 ** 3
four = json.loads(json.dumps(registry))
four["pair"].update(rank_weight_comfortable_gib=w * 0.30, rank_weight_limit_gib=w * 0.30, hosts=["s1", "s2"])
four["engines"] = [{"name": "native-x", "title": "native TensorFold x", "launch": "spark-node.sh",
                    "families": {"llama9": ["exl3"]}, "ranks": {"llama9": [1, 2, 4]}}]
json.dump(four, open(f"{T}/two.json", "w"))
four["pair"]["hosts"] = ["s1", "s2", "s3", "s4"]
json.dump(four, open(f"{T}/four.json", "w"))
# a DeepSeek drop-in too big for TP2 that TP4 would hold (a per-rank limit of 0.30 x its bytes): the family lists
# tp_unmeasured [4], as the shipped DeepSeek families do. Two cabled and four cabled: never servable, TP4 named
wd = sum(os.path.getsize(f"{T}/ds-pack/{n}") for n in os.listdir(f"{T}/ds-pack") if n.endswith(".safetensors")) / 1024 ** 3
big = json.loads(json.dumps(registry))
big["pair"].update(rank_weight_comfortable_gib=wd * 0.30, rank_weight_limit_gib=wd * 0.30, hosts=["s1", "s2"])
for f in big["families"]:
    if f["model_types"] == ["deepseek_v41"]:
        f.update(tp_unmeasured=[4], tp_unmeasured_note="the fork takes WORLD 1, 2 or 4")
json.dump(big, open(f"{T}/dsbig2.json", "w"))
big["pair"]["hosts"] = ["s1", "s2", "s3", "s4"]
json.dump(big, open(f"{T}/dsbig4.json", "w"))
registry["pair"]["rank_weight_limit_gib"] = 1e-9
registry["pair"]["rank_weight_comfortable_gib"] = 1e-9
for f in registry["families"]:
    if f["model_types"] == ["deepseek_v41"]:
        f["tp_unmeasured"] = [4]
json.dump(registry, open(f"{T}/tiny.json", "w"))
PY
export INTAKE_REGISTRY="$T/registry.json"
mkdir -p "$T/home/hf"

run() { out=$(bash "$SMI" "$@" 2>&1); rc=$?; }

# --- (a) a same-layout pack of a family we serve: DROP-IN, exit 0, the swap command
run "$T/ds-pack"
if [[ $rc == 0 ]] && grep -qx 'VERDICT: DROP-IN deepseek-v41' <<<"$out" \
   && grep -q "^Next       spark-deepseek-pack.sh use $T/ds-pack --dry-run" <<<"$out" && grep -q 'EXL3 2.8 bpw' <<<"$out"; then
  pass "same layout as the reference: DROP-IN, exit 0, the swap command"
else fail "drop-in (rc $rc): $out"; fi

# --- a GLM pack: DROP-IN for the GLM family
run "$T/glm-pack"
if [[ $rc == 0 ]] && grep -qx 'VERDICT: DROP-IN glm53' <<<"$out"; then pass "GLM same layout: DROP-IN glm53"
else fail "glm drop-in (rc $rc): $out"; fi

# --- same model_type, one tensor stored differently: SAME FAMILY, NOT A DROP-IN, with the index diff
run "$T/ds-v11"
if [[ $rc == 1 ]] && grep -qx 'VERDICT: SAME FAMILY, NOT A DROP-IN deepseek-v41' <<<"$out" \
   && grep -q "Index diff vs $T/home/ref-ds: +1 -1 keys" <<<"$out" && grep -q "'weight': 1" <<<"$out" \
   && grep -q 'no Zig family serves deepseek_v41' <<<"$out"; then
  pass "index differs: SAME FAMILY, NOT A DROP-IN, diff +1 -1 by suffix, native's refusal named"
else fail "same family (rc $rc): $out"; fi

# --- two families of one model_type. A 1214 pack is the 1214 family's drop-in, routed to its own recipe (never the
#     1017 pack tool); the registry has no index for that family yet, so it is read from the reference folder here
run "$T/ds1214-pack"
if [[ $rc == 0 ]] && grep -qx 'VERDICT: DROP-IN deepseek-v41-1214' <<<"$out" \
   && grep -q '^Next       beast-recipe.sh plan recipes/1214d; beast-spark dsd' <<<"$out" \
   && grep -q "reference index read from $T/home/ref-ds1214, not recorded in the registry (VERIFY" <<<"$out" \
   && ! grep -q 'spark-deepseek-pack' <<<"$out"; then
  pass "a 1214 pack: DROP-IN deepseek-v41-1214 (the deepseek_v41 family it matches), beast-spark dsd next"
else fail "1214 drop-in (rc $rc): $out"; fi
run "$T/ds-pack"
if [[ $rc == 0 ]] && grep -qx 'VERDICT: DROP-IN deepseek-v41' <<<"$out" && ! grep -q 'also a drop-in' <<<"$out"; then
  pass "a 1017 pack beside the 1214 family: the 1214 family is tried first and passed over, DROP-IN deepseek-v41"
else fail "1017 beside 1214 (rc $rc): $out"; fi
out=$(INTAKE_REGISTRY="$T/nohost.json" bash "$SMI" "$T/ds1214-pack" 2>&1); rc=$?
if [[ $rc == 1 ]] && grep -qx 'VERDICT: SAME FAMILY, NOT A DROP-IN deepseek-v41' <<<"$out" \
   && grep -q "not a drop-in for the family deepseek-v41-1214 either: the family's reference tensor index is not recorded yet" <<<"$out"; then
  pass "no recorded 1214 index and no reference folder here: never a drop-in, the nearest family named, the reason given"
else fail "1214 no host (rc $rc): $out"; fi

# --- four Sparks: a model only TP4 fits. Two cabled: it needs 4 Sparks, not servable here; four: NEEDS A PROFILE at TP4
out2=$(INTAKE_REGISTRY="$T/two.json" bash "$SMI" "$T/mystery" 2>&1); rc2=$?
out4=$(INTAKE_REGISTRY="$T/four.json" bash "$SMI" "$T/mystery" 2>&1); rc4=$?
if [[ $rc2 == 1 ]] && grep -qx 'VERDICT: NOT SERVABLE HERE' <<<"$out2" && grep -q 'but it needs 4 Sparks: TP4' <<<"$out2" \
   && grep -q '2 are cabled' <<<"$out2" && grep -q '^Next       when 4 Sparks are cabled' <<<"$out2" \
   && grep -q 'TP4: [0-9.]* GiB/rank fits (needs 4 Sparks)' <<<"$out2" \
   && [[ $rc4 == 1 ]] && grep -qx 'VERDICT: NEEDS A PROFILE' <<<"$out4" && grep -q 'claims model_type llama9 as exl3; TP4' <<<"$out4" \
   && grep -q 'TP3: [0-9.]* GiB/rank does not fit (rank count not allowed)' <<<"$out4" && grep -q '4 Sparks cabled' <<<"$out4"; then
  pass "a TP4-only model: needs 4 Sparks with two cabled, NEEDS A PROFILE at TP4 with four"
else fail "tp4 (rc $rc2/$rc4): $out2 /// $out4"; fi
# the per-rank rule is beast-recipe's: W / TP x (1 + 0.008 (TP - 1))
if python3 -I - "$REPO_DIR/scripts/backends/pylib" <<'PY'
import sys; sys.path.insert(0, sys.argv[1]); import model_intake as m, recipe
pair = {"rank_weight_factor": 1.008, "rank_weight_comfortable_gib": 92, "rank_weight_limit_gib": 100, "hosts": ["a", "b"]}
f = m.fit(360 * 1024 ** 3, pair, [2, 4])
for tp in (1, 2, 3, 4):
    assert f["rows"][tp]["per_rank_gib"] == round(recipe.per_rank_gib(360, tp, 0.008), 1), (tp, f["rows"][tp])
assert f["tp"] is None and f["tp_more_sparks"] == 4 and f["rows"][4]["needs_sparks"] and not f["rows"][2]["needs_sparks"]
PY
then pass "fit: per-rank weights match recipe.per_rank_gib at TP 1..4; TP4 on a pair is 'needs 4 Sparks'"
else fail "fit rule vs recipe.per_rank_gib"; fi

# --- GLM at 3 bits: the recipe's quant fields and native's EXL3 variant both refuse it
run "$T/glm-3bit"
if [[ $rc == 1 ]] && grep -qx 'VERDICT: SAME FAMILY, NOT A DROP-IN glm53' <<<"$out" && grep -q 'bits 3 (needs 4)' <<<"$out" \
   && grep -q 'reads glm5_next EXL3 only as' <<<"$out"; then
  pass "quant variant differs: SAME FAMILY, native's EXL3 variant check named"
else fail "glm 3bit (rc $rc): $out"; fi

# --- (b) an architecture native TensorFold claims: NEEDS A PROFILE, TP1, model-inspect next
run "$T/qwen-exl3"
if [[ $rc == 1 ]] && grep -qx 'VERDICT: NEEDS A PROFILE' <<<"$out" && grep -q 'claims model_type qwen3_5 as exl3; TP1' <<<"$out" \
   && grep -q -- '--write-profile NAME --backend tensorfold' <<<"$out"; then
  pass "engine claims it: NEEDS A PROFILE, TP1, the profile command"
else fail "needs profile (rc $rc): $out"; fi

# --- Hy4-flash: the NVFP4 build is the hy4-vllm family's drop-in; the EXL3 pack is single-host only
run "$T/hy4-nvfp4"
if [[ $rc == 0 ]] && grep -qx 'VERDICT: DROP-IN hy4-vllm' <<<"$out" && grep -q '^Next       beast-spark hy4' <<<"$out" \
   && grep -q 'format modelopt-nvfp4' <<<"$out" && grep -q 'CLAIMED ~82 GiB a Spark' <<<"$out"; then
  pass "Hy4 NVFP4 (ModelOpt, hf_quant_config.json): DROP-IN hy4-vllm, beast-spark hy4 next, the claimed resident size shown"
else fail "hy4 nvfp4 (rc $rc): $out"; fi
run "$T/hy4-exl3"
if [[ $rc == 1 ]] && grep -qx 'VERDICT: NOT SERVABLE HERE' <<<"$out" && grep -q 'hy_v4_flash as exl3 (EXL3 4 bpw.*single-host only: not servable at TP2' <<<"$out" \
   && grep -q 'no Zig family serves hy_v4_flash' <<<"$out" && grep -q '^Family     hy4-vllm' <<<"$out"; then
  pass "Hy4 EXL3: NOT SERVABLE HERE (single-host only, not at TP2), native's refusal named"
else fail "hy4 exl3 (rc $rc): $out"; fi
run "$T/hy4-fp8"
if [[ $rc == 1 ]] && grep -qx 'VERDICT: SAME FAMILY, NOT A DROP-IN hy4-vllm' <<<"$out" && grep -q 'format modelopt-fp8 (the family serves modelopt-nvfp4)' <<<"$out" \
   && grep -q 'vLLM hy4 serves hy_v4_flash only as modelopt-nvfp4' <<<"$out"; then
  pass "Hy4 in another format (ModelOpt FP8): SAME FAMILY, NOT A DROP-IN, the format named"
else fail "hy4 fp8 (rc $rc): $out"; fi
# the shipped registry on the same EXL3 layout: the real reason, the real refusal
out=$(INTAKE_REGISTRY="$REPO_DIR/scripts/backends/data/spark-families.json" bash "$SMI" "$T/hy4-exl3" 2>&1); rc=$?
if [[ $rc == 1 ]] && grep -qx 'VERDICT: NOT SERVABLE HERE' <<<"$out" && grep -q 'single-host only' <<<"$out" && grep -q 'NOT servable at TP2' <<<"$out" \
   && grep -q 'kept on purpose' <<<"$out" && grep -q 'no registered Zig family serves model_type hy_v4_flash' <<<"$out"; then
  pass "shipped registry: a Hy4 EXL3 folder is NOT SERVABLE HERE (single-host, kept on purpose), TensorFold 1.2.10's refusal quoted"
else fail "shipped hy4 exl3 (rc $rc): $out"; fi
# ...and on a 1214 layout whose reference copy sits where the Sparks keep the DERISKED pack
out=$(INTAKE_REGISTRY="$REPO_DIR/scripts/backends/data/spark-families.json" bash "$SMI" "$T/ds1214-pack" 2>&1); rc=$?
if [[ $rc == 0 ]] && grep -qx 'VERDICT: DROP-IN deepseek-v41-1214' <<<"$out" && grep -q '^Next .*beast-spark dsd' <<<"$out" \
   && grep -q 'not recorded in the registry' <<<"$out"; then
  pass "shipped registry: a 1214 pack is the deepseek-v41-1214 family (its recipe, beast-spark dsd), not a 1017 pack swap"
else fail "shipped 1214 (rc $rc): $out"; fi

# --- (c) nothing claims it
run "$T/mystery"
if [[ $rc == 1 ]] && grep -qx 'VERDICT: NOT SERVABLE HERE' <<<"$out" && grep -q "model_type 'llama9'" <<<"$out"; then
  pass "unknown architecture: NOT SERVABLE HERE, says why"
else fail "not servable (rc $rc): $out"; fi

# --- a drop-in that does not fit (fixture registry with a tiny per-rank limit)
out=$(INTAKE_REGISTRY="$T/tiny.json" bash "$SMI" "$T/ds-pack" 2>&1); rc=$?
if [[ $rc == 1 ]] && grep -qx 'VERDICT: NOT SERVABLE HERE' <<<"$out" && grep -q 'a deepseek-v41 drop-in by layout, but' <<<"$out" \
   && ! grep -q 'would fit at TP' <<<"$out"; then
  pass "drop-in layout that does not fit: NOT SERVABLE HERE (no wider size holds it either, none named)"
else fail "too big (rc $rc): $out"; fi

# --- four Sparks and a DeepSeek drop-in too big for TP2: TP4 named as UNVERIFIED, never servable (no TP4 recipe)
out2=$(INTAKE_REGISTRY="$T/dsbig2.json" bash "$SMI" "$T/ds-pack" 2>&1); rc2=$?
out4=$(INTAKE_REGISTRY="$T/dsbig4.json" bash "$SMI" "$T/ds-pack" 2>&1); rc4=$?
j4=$(INTAKE_REGISTRY="$T/dsbig4.json" bash "$SMI" --json "$T/ds-pack" 2>/dev/null)
if [[ $rc2 == 1 ]] && grep -qx 'VERDICT: NOT SERVABLE HERE' <<<"$out2" \
   && grep -q 'it would fit at TP4 ([0-9.]* GiB/rank, fits; UNVERIFIED), but no TP4 recipe of this family is measured: it serves TP2 only, and TP4 needs 4 Sparks, 2 are cabled' <<<"$out2" \
   && grep -q '^Next       a TP4 recipe of deepseek-v41' <<<"$out2" \
   && [[ $rc4 == 1 ]] && grep -qx 'VERDICT: NOT SERVABLE HERE' <<<"$out4" \
   && grep -q 'it would fit at TP4 .*it serves TP2 only (the fork takes WORLD 1, 2 or 4)' <<<"$out4" \
   && ! grep -q 'TP4 needs 4 Sparks' <<<"$out4" \
   && python3 -I -c 'import json,sys; d=json.loads(sys.argv[1]); d=d[0] if isinstance(d,list) else d; w=d["fit_unmeasured"]; assert d["verdict"]=="NOT SERVABLE HERE" and w["tp"]==4 and not w["needs_sparks"], d' "$j4"; then
  pass "a DeepSeek drop-in only TP4 holds: NOT SERVABLE HERE on 2 and on 4 Sparks, TP4 named UNVERIFIED (TP2-only recipe)"
else fail "ds tp4 hint (rc $rc2/$rc4): $out2 /// $out4 /// $j4"; fi
# the shipped registry keeps every DeepSeek family at a measured TP2, TP4 only as tp_unmeasured
if python3 -I - "$REPO_DIR/scripts/backends/data/spark-families.json" <<'PY'
import json, sys
reg = json.load(open(sys.argv[1]))
ds = [f for f in reg["families"] if "deepseek_v41" in f["model_types"]]
assert ds and all(f["tp"] == 2 and f.get("tp_unmeasured") == [4] for f in ds), [(f["name"], f["tp"], f.get("tp_unmeasured")) for f in ds]
PY
then pass "shipped registry: DeepSeek families serve TP2; TP4 is listed only as unmeasured"
else fail "shipped DeepSeek tp fields"; fi

# --- a shard missing: INCOMPLETE
run "$T/broken"
if [[ $rc == 1 ]] && grep -qx 'VERDICT: INCOMPLETE' <<<"$out" && grep -q '1 shard(s) the index names are missing' <<<"$out"; then
  pass "missing shard: INCOMPLETE"
else fail "incomplete (rc $rc): $out"; fi

# --- not models: a recipe repo, an overlay kit
run "$T/recipe"; r1=$out; run "$T/kit"; r2=$out
if grep -qx 'VERDICT: NOT A MODEL' <<<"$r1" && grep -q 'a recipe repository' <<<"$r1" \
   && grep -qx 'VERDICT: NOT A MODEL' <<<"$r2" && grep -q 'an overlay or patch kit' <<<"$r2"; then
  pass "recipe repo and overlay kit: NOT A MODEL, named"
else fail "not a model: $r1 / $r2"; fi

# --- checksums: not read by default; --checksums verifies and names a mismatch
run "$T/badsum"; d=$out; run "$T/badsum" --checksums; c=$out
run "$T/ds-pack" --checksums; g=$out
if grep -q 'not verified (--checksums)' <<<"$d" && grep -q 'verified 1 ok, 1 mismatched' <<<"$c" \
   && grep -q 'WARNING    SHA256SUMS: 1 mismatch' <<<"$c" && grep -q 'verified 2 ok, 0 mismatched' <<<"$g"; then
  pass "SHA256SUMS: untouched by default, --checksums finds the bad entry"
else fail "checksums: $d / $c / $g"; fi

# --- several folders: one verdict each, exit 1 unless all are drop-ins; --json parses
run "$T/ds-pack" "$T/glm-pack"; both=$rc; run "$T/ds-pack" "$T/mystery"; mixed=$rc
js=$(bash "$SMI" "$T/ds-pack" "$T/mystery" --json 2>/dev/null)
if [[ $both == 0 && $mixed == 1 ]] && python3 -c 'import json,sys; v=json.load(sys.stdin); assert [r["verdict"] for r in v]==["DROP-IN","NOT SERVABLE HERE"]; assert v[0]["fit"]["tp"]==2' <<<"$js"; then
  pass "several folders: exit 0 only if all drop in; --json lists each verdict"
else fail "multi/json: $both $mixed $js"; fi

# --- offline: a Hub id is refused, not fetched
run Mia-AiLab/Some-Model
if [[ $rc == 2 ]] && grep -q 'intake is offline' <<<"$out"; then pass "Hub id: refused (exit 2), never fetched"
else fail "hub id (rc $rc): $out"; fi

# --- the shipped registry: valid, every family has what intake and the playbook rely on
if python3 -I - "$REPO_DIR/scripts/backends/data/spark-families.json" <<'PY'
import json, re, sys
r = json.load(open(sys.argv[1]))
need = {"name", "model_types", "quant", "index_sha256", "index_keys", "tp", "recipe", "image", "unit", "served_name", "swap"}
for f in r["families"]:
    assert need <= set(f), (f.get("name"), need - set(f))
    # an index not measured yet is null AND says how to measure it, never a placeholder string
    assert re.fullmatch(r"[0-9a-f]{64}", f["index_sha256"] or "") or (
        f["index_sha256"] is None and "VERIFY" in f["index_status"]), f["name"]
assert [f["name"] for f in r["families"]] == ["deepseek-v41-1214", "deepseek-v41", "glm53", "hy4-vllm"]
d, old = r["families"][0], r["families"][1]     # the default is tried before the 1017 rollback (both deepseek_v41)
assert d["served_name"] == "DeepSeek-V4.1-Flash-1214-DERISKED" and d["unit"] == "beast-recipe-dsv41-1214d"
assert "beast-spark dsd" in d["swap"] and "plan recipes/deepseek-v41-flash-1214-derisked-exl3-2.9-tp2" in d["swap"]
assert d["quant"] == {"quant_method": "exl3", "codebook": "mul1"} and d["model_types"] == old["model_types"]
assert "rollback" in old["title"] and all("THE DEFAULT" not in t for t in old["known_packs"].values())
assert "rollback" in old["known_packs"]["04c13f12b83d57487912d87d0f1677b076810954"]
nat = r["engines"][0]
assert nat["name"] == "native-1.2.10" and {"deepseek_v41", "hy_v4_flash"} <= set(nat["refuses"])
lr = nat["launcher_rules"]                      # tensorfold/spark-node.sh's native rules, tagged with the release read
assert re.fullmatch(r"\d+\.\d+\.\d+", lr["read_from"]) and lr["tp_flags"] == [1, 2, 4, 8]
assert lr["families"]["glm5_next"]["place"] == "TF_GLM" and lr["families"]["nemotron_h"]["unwired"] is True
assert {"dots_ocr", "qwen3", "glm5_next"} <= set(nat["families"]) and "hy_v4_flash" not in nat["families"]
hy4 = next(f for f in r["families"] if f["name"] == "hy4-vllm")
assert hy4["tp"] == 2 and hy4["formats"] == ["modelopt-nvfp4"] and "exl3" in hy4["formats_not_servable"]
assert hy4["served_name"] == "Hy4-flash-NVFP4" and hy4["unit"] == "hy4-vllm-inference"
assert hy4["index_keys"] == 254168
v = next(e for e in r["engines"] if e["name"] == "vllm-hy4")
assert v["families"] == {"hy_v4_flash": ["modelopt-nvfp4"]} and v["ranks"]["hy_v4_flash"] == [2]
PY
then pass "shipped registry: four families complete (1214 first, 1017 the rollback; hy4-vllm: NVFP4 at TP2, EXL3 not servable), native 1.2.10 with its refusals and launcher rules, vllm-hy4"
else fail "shipped registry"; fi

# --- the local revision equals spark-deepseek-pack.sh's (GNU stat)
if stat -c %s "$T/registry.json" >/dev/null 2>&1; then
  a=$(bash "$SDP" _pack_rev "$T/ds-pack"); b=$(python3 -I -c 'import json,sys; print(json.load(sys.stdin)["local_rev"])' <<<"$(bash "$SMI" "$T/ds-pack" --json)")
  if [[ "$a" == "$b" ]]; then pass "local rev matches spark-deepseek-pack.sh _pack_rev"; else fail "rev: $a vs $b"; fi
else skip "local rev vs spark-deepseek-pack.sh needs GNU stat (runs on the Sparks)"; fi

# --- the content fingerprint equals spark-deepseek-pack.sh's (portable: head/tail/sha256), on shards over 1 MiB too
mkdir -p "$T/fp"; head -c 3145731 /dev/urandom > "$T/fp/model-00001-of-00002.safetensors"; head -c 1000 /dev/urandom > "$T/fp/model-00002-of-00002.safetensors"
a=$(bash "$SDP" _fingerprint "$T/fp")
b=$(python3 -I - "$REPO_DIR/scripts/backends/pylib" "$T/fp" <<'PY'
import sys; from pathlib import Path
sys.path.insert(0, sys.argv[1]); import model_intake as m
print(m.pack_fingerprint(Path(sys.argv[2])))
PY
)
c=$(python3 -I -c 'import json,sys; print(json.load(sys.stdin)["fingerprint"])' <<<"$(bash "$SMI" "$T/ds-pack" --json)")
d=$(bash "$SDP" _fingerprint "$T/ds-pack")
if [[ "$a" =~ ^[0-9a-f]{64}$ && "$a" == "$b" && "$c" == "$d" ]]; then pass "fingerprint: model_intake.py == spark-deepseek-pack.sh (3 MiB and tiny shards)"
else fail "fingerprint parity: $a / $b ; $c / $d"; fi
printf 'x' | dd of="$T/fp/model-00001-of-00002.safetensors" bs=1 seek=2000000 conv=notrunc 2>/dev/null   # mid-file byte: not covered
printf 'y' | dd of="$T/fp/model-00001-of-00002.safetensors" bs=1 seek=3145730 conv=notrunc 2>/dev/null   # last MiB: covered
e=$(bash "$SDP" _fingerprint "$T/fp")
if [[ "$e" != "$a" ]]; then pass "fingerprint: an edit in a shard's last MiB changes it (same size, same REV)"; else fail "fingerprint did not change"; fi

# --- a known pack's REV with other content: warned as NOT that pack (the REV is a size listing)
rev=$(python3 -I -c 'import json,sys; print(json.load(sys.stdin)["local_rev"])' <<<"$(bash "$SMI" "$T/ds-pack" --json)")
for fpv in "$d" 0000000000000000000000000000000000000000000000000000000000000000; do
  python3 -I - "$T/registry.json" "$T/known-$fpv.json" "$rev" "$fpv" <<'PY'
import json, sys
r = json.load(open(sys.argv[1])); f = next(x for x in r["families"] if x["name"] == "deepseek-v41")
f["known_packs"] = {sys.argv[3]: "Mia test pack"}; f["pack_fingerprints"] = {sys.argv[3]: sys.argv[4]}
json.dump(r, open(sys.argv[2], "w"))
PY
done
out=$(INTAKE_REGISTRY="$T/known-$d.json" bash "$SMI" "$T/ds-pack" 2>&1)
out0=$(INTAKE_REGISTRY="$T/known-0000000000000000000000000000000000000000000000000000000000000000.json" bash "$SMI" "$T/ds-pack" 2>&1)
if grep -q "this is a known pack: Mia test pack" <<<"$out" && grep -q "it is NOT that pack" <<<"$out0" && ! grep -q "this is a known pack" <<<"$out0"; then
  pass "known pack: matched by REV AND fingerprint; same REV, other content is flagged"
else fail "known pack: $out / $out0"; fi

# --- usage
if bash "$SMI" >/dev/null 2>&1; then fail "no folder should exit non-zero"; else pass "no folder: usage, non-zero exit"; fi

echo "=== $PASS passed, $FAIL failed, $SKIP skipped ==="
(( FAIL == 0 ))
