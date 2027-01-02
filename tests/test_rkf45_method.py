"""V5 RKF45 method checks use a rational oracle and no timing heuristic."""
from fractions import Fraction as F
from pathlib import Path
import runpy

import pytest

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "evals/refs/124_rkf45/rkf45.py"
PROBE = ROOT / "evals/audit/rkf45_method.py"
verify = runpy.run_path(str(PROBE))["verify_rkf45"]


def test_exact_rational_oracle():
    # Independently evaluate the Fehlberg tableau without binary rounding.
    h = F(1, 4)
    k1 = h
    k2 = h * (h/4 + 1 + k1/4)
    k3 = h * (3*h/8 + 1 + (3*k1 + 9*k2)/32)
    k4 = h * (12*h/13 + 1 + (1932*k1 - 7200*k2 + 7296*k3)/2197)
    k5 = h * (h + 1 + 439*k1/216 - 8*k2 + 3680*k3/513 - 845*k4/4104)
    k6 = h * (h/2 + 1 - 8*k1/27 + 2*k2 - 3544*k3/2565 + 1859*k4/4104 - 11*k5/40)
    y4 = 1 + 25*k1/216 + 1408*k3/2565 + 2197*k4/4104 - k5/5
    y5 = 1 + 16*k1/135 + 6656*k3/12825 + 28561*k4/56430 - 9*k5/50 + 2*k6/55
    assert y5 == F(16844051, 12779520)
    assert abs(y4 - y5) == F(29, 12779520)


def test_reference_passes():
    verify(runpy.run_path(str(REF))["rkf45"])


@pytest.mark.parametrize("old,new,why", [
    ("y = y5", "y = y4", "fifth-order"),
    ("if err < tol:", "if True:", "retry"),
    ("h = h * 5", "h = h * 2", "zero-error"),
    ("t + 3 * h / 8", "t + h / 2", "below tolerance"),
    ("+ 1859 * k4 / 4104 - 11 * k5 / 40", "+ 8 * k4 / 125", "below tolerance"),
])
def test_wrong_methods_fail(old, new, why):
    source = REF.read_text()
    assert old in source
    scope = {}
    exec(compile(source.replace(old, new), "<mutated reference>", "exec"), scope)
    with pytest.raises(AssertionError, match=why):
        verify(scope["rkf45"])


def test_validator_embeds_reviewed_probe():
    import json
    task = json.loads((ROOT / "evals/tasks/124_rkf45.json").read_text())
    script = task["validation"]["script"]
    assert script.endswith(PROBE.read_text() + "\nverify_rkf45(mod.rkf45)\nprint('OK')\n")
