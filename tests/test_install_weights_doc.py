"""docs/INSTALL.md fetches weights the verified way.

The per-model blocks used to run `hf download ... --local-dir weights/`: no
size or sha256 check, and it creates ./weights, which shadows the ../weights
a bootstrap-installed box already keeps its models in. Every block now leads
with ./scripts/fetch-weight.sh; `hf download` stays only as a commented
fallback into "$WEIGHTS_DIR". This pins both halves, and that every name the
doc passes to fetch-weight.sh is a real registry row.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOC = (REPO / "docs" / "INSTALL.md").read_text()


def _registry_names():
    names = set()
    for line in (REPO / "scripts" / "weights.registry").read_text().splitlines():
        if line and not line.startswith("#"):
            cols = line.split("\t")
            if len(cols) >= 3:
                names.add(cols[2])
    return names


def _code_lines():
    out, inside = [], False
    for line in DOC.splitlines():
        if line.lstrip().startswith("```"):
            inside = not inside
            continue
        if inside:
            out.append(line)
    return out


def test_no_live_hf_download_into_in_repo_weights():
    bad = [l for l in _code_lines()
           if not l.lstrip().startswith("#")
           and ("hf download" in l or re.search(r"--local-dir\s+weights/", l))]
    assert not bad, f"uncommented hf download / --local-dir weights/ in INSTALL.md: {bad}"


def test_fallbacks_write_to_resolved_weights_dir():
    for l in _code_lines():
        if "--local-dir" in l:
            target = l.split("--local-dir", 1)[1].split()[0]
            assert target.startswith(('"$WEIGHTS_DIR', "../weights/")), l


def test_every_fetch_weight_name_is_registered():
    reg = _registry_names()
    names = re.findall(r"fetch-weight\.sh\s+(?!--)\"?([A-Za-z0-9._-]+\.(?:gguf|basalt))", DOC)
    assert len(names) >= 15, names
    names += [f"Qwen3.8-Flash-Next-Uncensored-IQ4_XS-0000{n}-of-00003.gguf" for n in (1, 2, 3)]
    missing = sorted(n for n in set(names) if "$" not in n and n not in reg)
    assert not missing, f"INSTALL.md fetches names not in weights.registry: {missing}"
