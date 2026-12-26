"""beast-diffusion: the checks every job's parameters go through.

One copy, shared by the clip graph (workflow.py) and the picture graph
(image.py), so a rule such as the seed bound is changed in one place.

Pure functions, no I/O. Every error is a ParamError whose message is for the
user and names the field.
"""

from __future__ import annotations

import re

#: the longest prompt or negative prompt accepted
MAX_PROMPT = 8000
#: the largest seed accepted: the largest whole number a JSON number keeps
#: exactly in a browser (Number.MAX_SAFE_INTEGER), so a seed shown on the page,
#: stored and sent back is the seed that ran. The rig's own draws are below 2^48.
MAX_SEED = 2 ** 53 - 1

# Half of a surrogate pair cannot be written to disk or sent as JSON.
_LONE = re.compile("[\ud800-\udfff]")


class ParamError(ValueError):
    """A job parameter is missing or out of range; the message is for the user."""


def clean_text(params: dict, key: str) -> str:
    """`params[key]` as a stripped string without lone surrogates."""
    return _LONE.sub("", str(params.get(key) or "")).strip()


def clean_prompts(params: dict) -> tuple[str, str]:
    """The prompt and the negative prompt, each at most MAX_PROMPT characters."""
    prompt, negative = clean_text(params, "prompt"), clean_text(params, "negative")
    if len(prompt) > MAX_PROMPT or len(negative) > MAX_PROMPT:
        raise ParamError(f"the prompt is too long ({MAX_PROMPT:,} characters at most)")
    return prompt, negative


def num(params: dict, key: str, kind, lo, hi, default):
    """`params[key]` as `kind` within [lo, hi]; missing or empty is `default`."""
    raw = params.get(key)
    if raw is None or raw == "":
        raw = default
    try:
        val = kind(raw)
    except (TypeError, ValueError, OverflowError):
        raise ParamError(f"{key} must be a number") from None
    if val != val or not (lo <= val <= hi):            # NaN, or out of range
        raise ParamError(f"{key} must be between {lo} and {hi}")
    return val


def clean_seed(params: dict) -> int:
    """A seed from 0 to MAX_SEED, or -1 (missing or empty) for a random one."""
    seed = params.get("seed", -1)
    try:
        seed = int(seed) if seed not in (None, "") else -1
    except (TypeError, ValueError, OverflowError):
        raise ParamError("seed must be a whole number") from None
    if seed < -1 or seed > MAX_SEED:
        raise ParamError(f"seed must be between 0 and {MAX_SEED}, or -1 for a random one")
    return seed


def clean_choice(params: dict, key: str, choices, default: str) -> str:
    """`params[key]` (or `default`) if it is one of `choices`."""
    val = str(params.get(key) or default)
    if val not in choices:
        raise ParamError(f"{key} must be one of: {', '.join(choices)}")
    return val


def clean_model(params: dict, models: list[str] | None, default_model: str,
                what: str) -> str:
    """The model asked for (or the default), if installed. `what` names the
    kind for the message when none is installed, e.g. "denoiser"."""
    model = str(params.get("model") or default_model or "")
    if models is not None and model not in models:
        raise ParamError("that model is not installed on the rig" if model
                         else f"no {what} model is installed on the rig")
    return model
