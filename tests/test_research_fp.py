"""The research cache-provenance fingerprint (research/lowrank/experiments/_fp.py).

Five resumable research tools (pass1_cache, e13_reround, e13b_yaqa,
e26_lloyd, e27_extract) share it. These tests pin the contract that keeps
a resumed run from silently mixing caches: content hashes, never paths;
written once; any mismatch, older format or unfingerprinted cache exits.
"""
import hashlib
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
EXP = REPO / "research" / "lowrank" / "experiments"
sys.path.insert(0, str(EXP))
import _fp  # noqa: E402


@pytest.fixture
def inputs(tmp_path):
    quant = tmp_path / "q.gguf"
    quant.write_bytes(b"quant" * 1000)
    ref = tmp_path / "ref.gguf"
    ref.write_bytes(b"ref" * 1000)
    grams = tmp_path / "grams"
    grams.mkdir()
    (grams / "grams.json").write_text('{"blk.0.attn_k.weight": {"n": 8}}')
    return quant, ref, grams


def _fp_of(quant, ref, grams, **kw):
    return _fp.make("test-v1", quant=_fp.file_sha(quant),
                    ref=_fp.file_sha(ref), gram=_fp.manifest_sha(grams),
                    **kw)


def test_file_sha_matches_hashlib_and_reads_in_chunks(tmp_path, monkeypatch):
    p = tmp_path / "big.bin"
    data = bytes(range(256)) * 300
    p.write_bytes(data)
    monkeypatch.setattr(_fp, "_CHUNK", 1000)   # force several reads
    assert _fp.file_sha(p) == hashlib.sha256(data).hexdigest()[:16]
    assert len(_fp.file_sha(p, n=8)) == 8


def test_fingerprint_names_content_not_paths(inputs, tmp_path):
    quant, ref, grams = inputs
    fp = _fp_of(quant, ref, grams, rank=8, rank_map={"attn_q": 4})
    text = json.dumps(fp)
    assert str(tmp_path) not in text
    assert fp["fp_format"] == _fp.FORMAT and fp["algo"] == "test-v1"
    # the same content at another path gives the same fingerprint
    moved = tmp_path / "moved"
    moved.mkdir()
    (moved / "q.gguf").write_bytes(quant.read_bytes())
    (moved / "ref.gguf").write_bytes(ref.read_bytes())
    (moved / "grams").mkdir()
    (moved / "grams" / "grams.json").write_text(
        (grams / "grams.json").read_text())
    assert _fp_of(moved / "q.gguf", moved / "ref.gguf", moved / "grams",
                  rank=8, rank_map={"attn_q": 4}) == fp


def test_write_then_resume_then_refuse_on_mismatch(inputs, tmp_path):
    quant, ref, grams = inputs
    cache = tmp_path / "cache"
    fp = _fp_of(quant, ref, grams, s_damp=0.01)
    _fp.check_or_write(cache, fp, "--codes-dir")
    assert _fp.read(cache) == fp
    _fp.check_or_write(cache, fp, "--codes-dir")     # same inputs: resumes
    (cache / "t.npy").write_bytes(b"x")
    ref.write_bytes(b"another reference")            # the ref changed
    with pytest.raises(SystemExit) as e:
        _fp.check_or_write(cache, _fp_of(quant, ref, grams, s_damp=0.01),
                           "--codes-dir")
    assert "mismatch" in str(e.value) and "'ref'" in str(e.value)
    with pytest.raises(SystemExit):                  # a knob changed
        _fp.check_or_write(cache, _fp.make("test-v1", **{
            k: v for k, v in fp.items()
            if k not in ("fp_format", "algo", "s_damp")}, s_damp=0.1),
            "--codes-dir")


def test_older_format_cache_is_refused(inputs, tmp_path):
    quant, ref, grams = inputs
    cache = tmp_path / "old"
    cache.mkdir()
    (cache / "meta.json").write_text(json.dumps(
        {"quant": "bfac8bce038dbe5a", "gram_dir": "<home>/data/gram08b",
         "t_gram_dir": None, "t_damp": 0.001}))
    with pytest.raises(SystemExit) as e:
        _fp.check_or_write(cache, _fp_of(quant, ref, grams), "--codes-dir")
    assert "older fingerprint format" in str(e.value)


def test_unfingerprinted_cache_is_refused(inputs, tmp_path):
    quant, ref, grams = inputs
    cache = tmp_path / "bare"
    cache.mkdir()
    (cache / "blk.0.attn_q.weight.npz").write_bytes(b"stale")
    with pytest.raises(SystemExit) as e:
        _fp.check_or_write(cache, _fp_of(quant, ref, grams), "--cache-dir",
                           fname="fingerprint.json", legacy_glob="*.npz")
    assert "before the fingerprint" in str(e.value)
    assert not (cache / "fingerprint.json").exists()


def test_committed_cache_fingerprints_are_old_format():
    """The committed meta.json files are records of format-1 runs: the
    tools refuse to resume from them, and they carry no home path."""
    metas = sorted(EXP.glob("*/*/meta.json"))
    assert metas
    for m in metas:
        d = json.loads(m.read_text())
        assert d.get("fp_format") in (None, _fp.FORMAT), m
        assert "/home/" not in m.read_text() and "/Users/" not in m.read_text()
    assert not (EXP / "04-served-v0" / "codes-kron-clean").exists()
