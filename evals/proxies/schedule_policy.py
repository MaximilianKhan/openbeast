"""Per-turn request policy for the budget-schedule proxy (era-free).

A policy is a pure function of one chat-completions request body. It reads
what the request looks like (turn index, the last tool results, whether a
test just failed, whether the runner's capped-think nudge or turns notice is
in the tail) and returns a Decision: abstract knobs (thinking on/off, a
thinking budget, a reasoning effort, max_tokens, sampling). An EngineProfile
then writes those knobs in the wire fields the engine actually reads
(docs/reports/BUDGET_SCHEDULE_SPIKE-2026-12-16.md has the table and its
sources). Nothing here touches the network or the clock, so the same body
always gives the same decision.

Invariants every policy gets for free (apply_decision enforces them, tests
pin them):

  * `messages`, `tools` and every field the policy does not name are
    forwarded byte-for-byte (the JSON is re-serialised, the values are not
    touched).
  * max_tokens is never RAISED above what the client sent: the runner sizes
    its client timeout from its own cap, and a bigger cap could outlive it.
  * An explicit `enable_thinking: false` from the client (the runner's
    forced-act turn) is never switched back on.
  * A thinking budget is kept below max_tokens minus a floor of answer room,
    or dropped.

The runner strings matched below are snapshotted from agents/runner.py on
origin/main (2026-12-16, harness11) in tests/fixtures/budget_schedule/
runner_strings.json; tests/test_budget_schedule.py fails loudly if the runner
rewords them, instead of the policy going silently blind.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Protocol

# ── what the runner writes (agents/runner.py / agents/tools.py, read-only) ──

#: _capped_think_nudge: the previous reply ran to the cap while still thinking.
CAPPED_THINK_PREFIX = "Your last turn hit the "
CAPPED_THINK_MARK = "output cap while you were still thinking"
#: the plain capped-reply nudge (cut off with content, no reasoning).
CAPPED_REPLY_PREFIX = "Your last reply hit the "
#: _act_nudge and _force_act_note.
ACT_NUDGE_PREFIX = "[act now]"
FORCE_ACT_PREFIX = "[act turn]"
#: turns_notice (folded into the trailing user message by _with_plan).
TURNS_NOTICE_RE = re.compile(r"\[turn budget — (?:(\d+) turns left|this is your LAST turn)")
#: wall_notice (G23).
WALL_NOTICE_RE = re.compile(r"\[wall clock — \d+ s of your \d+ s wall used")
#: tools.bash appends "(exit code N)" on a nonzero exit.
EXIT_CODE_RE = re.compile(r"\(exit code (-?\d+)\)\s*$")
#: tools._diag_format's closing label when the checker found errors.
DIAG_ERROR_RE = re.compile(r"── (?:\d+ errors?(?: \(\d+ shown\))?|errors \(rc=-?\d+\)) ──")
#: failing-test output with a zero exit (scripts that print and exit 0).
FAIL_TEXT_RE = re.compile(
    r"Traceback \(most recent call last\)|AssertionError|\bFAILED\b|\bFAIL:|"
    r"\b[1-9]\d* (?:failed|failures?|errors?)\b|panicked at|Segmentation fault|"
    r"error\[E\d+\]|: error:|\berror: ", re.MULTILINE)
#: passing-test output: pytest/cargo/zig counts, unittest's lone "OK" line, PASS.
PASS_TEXT_RE = re.compile(
    r"(?i:\b\d+ (?:tests? )?passed\b|\ball tests passed\b)|^OK\b|\bPASS(?:ED)?\b", re.MULTILINE)
WRITE_TOOLS = ("write_file", "edit_file")
READ_TOOLS = ("read_file", "list_files", "grep", "update_plan")


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):     # OpenAI content parts
        return "\n".join(p.get("text", "") for p in content
                         if isinstance(p, dict) and isinstance(p.get("text"), str))
    return ""


# ── features: what the request looks like ──

@dataclass(frozen=True)
class ToolResult:
    name: str
    kind: str          # fail | pass | ok | write | read | error


@dataclass(frozen=True)
class Features:
    turn: int                       # 1 + assistant messages in the history
    n_messages: int
    prompt_chars: int               # all message text + tool-call arguments + tools schema
    results: tuple = ()             # ToolResult per tool message after the last assistant turn
    capped_think: bool = False      # the tail carries the capped-think nudge
    capped_reply: bool = False
    act_nudge: bool = False
    force_act: bool = False
    turns_left: int | None = None   # from the turns notice (None: no notice)
    wall_notice: bool = False
    client_thinking: bool | None = None   # what the client asked (chat_template_kwargs)
    client_max_tokens: int | None = None

    @property
    def failing(self) -> bool:
        return any(r.kind in ("fail",) for r in self.results)

    @property
    def tested_ok(self) -> bool:
        return bool(self.results) and any(r.kind == "pass" for r in self.results) and not self.failing

    @property
    def mechanical(self) -> bool:
        """Every result in the tail was a successful write/edit or a read: the
        next step is usually 'run it', not a design decision."""
        return bool(self.results) and all(r.kind in ("write", "read") for r in self.results)

    def summary(self) -> dict:
        d = asdict(self)
        d["results"] = [f"{r.name}:{r.kind}" for r in self.results]
        d.update(failing=self.failing, tested_ok=self.tested_ok, mechanical=self.mechanical)
        return d


def classify_result(name: str, text: str) -> str:
    t = text.rstrip()
    if t.startswith("Error:") or t.startswith("Error "):
        return "error"
    if name in WRITE_TOOLS:
        return "fail" if DIAG_ERROR_RE.search(t) else "write"
    if name in READ_TOOLS:
        return "read"
    if name == "bash":
        m = EXIT_CODE_RE.search(t)
        if m and m.group(1) != "0":
            return "fail"
        tail = t[-4000:]                  # the verdict is at the end; bound the scan
        if FAIL_TEXT_RE.search(tail):
            return "fail"
        if PASS_TEXT_RE.search(tail):
            return "pass"
        return "ok"
    return "ok"


def _client_thinking(body: dict) -> bool | None:
    kw = body.get("chat_template_kwargs")
    if isinstance(kw, dict):
        for k in ("enable_thinking", "thinking"):
            v = kw.get(k)
            if isinstance(v, bool):
                return v
    return None


def _int_or_none(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def extract(body: dict) -> Features:
    msgs = body.get("messages") or []
    if not isinstance(msgs, list):
        msgs = []
    last_a = -1
    n_assist = 0
    chars = 0
    for i, m in enumerate(msgs):
        if not isinstance(m, dict):
            continue
        chars += len(_text(m.get("content")))
        for tc in m.get("tool_calls") or []:
            if isinstance(tc, dict):
                chars += len(str((tc.get("function") or {}).get("arguments") or ""))
        if m.get("role") == "assistant":
            last_a, n_assist = i, n_assist + 1
    if body.get("tools"):
        chars += len(json.dumps(body["tools"], separators=(",", ":")))
    names = {}
    if last_a >= 0:
        for tc in msgs[last_a].get("tool_calls") or []:
            if isinstance(tc, dict):
                names[tc.get("id")] = (tc.get("function") or {}).get("name") or "?"
    tail = [m for m in msgs[last_a + 1:] if isinstance(m, dict)]
    results = tuple(ToolResult(names.get(m.get("tool_call_id"), "?"),
                               classify_result(names.get(m.get("tool_call_id"), "?"), _text(m.get("content"))))
                    for m in tail if m.get("role") == "tool")
    user_tail = "\n".join(_text(m.get("content")) for m in tail if m.get("role") == "user")
    turns_left = None
    tm = TURNS_NOTICE_RE.search(user_tail)
    if tm:
        turns_left = int(tm.group(1)) if tm.group(1) else 1
    cap = body.get("max_tokens", body.get("max_completion_tokens"))
    return Features(
        turn=n_assist + 1, n_messages=len(msgs), prompt_chars=chars, results=results,
        capped_think=CAPPED_THINK_PREFIX in user_tail and CAPPED_THINK_MARK in user_tail,
        capped_reply=CAPPED_REPLY_PREFIX in user_tail,
        act_nudge=ACT_NUDGE_PREFIX in user_tail, force_act=FORCE_ACT_PREFIX in user_tail,
        turns_left=turns_left, wall_notice=bool(WALL_NOTICE_RE.search(user_tail)),
        client_thinking=_client_thinking(body), client_max_tokens=_int_or_none(cap))


# ── decisions ──

@dataclass(frozen=True)
class Decision:
    """Abstract knobs. None = leave the client's value (or absence) alone."""
    rule: str
    thinking: bool | None = None
    budget: int | None = None          # thinking tokens; 0 = close at once
    effort: str | None = None          # reasoning_effort level
    max_tokens: int | None = None      # only ever lowers the client's cap
    sampling: dict = field(default_factory=dict)   # temperature / top_p / top_k / min_p / seed
    #: set when `budget` came from an answer-room tier: apply_decision then
    #: recomputes the budget from the cap it actually sends (after fitting)
    answer_room: int | None = None


class Policy(Protocol):
    name: str

    def decide(self, f: Features, body: dict) -> Decision: ...

    def config(self) -> dict: ...


@dataclass(frozen=True)
class Tier:
    """One level of the schedule. budget/answer_room are tokens; a budget of
    None with answer_room set means max_tokens - answer_room."""
    budget: int | None = None
    answer_room: int | None = None
    thinking: bool | None = None
    effort: str | None = None
    sampling: dict = field(default_factory=dict)

    def budget_for(self, cap: int | None) -> int | None:
        """The thinking budget at the client's cap. An answer-room tier needs a
        cap (T2 sends 8,192); without one it sends nothing. The room is at most
        half the cap, so a small cap never turns a deep tier into 'no thinking'."""
        if self.budget is not None:
            return self.budget
        if self.answer_room is not None and cap and cap > 0:
            return answer_room_budget(cap, self.answer_room)
        return None

    @property
    def room(self) -> int | None:
        """The answer room a Decision carries (only when the budget derives from it)."""
        return self.answer_room if self.budget is None else None


def answer_room_budget(cap: int, room: int) -> int:
    """cap minus the room, the room at most half the cap."""
    return cap - min(room, cap // 2)


class Passthrough:
    """Changes nothing: the control that shows the proxy itself is inert."""
    name = "passthrough"

    def decide(self, f: Features, body: dict) -> Decision:
        return Decision("passthrough")

    def config(self) -> dict:
        return {"name": self.name}


class Static:
    """One tier on every request (e.g. the answer room alone: a thinking
    budget of cap - room on every reply)."""

    def __init__(self, tier: Tier, name: str = "static"):
        self.tier, self.name = tier, name

    def decide(self, f: Features, body: dict) -> Decision:
        t = self.tier
        return Decision("static", thinking=t.thinking, budget=t.budget_for(f.client_max_tokens),
                        effort=t.effort, sampling=dict(t.sampling), answer_room=t.room)

    def config(self) -> dict:
        return {"name": self.name, "tier": asdict(self.tier)}


#: Rule order of the sandwich: the first that matches wins.
SANDWICH_RULES: tuple[tuple[str, Callable[[Features], bool], str], ...] = (
    ("stall", lambda f: f.capped_think or f.capped_reply or f.act_nudge, "light"),
    ("plan", lambda f: f.turn == 1, "deep"),
    ("fail", lambda f: f.failing, "deep"),
    ("verify", lambda f: (f.turns_left is not None) or f.wall_notice or f.tested_ok, "deep"),
    ("mechanical", lambda f: f.mechanical, "light"),
    ("default", lambda f: True, "normal"),
)


class Sandwich:
    """The reasoning sandwich, keyed on what the request looks like:
    deep thinking on the plan turn, after failing output and on the verify
    turns; light on mechanical turns and on the turn after a capped think
    (act from the tail the runner handed back); normal otherwise."""

    def __init__(self, tiers: dict[str, Tier], name: str = "sandwich",
                 rules: tuple = SANDWICH_RULES):
        missing = {t for _, _, t in rules} - set(tiers)
        if missing:
            raise ValueError(f"sandwich: tiers missing {sorted(missing)}")
        self.tiers, self.name, self.rules = tiers, name, rules

    def decide(self, f: Features, body: dict) -> Decision:
        for rule, match, tier_name in self.rules:
            if match(f):
                t = self.tiers[tier_name]
                return Decision(f"{rule}->{tier_name}", thinking=t.thinking,
                                budget=t.budget_for(f.client_max_tokens), effort=t.effort,
                                sampling=dict(t.sampling), answer_room=t.room)
        return Decision("none")

    def config(self) -> dict:
        return {"name": self.name, "rules": [(r, t) for r, _, t in self.rules],
                "tiers": {k: asdict(v) for k, v in sorted(self.tiers.items())}}


# ── engine profiles: abstract knobs → wire fields ──

@dataclass(frozen=True)
class EngineProfile:
    name: str
    budget_field: str | None        # where a thinking budget goes; None: not sent
    effort_field: str | None = "reasoning_effort"
    thinking_kwarg: str = "enable_thinking"
    honours_thinking_off: bool = True
    budget_extra: dict = field(default_factory=dict)


ENGINES = {
    # llama.cpp v1.1.1 (scripts/llama.cpp.ref 1579b025): tools/server/server-common.cpp
    # reads reasoning_budget_tokens (alias thinking_budget_tokens), reasoning_effort
    # and chat_template_kwargs.enable_thinking per request.
    "llama.cpp": EngineProfile("llama.cpp", "reasoning_budget_tokens"),
    # TensorFold native at Mia 1214's TF_REF 83b5b7f: docs/api.md "Request fields":
    # thinking_budget, reasoning_effort, chat_template_kwargs.enable_thinking. A
    # positive budget on an engine without budget support is refused with 400.
    "tensorfold": EngineProfile("tensorfold", "thinking_budget"),
    # Basalt v0.5.7 (Inkling): reasoning_budget_tokens honoured; thinking off is not.
    "basalt": EngineProfile("basalt", "reasoning_budget_tokens", honours_thinking_off=False),
    # vLLM (Hy4): ignores enable_thinking; budget unknown -> not sent.
    "vllm": EngineProfile("vllm", None, honours_thinking_off=False),
    # sampling / max_tokens only.
    "generic": EngineProfile("generic", None, effort_field=None),
}

#: A thinking budget must leave at least this much of max_tokens for the answer.
MIN_ANSWER_ROOM = 256
SAMPLING_KEYS = ("temperature", "top_p", "top_k", "min_p", "seed", "presence_penalty")


@dataclass
class Applied:
    body: dict
    changes: dict          # field -> [before, after]
    notes: list


def apply_decision(body: dict, d: Decision, eng: EngineProfile,
                   fit_cap: int | None = None) -> Applied:
    """A new body with the decision written in `eng`'s fields. `fit_cap` is the
    context-fitted ceiling for max_tokens (omp-style), or None."""
    out = dict(body)
    changes: dict = {}
    notes: list = []

    def put(key: str, val):
        before = out.get(key, "<absent>")
        if before != val:
            out[key] = val
            changes[key] = [before, val]

    # max_tokens: only ever lowered.
    cap_key = "max_tokens" if "max_tokens" in out or "max_completion_tokens" not in out else "max_completion_tokens"
    client_cap = _int_or_none(out.get(cap_key))
    want = [c for c in (d.max_tokens, fit_cap) if c is not None]
    if want:
        new_cap = min(want)
        if client_cap is not None and client_cap > 0:
            new_cap = min(new_cap, client_cap)
        if new_cap > 0 and new_cap != client_cap:
            put(cap_key, new_cap)
    cap = _int_or_none(out.get(cap_key))

    # thinking switch
    client_think = _client_thinking(body)
    thinking = d.thinking
    if thinking is True and client_think is False:
        notes.append("kept client's thinking off")
        thinking = None
    if thinking is False and not eng.honours_thinking_off:
        notes.append(f"{eng.name} does not honour thinking off: not sent")
        thinking = None
    if thinking is not None and thinking != client_think:
        kw = dict(out.get("chat_template_kwargs") or {}) if isinstance(out.get("chat_template_kwargs"), dict) else {}
        before = dict(kw)
        kw[eng.thinking_kwarg] = thinking
        out["chat_template_kwargs"] = kw
        changes["chat_template_kwargs"] = [before, kw]
    thinking_now = thinking if thinking is not None else client_think

    # thinking budget
    if d.budget is not None and thinking_now is not False:
        if eng.budget_field is None:
            notes.append(f"{eng.name}: no per-request budget field: not sent")
        else:
            b = d.budget
            if d.answer_room is not None and cap is not None and cap > 0:
                # the room is promised at the cap sent, not the client's: a
                # fitted (or decision-lowered) cap keeps min(room, cap // 2)
                rb = answer_room_budget(cap, d.answer_room)
                if rb != b:
                    notes.append("answer-room budget recomputed at the sent cap")
                    b = rb
            if cap is not None and cap > 0 and b > cap - MIN_ANSWER_ROOM:
                b = cap - MIN_ANSWER_ROOM
                notes.append("budget clamped below the cap")
            if b < 0:
                notes.append("no room for a budget: not sent")
            elif b == 0 and eng.name == "tensorfold":
                notes.append("tensorfold reads 0 as 'server default': not sent")
            else:
                put(eng.budget_field, b)
                for k, v in eng.budget_extra.items():
                    put(k, v)

    if d.effort is not None and eng.effort_field:
        put(eng.effort_field, d.effort)

    for k, v in sorted(d.sampling.items()):
        if k not in SAMPLING_KEYS:
            raise ValueError(f"unknown sampling key {k!r}")
        put(k, v)
    return Applied(out, changes, notes)


# ── omp-style output fitting ──

def fit_max_tokens(f: Features, ctx: int, chars_per_token: float = 3.0,
                   margin: float = 0.10, per_message: int = 16, floor: int = 1024) -> int:
    """The largest reply that fits the window: ctx minus the estimated prompt
    (chars / chars_per_token, plus `margin`, plus `per_message` tokens of
    framing per message, as omp's output-budget.ts). Conservative on purpose:
    3 chars a token over-counts code-heavy prompts. Never below `floor`."""
    est = int(f.prompt_chars / chars_per_token * (1 + margin)) + per_message * f.n_messages
    return max(floor, ctx - est)


# ── named policies ──

def _tiers(cfg: dict) -> dict[str, Tier]:
    return {k: Tier(**v) for k, v in cfg.items()}


#: Built-in policies. Budgets are in thinking tokens at T2's 8,192 cap.
#: Why these numbers (docs/reports/HARNESS_LOOSENESS-2026-12-16.md §2.4): on
#: DeepSeek-V4.1-Flash-1214, replies that ended on their own thought p95 ~3.3K
#: and p99 ~6.6K tokens, while 123 replies ran to the 8,192 cap. 4,096 cuts
#: about 1-5% of the natural thinks and every long-mode one, and leaves 4,096
#: for the call (Qwen4 writes the whole file in the call, so the room matters).
BUILTIN: dict[str, dict] = {
    "passthrough": {"kind": "passthrough"},
    "answer_room": {"kind": "static", "tier": {"answer_room": 4096}},
    # A fixed thinking budget of 8,192 on every reply, whatever the cap: Q4J_rb's
    # llama-server --reasoning-budget 8192, as a per-request field. Campaign arm
    # T2_rb pairs it with a 16,384 cap (thinking ends where T2's cap cut it, and
    # the call keeps 8,192 tokens). At T2's own 8,192 cap it would be clamped to
    # 7,936 (MIN_ANSWER_ROOM), so use it with a cap above 8,192.
    "budget_8k": {"kind": "static", "tier": {"budget": 8192}},
    "sandwich": {"kind": "sandwich", "tiers": {
        "deep": {"answer_room": 2048},     # 6,144 at an 8,192 cap
        "normal": {"answer_room": 4096},   # 4,096
        "light": {"budget": 1024},
    }},
    # Thinking OFF on mechanical turns instead of a small budget (llama.cpp and
    # TensorFold honour it; Basalt does not, so apply_decision drops it there).
    "sandwich_off": {"kind": "sandwich", "tiers": {
        "deep": {"answer_room": 2048},
        "normal": {"answer_room": 4096},
        "light": {"thinking": False},
    }},
}


def build(spec: str | dict, temperature: float | None = None) -> Policy:
    """A policy from a built-in name, a JSON file path, or a dict:
    {"kind": "passthrough"|"static"|"sandwich", "tier": {...} | "tiers": {...}}.
    `temperature` overrides sampling on every tier (and turns passthrough
    into a static policy that only sets it)."""
    if isinstance(spec, str):
        if spec in BUILTIN:
            name, cfg = spec, json.loads(json.dumps(BUILTIN[spec]))
        else:
            with open(spec, encoding="utf-8") as fh:
                cfg = json.load(fh)
            name = cfg.get("name") or spec.rsplit("/", 1)[-1].removesuffix(".json")
    else:
        cfg = json.loads(json.dumps(spec))
        name = cfg.get("name", cfg.get("kind", "custom"))
    kind = cfg.get("kind")
    temp = {} if temperature is None else {"temperature": temperature}
    if kind == "passthrough":
        if temp:
            return Static(Tier(sampling=temp), name=f"{name}+t{temperature:g}")
        return Passthrough()
    if kind == "static":
        t = dict(cfg["tier"])
        t["sampling"] = {**t.get("sampling", {}), **temp}
        return Static(Tier(**t), name=name + (f"+t{temperature:g}" if temp else ""))
    if kind == "sandwich":
        tiers = {}
        for k, v in cfg["tiers"].items():
            v = dict(v)
            v["sampling"] = {**v.get("sampling", {}), **temp}
            tiers[k] = Tier(**v)
        return Sandwich(tiers, name=name + (f"+t{temperature:g}" if temp else ""))
    raise ValueError(f"unknown policy kind {kind!r}")


def policy_sha(policy: Policy, engine: EngineProfile, extra: dict | None = None) -> str:
    """12 hex of the policy's config, the engine profile and the proxy options:
    the identity an arm's --model-name and results notes carry."""
    blob = json.dumps({"policy": policy.config(), "engine": asdict(engine), "extra": extra or {}},
                      sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]
