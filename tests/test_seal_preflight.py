"""evals/seal_preflight.py: no measured arm while the keyless tool server
answers on loopback (review X03-1), and the three entry points that ask it."""
from __future__ import annotations

import io
import json
import sys
import urllib.error
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))

import seal_preflight as SP  # noqa: E402


def _answer(body):
    @contextmanager
    def opener(url):
        assert url == "http://127.0.0.1:3001/health"
        if isinstance(body, Exception):
            raise body
        yield io.BytesIO(json.dumps(body).encode() if not isinstance(body, bytes) else body)
    return opener


@pytest.fixture(autouse=True)
def _checked(monkeypatch):
    monkeypatch.delenv(SP.ALLOW_ENV, raising=False)


def test_an_open_tool_server_refuses_and_names_the_fix():
    why = SP.open_tool_server(opener=_answer({"status": "ok", "auth": "open"}))
    assert why and "auth=open" in why and "setup-mcpo-keys.sh" in why and SP.ALLOW_ENV in why


@pytest.mark.parametrize("body", [
    {"status": "ok", "auth": "keyed"},
    urllib.error.URLError("refused"),
    ConnectionResetError(),                          # the netlock's reset
    b"not json",
    ["auth", "open"],
])
def test_keyed_absent_or_unrecognised_starts(body):
    assert SP.open_tool_server(opener=_answer(body)) is None


def test_the_operator_may_start_anyway(monkeypatch):
    monkeypatch.setenv(SP.ALLOW_ENV, "1")
    assert SP.open_tool_server(opener=_answer({"auth": "open"})) is None


def test_the_entry_points_ask_before_a_measured_arm():
    # outside run_eval's hashed functions: the check decides only whether an arm starts
    for name in ("profile.py", "campaign.py", "benchmark_all.py"):
        assert "seal_preflight.open_tool_server()" in (ROOT / "evals" / name).read_text(), name
    assert "seal_preflight" not in (ROOT / "evals" / "run_eval.py").read_text()


def test_campaign_run_is_refused_while_the_tool_server_is_open(monkeypatch):
    import campaign
    monkeypatch.setattr(SP, "open_tool_server", lambda: "the tool server is open")
    assert campaign.main(["run", "--model-name", "M", "--base-url", "http://127.0.0.1:9/v1"]) == 2


@pytest.mark.parametrize("extra", [[], ["--plan-only"]])
def test_profile_is_refused_while_the_tool_server_is_open(monkeypatch, extra):
    # --plan-only runs L0 (every unit, a live agent shell), so it is checked too
    import importlib.util
    import run_eval
    spec = importlib.util.spec_from_file_location("ob_eval_profile", ROOT / "evals" / "profile.py")
    P = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(P)           # never the stdlib `profile`
    monkeypatch.setattr(run_eval, "_install_signal_reaper", lambda: None)
    monkeypatch.setattr(run_eval, "detect_model", lambda url: "unknown")
    monkeypatch.setattr(SP, "open_tool_server", lambda: "the tool server is open")
    monkeypatch.setenv("OPENBEAST_EVAL_ENV_ERA", "1")   # main sets it; restored at teardown
    assert P.main(["--model-name", "M", "--base-url", "http://127.0.0.1:9/v1",
                   "--skip-preflight", "--budget-h", "1", *extra]) == 2
