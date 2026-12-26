"""`llamacpp_logprobs`: answer-boundary label scoring on llama-server (plan §5.6).

Wire (llama.cpp tools/server/README.md at our pinned tree — [DOC]):
  POST /tokenize   {"content": s, "add_special": false, "with_pieces": true}
                   -> {"tokens": [{"id": int, "piece": str}, ...]}  (or [int])
  POST /completion {"prompt": text, "n_predict": 1, "n_probs": K,
                    "temperature": -1, "cache_prompt": true, "stream": false}
                   -> completion_probabilities[0].top_logprobs[] =
                      {id, token, logprob, bytes}
  temperature < 0 makes n_probs "a simple softmax of the logits without
  considering any other sampler settings" — the pre-sampler, full-vocabulary
  top-K, which is what q_label must be. [HW] the exact shape at temperature
  -1 is confirmed on the P1 box.

A label outside the top-K gets q = min(top-K q) — an UPPER bound — and is
listed in `truncated`, which blocks `act`. label_mass sums only the labels
that were present (a lower bound when one is missing).

Rank sends N concurrent requests sharing a prefix (cache_prompt reuses the
prefix KV); exec_used = "sis".

Identity (the conformance probe): /props' model_alias or model_path basename
must equal the binding's `model`, AND the basename's row in
scripts/weights.registry (read-only, offline) must carry the binding's
model_sha256 — the hash that goes into decision_hash. The GGUF is never
hashed at runtime (33 GB); a basename the registry does not list is a
warning in checks, not a failure.

On the PRIMARY (allow_primary + busy_skip — the rig-qwen4 / rig-27b bindings) every call
first asks GET /slots: a slot with is_processing means a user's turn or an
agent owns the only (-np 1) slot, and the call raises EngineBusy at once
rather than queueing behind it. /slots is on by default in llama-server
(serve.sh never passes --no-slots). A /slots that times out counts as busy;
one the server does not offer (404/501) lets the call proceed under its
deadline — slow, never wrong. [HW] the /slots latency while decoding.
MTP does not touch the answer token's probabilities: n_predict 1 stops
before any draft ([DOC] server-context.cpp at the pinned tree; [HW] M5).
"""
from __future__ import annotations

import asyncio
import math
import os

from ..config import REPO_ROOT
from ..render import Rendered
from . import Caps, EngineBusy, EngineError, ScoreRow
from ._llm import LLMEngine, token_ids

WEIGHTS_REGISTRY = REPO_ROOT / "scripts" / "weights.registry"
_registry_cache: dict[str, tuple[int, dict[str, str]]] = {}


def registry_shas(path=None) -> dict[str, str]:
    """{local filename: sha256} from scripts/weights.registry (tab-separated:
    sha256, bytes, local filename, HF repo, remote filename). Cached by
    mtime; a missing or unreadable file is an empty map (the check then
    only warns)."""
    p = str(path or WEIGHTS_REGISTRY)
    try:
        mtime = os.stat(p).st_mtime_ns
    except OSError:
        return {}
    hit = _registry_cache.get(p)
    if hit and hit[0] == mtime:
        return hit[1]
    out: dict[str, str] = {}
    try:
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                f = line.rstrip("\n").split("\t")
                if len(f) >= 3 and f[2]:
                    out[f[2]] = f[0].strip()
    except (OSError, UnicodeDecodeError):
        return {}
    _registry_cache[p] = (mtime, out)
    return out


def parse_top_logprobs(resp: dict) -> dict[int, float]:
    """{token_id: prob} from a /completion response, validated."""
    try:
        cp = resp["completion_probabilities"]
        entries = cp[0]["top_logprobs"]
    except (KeyError, IndexError, TypeError):
        raise EngineError("completion_probabilities[0].top_logprobs missing") from None
    # Every shape check lives here: whatever the engine sends back, a bad
    # answer is an EngineError (-> fallback), never an exception that escapes.
    if not isinstance(entries, list):
        raise EngineError("top_logprobs is not a list")
    out: dict[int, float] = {}
    for e in entries:
        if not isinstance(e, dict):
            raise EngineError("malformed top_logprobs entry")
        try:
            if isinstance(e["id"], bool) or isinstance(e["logprob"], bool):
                raise TypeError("bool")
            tid = int(e["id"])
            lp = float(e["logprob"])
        except (KeyError, TypeError, ValueError, OverflowError):
            raise EngineError("malformed top_logprobs entry") from None
        if not math.isfinite(lp) or lp > 1e-6:
            raise EngineError("top_logprobs carries a non-log-probability")
        out[tid] = math.exp(min(0.0, lp))
    if not out:
        raise EngineError("empty top_logprobs")
    if sum(out.values()) > 1.0 + 1e-3:
        raise EngineError("top-K probabilities sum above 1 (not a distribution)")
    return out


def rows_from_topk(topk: dict[int, float], label_ids: dict[str, int]) -> ScoreRow:
    floor = min(topk.values())
    q: dict[str, float] = {}
    truncated: list[str] = []
    mass = 0.0
    for name, tid in label_ids.items():
        if tid in topk:
            q[name] = topk[tid]
            mass += topk[tid]
        else:
            q[name] = floor
            truncated.append(name)
    return ScoreRow(q=q, label_mass=mass, truncated=truncated)


class LlamaCppEngine(LLMEngine):
    adapter = "llamacpp_logprobs"
    caps = Caps(probs=True, label_mass=True, mis=False, setwise=False, head=False,
                deterministic=True, max_items=64)

    async def _tokenize_raw(self, text: str) -> list:
        path = self.binding.tokenize_path or "/tokenize"
        data = await self._post(path, {"content": text, "add_special": False,
                                       "with_pieces": True})
        toks = data.get("tokens") if isinstance(data, dict) else None
        if not isinstance(toks, list):
            raise EngineError("/tokenize: no tokens list")
        return toks

    async def _tokenize(self, text: str) -> list[int]:
        return token_ids(await self._tokenize_raw(text))

    async def _pieces(self, text: str) -> list[str] | None:
        try:
            toks = await self._tokenize_raw(text)
        except (EngineError, asyncio.TimeoutError):
            return None
        raw = [t.get("piece") for t in toks if isinstance(t, dict)]
        if len(raw) != len(toks):
            return None
        # llama-server sends a piece that is not valid UTF-8 on its own (an
        # emoji or rare CJK char split into byte tokens) as a list of byte
        # values; a run of those decodes as one piece. Refusing them all
        # used to drop truncation to the whitespace approximation.
        pieces: list[str] = []
        run = bytearray()
        for p in raw + [""]:
            if isinstance(p, list) and all(isinstance(b, int) and 0 <= b < 256 for b in p):
                run.extend(p)
                continue
            if run:
                pieces.append(run.decode("utf-8", errors="replace"))
                run = bytearray()
            if not isinstance(p, str):
                return None
            if p:
                pieces.append(p)
        return pieces

    async def _one(self, prompt: str, label_ids: dict[str, int], timeout_s: float) -> ScoreRow:
        body = {"prompt": prompt, "n_predict": 1, "n_probs": int(self.binding.n_probs),
                "temperature": -1, "cache_prompt": True, "stream": False}
        resp = await self._post("/completion", body, timeout_s)
        return rows_from_topk(parse_top_logprobs(resp), label_ids)

    async def _score_rendered(self, rendered: Rendered, label_ids: dict[str, int],
                              timeout_s: float):
        rows = await asyncio.gather(*[self._one(p, label_ids, timeout_s)
                                      for p in rendered.prefixes])
        return list(rows), "sis", None

    async def ensure_idle(self, timeout_s: float = 0.05) -> None:
        if not self.binding.busy_skip:
            return
        try:
            slots = await self._get("/slots", max(0.001, timeout_s))
        except asyncio.TimeoutError:
            raise EngineBusy(f"{self.id}: /slots did not answer in {timeout_s * 1000:.0f} ms")
        except EngineError as exc:
            if "HTTP 404" in str(exc) or "HTTP 501" in str(exc):
                return   # no /slots on this server: proceed under the deadline
            raise
        if not isinstance(slots, list):
            raise EngineError(f"{self.id}: /slots is not a list")
        for sl in slots:
            if not isinstance(sl, dict):
                raise EngineError(f"{self.id}: malformed /slots entry")
            if sl.get("is_processing") is True or sl.get("state") not in (None, 0):
                raise EngineBusy(f"{self.id}: slot {sl.get('id')} is processing")

    def _weights_check(self, checks: dict) -> str | None:
        want = self.binding.model_sha256
        base = getattr(self, "_served_file", "")
        if not want:
            return None
        if not base:
            checks["weights"] = "warning: /props gave no model_path (sha256 unchecked)"
            return None
        reg = registry_shas(self.ctx.get("weights_registry")).get(base)
        if not reg or reg == "PENDING":
            checks["weights"] = (f"warning: {base} has no sha256 in scripts/weights.registry "
                                 "(sha256 unchecked)")
            return None
        if reg != want:
            return (f"identity: {base} is sha256 {reg[:12]}… in scripts/weights.registry, "
                    f"the binding pins {want[:12]}…")
        checks["weights"] = f"{base}: registry sha256 matches the binding"
        return None

    async def _identity(self) -> str | None:
        props = await self._get("/props")
        if not isinstance(props, dict):
            raise EngineError("/props: not an object")
        alias = props.get("model_alias")
        path = props.get("model_path") or ""
        base = os.path.basename(path) if isinstance(path, str) else ""
        self._served_file = base
        if self.binding.model and self.binding.model in (alias, base):
            return self.binding.model
        return alias or base or None
