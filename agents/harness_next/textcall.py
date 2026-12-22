"""Tool calls that arrive as text, are cut at the cap, or are withheld (next era).

Three ways a call goes missing on our engines (docs/HARNESS_NOTES.md,
"Correction (2026-12-09)" and the Strata row; docs/reports/
MIA_1214_RECIPE_V141-2026-12-16.md, "0086 and harness11"):

1. **As text.** TensorFold with DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ
   v1.1-v2, 2.9 bpw) sometimes returns the DSML envelope in `content`
   (`<｜DSML｜ calls> <｜DSML｜ invoke name="write_file"> <｜DSML｜ parameter
   name="path" string="true">...`), so `message.tool_calls` is empty. When the
   envelope is complete the runner treats the reply as prose ("If the task is
   complete, call the task_done tool..."); when the cap cut it, it sends the
   generic cap message, never harness11's cut-call message.
2. **Cut and withheld.** Mia's 1214 recipe v1.4.1 (patch 0086) drops a call
   whose arguments are cut by `max_tokens` from a non-streamed reply:
   `finish_reason` "length", no `tool_calls`, markup stripped from content.
   Strata does the same for Qwen4 (62 capped replies in 14 units, 61 mid-call,
   44 empty, 0 parse errors). The runner then sees "thought to the cap" and
   sends the capped-think recovery, which never says the call was too long.
3. **Cut and returned** (llama.cpp's HTTP 500 before harness11, TensorFold at
   67f7fe4): already handled by harness11's `_cut_call_error`.

This module recognizes 1 and infers 2. It is a port of the IDEA of omp's DSML
leak handling (oh-my-pi `packages/ai/src/utils/dsml-leak.ts`, MIT:
complete envelopes are healed into structured calls, malformed ones stripped
and answered with a "your call arrived as text" nudge, at most twice in a
row), not of its code. The Hermes/Qwen `<tool_call>{json}</tool_call>`,
Qwen3-Coder `<function=name><parameter=k>v</parameter></function>` and GLM
`<tool_call>name<arg_key>k</arg_key><arg_value>v</arg_value></tool_call>`
forms are parsed the same way.

Use (next era): in agents/runner.py's `not message.tool_calls` branch, call
`classify(...)`. A `text_call` verdict carries structured calls the runner can
run as if the server had returned them (and log them as healed); `cut_text`
and `withheld_cut` get the harness11 cut-call message (`cut_message`); the
rest fall through to today's behaviour.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

_BAR = r"[｜|]{1,2}"
_DSML = rf"<\s*{_BAR}\s*DSML\s*{_BAR}\s*"
_DSML_CLOSE = rf"<\s*/\s*{_BAR}\s*DSML\s*{_BAR}\s*"
DSML_ANY = re.compile(rf"<\s*/?\s*{_BAR}\s*DSML\s*{_BAR}", re.U)
_DSML_INVOKE = re.compile(rf"{_DSML}invoke\s+name\s*=\s*\"([^\"]+)\"\s*>", re.U)
_DSML_INVOKE_END = re.compile(rf"{_DSML_CLOSE}invoke\s*>", re.U)
_DSML_PARAM = re.compile(rf"{_DSML}parameter\s+name\s*=\s*\"([^\"]+)\"(?:\s+string\s*=\s*\"(true|false)\")?\s*>",
                         re.U)
_DSML_PARAM_END = re.compile(rf"{_DSML_CLOSE}parameter\s*>", re.U)

_HERMES = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_HERMES_OPEN = re.compile(r"<tool_call>")
_QWEN_FN = re.compile(r"<function=([\w.-]+)>(.*?)</function>", re.S)
_QWEN_FN_OPEN = re.compile(r"<function=([\w.-]+)>")
_QWEN_PARAM = re.compile(r"<parameter=([\w.-]+)>\n?(.*?)\n?</parameter>", re.S)
_GLM = re.compile(r"<tool_call>\s*([\w.-]+)\s*((?:<arg_key>.*?</arg_key>\s*<arg_value>.*?</arg_value>\s*)*)</tool_call>",
                  re.S)
_GLM_KV = re.compile(r"<arg_key>(.*?)</arg_key>\s*<arg_value>(.*?)</arg_value>", re.S)
_QUOTED = re.compile(r"(```|~~~)[\s\S]*?(?:\1|$)")


@dataclass
class TextCall:
    name: str
    arguments: dict
    complete: bool          # every closing tag arrived
    dialect: str            # dsml | hermes | qwen_xml | glm
    start: int = 0          # offset in the text


@dataclass
class Verdict:
    kind: str               # text_call | cut_text | withheld_cut | think_only | prose | none
    calls: list = field(default_factory=list)   # complete TextCalls (text_call)
    tool: str | None = None  # the cut call's tool, when known
    reason: str = ""


def _unquoted_spans(text: str) -> list[tuple[int, int]]:
    """Spans of `text` outside fenced code: markup inside a fence is a quote."""
    spans, cur = [], 0
    for m in _QUOTED.finditer(text):
        # A fence that opens AFTER a DSML tag in the same stretch is the call's
        # own content (write_file of a markdown file), not a quote.
        if DSML_ANY.search(text, cur, m.start()):
            continue
        spans.append((cur, m.start()))
        cur = m.end()
    spans.append((cur, len(text)))
    return spans


def _coerce(value: str, is_string: str | None):
    if is_string == "false":
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def parse_dsml(text: str) -> list[TextCall]:
    out = []
    pos = 0
    while True:
        m = _DSML_INVOKE.search(text, pos)
        if not m:
            break
        name, start = m.group(1), m.start()
        end_m = _DSML_INVOKE_END.search(text, m.end())
        nxt = _DSML_INVOKE.search(text, m.end())
        body_end = end_m.start() if end_m and (not nxt or end_m.start() < nxt.start()) else (
            nxt.start() if nxt else len(text))
        body = text[m.end():body_end]
        args, complete, p = {}, bool(end_m and (not nxt or end_m.start() < nxt.start())), 0
        while True:
            pm = _DSML_PARAM.search(body, p)
            if not pm:
                break
            pe = _DSML_PARAM_END.search(body, pm.end())
            if not pe:
                args[pm.group(1)] = _coerce(body[pm.end():], pm.group(2))
                complete = False
                break
            args[pm.group(1)] = _coerce(body[pm.end():pe.start()], pm.group(2))
            p = pe.end()
        out.append(TextCall(name, args, complete, "dsml", start))
        pos = body_end if body_end > m.end() else m.end()
    if not out and DSML_ANY.search(text):
        # An envelope with no readable invoke (the opening tag was cut or
        # malformed): a call was attempted, its tool is unknown.
        out.append(TextCall("", {}, False, "dsml", DSML_ANY.search(text).start()))
    return out


def parse_hermes(text: str) -> list[TextCall]:
    out = []
    for m in _HERMES.finditer(text):
        try:
            obj = json.loads(m.group(1))
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("name"), str):
            args = obj.get("arguments", obj.get("parameters", {}))
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {"_raw": args}
            out.append(TextCall(obj["name"], args if isinstance(args, dict) else {}, True, "hermes", m.start()))
    return out


def parse_qwen_xml(text: str) -> list[TextCall]:
    out = []
    for m in _QWEN_FN.finditer(text):
        args = {k: v for k, v in _QWEN_PARAM.findall(m.group(2))}
        out.append(TextCall(m.group(1), args, True, "qwen_xml", m.start()))
    return out


def parse_glm(text: str) -> list[TextCall]:
    out = []
    for m in _GLM.finditer(text):
        args = {k.strip(): v for k, v in _GLM_KV.findall(m.group(2))}
        out.append(TextCall(m.group(1), args, True, "glm", m.start()))
    return out


def find_text_calls(text: str) -> list[TextCall]:
    """Every tool call written as text outside fenced code, in text order.
    Incomplete ones (complete=False) are calls the cap or the model cut."""
    if not text:
        return []
    found: list[TextCall] = []
    for a, b in _unquoted_spans(text):
        seg = text[a:b]
        for parser in (parse_dsml, parse_hermes, parse_qwen_xml, parse_glm):
            for c in parser(seg):
                c.start += a
                found.append(c)
        # Opened but never closed (cut): Hermes / Qwen-XML forms.
        last_open = max((m.start() for m in _HERMES_OPEN.finditer(seg)), default=-1)
        if last_open >= 0 and "</tool_call>" not in seg[last_open:]:
            name = re.search(r'"name"\s*:\s*"([^"]+)"', seg[last_open:])
            glm_name = re.match(r"<tool_call>\s*([\w.-]+)\s*<arg_key>", seg[last_open:])
            found.append(TextCall((name or glm_name).group(1) if (name or glm_name) else "", {}, False,
                                  "hermes" if name or not glm_name else "glm", a + last_open))
        fo = list(_QWEN_FN_OPEN.finditer(seg))
        if fo and "</function>" not in seg[fo[-1].start():]:
            found.append(TextCall(fo[-1].group(1), {}, False, "qwen_xml", a + fo[-1].start()))
    seen, out = set(), []
    for c in sorted(found, key=lambda c: c.start):
        if c.start in seen:
            continue
        seen.add(c.start)
        out.append(c)
    return out


#: Engine quirks, in omp's catalog-rule style (one row per serving stack).
#: `withholds_cut_call`: the server drops a call cut by max_tokens from a
#: non-streamed reply. `answer_room`: the server closes thinking at this
#: many tokens and keeps the rest of the cap for the answer (so a capped
#: empty reply is a cut answer, never a cut think).
ENGINE_QUIRKS = {
    "tensorfold-mia-1214-v141": {"withholds_cut_call": True, "text_calls": False, "answer_room": None},
    "tensorfold-mia-1214-67f7fe4": {"withholds_cut_call": False, "text_calls": False, "answer_room": None},
    "tensorfold-mia-1017": {"withholds_cut_call": False, "text_calls": True, "answer_room": None},
    "tensorfold-glm": {"withholds_cut_call": False, "text_calls": False, "answer_room": None},
    "vllm": {"withholds_cut_call": False, "text_calls": False, "answer_room": None},
    "strata": {"withholds_cut_call": True, "text_calls": False, "answer_room": 2048},
    "llama.cpp": {"withholds_cut_call": False, "text_calls": False, "answer_room": None},
    "basalt": {"withholds_cut_call": False, "text_calls": False, "answer_room": None},
}

#: The end of a reasoning text that ended on its own and was about to act.
_ACT_INTENT = re.compile(
    r"(let me|let's|let us|i'll|i will|i'm going to|now i|now,? (?:write|run|create)|time to|"
    r"writing|going to)\s+[^\n]{0,60}?\b(write|run|create|test|compile|build|implement|do|code|"
    r"save|check|try|call|grep|benchmark|execute|fix|patch|apply|edit|update)\b[^\n]{0,80}$",
    re.I)


def reasoning_closed(reasoning: str) -> bool:
    """True when the reasoning text ends like a finished thought (sentence
    punctuation or a line break) rather than mid-word: the cap did not cut
    it, so the cap was spent after it, on output the client never saw."""
    s = (reasoning or "").rstrip(" \t")
    return bool(s) and (s.endswith("\n") or s[-1] in ".:!?)]`*\"'")


def ends_with_intent(reasoning: str) -> bool:
    tail = (reasoning or "").rstrip()[-240:]
    last = tail.splitlines()[-1] if tail else ""
    return bool(_ACT_INTENT.search(last))


def classify(*, finish_reason: str, content: str, reasoning: str, has_tool_calls: bool,
             engine: str | None = None, tools: set | None = None) -> Verdict:
    """What a reply with no structured call was. Pure; call it only when
    `message.tool_calls` is empty (has_tool_calls False), or to audit."""
    if has_tool_calls:
        return Verdict("none")
    quirks = ENGINE_QUIRKS.get(engine or "", {})
    calls = find_text_calls(content or "")
    if tools is not None:
        calls = [c for c in calls if not c.name or c.name in tools]
    complete = [c for c in calls if c.complete and c.name]
    cut = [c for c in calls if not c.complete]
    if complete and not cut:
        return Verdict("text_call", complete, complete[0].name, "a complete call arrived as text")
    if cut:
        # A complete call before the cut one still runs (as the server would
        # have returned it); the cut one gets the cut-call message.
        return Verdict("cut_text", complete, cut[-1].name or None,
                       "a call in the text was cut" + (" at the cap" if finish_reason == "length" else ""))
    if finish_reason == "length" and not (content or "").strip():
        if quirks.get("answer_room"):
            return Verdict("withheld_cut", [], None,
                           "empty capped reply on a server that reserves answer room: the answer (a call) was cut")
        if reasoning and reasoning_closed(reasoning) and ends_with_intent(reasoning):
            if quirks.get("withholds_cut_call", True):
                return Verdict("withheld_cut", [], None,
                               "the reasoning ended on its own with an intent to act, then the cap ran out "
                               "on output that never arrived: a call the server withheld")
        return Verdict("think_only", [], None, "thought to the cap")
    if (content or "").strip():
        return Verdict("prose")
    return Verdict("none")


def cut_message(tool: str | None, max_tokens: int, healed: int = 0) -> str:
    """The message for a cut or withheld call. Worded like harness11's
    `_cut_call_error` so the model learns the same lesson on every engine."""
    what = f"your {tool} call" if tool else "your tool call"
    return (f"Your last reply ran out of its {max_tokens:,}-token output cap while writing {what}; "
            "the call was cut off, so nothing was executed. Do not resend it whole: send a shorter "
            "first part (write the file in pieces, the first with write_file and the rest with "
            "edit_file or a bash append), or think less before the call.")


def text_call_message(n: int) -> str:
    return (f"[{n} tool call(s) in your last reply arrived as text, not as a tool call. They were "
            "run as if called. Next time emit the call through the tool-call interface.]")
