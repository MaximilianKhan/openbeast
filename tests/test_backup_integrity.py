"""Termination and coverage checks on synthetic backup generations."""

import builtins
import contextlib
import json
from types import SimpleNamespace

from scripts.backends.pylib import spark_backup as sb


def test_deep_requires_complete_generation(tmp_path, monkeypatch):
    gen = str(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    (home / "a").write_bytes(b"a")
    (home / "b").write_bytes(b"b")
    sb.write_manifest(gen, "", True)
    man = tmp_path / "MANIFEST.jsonl"
    meta = dict(files=2, bytes_unique=2, hashed=True, manifest_sha256=sb.sha256_file(str(man)))
    (tmp_path / "BACKUP.json").write_text(json.dumps(meta))
    args = SimpleNamespace(gen=gen, deep=True, against_live=False)
    assert sb.cmd_verify(args) == 0
    rows = man.read_text().splitlines(keepends=True)

    def interrupted():
        yield rows[0]
        raise OSError("interrupted")

    def reader(p, *a, **kw):
        if str(p) == str(man) and kw.get("encoding"):
            return contextlib.nullcontext(interrupted())
        return builtins.open(p, *a, **kw)

    with monkeypatch.context() as mp:
        mp.setattr(sb, "open", reader, raising=False)
        assert sb.cmd_verify(args) != 0
    for text in (rows[0], rows[0] * 2):
        man.write_text(text)
        assert sb.cmd_verify(args) != 0
    sb.write_manifest(gen, "", False)
    meta.update(hashed=False, manifest_sha256=sb.sha256_file(str(man)))
    (tmp_path / "BACKUP.json").write_text(json.dumps(meta))
    assert sb.cmd_verify(args) != 0
    args.deep = False
    assert sb.cmd_verify(args) == 0
