"""Guards in reference solutions and family provers (review F06).

A reference is the documentation of what a passing solution looks like, so
it must not model a bug the prompt does not ask for: a JWT header that names
an algorithm the signature does not use, or an ODE loop that records steps
which never advance t. And a family prover must check what its docstring
promises (196's slow arm inside the harness timeout)."""
import ast
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REFS = ROOT / "evals" / "refs"


def _load(rel, name):
    spec = importlib.util.spec_from_file_location(name, REFS / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_109_jwt_ref_refuses_an_algorithm_it_does_not_sign_with():
    jwt = _load("109_jwt/jwt.py", "ref_jwt_109")
    tok = jwt.jwt_encode({"a": 1}, "s")
    assert jwt.jwt_decode(tok, "s") == {"a": 1}
    with pytest.raises(ValueError):
        jwt.jwt_encode({"a": 1}, "s", algorithm="HS512")


def test_124_rkf45_ref_never_records_a_step_that_does_not_advance_t():
    rk = _load("124_rkf45/rkf45.py", "ref_rkf45_124")
    # h_init far below one ulp of t0: an accepted step cannot move t
    out = rk.rkf45(lambda t, y: 0.0, 1.0, 1.0, 2.0, h_init=1e-30)
    ts = [t for t, _ in out]
    assert ts[-1] == 2.0
    assert all(b > a for a, b in zip(ts, ts[1:])), ts[:5]
    # the ordinary path is unchanged: y' = y from 0 to 1
    out = rk.rkf45(lambda t, y: y, 0.0, 1.0, 1.0)
    assert out[-1][0] == 1.0 and abs(out[-1][1] - 2.718281828459045) < 1e-6


def test_196_prover_bounds_the_slow_arm_by_the_harness_timeout():
    src = (REFS / "196_polyphase_resampler" / "prove.py").read_text()
    names = {n.attr for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Attribute)}
    assert "VALIDATION_TIMEOUT_S" in names and "validator_timed_out" in names


def test_190_prove_notes_is_a_short_summary_with_history_beside_it():
    notes = json.loads((REFS / "190_autograd_mlp" / "prove.json").read_text())["notes"]
    assert len(notes) < 1000 and "192 programs" in notes and "NOTES.md" in notes
    assert (REFS / "190_autograd_mlp" / "NOTES.md").is_file()
