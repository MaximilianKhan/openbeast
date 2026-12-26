#!/usr/bin/env python3
"""The project opencode.json lists every shipped llama.cpp serve script.

llama-server ignores the model id, so a missing entry still chats, but
OpenCode then uses the selected entry's context and output limits: a 196K
model served under a 262K entry overfills its window before OpenCode
compacts (review finding U001-22). The catalog is static on purpose:
scripts/engine.sh and use-model.sh never write the tracked file.

Run: python3 -m pytest tests/test_opencode_catalog.py -q
"""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
# Not chat models: the bootstrap placeholder and the instinct scorers.
NOT_CHAT = {"bootstrap", "instinct-scorer", "openjev"}


def _models() -> dict:
    cfg = json.loads((REPO / "opencode.json").read_text())
    return cfg["provider"]["llama-cpp"]["models"]


def _served_ctx(script: Path) -> int:
    code = [ln for ln in script.read_text().splitlines() if not ln.lstrip().startswith("#")]
    found = {int(m.group(1)) for ln in code for m in re.finditer(r"(?:^|\s)(?:-c|--ctx-size)\s+(\d+)\b", ln)}
    assert len(found) == 1, (script.name, found)
    return found.pop()


def _scripts():
    for p in sorted((REPO / "scripts").glob("serve-*.sh")):
        slug = p.name[len("serve-"):-len(".sh")]
        if slug not in NOT_CHAT:
            yield slug, p


def test_every_serve_script_has_an_entry_with_its_context():
    models = _models()
    missing = [s for s, _ in _scripts() if s not in models]
    assert not missing, f"opencode.json has no entry for {missing}"
    wrong = {s: (models[s]["limit"]["context"], _served_ctx(p))
             for s, p in _scripts() if models[s]["limit"]["context"] != _served_ctx(p)}
    assert not wrong, f"opencode.json context != the serve script's -c: {wrong}"


def test_every_entry_is_a_shipped_serve_script_with_limits():
    slugs = {s for s, _ in _scripts()}
    models = _models()
    assert set(models) <= slugs, sorted(set(models) - slugs)
    for k, v in models.items():
        lim = v["limit"]
        assert 0 < lim["output"] < lim["context"], (k, lim)


def test_no_top_level_model_key():
    # A project "model" would override the user's global choice; on a client
    # (provider openbeast-rig, no localhost:8080) it would open on a dead URL.
    assert "model" not in json.loads((REPO / "opencode.json").read_text())
