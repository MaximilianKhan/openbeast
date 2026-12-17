"""The turn-economy hint pack (OPENBEAST_TURN_HINT_PACK=1, arm Q4_T2_turnhint,
2026-12-17).

Pinned here:

  1. The pack bytes are frozen (sha pinned here and in pack_context, checked
     at run start) and name no v5 unit.
  2. What it claims is what the runner does: every call of one reply runs in
     one turn (the test drives agents/runner.py with three calls in reply 1
     and task_done in reply 2 at max_iter=2).
  3. packs_flag: off, every file and the component are exactly as before;
     algo alone is byte-identical to the pre-hint behaviour; the hint goes
     last to every unit and moves only its own component; without packs, or
     with edited bytes, the run stops.
  4. Not an era change: the harness fingerprint matches evals/HARNESS_VERSION
     and packs_flag is not a fingerprinted function.
  5. The campaign arm is Q4_T2 plus one switch.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))
sys.path.insert(0, str(ROOT / "evals"))

#: Never edit this pin to make a test pass: an edited hint is a new file.
HINT_SHA256 = "aa7865b7b0eefc5c030d7c68a072254a7035238cc4090fb66be1d48cdbf0ba4b"
ALGO_SHA256 = "6c5324007750c44091a03c98cfef813cac0f3e576f982beb8908c0732e2ac09d"


def _hint():
    from lang import pack_context as PC
    return PC, (ROOT / "agents" / "packs" / PC.TURN_HINT_PACK_FILE).read_bytes()


def test_the_hint_pack_is_frozen_and_pinned():
    PC, data = _hint()
    assert PC.TURN_HINT_PACK_FILE == "turn-hint-v1.md"
    assert hashlib.sha256(data).hexdigest() == HINT_SHA256 == PC.TURN_HINT_PACK_SHA256
    assert PC.turn_hint_pack_problem(data) is None
    assert "frozen" in PC.turn_hint_pack_problem(data + b" ")
    assert HINT_SHA256 in (ROOT / "evals" / "CHANGELOG.md").read_text()
    camp = (ROOT / "evals" / "campaigns" / "v5-thinking-first.json").read_text()
    assert HINT_SHA256 in camp


def test_the_hint_names_no_v5_unit_and_is_short():
    _, data = _hint()
    text = data.decode().lower()
    suite = json.loads((ROOT / "evals" / "suites" / "v5.json").read_text())
    nouns = {w.lower() for u in suite["units"] for w in u["id"].split("_")[1:]
             if len(w) >= 3 and not w.isdigit()}
    # "budget" (a v5 unit's noun) is the runner's own wording: budget_line
    # tells every unit "Turn budget: you have N tool turns".
    hits = (nouns & set(re.findall(r"[a-z0-9]+", text))) - {"budget"}
    assert not hits, hits
    assert len(data) / 4 <= 250                       # well under the algo pack's ~400
    for needle in ("one reply", "task_done", "output", "next"):
        assert needle in text


# --- 2. the claim is the runner's behaviour --------------------------------------------------


class _Client:
    def __init__(self, script):
        self.script = list(script)
        self.chat = self
        self.completions = self
        self.n = 0

    def create(self, model, messages, tools, temperature, **kw):
        self.n += 1
        return self.script.pop(0)


def _reply(calls):
    tcs = [type("T", (), {"id": f"c{i}", "function": type("F", (), {
        "name": n, "arguments": json.dumps(a)})()})() for i, (n, a) in enumerate(calls)]
    msg = type("M", (), {"content": "", "tool_calls": tcs})()
    usage = type("U", (), {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})()
    return type("R", (), {"choices": [type("C", (), {"message": msg, "finish_reason": "tool_calls"})()],
                          "usage": usage, "model": "m"})()


def test_several_calls_in_one_reply_cost_one_turn(tmp_path, monkeypatch):
    import runner
    import tools
    for k in ("OPENBEAST_AGENT_MAX_TOKENS", "OPENBEAST_AGENT_ACT_NUDGE", "OPENBEAST_AGENT_VERIFY_DONE",
              "OPENBEAST_AGENT_FORCE_ACT", "OPENBEAST_EVAL", "OPENBEAST_TASK_PATHS",
              "OPENBEAST_AGENT_SEED", "OPENBEAST_AGENT_THINKING"):
        monkeypatch.delenv(k, raising=False)
    tools.reset_plan()
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    client = _Client([
        _reply([("write_file", {"path": str(a), "content": "x\n"}),
                ("write_file", {"path": str(b), "content": "y\n"}),
                ("bash", {"command": f"cat {a} {b}"})]),
        _reply([("task_done", {"summary": "both written"})]),
    ])
    monkeypatch.setattr(runner, "OpenAI", lambda **kw: client)
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    log = tmp_path / "run.jsonl"
    runner.run_agent("task", max_iter=2, log_file=str(log), system_prompt="s", workdir=str(tmp_path))
    ev = [json.loads(x) for x in log.read_text().splitlines()]
    assert a.read_text() == "x\n" and b.read_text() == "y\n"
    assert client.n == 2                                   # two replies = two turns
    assert [e["name"] for e in ev if e["type"] == "tool_call"] == \
        ["write_file", "write_file", "bash", "task_done"]
    assert any(e["type"] == "done" for e in ev)
    tools.reset_plan()


# --- 3. packs_flag --------------------------------------------------------------------------------


def _flag(monkeypatch, tmp_path, env):
    import run_eval
    monkeypatch.setattr(run_eval, "HOST_PACK_DIR", str(tmp_path / "hp"))
    return run_eval, run_eval.packs_flag(env)


BASE = {"BEAST_PACKS": "1", "OPENBEAST_PACK_VARIANT": "v3"}


def test_hint_off_changes_nothing(tmp_path, monkeypatch):
    _, a = _flag(monkeypatch, tmp_path, BASE)
    _, b = _flag(monkeypatch, tmp_path, {**BASE, "OPENBEAST_TURN_HINT_PACK": "0"})
    assert a == b and "turn_hint" not in a[2]["sha"] and "common_path" not in a[2]


def test_algo_alone_is_byte_identical_to_before(tmp_path, monkeypatch):
    """The pre-hint join, reimplemented: host/lang file + \\n\\n + algo bytes."""
    _, (_, comp0, meta0) = _flag(monkeypatch, tmp_path, BASE)
    _, (_, comp1, meta1) = _flag(monkeypatch, tmp_path, {**BASE, "OPENBEAST_ALGO_PACK": "1"})
    from lang import pack_context as PC
    algo = (ROOT / "agents" / "packs" / PC.ALGO_PACK_FILE).read_bytes()
    h = hashlib.sha256()
    for lang in sorted(meta0["paths"]):
        h.update(Path(meta0["paths"][lang]).read_bytes())
    host = meta0.get("host") or {}
    if host.get("path"):
        h.update(Path(host["path"]).read_bytes())
    assert comp0 == f"pack1-{h.hexdigest()[:8]}"
    h.update(algo)
    assert comp1 == f"pack1-{h.hexdigest()[:8]}"
    for lang, p in meta0["unit_paths"].items():
        want = Path(p).read_bytes().rstrip(b"\n") + b"\n\n" + algo
        assert Path(meta1["unit_paths"][lang]).read_bytes() == want
    common = (Path(host["path"]).read_bytes().rstrip(b"\n") + b"\n\n" + algo) if host.get("path") else algo
    assert Path(meta1["common_path"]).read_bytes() == common
    assert meta1["sha"]["algo"] == ALGO_SHA256[:8]


def test_hint_rides_last_on_every_unit_and_moves_only_its_component(tmp_path, monkeypatch):
    _, hint = _hint()
    R, (on0, comp0, meta0) = _flag(monkeypatch, tmp_path, BASE)
    _, (on1, comp1, meta1) = _flag(monkeypatch, tmp_path, {**BASE, "OPENBEAST_TURN_HINT_PACK": "1"})
    assert on0 and on1 and comp0 != comp1
    assert meta1["sha"]["turn_hint"] == HINT_SHA256[:8]
    for k in meta0["sha"]:
        assert meta0["sha"][k] == meta1["sha"][k]
    zig = Path(meta1["unit_paths"]["zig"]).read_bytes()
    assert zig.endswith(hint) and zig.startswith(Path(meta0["paths"]["zig"]).read_bytes()[:200])
    assert Path(meta1["common_path"]).read_bytes().endswith(hint)
    ctx = R.ArmCtx.__new__(R.ArmCtx)
    ctx.packs_on, ctx.packs_meta = True, meta1
    assert ctx.pack_path({"language": "python"}) == meta1["common_path"]
    assert ctx.pack_path({"language": "zig"}) == meta1["unit_paths"]["zig"]
    # with the algorithmic pack too: algo, then the hint, last
    _, (_, comp2, meta2) = _flag(monkeypatch, tmp_path, {**BASE, "OPENBEAST_ALGO_PACK": "1",
                                                          "OPENBEAST_TURN_HINT_PACK": "1"})
    from lang import pack_context as PC
    algo = (ROOT / "agents" / "packs" / PC.ALGO_PACK_FILE).read_bytes()
    body = Path(meta2["common_path"]).read_bytes()
    assert body.endswith(algo.rstrip(b"\n") + b"\n\n" + hint)
    assert len({comp0, comp1, comp2}) == 3


def test_hint_without_packs_or_with_edited_bytes_stops_the_run(tmp_path, monkeypatch):
    R, _ = _flag(monkeypatch, tmp_path, {})
    with pytest.raises(SystemExit, match="needs packs on"):
        R.packs_flag({"OPENBEAST_TURN_HINT_PACK": "1"})
    assert R.packs_flag({"OPENBEAST_TURN_HINT_PACK": "0"}) == (False, None, {})
    from lang import pack_context as PC
    monkeypatch.setattr(PC, "TURN_HINT_PACK_SHA256", "0" * 64)
    with pytest.raises(SystemExit, match="frozen"):
        R.packs_flag({**BASE, "OPENBEAST_TURN_HINT_PACK": "1"})


# --- 4. no era move --------------------------------------------------------------------------------


def test_not_an_era_change():
    import cache
    assert "packs_flag" not in cache.HARNESS_FUNCTIONS
    ver, fp = cache.pinned_harness()
    assert cache.harness_fingerprint() == fp
    for p in cache.CONTEXT_FILES:
        assert "pack" not in Path(p).name


# --- 5. the campaign arm ---------------------------------------------------------------------------


def test_the_campaign_arm_is_q4_t2_plus_one_switch():
    import campaign
    camp = campaign.load_campaign("v5-thinking-first")
    arm, base = campaign.resolve_arm(camp, "Q4_T2_turnhint"), campaign.resolve_arm(camp, "Q4_T2")
    assert arm["args"] == base["args"]
    diff = {k: v for k, v in arm["env"].items() if base["env"].get(k) != v}
    assert diff == {"OPENBEAST_TURN_HINT_PACK": "1"}
    assert base["env"]["OPENBEAST_TURN_HINT_PACK"] == "0"
    assert (arm["jobs"], arm["slots"]) == (1, 1)
    assert "OPENBEAST_TURN_HINT_PACK" in arm["requires"]["env"]
    assert not campaign.missing_requirements(str(ROOT), sys.executable,
                                             {"env": ["OPENBEAST_TURN_HINT_PACK"]})
