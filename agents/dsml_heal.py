"""DSML tool-call repair for beast-gate (GATE_DSML_HEAL, default on).

DeepSeek V4.1 writes tool calls as DSML markup, which TensorFold's parser
turns into OpenAI `tool_calls`:

    <｜DSML｜tool_calls>
    <｜DSML｜invoke name="bash">
    <｜DSML｜parameter name="command" string="true">ls</｜DSML｜parameter>
    </｜DSML｜invoke>
    </｜DSML｜tool_calls>

Deep into a long conversation (seen from ~175K to 430K tokens, on
DeepSeek-V4.1-Flash-1017 and 1214-DERISKED, Mia EXL3 2.9 bpw) the model
sometimes writes a variant the engine does not recognise, e.g.
`<｜DSML｜ calls>` with `<｜DSML｜ invoke ...>` (a dropped token, a space after
the marker). The engine then returns the block as plain reply text, the
client (OpenCode, Open WebUI) sees no tool call, and the turn ends with
nothing run; the leaked text in the history then tends to be copied on the
next turn. This module turns such a block back into structured tool calls.

Why the engine leaves such a block as text: TensorFold keeps a DSML call as
reply text when it names a tool the request did not offer (by design:
MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks#67, #296), and prints it
with a space after each marker (`<｜DSML｜ calls>`). Deep into a long
session the model drifts to tool names it knows from the system prompt
rather than the client's: `bash` where OpenCode 2.3 offers `shell` and the
MCP tool `openbeast-tools_bash` (2026-12-20, ~175K tokens). So a name that
is not offered is mapped to the one offered tool it plainly means
(resolve_name): `<prefix>_<name>` (an MCP server's prefix), else a known
synonym (bash/shell), and only when the call's arguments fit that tool's
schema. A call to a tool the client really withheld (e.g. `write` in
OpenCode's plan mode) has no such match and stays text.

What it repairs, and what it never touches:
  - only a reply to a request that offered tools (and not tool_choice none);
  - only a block that parses COMPLETELY: every invoke closed, every
    parameter closed, nothing but whitespace and the calls opener/closer
    around them. A call cut by the output cap stays text (it is not a call);
  - only invokes that name a tool the request offered, or map to exactly one
    offered tool (resolve_name) whose schema their arguments fit;
  - reasoning is never touched; a reply without the DSML marker passes
    through byte for byte (streamed events are relayed as they arrived).

The marker is matched loosely (whitespace inside and after `<｜DSML｜`); the
opener's word (tool_calls, function_calls, " calls") is not required.
Parameter values follow the engine's rule (patch 0100): string="true" is the
text as written; string="false" or no attribute is JSON when it parses to a
finite value, else the text.

Pure functions plus one streaming state machine; no I/O. agents/edge.py
wires it in (docs/SPARK_HYDRA.md, "beast-gate's DSML repair").
"""
from __future__ import annotations

import json
import math
import re
import secrets

# `<｜DSML｜`, `</｜DSML｜`, tolerant of whitespace; the bars are U+FF5C.
_MARK = re.compile(r"<\s*(/?)\s*｜\s*DSML\s*｜\s*")
# Where a block may start in reply text.
_START = re.compile(r"<\s*｜\s*DSML\s*｜")
# A reply tail that could still become the start of a marker ("<", "<｜DS"...).
_PARTIAL = re.compile(r"<\s{0,4}(?:｜\s{0,4}(?:D(?:S(?:M(?:L\s{0,4})?)?)?)?)?$")
_INVOKE = re.compile(r"<\x00invoke\s+name\s*=\s*\"([^\"]+)\"\s*>(.*?)</\x00invoke\s*>", re.S)
_PARAM = re.compile(
    r"<\x00parameter\s+name\s*=\s*\"([^\"]+)\"(?:\s+string\s*=\s*\"(true|false)\")?\s*>"
    r"(.*?)</\x00parameter\s*>", re.S)
_WRAPPER = re.compile(r"</?\x00[A-Za-z_ ]*\s*>")

MAX_CAPTURE = 1 << 20          # a block longer than 1 MiB is left as text
MAX_WHOLE = 16 << 20           # non-streamed bodies larger than this pass as is


def _value(raw: str, string: str | None):
    if string == "true":
        return raw
    try:
        v = json.loads(raw)
    except ValueError:
        return raw
    if isinstance(v, float) and not math.isfinite(v):
        return raw
    return v


# Names a model uses for the same tool under different clients.
_SYNONYMS = {"bash": ("shell",), "shell": ("bash",),
             "read_file": ("read",), "read": ("read_file",),
             "write_file": ("write",), "write": ("write_file",),
             "edit_file": ("edit",), "edit": ("edit_file",)}


def _schemas(tools) -> dict:
    """{name: (properties or None, required)} from a mapping, or from a bare
    set of names (no schema: any arguments fit)."""
    if isinstance(tools, dict):
        return tools
    return {n: (None, frozenset()) for n in (tools or ())}


def _fits(args: dict, schema) -> bool:
    props, required = schema
    if props is not None and not set(args) <= set(props):
        return False
    return set(required or ()) <= set(args)


def resolve_name(name: str, args: dict, tools) -> str | None:
    """The offered tool an invoke means: itself when offered; else the ONE
    offered `<prefix>_<name>` whose schema the arguments fit; else the ONE
    offered synonym that fits. None when there is no single fit."""
    tools = _schemas(tools)
    if name in tools:
        return name
    for cands in ([t for t in tools if t.endswith("_" + name) and t != name],
                  [t for t in _SYNONYMS.get(name, ()) if t in tools]):
        fit = [t for t in cands if _fits(args, tools[t])]
        if len(fit) == 1:
            return fit[0]
        if len(cands) > 0 and len(fit) > 1:
            return None
    return None


def parse_block(text: str, tool_names) -> list[dict] | None:
    """The calls in a DSML block (text starting at the marker), as
    [{"name", "arguments" (a JSON string)}], or None when the block is not
    a complete, well-formed set of calls to offered tools. `tool_names` is a
    set of names or {name: (properties or None, required)}."""
    if not tool_names or not _START.match(text):
        return None
    t = _MARK.sub(lambda m: "<" + m.group(1) + "\x00", text)
    calls, rest, pos = [], [], 0
    for m in _INVOKE.finditer(t):
        rest.append(t[pos:m.start()])
        pos = m.end()
        name, body = m.group(1).strip(), m.group(2)
        args, bpos, leftover = {}, 0, []
        for p in _PARAM.finditer(body):
            leftover.append(body[bpos:p.start()])
            bpos = p.end()
            args[p.group(1).strip()] = _value(p.group(3), p.group(2))
        leftover.append(body[bpos:])
        if "".join(leftover).strip():
            return None                 # an unclosed or unknown element
        name = resolve_name(name, args, tool_names)
        if name is None:
            return None                 # no offered tool it plainly means
        calls.append({"name": name, "arguments": json.dumps(args, ensure_ascii=False)})
    rest.append(t[pos:])
    if not calls or _WRAPPER.sub("", "".join(rest)).strip():
        return None                     # no call, or text/cut elements around them
    return calls


def split(text: str) -> tuple[str, str] | None:
    """(text before the block, the block) when the reply holds a DSML marker."""
    m = _START.search(text or "")
    if not m:
        return None
    return text[:m.start()], text[m.start():]


def _tool_calls(calls, first_index: int) -> list[dict]:
    return [{"index": first_index + i, "id": "call_dsml_" + secrets.token_hex(8),
             "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
            for i, c in enumerate(calls)]


def heal_json(raw: bytes, tool_names) -> tuple[bytes, int] | None:
    """A non-streamed chat completion with a leaked block in choice 0's
    content: the body with that block as tool_calls, and the number of
    calls. None when there is nothing to repair."""
    if len(raw) > MAX_WHOLE:
        return None
    try:
        obj = json.loads(raw)
        ch = obj["choices"]
        if not isinstance(ch, list) or len(ch) != 1:
            return None
        msg = ch[0]["message"]
        sp = split(msg.get("content") if isinstance(msg.get("content"), str) else "")
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if not sp:
        return None
    calls = parse_block(sp[1], tool_names)
    if not calls:
        return None
    have = msg.get("tool_calls") if isinstance(msg.get("tool_calls"), list) else []
    tcs = _tool_calls(calls, len(have))
    for t in tcs:
        t.pop("index")
    msg["tool_calls"] = have + tcs
    msg["content"] = sp[0].rstrip() or None
    ch[0]["finish_reason"] = "tool_calls"
    return json.dumps(obj, ensure_ascii=False).encode(), len(calls)


class StreamHealer:
    """Repairs a streamed chat completion (SSE). feed() takes upstream bytes
    and returns bytes to relay; close() returns what is left. An event whose
    content cannot start a block is relayed unchanged; content after a
    marker is held until the choice finishes, then sent as tool_calls (it
    parsed) or as the original text (it did not)."""

    def __init__(self, tool_names):
        self.tools = tool_names if isinstance(tool_names, dict) else frozenset(tool_names or ())
        self.buf = b""
        self.held = ""          # reply text that may be the start of a marker
        self.capture = None     # the block, once a marker was seen
        self.template = None    # the last parsed event, for synthesized ones
        self.next_index = 0     # the next free tool_calls index
        self.healed = 0         # calls repaired (for the gate's metric)

    def feed(self, chunk: bytes) -> bytes:
        self.buf += chunk
        out = []
        while True:
            i = self.buf.find(b"\n\n")
            if i < 0:
                break
            ev, self.buf = self.buf[:i + 2], self.buf[i + 2:]
            out.append(self._event(ev))
        return b"".join(out)

    def close(self) -> bytes:
        out, _ = self._resolve(None)
        rest, self.buf = self.buf, b""
        return out + rest

    def _data(self, obj) -> bytes:
        return b"data: " + json.dumps(obj, ensure_ascii=False).encode() + b"\n\n"

    def _emit(self, delta: dict, base=None) -> bytes:
        obj = dict(base or self.template or {"object": "chat.completion.chunk"})
        obj.pop("usage", None)
        obj["choices"] = [{"index": 0, "delta": delta, "finish_reason": None}]
        return self._data(obj)

    def _resolve(self, base) -> tuple[bytes, bool]:
        """Send what is pending: the capture as tool_calls (it parsed) or as
        text, or a held tail as text. (bytes, whether calls were repaired)."""
        if self.capture is not None:
            block, self.capture, self.held = self.capture, None, ""
            calls = parse_block(block, self.tools)
            if calls:
                tcs = _tool_calls(calls, self.next_index)
                self.next_index += len(tcs)
                self.healed += len(tcs)
                return self._emit({"tool_calls": tcs}, base), True
            return self._emit({"content": block}, base), False
        if self.held:
            held, self.held = self.held, ""
            return self._emit({"content": held}, base), False
        return b"", False

    def _event(self, ev: bytes) -> bytes:
        line = ev.strip()
        if not line.startswith(b"data:"):
            return ev
        payload = line[5:].strip()
        if payload == b"[DONE]":
            return self.close() + ev
        try:
            obj = json.loads(payload)
            choices = obj.get("choices")
        except (ValueError, AttributeError):
            return ev
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            if self.capture is None and not self.held:
                return ev
            out, _ = self._resolve(None)        # a usage-only event ends a pending tail
            return out + ev
        base = {k: v for k, v in obj.items() if k not in ("choices", "usage")}
        self.template = base
        choice = choices[0]
        delta = choice.get("delta") if isinstance(choice.get("delta"), dict) else {}
        fin = choice.get("finish_reason")
        for tc in delta.get("tool_calls") or []:
            if isinstance(tc, dict) and isinstance(tc.get("index"), int):
                self.next_index = max(self.next_index, tc["index"] + 1)
        content = delta.get("content")
        out, consumed = b"", False
        if isinstance(content, str) and content:
            if self.capture is not None:
                consumed = True
                self.capture += content
                if len(self.capture) > MAX_CAPTURE:   # not a call: give it back
                    out += self._emit({"content": self.capture}, base)
                    self.capture = None
            else:
                s = self.held + content
                sp = split(s)
                if sp:
                    consumed = True
                    before, self.capture = sp
                    self.held = ""
                    if before:
                        out += self._emit({"content": before}, base)
                else:
                    m = _PARTIAL.search(s[-24:])
                    tail = m.group(0) if m else ""
                    if tail or self.held:
                        consumed = True
                        self.held = tail
                        if s[:len(s) - len(tail)]:
                            out += self._emit({"content": s[:len(s) - len(tail)]}, base)
        others = {k: v for k, v in delta.items() if k != "content"}
        if fin is None:
            if not consumed:
                return ev
            if {k for k in others if k != "role"}:
                out += self._emit(others, base)
            return out
        # the choice ends here
        if not consumed and self.capture is None and not self.held:
            return ev
        pend, healed = self._resolve(base)
        last = dict(choice, delta=others if consumed else
                    {k: v for k, v in delta.items() if k != "content"} or {},
                    finish_reason="tool_calls" if healed else fin)
        if not consumed and isinstance(content, str) and content:
            # an unconsumed content on the finishing event (cannot happen
            # with a pending tail, which consumes); keep it in order
            out += self._emit({"content": content}, base)
        end = dict(obj, choices=[last])
        return out + pend + self._data(end)
