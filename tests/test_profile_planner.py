"""evals/profile.py's budget planner (brief §1, §5.4), without a model.

Pinned: k is measured on L0's LIVE units only; L0 and L1 are never cut;
L2 is cut in the fixed order (stratified -> probes -> rust -> c) only as
far as the remaining time needs; the stratified sample keeps every L0
failure and a seeded third of the passes, deterministically; and a profile
run end to end (fake agent) writes three arm files a report can pair, with
budget_skip rows instead of failures once the deadline passes.
"""

import importlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))
sys.path.insert(0, str(ROOT / "agents"))


def _profile():
    spec = importlib.util.spec_from_file_location("evals_profile", ROOT / "evals" / "profile.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _profile()
CUTS = ["stratified_l2", "drop_probes_l2", "drop_rust_l2", "drop_c_l2"]


def _units():
    """6 zig (L0/L1/L2), 6 each go/c/rust (L0/L2), 6 python (L0 only),
    2 zig probes; 100 R-s each."""
    u = {}
    for lang in ("zig", "go", "c", "rust", "python"):
        for i in range(6):
            arms = ["L0"] + (["L1"] if lang == "zig" else []) + \
                (["L2"] if lang != "python" else [])
            u[f"{lang}{i}"] = {"lang": lang, "arms": arms, "est_s": 100, "role": "scored"}
    for i in range(2):
        u[f"probe{i}"] = {"lang": "zig", "arms": ["L0", "L1", "L2"], "est_s": 100,
                          "role": "probe"}
    return u


def _l0(units, fail=()):
    return [{"id": u, "passed": u not in fail} for u in units]


def test_k_counts_live_units_only():
    rows = [{"id": "a"}, {"id": "b", "from_cache": True}, {"id": "c", "reason": "budget_skip"}]
    assert P.measured_k(rows, {"a": 100, "b": 100, "c": 100}, 50.0) == 0.5
    assert P.measured_k([{"id": "b", "from_cache": True}], {"b": 100}, 50.0) is None


def test_everything_fits_means_no_cuts():
    u = _units()
    plan = P.plan_arms(u, _l0(u), k=1.0, remaining_s=10_000, cut_order=CUTS, frac=1 / 3,
                       seed="s")
    assert plan["cuts"] == [] and plan["fits"]
    assert len(plan["l1"]) == 8 and len(plan["l2"]) == 26     # 6 zig + 18 + 2 probes


def test_cuts_apply_in_order_and_only_as_far_as_needed():
    u = _units()
    fail = {"zig0", "go0", "c0", "rust0"}
    l0 = _l0(u, fail)
    # L1 800 s; full L2 2600 s. Budget 2000 s: stratified L2 ~ (4 fails +
    # third of 22 passes = 7) ... fits after the first cut.
    plan = P.plan_arms(u, l0, 1.0, 2000, CUTS, 1 / 3, "seed")
    assert plan["cuts"] == ["stratified_l2"] and plan["fits"]
    assert fail <= plan["l2"]                                   # every L0 failure reruns
    assert all(plan["pi"][x] == 1.0 for x in fail)
    sampled_passes = [x for x, p in plan["pi"].items() if p < 1]
    assert len(sampled_passes) == round(22 / 3)
    assert len(plan["l1"]) == 8                                  # L1 never cut
    # Tighter: probes, then rust, then c go too.
    tight = P.plan_arms(u, l0, 1.0, 800 + 300, CUTS, 1 / 3, "seed")
    assert tight["cuts"][:2] == ["stratified_l2", "drop_probes_l2"]
    assert not any(x.startswith("probe") for x in tight["l2"])
    assert len(tight["l1"]) == 8
    tighter = P.plan_arms(u, l0, 1.0, 800, CUTS, 1 / 3, "seed")
    assert tighter["cuts"] == CUTS and not tighter["fits"]
    assert not any(x.startswith(("rust", "c")) for x in tighter["l2"])
    assert any(x.startswith("zig") for x in tighter["l2"])       # zig > go > c > rust


def test_stratified_sample_is_seeded():
    u = _units()
    l0 = _l0(u)
    a = P.stratified_sample(l0, set(u), 1 / 3, "pair-1")
    b = P.stratified_sample(l0, set(u), 1 / 3, "pair-1")
    c = P.stratified_sample(l0, set(u), 1 / 3, "pair-2")
    assert a == b and a != c


def test_stratified_pi_is_the_true_inclusion_probability():
    """pi feeds the Horvitz-Thompson weights in ablation.py, so it must be
    k/n for the draw actually made, not the nominal frac (review 1116)."""
    for n, k in ((4, 1), (5, 2), (250, 83)):
        ids = [f"u{i}" for i in range(n)]
        rows = [{"id": u, "passed": True} for u in ids]
        pi = P.stratified_sample(rows, set(ids), 1 / 3, "s")
        sampled = [u for u, p in pi.items() if p < 1]
        assert len(sampled) == k
        assert all(abs(pi[u] - k / n) < 1e-12 for u in sampled), (n, pi)
    # unbiased: the HT total of an all-pass set recovers n exactly
    ids = [f"u{i}" for i in range(4)]
    pi = P.stratified_sample([{"id": u, "passed": True} for u in ids], set(ids), 1 / 3, "x")
    assert sum(1 / p for p in pi.values()) == 4


def test_a_profile_end_to_end_with_a_fake_agent(tmp_path, monkeypatch):
    tasks_dir, suites, results = tmp_path / "tasks", tmp_path / "suites", tmp_path / "results"
    for d in (tasks_dir, suites, results):
        d.mkdir()
    (tasks_dir / "801_t.json").write_text(json.dumps({
        "id": "801_t", "difficulty": "hard", "category": "Algorithms & DS", "task": "t",
        "max_iter": 5, "validation": {"type": "bash", "script": "true"},
        "variants": [{"id": "a", "language": "python"}, {"id": "b", "language": "go"}]}))
    man = {"suite": "minip", "format": 1, "board_arm": "L0",
           "arms": {"L0": {}, "L1": {"packs": False}, "L2": {"diag": True}},
           "cut_order": CUTS, "stratified_pass_fraction": 1 / 3, "max_iter_ceiling": 30,
           "units": [
               {"id": "801_t_a", "task": 801, "lang": "python", "category": "Algorithms & DS",
                "tier": "hard", "role": "scored", "est_s": 10, "max_wall_s": 900,
                "arms": ["L0"], "stratum": None},
               {"id": "801_t_b", "task": 801, "lang": "go", "category": "Algorithms & DS",
                "tier": "hard", "role": "scored", "est_s": 10, "max_wall_s": 900,
                "arms": ["L0", "L2"], "stratum": None}]}
    (suites / "minip.json").write_text(json.dumps(man))
    for mod in ("cache", "run_eval"):
        sys.modules.pop(mod, None)
    cache = importlib.import_module("cache")
    cache.CACHE_DIR = tmp_path / "cache"
    cache.STRIKES_DIR = cache.CACHE_DIR / "env-strikes"
    run_eval = importlib.import_module("run_eval")
    run_eval.TASKS_DIR, run_eval.SUITES_DIR, run_eval.RESULTS_DIR = \
        str(tasks_dir), str(suites), str(results)
    import suite_manifest
    monkeypatch.setattr(suite_manifest, "SUITES_DIR", str(suites))
    monkeypatch.setenv("OPENBEAST_EVAL_ENV_ERA", "1")
    run_eval.run_agent = lambda task, *a, **kw: {
        "exit_code": 0, "elapsed_seconds": 0.1, "stdout": "", "stderr": "",
        "tokens": {"prompt": 1, "completion": 2, "total": 3}}
    monkeypatch.setattr(run_eval, "detect_model", lambda url: "fake")

    class A:
        model_name, model, base_url, api_key_env = "fake", None, "http://127.0.0.1:9/v1", None
        suite, budget_h, jobs, slots, reasoning_budget = "minip", 1.0, 1, None, "4096"
        k_default, resume, fresh_deadline, plan_only = 1.0, None, False, False
        no_cache, allow_missing, allow_uncapped, skip_preflight = False, False, False, True
    assert P.run_profile(A, run_eval) == 0
    (state,) = list(results.glob("profile-fake-*.json"))
    st = json.loads(state.read_text())
    assert st["phase"] == "done" and set(st["results"]) == {"L0", "L1", "L2"}
    l2 = json.loads(Path(st["results"]["L2"]).read_text())
    rows = {t["id"]: t for t in l2["tasks"]}
    assert rows["801_t_a"].get("shared_from") == "L0"            # python: same request
    assert l2["harness"]["pair_id"] == st["pair_id"]
    # Resume after completion runs nothing new and keeps the recorded plan
    # (review U029-5): a replan from the time left would record cuts that
    # never ran.
    plan_before = st["plan"]
    A.resume = str(state)
    A.budget_h = 0.0          # no time left: a replan would cut L2
    calls = []
    real = run_eval.run_eval
    run_eval.run_eval = lambda **kw: calls.append(kw) or real(**kw)
    try:
        assert P.run_profile(A, run_eval) == 0
    finally:
        run_eval.run_eval = real
    assert calls == []
    assert json.loads(state.read_text())["plan"] == plan_before


def _edge(cap):
    """A loopback stand-in for beast-gate: admits `cap` in flight, 429 past it."""
    import threading
    import time as _t
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    lock, state = threading.Lock(), {"n": 0}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            with lock:
                ok = state["n"] < cap
                state["n"] += ok
            if not ok:
                self.send_response(429)
                self.send_header("Retry-After", "5")
                self.end_headers()
                return
            _t.sleep(0.3)   # hold the slot so the probes overlap
            with lock:
                state["n"] -= 1
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v1"


def test_admission_check_refuses_an_edge_below_jobs():
    srv, url = _edge(cap=2)
    try:
        msg = P.admission_check(url, 4, "m")
        assert msg and "got 429" in msg and "--jobs 4" in msg
    finally:
        srv.shutdown()


def test_admission_check_passes_when_the_edge_admits_jobs():
    srv, url = _edge(cap=4)
    try:
        assert P.admission_check(url, 4, "m") is None
        assert P.admission_check(url, 1, "m") is None   # nothing to check
    finally:
        srv.shutdown()


# --- resume, base URL, budget, report (review U029-4/-5/-6/-7/-10) ----------------

class _Args:
    def __init__(self, **kw):
        self.base_url = kw.get("base_url")
        self.model_name = kw.get("model_name")


def test_resume_fills_unset_values_from_the_state_and_refuses_others():
    st = {"base_url": "http://a:1/v1", "model_name": "M"}
    a = _Args()
    assert P.resume_conflicts(a, st) == [] and (a.base_url, a.model_name) == ("http://a:1/v1", "M")
    a = _Args(base_url="http://b:2/v1", model_name="M")
    (why,) = P.resume_conflicts(a, st)
    assert "--base-url" in why and "http://a:1/v1" in why and "--force" in why
    assert P.resume_conflicts(_Args(base_url="http://b:2/v1", model_name="N"), st, force=True) == []
    assert len(P.resume_conflicts(_Args(base_url="http://b:2/v1", model_name="N"), st)) == 2
    # a state that recorded no name (it was read from /v1/models) accepts one
    assert P.resume_conflicts(_Args(model_name="N"), {"base_url": None, "model_name": None}) == []


def test_served_model_check_before_a_resumed_l1():
    assert P.served_problem("m1", "m1") is None
    assert P.served_problem("m1", None) is None            # an older state: nothing to compare
    assert "m0" in P.served_problem("m1", "m0")
    assert "/v1/models" in P.served_problem("unknown", "m0")


def test_the_manifest_gives_the_reference_hours():
    import suite_manifest
    man = suite_manifest.load_manifest("v5", strict=False)
    l0, full = P.l0_estimate_h(man)
    assert l0 and full and l0 < full


def _main(monkeypatch, argv, served="served-id", admission=None):
    """profile.main up to run_profile, with every host, network and lock
    step stubbed; returns the args run_profile got (or the exit code)."""
    import eval_host
    import eval_lock
    import run_eval
    import seal_preflight
    monkeypatch.setattr(eval_host, "ensure_host", lambda **kw: [])
    monkeypatch.setattr(run_eval, "_install_signal_reaper", lambda: None)
    monkeypatch.setattr(run_eval, "detect_model", lambda url: served)
    monkeypatch.setattr(seal_preflight, "open_tool_server", lambda: None)
    monkeypatch.setattr(P, "preflight", lambda *a, **k: [])
    monkeypatch.setattr(P, "admission_check", lambda *a, **k: admission)

    class _Hold:
        def __enter__(self):
            return self

        def __exit__(self, *e):
            return False
    monkeypatch.setattr(eval_lock, "hold", lambda *a, **k: _Hold())
    for k in ("OPENBEAST_INFERENCE_MODEL", "OPENBEAST_API_KEY", "OPENBEAST_AGENT_INFERENCE_URL",
              "OPENBEAST_EVAL_ENV_ERA"):
        monkeypatch.setenv(k, "")
        monkeypatch.delenv(k)
    got = {}
    monkeypatch.setattr(P, "run_profile", lambda a, re_: got.setdefault("a", a) and 0)
    rc = P.main(argv)
    return got.get("a") if "a" in got else rc


def test_budget_h_is_required_for_a_new_profile(monkeypatch, capsys):
    import pytest
    with pytest.raises(SystemExit):
        _main(monkeypatch, ["--model-name", "m", "--no-provision"])
    assert "--budget-h is required" in capsys.readouterr().err
    a = _main(monkeypatch, ["--model-name", "m", "--no-provision", "--budget-h", "4"])
    assert a.budget_h == 4.0 and a.base_url == P.DEFAULT_BASE_URL


def test_a_remote_entry_takes_its_url_from_the_env_and_an_explicit_one_wins(monkeypatch, capsys):
    import pytest
    monkeypatch.setenv("OPENBEAST_SPARK_API_KEY", "k")
    monkeypatch.setenv("OPENBEAST_SPARK_URL", "https://gate.example:8443/v1")
    argv = ["--model", "deepseek-v4.1-flash-1214-derisked", "--no-provision", "--budget-h", "4"]
    a = _main(monkeypatch, argv)
    assert a.base_url == "https://gate.example:8443/v1" and a.slots == 4
    assert a.model_name == "DeepSeek-V4.1-Flash-1214-DERISKED"
    assert a.reasoning_budget is None          # undeclared: preflight makes the operator state it
    a = _main(monkeypatch, argv + ["--base-url", "http://127.0.0.1:9/v1"])
    assert a.base_url == "http://127.0.0.1:9/v1"           # the entry no longer overwrites it
    monkeypatch.delenv("OPENBEAST_SPARK_URL")
    with pytest.raises(SystemExit):
        _main(monkeypatch, argv)
    assert "OPENBEAST_SPARK_URL" in capsys.readouterr().err
    # a local entry: localhost, and no remote fields
    a = _main(monkeypatch, ["--model", "qwen4-35b-a3b-abl-mix33g", "--no-provision",
                            "--budget-h", "48"])
    assert a.base_url == P.DEFAULT_BASE_URL and a.slots is None and a.api_key_env is None


def test_resume_takes_the_state_endpoint_and_checks_the_served_model(monkeypatch, tmp_path,
                                                                    capsys):
    import pytest
    state = tmp_path / "profile-x.json"
    state.write_text(json.dumps({"base_url": "http://127.0.0.1:7/v1", "model_name": "X",
                                 "served_model": "served-id", "phase": "L0", "results": {}}))
    a = _main(monkeypatch, ["--resume", str(state), "--no-provision"])
    assert (a.base_url, a.model_name) == ("http://127.0.0.1:7/v1", "X")
    # another endpoint: refused unless --force
    with pytest.raises(SystemExit):
        _main(monkeypatch, ["--resume", str(state), "--no-provision",
                            "--base-url", "http://127.0.0.1:8/v1"])
    assert "--force" in capsys.readouterr().err
    a = _main(monkeypatch, ["--resume", str(state), "--no-provision", "--force",
                            "--base-url", "http://127.0.0.1:8/v1"])
    assert a.base_url == "http://127.0.0.1:8/v1"
    # the endpoint now serves another model: the preflight refuses the resume
    assert _main(monkeypatch, ["--resume", str(state), "--no-provision"], served="other") == 2
    assert "served-id" in capsys.readouterr().out
    # ... and the admission probe runs on a resume too
    seen = _main(monkeypatch, ["--resume", str(state), "--no-provision"],
                 admission="2 of 4 got 429")
    assert seen == 2 and "got 429" in capsys.readouterr().out
    # --fresh-deadline needs a budget again
    with pytest.raises(SystemExit):
        _main(monkeypatch, ["--resume", str(state), "--no-provision", "--fresh-deadline"])
    # a finished profile runs nothing, so a resume (the report again) needs
    # no live endpoint: neither check refuses it
    done = json.loads(state.read_text())
    done["phase"] = "done"
    state.write_text(json.dumps(done))
    a = _main(monkeypatch, ["--resume", str(state), "--no-provision"], served="unknown",
              admission="2 of 4 got 429")
    assert a.base_url == "http://127.0.0.1:7/v1"


def test_the_profile_report_equals_ablation_profile(tmp_path, monkeypatch):
    """review U029-4: the summary profile.py prints and stores goes through
    the same loader as `ablation.py --profile`, so an overflow.json verdict
    (a server_error row relabelled context_overflow: a model fail that stays
    in the pair) counts the same in both."""
    import ablation
    import v5_board

    def arm(name, rows):
        p = tmp_path / f"eval-x-{name}.json"
        p.write_text(json.dumps({"model": "x", "tasks": rows,
                                 "summary": {"total": len(rows)}}))
        return str(p)
    ok = {"passed": True, "reason": None}
    l0 = arm("L0", [{"id": "u1", **ok}, {"id": "u2", **ok},
                    {"id": "u3", "passed": False, "reason": "server_error",
                     "agent_exit_code": 1, "tokens_completion": 5}])
    l1 = arm("L1", [{"id": "u1", **ok}, {"id": "u2", "passed": False, "reason": None,
                                         "agent_exit_code": 0, "tokens_completion": 9},
                    {"id": "u3", **ok}])
    l2 = arm("L2", [{"id": "u1", **ok}, {"id": "u2", **ok}, {"id": "u3", **ok}])
    overflow = [{"file": "eval-x-L0.json", "unit": "u3", "verdict": "overflow"}]
    monkeypatch.setattr(v5_board, "load_overflow", lambda *a, **k: overflow)
    monkeypatch.setattr(v5_board, "load_voided", lambda *a, **k: [])
    monkeypatch.setattr(ablation, "_board_inputs", lambda: ({"runs": []}, {"exclusions": []}))
    st = {"results": {"L0": l0, "L1": l1, "L2": l2}}
    state = tmp_path / "profile-x.json"
    state.write_text(json.dumps(st))
    mine = P.summarize(P.profile_reports(st))
    out = tmp_path / "abl.json"
    ablation.main(["--profile", str(state), "--json", str(out), "--force"])
    theirs = P.summarize(json.loads(out.read_text()))
    assert mine == theirs
    # the relabelled row is in the L0-L1 pair (n 3), not dropped as invalid
    assert mine[0]["contrasts"][0]["n"] == 3
