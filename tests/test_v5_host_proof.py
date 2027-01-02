"""Evaluator admission fails closed without spending a model request."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import host_proof as gate
import vlib


def test_receipt_invalidated_by_environment_and_time():
    ids = {"one", "two"}
    rec = dict(at=100, environment="a", results=dict.fromkeys(ids, "PROVEN"))
    assert gate.current(rec, "a", 101, ids)
    assert not gate.current(rec, "b", 101, ids)
    assert not gate.current(rec, "a", 100 + gate.MAX_AGE, ids)
    assert not gate.current(rec, "a", 99, ids)
    for v in ({}, {"one": "PROVEN"}, {"one": "PROVEN", "two": "NOT PROVEN"},
              {"one": "PROVEN", "two": "PROVEN", "extra": "PROVEN"}):
        assert not gate.current(dict(rec, results=v), "a", 101, ids)


def test_fingerprint_binds_compiler_and_runtime(monkeypatch):
    key = gate.fingerprint({})
    assert key == gate.fingerprint({})
    assert key != gate.fingerprint({"rustc": {"digest": "changed"}})
    monkeypatch.setenv("SDKROOT", "/alternate")
    assert key != gate.fingerprint({})
    assert len(gate.expected()) == 71


def test_failed_recheck_clears_success(monkeypatch, tmp_path):
    path = tmp_path / "receipt"
    monkeypatch.setattr(gate, "receipt", lambda: path)
    monkeypatch.setattr(gate, "fingerprint", lambda pins: "host")
    monkeypatch.setattr(vlib, "check_toolchain", lambda pins: [])
    def prove(argv, **kwargs):
        assert kwargs["check"]
        Path(argv[-1]).write_text(json.dumps(dict.fromkeys(gate.expected(), "PROVEN")))
    monkeypatch.setattr(subprocess, "run", prove)
    assert gate.qualify({}) == gate.require({}) == "host"
    monkeypatch.setattr(vlib, "check_toolchain", lambda pins: ["changed compiler"])
    with pytest.raises(SystemExit):
        gate.qualify({})
    assert not path.exists()
    path.write_text("{")
    with pytest.raises(SystemExit):
        gate.require({})
