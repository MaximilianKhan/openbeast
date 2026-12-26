"""scripts/backends/pylib/vendor_lists.py: the generator of data/{vllm,tensorfold}.json
and the source of their EXTRA_ARGS policy (obprofile.check_extra_args). Hermetic: the
TensorFold run reads a tiny synthetic --src tree, nothing touches the network.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PYLIB = ROOT / "scripts" / "backends" / "pylib"
DATA = ROOT / "scripts" / "backends" / "data"
sys.path.insert(0, str(PYLIB))
import vendor_lists as vl  # noqa: E402

SHA = "0123456789abcdef0123456789abcdef01234567"

CLI = '''
import argparse
def build():
    p = argparse.ArgumentParser()
    p.add_argument("--tp"); p.add_argument("--host"); p.add_argument("--port")
    p.add_argument("--max-tokens"); p.add_argument("--temperature"); p.add_argument("--kv-dtype")
    p.add_argument("--thinking", action=argparse.BooleanOptionalAction)
    p.add_argument("--drafter")
'''
FAMILY = '''
TITLE = "Toy"
MODEL_TYPES = ("toy", "toy_moe")
QUANT_METHODS = {"cuda": ("mlx", "exl3")}
EXL3_VARIANT = "any"
MODELS = ("acme/Toy-1",)
def load(): pass
def cuda_engine(): pass
'''


def _src(tmp_path: Path) -> Path:
    src = tmp_path / "tf"
    (src / "src/tensorfold/families/toy").mkdir(parents=True)
    (src / "src/tensorfold/families/empty").mkdir()        # no __init__.py: not a family
    (src / "src/tensorfold/cli.py").write_text(CLI)
    (src / "src/tensorfold/families/toy/__init__.py").write_text(FAMILY)
    return src


def test_tensorfold_from_a_synthetic_source_tree(tmp_path):
    out = tmp_path / "tf.json"
    assert vl.main(["tensorfold", "--commit", SHA, "--src", str(_src(tmp_path)), "--out", str(out)]) == 0
    d = json.loads(out.read_text())
    assert d["_provenance"]["commit"] == SHA
    fam = d["families"]["toy"]
    assert fam["model_types"] == ["toy", "toy_moe"] and fam["backends"] == ["mlx", "cuda"]
    assert fam["cuda_quant_methods"] == ["mlx", "exl3"] and fam["cuda_exl3_variant"] == "any"
    assert "empty" not in d["families"]
    assert {"tp", "max-tokens", "kv-dtype", "thinking", "no-thinking"} <= set(d["serve_flags"])
    # allow-listed flags this commit lacks are dropped, never invented
    assert set(d["extra_args_allow"]) == {"max-tokens", "temperature", "kv-dtype", "thinking", "no-thinking"}
    assert d["extra_args_never"] == sorted(vl.TF_EXTRA_NEVER)
    nat = d["native"]
    assert "kv-dtype" not in nat["extra_args_allow"] and "kv-dtype" in nat["extra_args_never"]
    assert {"api-key-file", "kv-cache", "memory-reserve-gib"} <= set(nat["extra_args_never"])


def test_branch_or_tag_refused(tmp_path, capsys):
    assert vl.main(["tensorfold", "--commit", "main", "--src", str(_src(tmp_path)),
                    "--out", str(tmp_path / "x.json")]) == 2
    assert vl.main(["vllm", "--out", str(tmp_path / "x.json")]) == 2
    assert not (tmp_path / "x.json").exists()


@pytest.mark.parametrize("engine", ["vllm", "tensorfold"])
def test_committed_policy_equals_the_constants(engine):
    """data/<engine>.json's EXTRA_ARGS policy is exactly what vendor_lists.py's constants give
    (regenerate with `vendor_lists.py <engine> --policy-only` after a policy edit)."""
    d = json.loads((DATA / f"{engine}.json").read_text())
    assert vl.policy_only(d, engine) == d
    allow, never = ((vl.VLLM_EXTRA_ALLOW, vl.VLLM_EXTRA_NEVER) if engine == "vllm"
                    else (vl.TF_EXTRA_ALLOW, vl.TF_EXTRA_NEVER))
    assert set(d["extra_args_allow"]) <= set(allow) and d["extra_args_never"] == sorted(never)
    assert not set(d["extra_args_allow"]) & set(d["extra_args_never"])


def test_vllm_loader_flags_are_not_performance_only():
    d = json.loads((DATA / "vllm.json").read_text())
    for flag in ("load-format", "default-chat-template-kwargs"):
        assert flag not in vl.VLLM_EXTRA_ALLOW and flag not in d["extra_args_allow"]
        assert flag not in d["extra_args_never"]                  # the ACK can still allow them


def test_policy_only_keeps_engine_facts_and_adds_native(tmp_path):
    d = json.loads((DATA / "tensorfold.json").read_text())
    old = {k: v for k, v in d.items() if k != "native"}
    old["extra_args_allow"] = ["max-tokens"]
    new = vl.policy_only(old, "tensorfold")
    assert new["families"] == d["families"] and new["serve_flags"] == d["serve_flags"]
    assert new == d
    keys = list(new)
    assert keys.index("native") == keys.index("extra_args_never") + 1
    out = tmp_path / "tf.json"
    out.write_text(json.dumps(old))
    assert vl.main(["tensorfold", "--policy-only", "--out", str(out)]) == 0
    assert json.loads(out.read_text()) == d
