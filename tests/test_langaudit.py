"""evals/audit/langaudit.py, the per-language failure taxonomy whose K share
decides arm E's language packs (evals/audit/README.md). Synthetic transcripts
only: compiler wordings, never a task's sealed content (review U032-14)."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _mod():
    spec = importlib.util.spec_from_file_location("langaudit_t", ROOT / "evals" / "audit" / "langaudit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _transcript(path, results, args=None):
    lines = [{"type": "start", "task": "t", "timestamp": "2026-11-16T10:00:00"}]
    for i, res in enumerate(results, 1):
        lines.append({"type": "iteration", "number": i})
        lines.append({"type": "tool_call", "name": "bash",
                      "args": (args or {}).get(i, {"command": "build"}), "result": res})
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    return str(path)


@pytest.mark.parametrize("lang,result,cls", [
    ("zig", "main.zig:3:20: error: root source file struct 'std' has no member named 'io'", "K"),
    ("zig", "main.zig:9:5: error: no field or member function named 'append' in 'array_list"
            ".Aligned(u8,null)'", "K"),
    ("zig", "main.zig:4:11: error: unused local variable", "L"),
    ("zig", "main.zig:7:9: error: local variable is never mutated", "L"),
    ("rust", "error[E0382]: borrow of moved value: `v`", "B"),
    ("rust", "error[E0599]: no method named `try_into` found", "K"),
    ("go", "./main.go:5:4: no new variables on left side of :=", "K"),
    ("c", "a.c:1:10: fatal error: 'bits/stdc++.h' file not found", "K"),
    ("python", "bash: nproc: command not found", "H"),
    ("c", "sed: 1: \"s/x/y/\": invalid command code", "H"),
])
def test_each_family_lands_in_its_class(tmp_path, lang, result, cls):
    L = _mod()
    s = L.scan(_transcript(tmp_path / "agent-1.jsonl", ["ok", result]), lang)
    assert cls in L.classes(s["hits"]), (lang, result, s["hits"])
    fam = next(f for f in s["hits"] if f != "research")
    assert s["hits"][fam] == [2] and s["iterations"] == 2


def test_language_bound_patterns_do_not_fire_for_other_languages(tmp_path):
    L = _mod()
    p = _transcript(tmp_path / "agent-1.jsonl", ["error: unused local variable",
                                                 "error[E0382]: borrow of moved value"])
    assert L.classes(L.scan(p, "go")["hits"]) == set()
    assert L.classes(L.scan(p, "zig")["hits"]) == {"L"}


def test_research_turns_read_the_toolchain(tmp_path):
    L = _mod()
    p = _transcript(tmp_path / "agent-1.jsonl", ["...", "..."],
                    args={1: {"command": "ls $(zig env | jq -r .lib_dir)/std"}, 2: {"command": "make"}})
    s = L.scan(p, "zig")
    assert s["hits"]["research"] == [1] and L.classes(s["hits"]) == {"R"}


def test_norm_lang():
    L = _mod()
    assert [L.norm_lang(x) for x in ("C++", "golang", "rs", None, "Zig")] == \
        ["cpp", "go", "rust", "python", "zig"]


def test_summary_indicates_a_pack_at_the_k_share():
    L = _mod()

    def u(lang, classes, transcript="t"):
        return {"run": "A", "unit": "x", "lang": lang, "classes": classes, "transcript": transcript}
    units = ([u("zig", ["K"]), u("zig", ["K", "L"]), u("zig", [])]           # 2/3 K
             + [u("rust", ["K"])] + [u("rust", ["B"])] * 3                    # 1/4 K
             + [u("go", []), u("c", ["H"], transcript=None)])
    text, v = L.summary(units, 0.3)
    assert v["pack_langs"] == ["zig"] and v["host_hits"] == 1
    assert v["by_lang"]["rust"] == {"k": 1, "failed": 4, "h": 0}
    assert "| A | c | 1 | 0 | 0 | 0 | 1 | 0 | 1 |" in text
    assert "a host pack" in text
    _, v = L.summary(units, 0.25)                                              # 1/4 hits 25%
    assert v["pack_langs"] == ["rust", "zig"]


def test_run_label_scans_the_failed_scorable_units(tmp_path):
    L = _mod()
    logs = tmp_path / "logs"
    logs.mkdir()
    for name, task, ts in (("agent-1.jsonl", "Do Z.", "2026-11-25T01:00:00"),
                           ("agent-2.jsonl", "Do G.", "2026-11-25T01:10:00")):
        lines = [{"type": "start", "task": task, "timestamp": ts}, {"type": "iteration", "number": 1},
                 {"type": "tool_call", "name": "bash", "args": {"command": "zig build"},
                  "result": "error: root source file struct 'std' has no member named 'io'"}]
        (logs / name).write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    res = tmp_path / "r.json"
    res.write_text(json.dumps({"timestamp": "2026-11-25T00:59:00", "saved": "2026-11-25T02:00:00+00:00",
                               "tasks": [{"id": "z", "passed": False, "reason": "ok", "language": "zig",
                                          "tokens_completion": 9},
                                         {"id": "g", "passed": True, "reason": "ok", "language": "go"}]}))
    tasks = {"z": {"task": "Do Z."}, "g": {"task": "Do G."}}
    L.T.set_default_tz("UTC")
    try:
        out = L.run_label("A", [str(res)], str(tmp_path), str(logs), tasks)
    finally:
        L.T.set_default_tz(None)
    assert [(u["unit"], u["classes"]) for u in out] == [("z", ["K"])]
    assert out[0]["transcript"] == str(logs / "agent-1.jsonl")
