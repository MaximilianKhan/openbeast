"""benchmark_all's remote MODELS entries (v5): the spark-hydra pair's models
(DeepSeek-V4.1-Flash-1214-DERISKED, the default; -1017, the rollback; GLM-5.3-Flash)
are reached at a URL this harness never starts or stops. The URL and the key
come from the env at run time (never the file), --jobs is clamped to the
slots, the reasoning budget is declared, they never take the local GPU lease,
never join a bare sweep, and leave os.environ as they found it."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))
sys.path.insert(0, str(ROOT / "agents"))

import benchmark_all as B  # noqa: E402


@pytest.fixture(autouse=True)
def _restore_remote_env(monkeypatch):
    # benchmark_remote exports the endpoint and key into os.environ (the
    # sweep process is the runner's parent). Registered here, monkeypatch puts
    # them back after the test: leaked, OPENBEAST_AGENT_INFERENCE_URL made a
    # later chat_server test's runner argv carry --base-url, and the key
    # changed test_eval_key_policy's ambient-key verdicts.
    # (setenv first: delenv of an ABSENT var records nothing to undo.)
    for k in ("OPENBEAST_AGENT_INFERENCE_URL", "OPENBEAST_API_KEY", "OPENBEAST_SPARK_URL"):
        monkeypatch.setenv(k, "")
        monkeypatch.delenv(k)


def _glm():
    return _entry("glm-5.3-flash")


URL = "https://gate.example:8443/v1"
# (declared budget, served streams). DeepSeek's 8192 per-turn cap is the
# harness's (OPENBEAST_AGENT_MAX_TOKENS, set per campaign arm), so its
# entries declare none: a profile must state it, never inherit a false one.
REMOTE = {"glm-5.3-flash": ("0", 4), "deepseek-v4.1-flash-1214-derisked": (None, 4),
          "deepseek-v4.1-flash-1017": (None, 8)}


def _entry(slug):
    return next(m for m in B.MODELS if m["slug"] == slug)


@pytest.mark.parametrize("slug,want", sorted(REMOTE.items()))
def test_remote_entries_read_url_and_key_from_the_env(slug, want):
    m = _entry(slug)
    assert B.is_remote(m) and "serve" not in m and "base_url" not in m
    assert m["base_url_env"] == "OPENBEAST_SPARK_URL"
    assert m["api_key_env"] == "OPENBEAST_SPARK_API_KEY"
    assert (m.get("reasoning_budget"), m["slots"]) == want and not B.in_bare_sweep(m)


def test_only_the_spark_entries_are_remote():
    assert {x["slug"] for x in B.MODELS if B.is_remote(x)} == set(REMOTE)


def test_the_deepseek_entries_name_their_weights_exactly():
    assert _entry("deepseek-v4.1-flash-1214-derisked")["weights"] == \
        "DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)"
    assert _entry("deepseek-v4.1-flash-1017")["weights"] == \
        "DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)"
    # the --model-name their campaigns ran under (state dirs and cache keys)
    assert _entry("deepseek-v4.1-flash-1214-derisked")["name"] == "DeepSeek-V4.1-Flash-1214-DERISKED"
    assert _entry("deepseek-v4.1-flash-1017")["name"] == "DeepSeek-V4.1-Flash"


def test_a_bare_sweep_is_the_local_entries_that_do_not_opt_out():
    """New entries (the Spark models, the 5090 default) must not widen a bare
    sweep: that is days of the GPU."""
    bare = [m["slug"] for m in B.MODELS if B.in_bare_sweep(m)]
    assert len(bare) == 20
    assert "qwen4-35b-a3b-abl-mix33g" not in bare and not set(REMOTE) & set(bare)
    q4 = _entry("qwen4-35b-a3b-abl-mix33g")
    assert q4["serve"] == "scripts/serve-qwen4-35b-a3b-abl-mix33g.sh" and q4["sweep"] is False
    assert q4["serve"] not in B.BENCH_EXCLUDED


def test_list_counts_at_run_time_and_marks_the_opt_in_rows():
    out = B.list_models(env={"OPENBEAST_SPARK_URL": URL})
    assert out.startswith(f"Configured models ({len(B.MODELS)}; a bare sweep runs 20,")
    assert "$OPENBEAST_SPARK_URL [set]" in out and URL not in out
    assert "[unset]" in B.list_models(env={})
    assert out.count("[not in a bare sweep]") == len(B.MODELS) - 20


def test_remote_url_comes_from_the_env_and_unset_refuses():
    m = _glm()
    assert B.remote_base_url(m, env={"OPENBEAST_SPARK_URL": URL}) == URL
    with pytest.raises(KeyError, match="OPENBEAST_SPARK_URL"):
        B.remote_base_url(m, env={"OPENBEAST_SPARK_URL": "  "})
    # a literal base_url (an entry with no variable) still works
    assert B.remote_base_url({"slug": "x", "base_url": URL}, env={}) == URL


def test_remote_env_needs_the_url_and_the_key_and_marks_the_endpoint():
    m = _glm()
    with pytest.raises(KeyError, match="OPENBEAST_SPARK_URL"):
        B.remote_env(m, env={m["api_key_env"]: "k-123"})
    with pytest.raises(KeyError, match=m["api_key_env"]):
        B.remote_env(m, env={"OPENBEAST_SPARK_URL": URL})
    env = B.remote_env(m, env={m["api_key_env"]: "k-123", "OPENBEAST_SPARK_URL": URL})
    assert env == {"OPENBEAST_API_KEY": "k-123", "OPENBEAST_AGENT_INFERENCE_URL": URL}


def test_benchmark_remote_refuses_without_a_url(monkeypatch):
    m = _glm()
    monkeypatch.setenv(m["api_key_env"], "k")
    monkeypatch.delenv("OPENBEAST_SPARK_URL", raising=False)
    monkeypatch.setattr(B, "remote_alive",
                        lambda url: (_ for _ in ()).throw(AssertionError("probed")))
    out = B.benchmark_model(m, None, None)
    assert "OPENBEAST_SPARK_URL" in out["error"] and out["gpu_work"] is False


def test_benchmark_remote_passes_slots_url_and_declared_budget(monkeypatch):
    m = _glm()
    monkeypatch.setenv(m["api_key_env"], "k-xyz")
    monkeypatch.setenv("OPENBEAST_SPARK_URL", URL)
    seen = {}
    monkeypatch.setattr(B, "remote_alive", lambda url: True)

    def fake_run_eval(**kw):
        seen.update(kw)
        # the runner subprocesses inherit these while the entry runs
        seen["env"] = {k: os.environ.get(k) for k in
                       ("OPENBEAST_API_KEY", "OPENBEAST_AGENT_INFERENCE_URL")}
        return {"tasks": [], "summary": {"total": 0}}
    monkeypatch.setattr(B.run_eval, "run_eval", fake_run_eval)
    # never touches the local server
    monkeypatch.setattr(B, "stop_llama_server",
                        lambda: (_ for _ in ()).throw(AssertionError("stopped a local server")))
    monkeypatch.setattr(B, "start_model",
                        lambda *a: (_ for _ in ()).throw(AssertionError("started a model")))
    out = B.benchmark_model(m, None, None, jobs=8, suite="v5")
    assert "results" in out
    assert seen["base_url"] == URL and seen["slots"] == 4 and seen["jobs"] == 8
    assert seen["reasoning_budget"] == "0" and seen["recover_cb"] is None
    assert seen["env"] == {"OPENBEAST_API_KEY": "k-xyz", "OPENBEAST_AGENT_INFERENCE_URL": URL}
    # ...and not after it (review U029-11)
    assert "OPENBEAST_API_KEY" not in os.environ
    assert "OPENBEAST_AGENT_INFERENCE_URL" not in os.environ


def test_a_local_model_after_a_remote_one_inherits_neither(monkeypatch):
    """A remote entry followed by a local one in the same sweep: the local
    run must see the variables as they were before the remote one (here a
    prior value, restored; unset ones stay unset)."""
    m = _glm()
    monkeypatch.setenv(m["api_key_env"], "k-remote")
    monkeypatch.setenv("OPENBEAST_SPARK_URL", URL)
    monkeypatch.setenv("OPENBEAST_API_KEY", "k-before")
    monkeypatch.setattr(B, "remote_alive", lambda url: True)
    monkeypatch.setattr(B.run_eval, "run_eval",
                        lambda **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    out = B.benchmark_model(m, None, None)
    assert "eval crashed" in out["error"]                  # restored on the error path too
    assert os.environ["OPENBEAST_API_KEY"] == "k-before"
    assert "OPENBEAST_AGENT_INFERENCE_URL" not in os.environ


def test_cache_only_on_a_remote_entry_replays_its_declared_budget(monkeypatch):
    """--cache-only never talks to the endpoint, but it must look up the era
    the live path keyed: the entry's declared budget, not the uncapped one."""
    m = _glm()
    seen = {}
    monkeypatch.setattr(B.run_eval, "run_eval", lambda **kw: seen.update(kw) or
                        {"tasks": [], "summary": {"total": 0}})
    monkeypatch.setattr(B, "benchmark_remote",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("went live")))
    B.benchmark_model(m, None, None, cache_only=True, suite="v5")
    assert seen["cache_only"] is True and seen["reasoning_budget"] == m["reasoning_budget"] == "0"
    # an explicit --reasoning-budget still wins
    B.benchmark_model(m, None, None, cache_only=True, suite="v5", reasoning_budget="-1")
    assert seen["reasoning_budget"] == "-1"
    # a local entry declares none: the CLI value passes through unchanged
    local = next(x for x in B.MODELS if not B.is_remote(x))
    B.benchmark_model(local, None, None, cache_only=True, suite="v5")
    assert seen["reasoning_budget"] is None


def test_benchmark_remote_refuses_without_a_key(monkeypatch):
    m = _glm()
    monkeypatch.delenv(m["api_key_env"], raising=False)
    monkeypatch.setenv("OPENBEAST_SPARK_URL", URL)
    out = B.benchmark_model(m, None, None)
    assert "error" in out and m["api_key_env"] in out["error"] and out["gpu_work"] is False


class _Resp:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _http_error(code):
    import urllib.error
    return urllib.error.HTTPError("http://x/v1/models", code, "x", {}, None)


@pytest.mark.parametrize("answers,alive,calls", [
    ([_http_error(429)], True, 1),                  # the gate answered: alive
    ([OSError("tls blip"), "ok"], True, 2),         # one blip is retried
    ([_http_error(502), _http_error(503), "ok"], True, 3),
    ([OSError("down")] * 3, False, 3),
    ([_http_error(401)], False, 1),                 # a bad key is not retried
])
def test_remote_health_retries_and_treats_429_as_alive(monkeypatch, answers, alive, calls):
    """One failed /v1/models (a 429 from beast-gate's shared device bucket,
    or a tailnet blip) used to abort the whole remote sweep (review 1116)."""
    seq = list(answers)
    seen = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.full_url)
        a = seq.pop(0)
        if isinstance(a, BaseException):
            raise a
        return _Resp()
    monkeypatch.setattr(B.urllib.request, "urlopen", fake_urlopen)
    assert B.remote_alive("https://spark.example:8443/v1", sleep=lambda s: None) is alive
    assert len(seen) == calls and seen[0] == "https://spark.example:8443/v1/models"
