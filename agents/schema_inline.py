"""Inline local `$ref`s in tool-parameter schemas, for beast-gate (GATE_SCHEMA_INLINE).

TensorFold enforces `tool_choice: "required"` (or a named function) by
compiling each tool's JSON schema into a grammar, and its compiler does not
follow `$ref` into `$defs`:

    tool_choice "required" or a named function on backend 'dsv41-cuda': the
    grammar cannot be enforced: Cannot find field $defs in #/$defs/PlanStep

Pydantic-based agents (NVIDIA NOCA's planner, 2026-12-20; anything built on
Pydantic AI) always emit nested models that way, so every forced tool call
from them was refused with HTTP 400. The same schema with each `$ref`
replaced by the definition it names means exactly the same thing, so the
gate rewrites it before the request reaches the engine.

Second fix, same pass: TensorFold matches a string `pattern` against the
WHOLE value, while JSON Schema searches anywhere in it. NOCA's `"\\S"` ("has a
non-space character") therefore allowed exactly one character: forced tool
calls came back as `"description": "G"`, `"conclusion": "S"` (2026-12-20).
Wrapping it as `[\\s\\S]*(?:P)[\\s\\S]*` stopped multi-line values, so
a pattern not anchored at both ends (`^...$`) is dropped instead. That only
loosens the grammar; the client still validates what it gets. Anchored
patterns are kept: the engine reads those correctly.

Third fix, same pass: the engine's grammar emits an object's properties in
the order the schema lists them. NOCA's PlanStep lists the optional
`description` before the required `id`; the model writes `id` first, and
`description` can then never follow, so every plan failed NOCA's
validation (2026-12-20). Property order has no meaning in JSON Schema, so
each object's required properties are moved to the front, the rest keeping
their order.

Only local refs (`#/$defs/<name>`, `#/definitions/<name>`) are inlined. The
schema is left exactly as sent when a ref is recursive, points anywhere
else, names a missing definition, or the inlined schema would pass
MAX_INLINED_BYTES. Pure functions; no I/O.
"""
from __future__ import annotations

import copy
import json

MAX_INLINED_BYTES = 256 * 1024
_PREFIXES = ("#/$defs/", "#/definitions/")


class _Keep(Exception):
    """Leave this schema as sent."""


def _resolve(node, defs, stack):
    if isinstance(node, list):
        return [_resolve(x, defs, stack) for x in node]
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if ref is not None:
        if not isinstance(ref, str) or not ref.startswith(_PREFIXES):
            raise _Keep()
        name = ref.split("/", 2)[2]
        if name in stack or name not in defs:
            raise _Keep()                    # recursive or dangling: not ours to guess
        target = _resolve(copy.deepcopy(defs[name]), defs, stack | {name})
        if not isinstance(target, dict):
            raise _Keep()
        siblings = {k: _resolve(v, defs, stack) for k, v in node.items() if k != "$ref"}
        return {**target, **siblings}         # 2020-12 keeps keywords beside $ref
    return {k: _resolve(v, defs, stack) for k, v in node.items() if k not in ("$defs", "definitions")}


def _anchored(p: str) -> bool:
    """^...$ with the $ not escaped."""
    if not (p.startswith("^") and p.endswith("$")):
        return False
    i, n = len(p) - 2, 0
    while i >= 0 and p[i] == "\\":
        n += 1
        i -= 1
    return n % 2 == 0


def drop_unanchored(node) -> int:
    """Remove string `pattern`s not anchored at both ends, in place; the count."""
    n = 0
    if isinstance(node, list):
        for x in node:
            n += drop_unanchored(x)
    elif isinstance(node, dict):
        p = node.get("pattern")
        if isinstance(p, str) and not _anchored(p):
            del node["pattern"]
            n += 1
        for k, v in list(node.items()):
            if k not in ("enum", "const", "default", "examples"):
                n += drop_unanchored(v)
    return n


def required_first(node) -> int:
    """Move each object's required properties to the front, in place; the
    number of objects reordered."""
    n = 0
    if isinstance(node, list):
        for x in node:
            n += required_first(x)
    elif isinstance(node, dict):
        props, req = node.get("properties"), node.get("required")
        if isinstance(props, dict) and isinstance(req, list) and req:
            keys = list(props)
            want = [k for k in keys if k in req] + [k for k in keys if k not in req]
            if want != keys:
                node["properties"] = {k: props[k] for k in want}
                n += 1
        for k, v in list(node.items()):
            if k not in ("enum", "const", "default", "examples"):
                n += required_first(v)
    return n


def inline(schema):
    """(schema without local refs, True) or (the schema as sent, False)."""
    if not isinstance(schema, dict):
        return schema, False
    try:
        raw = json.dumps(schema)
    except (TypeError, ValueError):
        return schema, False
    if '"$ref"' not in raw:
        return schema, False
    defs = {}
    for key in ("$defs", "definitions"):
        if isinstance(schema.get(key), dict):
            defs.update(schema[key])
    try:
        out = _resolve(schema, defs, frozenset())
    except (_Keep, RecursionError):
        return schema, False
    if len(json.dumps(out)) > MAX_INLINED_BYTES:
        return schema, False
    return out, True


def inline_tools(body: dict) -> int:
    """Rewrite body["tools"][*].function.parameters in place (refs inlined,
    unanchored patterns dropped); the number of tool schemas changed."""
    n = 0
    for t in body.get("tools") or []:
        fn = t.get("function") if isinstance(t, dict) else None
        if isinstance(fn, dict) and isinstance(fn.get("parameters"), dict):
            new, changed = inline(fn["parameters"])
            if drop_unanchored(new):
                changed = True
            if required_first(new):
                changed = True
            if changed:
                fn["parameters"] = new
                n += 1
    return n
