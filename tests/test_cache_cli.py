"""evals/cache_cli.py: stats, list and clear against a temp cache dir.

The per-model clear must also drop that model's env-error strikes (as the
unscoped clear does) and must refuse a slug with glob characters, which
would otherwise match every model (review findings U029-16, X06-8)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))

import cache_cli  # noqa: E402

# The module cache_cli itself holds: other tests re-import `cache`, so patch
# the object the CLI will actually call.
cache = cache_cli.cache


@pytest.fixture
def tmp_cache(tmp_path, monkeypatch):
    d = tmp_path / "cache"
    monkeypatch.setattr(cache, "CACHE_DIR", d)
    monkeypatch.setattr(cache, "STRIKES_DIR", d / "env-strikes")
    d.mkdir()
    (d / "env-strikes").mkdir()
    for slug, task in (("ma", "t1"), ("ma", "t2"), ("mb", "t1")):
        key = f"{slug}.{task}.abc.def"
        (d / f"{key}.json").write_text(json.dumps(
            {"passed": slug == "ma", "elapsed_seconds": 3, "cached_at": "x"}))
        (d / "env-strikes" / f"{key}.json").write_text(json.dumps({"strikes": 1}))
    return d


def _run(monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["cache_cli.py", *argv])
    code = 0
    try:
        cache_cli.main()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
        if e.code and not isinstance(e.code, int):
            print(e.code, file=sys.stderr)
    out = capsys.readouterr()
    return code, out.out, out.err


def _names(d: Path) -> list[str]:
    return sorted(p.name for p in d.glob("*.json"))


def test_stats_counts_entries(tmp_cache, monkeypatch, capsys):
    code, out, _ = _run(monkeypatch, capsys, "stats")
    assert code == 0
    assert "Entries:          3" in out


def test_list_filters_by_model(tmp_cache, monkeypatch, capsys):
    code, out, _ = _run(monkeypatch, capsys, "list", "--model", "mb")
    assert code == 0
    assert "mb.t1.abc.def  FAIL" in out
    assert "ma." not in out


def test_clear_model_removes_entries_and_strikes(tmp_cache, monkeypatch, capsys):
    code, out, _ = _run(monkeypatch, capsys, "clear", "--model", "ma")
    assert code == 0
    assert "Removed 2 entries for model 'ma'" in out
    assert _names(tmp_cache) == ["mb.t1.abc.def.json"]
    assert _names(tmp_cache / "env-strikes") == ["mb.t1.abc.def.json"]


@pytest.mark.parametrize("slug", ["*", "m?", "m[ab]"])
def test_clear_model_refuses_glob_slug(tmp_cache, monkeypatch, capsys, slug):
    code, _, err = _run(monkeypatch, capsys, "clear", "--model", slug)
    assert code != 0
    assert "glob character" in err
    assert len(_names(tmp_cache)) == 3
    assert len(_names(tmp_cache / "env-strikes")) == 3


def test_clear_all_removes_entries_and_strikes(tmp_cache, monkeypatch, capsys):
    code, out, _ = _run(monkeypatch, capsys, "clear")
    assert code == 0
    assert "Removed 3 entries." in out
    assert _names(tmp_cache) == []
    assert _names(tmp_cache / "env-strikes") == []


def test_invalidate_model_without_cache_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "none")
    monkeypatch.setattr(cache, "STRIKES_DIR", tmp_path / "none" / "env-strikes")
    assert cache.cache_invalidate_model("ma") == 0
