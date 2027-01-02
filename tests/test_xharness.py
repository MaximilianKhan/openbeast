"""evals/xharness: the foreign-harness relay, driver and adapters, offline.

Unit tests need nothing outside the repo. The end-to-end tests drive a real
outside harness against tests/fakes/scripted_engine.py and run only when
OPENBEAST_XH_ROOT names a harness root with that harness installed (the
layout in evals/xharness/adapters/__init__.py); otherwise they skip.
"""
from __future__ import annotations

import glob
import json
import os
import sys
import urllib.error
import urllib.request

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for _p in (os.path.join(REPO, "tests", "fakes"), os.path.join(REPO, "evals"),
           os.path.join(REPO, "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scripted_engine import ScriptedEngine  # noqa: E402
from xharness import drive  # noqa: E402
from xharness.adapters import UnitCtx, registry  # noqa: E402
from xharness.canary import Canary  # noqa: E402
from xharness.relay import EXHAUSTED_TURNS, EXHAUSTED_WALL, Relay, RelayPolicy  # noqa: E402


def _post(url: str, body: dict, headers: dict | None = None):
    req = urllib.request.Request(url + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


# --- RelayPolicy ---------------------------------------------------------------
def test_policy_forces_cap_thinking_model():
    pol = RelayPolicy(cap=8192, thinking="on", served_model="m", seed=7)
    out, changed = pol.apply({"model": "openai/x", "max_completion_tokens": 64000,
                              "reasoning_effort": "high", "n": 3,
                              "messages": [{"role": "user", "content": "hi"}]})
    assert out["max_tokens"] == 8192 and "max_completion_tokens" not in out
    assert out["chat_template_kwargs"] == {"enable_thinking": True}
    assert "reasoning_effort" not in out and "n" not in out
    assert out["model"] == "m" and out["seed"] == 7
    assert out["messages"] == [{"role": "user", "content": "hi"}]
    assert changed["harness_max_tokens"] == 64000
    assert changed["dropped"] == {"reasoning_effort": "high"}
    assert changed["harness_model"] == "openai/x"


def test_policy_thinking_unset_and_stream_usage():
    out, _ = RelayPolicy(cap=0, thinking=None).apply({"stream": True, "max_tokens": 5})
    assert "max_tokens" not in out and "chat_template_kwargs" not in out
    assert out["stream_options"] == {"include_usage": True}


def test_policy_drops_cap_spellings_and_harness_thinking():
    """Review U052-4: n_predict (llama-server prefers it over max_tokens) and the other cap spellings never
    reach the engine; with the switch unset, the harness's own ctk thinking knobs are dropped too."""
    out, changed = RelayPolicy(cap=100, thinking="on").apply(
        {"max_tokens": 50, "n_predict": 90000, "max_new_tokens": 7, "max_output_tokens": 8,
         "chat_template_kwargs": {"enable_thinking": False, "thinking_budget": 9, "x": 1}})
    assert out["max_tokens"] == 100
    assert not {"n_predict", "max_new_tokens", "max_output_tokens"} & set(out)
    assert changed["dropped_caps"] == {"n_predict": 90000, "max_new_tokens": 7, "max_output_tokens": 8}
    assert out["chat_template_kwargs"] == {"enable_thinking": True, "x": 1}
    assert changed["dropped_ctk"] == {"thinking_budget": 9} and changed["harness_enable_thinking"] is False
    out, changed = RelayPolicy(cap=100, thinking=None).apply(
        {"chat_template_kwargs": {"enable_thinking": True, "reasoning_budget": 4}})
    assert "chat_template_kwargs" not in out                  # empty after the drop: not sent at all
    assert changed["dropped_ctk"] == {"enable_thinking": True, "reasoning_budget": 4}
    out, _ = RelayPolicy(thinking=None).apply({"chat_template_kwargs": {"enable_thinking": True, "x": 1}})
    assert out["chat_template_kwargs"] == {"x": 1}
    for bad in ({"chat_template_kwargs": "x"}, {"stream": True, "stream_options": True}):
        with pytest.raises((TypeError, ValueError)):
            RelayPolicy().apply(bad)


def test_policy_rejects_bad_thinking():
    with pytest.raises(ValueError):
        RelayPolicy(thinking="maybe")


# --- Relay against the scripted engine -------------------------------------------
@pytest.fixture
def engine():
    eng = ScriptedEngine([{"text": "one"}, {"text": "two"}, {"text": "three"}])
    eng.start()
    yield eng
    eng.stop()


def test_relay_turn_budget_and_key(engine, tmp_path):
    relay = Relay(engine.url, RelayPolicy(cap=100, thinking="off", max_turns=2,
                                          served_model="scripted-model"),
                  str(tmp_path), api_key="real-key")
    relay.start()
    try:
        msgs = [{"role": "user", "content": "go"}]
        for want in ("one", "two"):
            st, body = _post(relay.url, {"model": "x", "messages": msgs},
                             {"Authorization": "Bearer harness-key"})
            assert st == 200 and body["choices"][0]["message"]["content"] == want
        st, body = _post(relay.url, {"model": "x", "messages": msgs})
        assert st == 400 and EXHAUSTED_TURNS in body["error"]["message"]
    finally:
        relay.stop()
    assert relay.exhausted == EXHAUSTED_TURNS
    s = relay.snapshot()
    assert s["iterations"] == 2 and s["refused"] == 1 and s["tokens_total"] > 0
    assert len(engine.requests) == 2          # the refused turn never reached the engine
    for r in engine.requests:
        assert r["max_tokens"] == 100
        assert r["chat_template_kwargs"] == {"enable_thinking": False}
        assert r["_headers"].get("Authorization") == "Bearer real-key"
    turns = [json.loads(x) for x in open(tmp_path / "relay.jsonl")]
    assert [t["kind"] for t in turns].count("turn") == 2
    assert json.load(open(tmp_path / "stats.json"))["iterations"] == 2
    assert "TOKENS: prompt=" in open(tmp_path / "relay.log").read()


def test_relay_bad_body_is_400_without_a_reservation(engine, tmp_path):
    """Review U052-3: a body the policy cannot apply is the harness's 400, before any turn is reserved."""
    relay = Relay(engine.url, RelayPolicy(max_turns=1), str(tmp_path))
    relay.start()
    try:
        for bad in ({"chat_template_kwargs": "x"}, {"stream": True, "stream_options": True},
                    {"tools": [{"function": "bash"}]}, {"tools": "bash"}):
            st, body = _post(relay.url, {"messages": [{"role": "user", "content": "go"}], **bad})
            assert st == 400 and "bad request" in body["error"]["message"], bad
            assert relay.inflight == 0, bad
        st, body = _post(relay.url, {"messages": [{"role": "user", "content": "go"}]})
        assert st == 200                                   # the one turn of the budget is still there
    finally:
        relay.stop()
    assert relay.snapshot()["iterations"] == 1 and len(engine.requests) == 1


class _ErrEngine:
    """An engine that answers every chat request with HTTP 500."""

    def __init__(self):
        import http.server
        import threading

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                data = b'{"error": {"message": "boom"}}'
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.mark.parametrize("upstream", ["ok", "error"])
def test_relay_settles_once_when_the_harness_hangs_up(upstream, engine, tmp_path, monkeypatch):
    """Review U052-2: a harness that hung up before a whole reply (non-stream, or an engine error) is written is
    logged harness_disconnected. The reservation is settled exactly once (inflight back to 0, not -1), and a reply
    the engine produced is still a turn, never an upstream error."""
    from xharness import relay as relay_mod
    err = _ErrEngine() if upstream == "error" else None
    relay = Relay(err.url if err else engine.url, RelayPolicy(max_turns=1), str(tmp_path))

    def hung_up(self, *a, **k):
        raise BrokenPipeError(32, "Broken pipe")
    monkeypatch.setattr(relay_mod._Handler, "end_headers", hung_up, raising=False)
    relay.start()
    try:
        with pytest.raises(Exception):  # noqa: B017 - the connection just closes
            _post(relay.url, {"messages": [{"role": "user", "content": "go"}]})
    finally:
        relay.stop()
        if err:
            err.stop()
    s = relay.snapshot()
    assert relay.inflight == 0
    rows = [json.loads(x) for x in open(tmp_path / "relay.jsonl")]
    assert [r["kind"] for r in rows if r["kind"] == "harness_disconnected"] == ["harness_disconnected"]
    if upstream == "ok":
        assert s["iterations"] == 1 and s["upstream_errors"] == 0
    else:
        assert s["iterations"] == 0 and s["upstream_errors"] == 1


def test_relay_wall_refusal(engine, tmp_path):
    relay = Relay(engine.url, RelayPolicy(deadline=1.0), str(tmp_path))
    relay.start()
    try:
        st, body = _post(relay.url, {"messages": [{"role": "user", "content": "go"}]})
    finally:
        relay.stop()
    assert st == 400 and EXHAUSTED_WALL in body["error"]["message"]
    assert engine.requests == []


def test_relay_streams_and_withholds_usage(engine, tmp_path):
    relay = Relay(engine.url, RelayPolicy(cap=100, thinking=None), str(tmp_path))
    relay.start()
    try:
        req = urllib.request.Request(relay.url + "/chat/completions", data=json.dumps(
            {"stream": True, "messages": [{"role": "user", "content": "go"}]}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode()
    finally:
        relay.stop()
    chunks = [json.loads(x[6:]) for x in raw.split("\n") if x.startswith("data: {")]
    assert "".join((c["choices"][0]["delta"].get("content") or "") for c in chunks
                   if c.get("choices")) == "one"
    assert not any("usage" in c and not c.get("choices") for c in chunks)
    assert relay.snapshot()["tokens_total"] > 0       # the relay still counted it


def test_relay_late_settle_after_unit_teardown(tmp_path, capsys):
    import shutil
    unit = tmp_path / "unit"
    relay = Relay("http://127.0.0.1:1/v1", RelayPolicy(max_turns=5), str(unit))
    assert relay.reserve() is None
    assert relay.settle(True, {"model": "m"}, {"prompt_tokens": 3, "completion_tokens": 4}) == 1
    st = json.load(open(unit / "stats.json"))        # normal case still writes
    assert st["iterations"] == 1 and st["tokens_total"] == 7
    assert "[iter 1/5]" in open(unit / "relay.log").read()
    assert not (unit / "stats.json.tmp").exists()
    shutil.rmtree(unit)                               # the unit hit its wall and was torn down
    assert relay.reserve() is None
    assert relay.settle(True, {"model": "m"}, {"prompt_tokens": 1, "completion_tokens": 1}) == 2
    relay.settle(False)
    relay.log({"kind": "turn", "turn": 2})
    assert not unit.exists()                          # never recreated
    assert relay.snapshot()["iterations"] == 2        # the counters still moved
    assert "unit dir gone" in capsys.readouterr().err


def test_relay_concurrent_settles_share_no_tmp(tmp_path, monkeypatch):
    # XH_OMP_DS1214D_C32, 163_bigint_divmod_a: two requests settling at once both wrote
    # stats.json.tmp and the second os.replace found it gone (FileNotFoundError in the
    # handler thread) with the unit dir intact. Writes are serialized now, and the last
    # file written carries every settled turn.
    import threading
    import time as _time
    from xharness import relay as relay_mod
    real_replace = relay_mod.os.replace
    def slow_replace(a, b):
        _time.sleep(0.02)                             # widen the window the race needed
        return real_replace(a, b)
    monkeypatch.setattr(relay_mod.os, "replace", slow_replace)
    unit = tmp_path / "unit"
    relay = Relay("http://127.0.0.1:1/v1", RelayPolicy(max_turns=50), str(unit))
    errs, n = [], 8
    for _ in range(n):
        assert relay.reserve() is None
    def one():
        try:
            relay.settle(True, {"model": "m"}, {"prompt_tokens": 1, "completion_tokens": 1})
        except Exception as e:                        # noqa: BLE001 - the regression is any raise
            errs.append(e)
    ts = [threading.Thread(target=one) for _ in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errs == []
    st = json.load(open(unit / "stats.json"))
    assert st["iterations"] == n and st["tokens_total"] == 2 * n
    assert not (unit / "stats.json.tmp").exists()


# --- canary ------------------------------------------------------------------------
def test_canary_records_proxied_request():
    c = Canary()
    c.start()
    try:
        env = c.env()
        assert env["HTTPS_PROXY"] == env["http_proxy"] == c.url
        assert "127.0.0.1" in env["NO_PROXY"]
        op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": c.url}))
        with pytest.raises(urllib.error.HTTPError) as e:
            op.open("http://example.invalid/phone-home", timeout=10)
        assert e.value.code == 403
    finally:
        c.stop()
    assert [h["host"] for h in c.snapshot()] == ["example.invalid"]


# --- driver helpers ------------------------------------------------------------
def test_relocate_rewrites_eval_paths(tmp_path):
    t = {"id": "x", "task": "Create /tmp/eval_bs/bs.py", "dest": "/private/tmp/eval_bs/bs.py",
         "validate": ["python3 /tmp/eval_bs/check.py", "ls /var/tmp/eval_keep"]}
    out = drive.relocate(t, str(tmp_path))
    assert out["task"] == f"Create {tmp_path}/eval_bs/bs.py"
    assert out["dest"] == f"{tmp_path}/eval_bs/bs.py"
    assert out["validate"][1] == "ls /var/tmp/eval_keep"   # not a /tmp/eval path
    assert out["id"] == "x" and out["_relocated"] == str(tmp_path)


def test_harness_env_is_an_allowlist(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENBEAST_API_KEY", "secret")
    monkeypatch.setenv("HF_TOKEN", "secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    env = drive.harness_env(str(tmp_path), {"X_EXTRA": "1"}, "tag123", None)
    assert not [k for k in env if "KEY" in k or "TOKEN" in k or "SECRET" in k]
    assert "secret" not in env.values()
    assert env["HOME"] == os.path.join(str(tmp_path), "home")
    assert env["XDG_CONFIG_HOME"].startswith(str(tmp_path))
    assert env["OPENBEAST_EVAL"] == "1" and env["X_EXTRA"] == "1"


def test_harness_env_gives_cargo_a_private_home(tmp_path, monkeypatch):
    """Review U052-7: CARGO_HOME is a per-unit dir (config copied, never credentials), and neither toolchain
    home is a writable cache under the Linux seal; RUSTUP_HOME is read-only."""
    real = tmp_path / "cargo"
    real.mkdir()
    (real / "config.toml").write_text("[net]\noffline = true\n")
    (real / "credentials.toml").write_text("token = 'x'\n")
    monkeypatch.setenv("CARGO_HOME", str(real))
    state = tmp_path / "state"
    env = drive.harness_env(str(state), {}, "tag", None)
    assert env["CARGO_HOME"] == os.path.join(str(state), "cargo")
    assert (state / "cargo" / "config.toml").read_text().startswith("[net]")
    assert not (state / "cargo" / "credentials.toml").exists()
    assert "CARGO_HOME" not in drive.LINUX_CACHE_VARS and "RUSTUP_HOME" not in drive.LINUX_CACHE_VARS
    assert drive.LINUX_READ_VARS == ("RUSTUP_HOME",)


def test_linux_grants_refuse_a_write_grant_in_the_eval_prefix(tmp_path, monkeypatch):
    prefix = tmp_path / "openbeast-eval"
    (prefix / "cargo").mkdir(parents=True)
    monkeypatch.setenv("OPENBEAST_EVAL_PREFIX", str(prefix))
    monkeypatch.setattr(seal, "sealed_roots", lambda: [])
    with pytest.raises(seal.SealError, match="eval toolchain prefix"):
        seal.linux_grants([], [str(prefix / "cargo")])
    ro, _ = seal.linux_grants([str(prefix)], [str(tmp_path / "state")])    # reading it is fine
    assert os.path.realpath(str(prefix)) in ro


def test_no_seal_needs_the_test_env_on_every_platform(tmp_path, monkeypatch):
    """Review U052-6: --no-seal is refused without OPENBEAST_XH_TEST, Linux included."""
    monkeypatch.delenv("OPENBEAST_XH_TEST", raising=False)
    for plat in ("linux", "darwin"):
        monkeypatch.setattr(drive.sys, "platform", plat)
        with pytest.raises(SystemExit, match="tests only"):
            drive.main(["--adapter", "mini_tool", "--base-url", "http://127.0.0.1:9/v1", "--served-model", "m",
                        "--model-name", "m xh", "--harness-root", str(tmp_path), "--out", str(tmp_path / "o"),
                        "--no-seal"])


def test_seal_is_checked_once_before_any_unit(tmp_path, monkeypatch):
    """Review U052-5: a host without the seal is refused in main(), before the adapter or any unit runs."""
    monkeypatch.setattr(seal, "seal_kind", lambda: None)
    monkeypatch.setattr(drive, "registry", lambda: pytest.fail("reached the adapter"))
    with pytest.raises(SystemExit, match="integrity seal is unavailable"):
        drive.main(["--adapter", "mini_tool", "--base-url", "http://127.0.0.1:9/v1", "--served-model", "m",
                    "--model-name", "m xh", "--harness-root", str(tmp_path), "--out", str(tmp_path / "o")])


def test_a_unit_that_fails_before_the_harness_leaks_nothing(tmp_path, monkeypatch):
    """Review U052-5: an exception between the relay's start and the harness's launch (here the adapter's
    build) stops the relay, cleans the fixture and removes the unit's state dir."""
    a = drive.build_parser().parse_args(["--adapter", "mini_tool", "--base-url", "http://127.0.0.1:9/v1",
                                         "--served-model", "m", "--model-name", "m xh",
                                         "--harness-root", str(tmp_path / "root"), "--out", str(tmp_path / "o"),
                                         "--relocate-root", str(tmp_path / "reloc"), "--no-canary"])
    for k, v in (("cap", 8192), ("thinking", "on"), ("turns_per_wall_s", 0), ("wall_scale", 1.0), ("jobs", 1)):
        setattr(a, k, v)
    monkeypatch.setattr(drive.tempfile, "tempdir", str(tmp_path))
    d = drive.Drive(a)
    cleaned = []
    monkeypatch.setattr(drive.R, "run_cleanup", lambda task, log=None: cleaned.append(task["id"]))
    monkeypatch.setattr(drive.R, "run_setup", lambda task, log=None: True)

    def boom(ctx):
        raise RuntimeError("build failed")
    monkeypatch.setattr(d.adapter, "build", boom)
    task = {"id": "u1", "task": "Create /tmp/eval_u1/a.py", "difficulty": "easy", "max_iter": 3,
            "_max_wall_s": 60.0}
    with pytest.raises(RuntimeError, match="build failed"):
        d.run_unit("u1", task)
    assert d._live == {}
    assert glob.glob(str(tmp_path / "ob-xh-u1-*")) == []             # the state dir is gone
    assert cleaned == ["u1", "u1"]                                    # before setup, and after the failure
    assert "TOKENS: prompt=0" in open(tmp_path / "o" / "units" / "u1" / "relay.log").read()   # relay stopped


def test_header_stamps_era_and_marks_unsealed(tmp_path, monkeypatch):
    """Review U036-6 / U052-6 / C02-12: the grader's era under harness.era (the key native rows use), a
    top-level unsealed flag on a --no-seal run, and seal_signals_scoped (None off Linux)."""
    import cache
    a = drive.build_parser().parse_args(["--adapter", "omp", "--base-url", "http://127.0.0.1:9/v1",
                                         "--served-model", "m", "--model-name", "m xh",
                                         "--harness-root", str(tmp_path), "--out", str(tmp_path / "o")])
    a.cap, a.thinking, a.jobs, a.wall_scale, a.turns_per_wall_s = 8192, "on", 1, 1.0, 15.0
    ad = registry()["omp"]
    h = drive.header(a, ad, [])
    assert h["harness"]["era"] == cache.current_era() and "unsealed" not in h
    if not sys.platform.startswith("linux"):
        assert h["harness"]["seal_signals_scoped"] is None
    a.no_seal = True
    h = drive.header(a, ad, [])
    assert h["unsealed"] is True and h["harness"]["sealed"] is False


def test_positional_prompt_adapters_refuse_a_dash_task(tmp_path, monkeypatch):
    """Review U053-12: omp and opencode take the task text as a bare argument after their options; a text
    that starts with '-' is refused before the run instead of being read as a flag."""
    assert registry()["omp"].positional_prompt and registry()["opencode"].positional_prompt
    assert not registry()["mini_tool"].positional_prompt          # mini passes it as -t's value
    monkeypatch.setattr(seal, "seal_kind", lambda: "test")
    ad = registry()["omp"]
    monkeypatch.setattr(ad, "problem", lambda root: None)
    monkeypatch.setattr(drive, "registry", lambda: {"omp": ad})
    monkeypatch.setattr(drive, "load_units", lambda suite, ids: [("u1", {"task": "- list the files"})])
    with pytest.raises(SystemExit, match="flag: u1"):
        drive.main(["--adapter", "omp", "--base-url", "http://127.0.0.1:9/v1", "--served-model", "m",
                    "--model-name", "m xh", "--harness-root", str(tmp_path), "--out", str(tmp_path / "o")])


def test_model_name_must_mark_reference(tmp_path):
    with pytest.raises(SystemExit):
        drive.main(["--adapter", "mini_tool", "--base-url", "http://127.0.0.1:9/v1",
                    "--served-model", "m", "--model-name", "plain-name",
                    "--harness-root", str(tmp_path), "--out", str(tmp_path / "o")])


def test_arms_fill_unset_flags_only():
    arms = json.load(open(drive.ARMS_PATH))["arms"]
    assert {a["args"]["adapter"] for a in arms} <= set(registry())
    a = drive.build_parser().parse_args(["--arm", "XH_MINI_TEXT", "--jobs", "2"])
    drive.apply_arm(a)
    assert a.adapter == "mini_text" and a.cap == 8192 and a.thinking == "on"
    assert a.jobs == 2                       # the command line wins
    assert a.base_url is None                # never from the arm file


# --- seal: no name resolution, loopback by IP still open (macOS) -------------------
_DNS_PROBE = r"""
import socket, sys
out = {}
try:
    socket.getaddrinfo(sys.argv[1], 443, proto=socket.IPPROTO_TCP)
    out["public"] = "resolved"
except OSError as e:
    out["public"] = "fail: %s" % e
try:
    out["localhost"] = sorted({a[4][0] for a in socket.getaddrinfo("localhost", 80, proto=socket.IPPROTO_TCP)})
except OSError as e:
    out["localhost"] = "fail: %s" % e
s = socket.create_connection(("127.0.0.1", int(sys.argv[2])), timeout=5)
s.sendall(b"ping")
out["loopback"] = s.recv(4).decode()
s.close()
print(__import__("json").dumps(out))
"""


@pytest.mark.skipif(sys.platform != "darwin", reason="the kernel seal is macOS only (sandbox-exec)")
def test_seal_denies_dns_keeps_loopback(tmp_path):
    import socket
    import subprocess
    import threading

    from xharness import seal
    prefix = seal.seal_prefix()
    if not prefix:
        pytest.skip("sandbox-exec unusable here")
    assert seal.DNS_DENY in prefix[2]
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def echo():
        c, _ = srv.accept()
        c.sendall(c.recv(4))
        c.close()
    t = threading.Thread(target=echo, daemon=True)
    t.start()
    probe = tmp_path / "probe.py"
    probe.write_text(_DNS_PROBE)
    # A real public name (it resolves unsealed on a connected host; the
    # resolver's cache lives in mDNSResponder, which the seal closes too).
    name = "example.com"
    r = subprocess.run(prefix + [sys.executable, "-I", str(probe), name, str(srv.getsockname()[1])],
                       capture_output=True, text=True, timeout=60)
    srv.close()
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["public"].startswith("fail"), out          # the resolver is closed
    assert "127.0.0.1" in out["localhost"], out           # localhost still answers locally
    assert out["loopback"] == "ping", out                 # the relay's path stays open

# --- adapters --------------------------------------------------------------------
def _ctx(tmp_path) -> UnitCtx:
    return UnitCtx(uid="u1", task_text="Create /tmp/eval_x/a.py", relay_url="http://127.0.0.1:1/v1",
                   served_model="m", max_iter=12, wall_s=600.0, cap=8192, thinking="on",
                   workdir="/tmp", state_dir=str(tmp_path / "state"), unit_dir=str(tmp_path / "unit"),
                   harness_out=str(tmp_path / "out"), harness_root=str(tmp_path / "root"))


def test_registry_and_missing_install(tmp_path):
    reg = registry()
    assert sorted(reg) == ["mini_text", "mini_tool", "omp", "omp198", "opencode"]
    for name, ad in reg.items():
        assert ad.problem(str(tmp_path)), name           # nothing installed there
        ident = ad.identity(str(tmp_path))
        assert ident["version"] == ad.pin()["version"]


def test_platform_keyed_pins(tmp_path, monkeypatch):
    """Review U053-10: a binary is checked against THIS platform's pin only; another platform's pinned
    binary, or a platform with no pin, is refused before any unit."""
    from xharness import adapters as A
    assert A.platform_key("darwin", "arm64") == "darwin-arm64"
    assert A.platform_key("linux", "x86_64") == "linux-x64" and A.platform_key("linux", "aarch64") == "linux-arm64"
    b = tmp_path / "bin"
    b.write_bytes(b"x")
    h = A.sha256_file(str(b))
    here = A.platform_key()
    other = "linux-x64" if here != "linux-x64" else "darwin-arm64"
    assert A.pin_problem(str(b), {"sha256": {here: h}}) is None
    assert "is not" in A.pin_problem(str(b), {"sha256": {here: "0" * 64, other: h}})
    assert A.pin_problem(str(b), {"sha256": {other: h}}) == f"no pinned build for {here} (pins.json)"


def _fake_mini_venv(root, lock: dict, **override):
    ad = registry()["mini_tool"]
    venv = os.path.join(ad.install_dir(str(root)), "venv")
    os.makedirs(os.path.join(venv, "bin"))
    open(os.path.join(venv, "bin", "python"), "w").close()
    site = os.path.join(venv, "lib", "python3.12", "site-packages")
    os.makedirs(os.path.join(site, "minisweagent"))
    with open(os.path.join(site, "minisweagent", "__init__.py"), "w") as f:
        f.write(f'__version__ = "{ad.pin()["version"]}"\n')
    for name, ver in {**lock, "pip": "26.0", **override}.items():
        if ver is not None:
            os.makedirs(os.path.join(site, f"{name.replace('-', '_')}-{ver}.dist-info"))
    return ad


def test_mini_checks_and_records_the_dependency_set(tmp_path):
    """Review U053-11: the mini venv must hold exactly mini-requirements.lock (installer tools aside), and its
    identity records litellm and a hash of the resolved set."""
    from xharness.adapters import mini
    lock = mini.lock_pins(registry()["mini_tool"].lock_path())
    assert lock["mini-swe-agent"] == registry()["mini_tool"].pin()["version"] and "litellm" in lock
    ad = _fake_mini_venv(tmp_path / "ok", lock)
    assert ad.problem(str(tmp_path / "ok")) is None
    ident = ad.identity(str(tmp_path / "ok"))
    assert ident["litellm"] == lock["litellm"] and len(ident["deps_sha256"]) == 64
    ad = _fake_mini_venv(tmp_path / "drift", lock, litellm="0.0.1", requests=None)
    prob = ad.problem(str(tmp_path / "drift"))
    assert "litellm 0.0.1 (lock" in prob and "requests missing" in prob
    assert ad.identity(str(tmp_path / "drift"))["deps_sha256"] != ident["deps_sha256"]
    ad = _fake_mini_venv(tmp_path / "extra", lock, evil="1.0")
    assert "evil 1.0 (not in the lock)" in ad.problem(str(tmp_path / "extra"))


def test_omp_versions_are_separate_pins_and_dirs(tmp_path):
    """XH_OMP198_* run omp 19.8.14 (the length-stop fix); the older omp arms keep 19.7.1."""
    reg = registry()
    old, new = reg["omp"], reg["omp198"]
    assert old.pin()["version"] == "19.7.1" and new.pin()["version"] == "19.8.14"
    assert old.install_dir("/r") == "/r/omp-19.7.1" and new.install_dir("/r") == "/r/omp-19.8.14"
    assert not set(old.pin()["sha256"].values()) & set(new.pin()["sha256"].values())
    assert new.identity(str(tmp_path))["external"] == "omp"
    arms = {a["id"]: a["args"] for a in json.load(open(drive.ARMS_PATH))["arms"]}
    for old_id, new_id in (("XH_OMP_DS1214D", "XH_OMP198_DS1214D"), ("XH_OMP_Q4", "XH_OMP198_Q4"),
                           ("XH_OMP_Q4_C32", "XH_OMP198_Q4_C32")):
        a, b = dict(arms[old_id]), dict(arms[new_id])
        assert a.pop("adapter") == "omp" and b.pop("adapter") == "omp198" and a == b, new_id


@pytest.mark.parametrize("name", ["mini_tool", "mini_text", "opencode", "omp", "omp198"])
def test_adapter_spec_uses_relay_and_dummy_key(name, tmp_path):
    for d in ("state", "unit", "out", "root"):
        os.makedirs(tmp_path / d, exist_ok=True)
    spec = registry()[name].build(_ctx(tmp_path))
    blob = json.dumps({"argv": spec.argv, "env": spec.env})
    assert "secret" not in blob
    assert not [k for k in spec.env if "TOKEN" in k.upper()]
    assert spec.argv and spec.cwd


# --- end to end (real harness, scripted engine) -----------------------------------
HELLO = [{"bash": "cat > @ROOT@/eval_hello.py <<'EOF2'\ndef greet(name):\n"
                  "    return f'Hello, {name}!'\nEOF2", "reasoning": "write the file"},
         {"bash": "python3 -c \"import sys; sys.path.insert(0, '@ROOT@'); import eval_hello; "
                  "print(eval_hello.greet('World'))\""},
         {"done": "done"}]


@pytest.mark.parametrize("name", ["mini_tool", "mini_text", "opencode", "omp", "omp198"])
def test_e2e_scripted(name, tmp_path):
    root = os.environ.get("OPENBEAST_XH_ROOT")
    if not root:
        pytest.skip("OPENBEAST_XH_ROOT not set (no outside harness installed)")
    prob = registry()[name].problem(root)
    if prob:
        pytest.skip(f"{name}: {prob}")
    reloc = tmp_path / "reloc"
    unit = "01_create_file"
    eng = ScriptedEngine([{k: (v.replace("@ROOT@", str(reloc / unit)) if isinstance(v, str) else v)
                           for k, v in s.items()} for s in HELLO])
    eng.start()
    try:
        rc = drive.main(["--adapter", name, "--base-url", eng.url, "--served-model", "scripted-model",
                         "--model-name", f"scripted xh-{name}", "--suite", "none", "--units", unit,
                         "--jobs", "1", "--harness-root", root, "--out", str(tmp_path / "out"),
                         "--relocate-root", str(reloc)])
    finally:
        eng.stop()
    assert rc == 0
    res = json.load(open(glob.glob(str(tmp_path / "out" / "eval-*.json"))[0]))
    row = res["tasks"][0]
    assert res["harness"]["reference_row"] and res["harness"]["never_ranked"]
    assert row["relocated"] and row["xharness"]["end"] == "exit"
    assert row["passed"], row["validation_output"]
    if not name.startswith("omp"):     # omp's startup lookups are known (see adapters/omp.py)
        assert row["xharness"]["canary_hits"] == []


# Four reasoning-only capped replies, never more than two in a row: omp 19.7.1 counts them
# across the tool turn between and gives up at the fourth (the bug we reported upstream,
# can1357/oh-my-pi#23861); 19.8.14 (PR #23962) clears the count on the delivered tool turn.
_CAPPED = {"think": "still reasoning about the task", "finish_reason": "length"}
LENGTH_STOPS = [_CAPPED, _CAPPED, {"bash": "echo probe"}, _CAPPED, _CAPPED] + HELLO
LENGTH_STOPS_IN_A_ROW = [_CAPPED] * 4 + HELLO          # the cap itself still holds in 19.8.14


@pytest.mark.parametrize("name,script,gives_up", [("omp", LENGTH_STOPS, True),
                                                  ("omp198", LENGTH_STOPS, False),
                                                  ("omp198", LENGTH_STOPS_IN_A_ROW, True)])
def test_omp_length_stop_counter(name, script, gives_up, tmp_path):
    root = os.environ.get("OPENBEAST_XH_ROOT")
    if not root:
        pytest.skip("OPENBEAST_XH_ROOT not set (no outside harness installed)")
    prob = registry()[name].problem(root)
    if prob:
        pytest.skip(f"{name}: {prob}")
    reloc = tmp_path / "reloc"
    unit = "01_create_file"
    eng = ScriptedEngine([{k: (v.replace("@ROOT@", str(reloc / unit)) if isinstance(v, str) else v)
                           for k, v in s.items()} for s in script])
    eng.start()
    try:
        rc = drive.main(["--adapter", name, "--base-url", eng.url, "--served-model", "scripted-model",
                         "--model-name", f"scripted xh-{name}", "--suite", "none", "--units", unit,
                         "--jobs", "1", "--harness-root", root, "--out", str(tmp_path / "out"),
                         "--relocate-root", str(reloc)])
    finally:
        eng.stop()
    assert rc == 0
    row = json.load(open(glob.glob(str(tmp_path / "out" / "eval-*.json"))[0]))["tasks"][0]
    stdout = "".join(open(p, errors="replace").read()
                     for p in glob.glob(str(tmp_path / "out" / "**" / "harness.stdout"), recursive=True))
    assert ("Length-stop recovery gave up" in stdout) == gives_up
    assert row["passed"] == (not gives_up), row["validation_output"]


# --- the Linux seal (Landlock) ------------------------------------------------------
from xharness import linux_seal, seal  # noqa: E402


def test_linux_grants_leave_the_tree_out_and_refuse_overlap(tmp_path, monkeypatch):
    """The rig XH container fix: the grader needs the tree, the harness must not see it."""
    tree = "/srv/ob-run-tree"                            # as on the rig: the tree outside /tmp
    monkeypatch.setattr(seal, "sealed_roots", lambda: [tree + "/evals", tree + "/tests"])
    ro, rw = seal.linux_grants([str(tmp_path / "hroot")], [str(tmp_path / "state")])
    for p in ro + rw:
        assert not p.startswith(tree), p
        assert p not in ("/", "/home", "/mnt", "/root", "/srv", "/Users")
    assert os.path.realpath("/tmp") in rw and os.path.realpath(str(tmp_path / "hroot")) in ro
    for bad_ro, bad_rw in (([tree], []), ([], [tree + "/evals/tasks"]),
                           (["/"], []), ([], ["/srv/other-clone/evals/refs"])):
        with pytest.raises(seal.SealError):
            seal.linux_grants(bad_ro, bad_rw)


def test_linux_seal_argv_parsing():
    assert linux_seal.parse(["--ro", "/a", "--rw", "/b", "--oom-score-adj", "900", "--", "x", "--ro"]) \
        == (["/a"], ["/b"], 900, ["x", "--ro"])
    with pytest.raises(SystemExit):
        linux_seal.parse(["--ro", "/a", "x"])
    assert linux_seal.handled_fs(1) & linux_seal.FS["refer"] == 0
    assert linux_seal.handled_fs(5) & linux_seal.FS["ioctl"]


@pytest.mark.skipif(linux_seal.abi() < 1, reason="needs Linux with Landlock (the rig's eval container)")
def test_linux_seal_hides_the_tree_from_find(tmp_path, monkeypatch):
    """`find /` under the seal lists no path of the run tree, cat cannot read it, and the
    harness's own /tmp works."""
    # ~/.claude is a sealed root, and Landlock cannot deny a directory inside a granted
    # one, so linux_grants refuses (rightly) when HOME sits under a write grant: the rig's
    # test container runs with HOME=/tmp/home. What this test pins is the run tree, so
    # there HOME moves outside the grants; a host whose HOME is elsewhere keeps its own.
    claude = os.path.realpath(os.path.join(os.path.expanduser("~"), ".claude"))
    if any(seal._inside(claude, os.path.realpath(g)) for g in seal.LINUX_RW):
        monkeypatch.setenv("HOME", "/nonexistent-openbeast-test-home")
    # The probe runs the BASE interpreter, granted read on its own prefix: sys.executable may
    # be a venv outside the grants (the rig's test container: /uv-cache/...), whose
    # pyvenv.cfg the sealed child cannot read, so Python died in site before the probe ran.
    py = os.path.realpath(sys.executable)
    pre = seal.linux_prefix([sys.base_prefix], [str(tmp_path)])
    assert pre and pre[-1] == "--"
    probe = ("import os, subprocess, sys\n"
             f"repo = {REPO!r}\n"
             "out = subprocess.run(['find', '/', '-path', '/proc', '-prune', '-o', '-path', '/sys',"
             " '-prune', '-o', '-print'], capture_output=True, text=True).stdout.splitlines()\n"
             "leak = [x for x in out if x.startswith(repo) or '/evals/refs' in x or '/evals/tasks' in x]\n"
             "assert not leak, leak[:5]\n"
             "for p in (os.path.join(repo, 'evals', 'README.md'), repo):\n"
             "    try:\n"
             "        open(p).read() if p.endswith('.md') else os.listdir(p)\n"
             "        sys.exit('readable: ' + p)\n"
             "    except PermissionError:\n"
             "        pass\n"
             f"open({str(tmp_path / 'ok')!r}, 'w').write('x')\n"
             "print('SEALED', len(out))\n")
    import subprocess
    r = subprocess.run(pre + [py, "-I", "-c", probe], capture_output=True, text=True,
                       timeout=600)
    assert r.returncode == 0 and "SEALED" in r.stdout, r.stdout[-2000:] + r.stderr[-2000:]
    assert (tmp_path / "ok").read_text() == "x"


def test_opencode_gets_the_pinned_ripgrep_in_its_own_bin_dir(tmp_path, monkeypatch):
    from xharness.adapters import opencode as oc
    root = tmp_path / "root"
    (root / "ripgrep-15.1.0").mkdir(parents=True)
    (root / "ripgrep-15.1.0" / "rg").write_bytes(b"#!/bin/sh\necho rg\n")
    for d in ("state", "unit", "out"):
        os.makedirs(tmp_path / d, exist_ok=True)
    ad = registry()["opencode"]
    assert ad.ripgrep(str(root)) is None                 # not the pinned bytes: not used
    pin = dict(oc.pins())
    from xharness.adapters import platform_key
    pin["ripgrep"] = dict(pin["ripgrep"], sha256={platform_key(): oc.sha256_file(str(root / "ripgrep-15.1.0" / "rg"))})
    monkeypatch.setattr(oc, "pins", lambda: pin)
    spec = ad.build(_ctx(tmp_path))
    placed = tmp_path / "state" / "xdg" / "cache" / "opencode" / "bin" / "rg"
    assert spec.notes["ripgrep"] == str(placed) and os.access(placed, os.X_OK)
    assert "PATH" not in spec.env                        # the agent's shell gets no rg


def test_invalid_events_keep_process_result(tmp_path):
    from types import SimpleNamespace
    from xharness.adapters.omp import OmpAdapter
    from xharness.adapters.opencode import OpenCodeAdapter
    ctx = SimpleNamespace(unit_dir=str(tmp_path))
    (tmp_path / "harness.stdout").write_text('{"type":[]}\ninvalid\n{"type":"message_end","message":[3]}\n{"type":"ok"}\n')
    for adapter, count in [(OmpAdapter, 3), (OpenCodeAdapter, 2)]:
        result = adapter.end_state(None, ctx, 7)
        assert result["events"]["ok"] == 1 and result["exit_code"] == 7
        assert result["malformed"] == count


@pytest.mark.parametrize("suite", ["v5", "_lost-test"])
def test_v5_requires_and_records_proof_before_foreign_harness(monkeypatch, tmp_path, suite):
    ad = registry()["mini_tool"]
    monkeypatch.setattr(drive.seal, "seal_kind", lambda: "test")
    monkeypatch.setattr(drive, "registry", lambda: {"mini_tool": ad})
    monkeypatch.setattr(ad, "problem", lambda root: None)
    monkeypatch.setattr(drive, "load_units", lambda suite, ids: [])
    monkeypatch.setattr(drive.M, "load_manifest", lambda name: {"suite": "v5"})
    monkeypatch.setattr(drive.R, "toolchain_pins", lambda: {"cc": "test"})
    monkeypatch.setattr(drive.R, "_install_signal_reaper", lambda: None)
    out = tmp_path / "out"
    args = ["--adapter", "mini_tool", "--base-url", "http://127.0.0.1:9/v1",
            "--served-model", "m", "--harness-root", str(tmp_path), "--out", str(out),
            "--suite", suite]

    def refuse(pins):
        assert pins == {"cc": "test"}
        raise SystemExit("proof unavailable")

    monkeypatch.setattr(drive.host_proof, "require", refuse)
    with pytest.raises(SystemExit, match="proof unavailable"):
        drive.main(args)
    assert not out.exists()

    monkeypatch.setattr(drive.host_proof, "require", lambda pins: "test-receipt")
    monkeypatch.setattr(drive, "header", lambda *a: {"summary": {"passed": 0, "total": 0}})
    assert drive.main(args) == 0
    result = json.loads(next(out.glob("eval-*.json")).read_text())
    assert result["evaluator_proof"] == "test-receipt"
    assert result["validator_revision"] == "v5.1"
