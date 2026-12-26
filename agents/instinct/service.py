"""The instinct orchestrator: registry + engines + cascade + lifecycle + ledger.

Both the HTTP service (server.py) and the in-process library API
(`instinct.decide`) go through `Instinct.decide`, so there is exactly one
implementation of the rules that matter:

  * the caller cannot set the mode; it may pass a CEILING (min wins);
  * `enforce` is true only when the effective mode allows it AND the action
    is `act` — it is the only field a caller acts on;
  * only labels in policy.act can act (I4); an engine without probabilities
    can never be calibrated, so never enforce (I6);
  * every call writes exactly one ledger row (I5), whatever happened;
  * engine trouble is never an error to the caller — it is action=fallback.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import calibrate
from .config import REPO_ROOT, ServiceConfig, effective_chain
from .core import (MODE_ORDER, Answer, build_answer, canary_bucket, decide_action, is_enforced,
                   mask_mechanical, min_mode)
from .engines import (Engine, EngineBusy, EngineError, LockResult, ProbeResult, ScoreReq,
                      build_engine)
from .engines.rules import mechanical_label
from .ledger import Ledger, excerpt, input_sha256
from .lifecycle import (AutoDemoter, Demotions, LifecycleInputs, effective_mode,
                        gate_record_ok, git_committed)
from .render import InputError, validate_inputs
from .spec import SUBSTITUTE_BASELINE, DecisionSpec, decision_hash, load_registry

SERVICE_VERSION = "0.1.0"
CONTRACTS = ["instinct/1", "instinct-route/1"]
TASK_CLASS = "hydra.task_class"

# The caller-side ceiling at or above which a verdict may be acted on (awaited).
_ACTABLE = MODE_ORDER["canary"]
# Abstain reasons that mean the engine could not judge THIS row (its label
# set got cut, its mass left the labels, the input is out of distribution):
# that is the tier failing, so the next tier may answer.
_ENGINE_FAILED = frozenset({"labels_truncated", "low_label_mass", "ood_input"})
# A probe deferred because the primary's slot was busy retries this soon,
# not a full probe_interval_s later: on a rig whose agents keep the -np 1
# slot busy, a 300 s cadence could leave the 27B unprobed indefinitely and
# the 0.6B fallback deciding de facto.
PROBE_BUSY_RETRY_S = 15


class UnknownDecision(LookupError):
    pass


@dataclass
class EngineState:
    healthy: bool = False
    last_probe: float | None = None
    probe: ProbeResult | None = None
    locks: dict[str, LockResult] = field(default_factory=dict)


@dataclass
class Outcome:
    engine: str
    answer: Answer | None
    action: str
    reason: str | None
    items: list[dict] | None = None
    exec_used: str | None = None
    engine_ms: float = 0.0


def baseline_label(spec: DecisionSpec, baseline: Any) -> str | None:
    """The label today's behaviour chose, when the caller's baseline names one.
    The router sends "nohint"/"hint": no hint IS today's pass-through, i.e.
    `inline` (exactly what the router_hints rules engine answers); a hinted
    turn runs the legacy generative classify, whose verdict is unknown here
    (it arrives later through /feedback), so it has no label."""
    if not isinstance(baseline, str):
        return None
    if baseline in spec.label_names:
        return baseline
    if spec.rule_set == "router_hints" and baseline == "nohint" and "inline" in spec.label_names:
        return "inline"
    return None


def new_trace_id() -> str:
    return "ins_" + uuid.uuid4().hex[:20]


@dataclass(frozen=True)
class View:
    specs: dict[str, DecisionSpec]
    chains: dict[str, list[str]]
    hashes: dict[tuple[str, str], str | None]
    calib: dict[tuple[str, str], dict | None]
    gates: dict[tuple[str, str], bool]


class Instinct:
    def __init__(self, cfg: ServiceConfig, *, engine_ctx: dict | None = None,
                 clock=time.monotonic, wall=time.time, repo_root: Path = REPO_ROOT,
                 read_only: bool = False):
        self.cfg = cfg
        # read_only (scripts/instinct.sh promote): the same reload + probe as
        # the service, but no state file is written — the live service is the
        # only writer of auto-demoted.json and locks/*.json.
        self.read_only = read_only
        self.clock, self.wall = clock, wall
        self.repo_root = Path(repo_root)
        self.ledger = Ledger(cfg.ledger_dir, retention_days=cfg.retention_days, clock=wall)
        self.demotions = Demotions(Path(cfg.state_dir) / "demoted.json", read_only=read_only)
        self.autodemoter = AutoDemoter(self.demotions, hashes_for=self.hashes_of)
        ctx = dict(engine_ctx or {})
        ctx.setdefault("records_dir", cfg.records_dir)
        self.engines: dict[str, Engine] = {n: build_engine(b, **ctx)
                                           for n, b in cfg.engines.items()}
        self.states: dict[str, EngineState] = {n: EngineState() for n in self.engines}
        self.specs: dict[str, DecisionSpec] = {}
        self.spec_errors: dict[str, str] = {}
        self.chains: dict[str, list[str]] = {}
        self.hashes: dict[tuple[str, str], str | None] = {}
        self.calib: dict[tuple[str, str], dict | None] = {}
        self.gates: dict[tuple[str, str], bool] = {}
        self._sem: asyncio.Semaphore | None = None
        self._shadow_sem: asyncio.Semaphore | None = None
        self.shadow_inflight = 0
        self._bg: set[asyncio.Task] = set()   # shadow walks answered early
        self.probe_deferred = False
        self._deferred: set[str] = set()      # engines whose last probe met a busy slot
        # reload() and probe_all() rebuild the same lock maps across awaits:
        # one at a time (a SIGHUP reload racing the periodic probe could
        # otherwise lose the new registry's locks to the old one's).
        self._registry_lock = asyncio.Lock()

    # ------------------------------------------------------------------ setup
    async def start(self) -> None:
        await self.reload()
        await self.probe_all()

    async def drain(self) -> None:
        """Wait for shadow walks that answered their caller early (each is
        bounded by its decision's deadline plus, past the primary, each
        remaining engine's own timeout_ms)."""
        while self._bg:
            await asyncio.gather(*list(self._bg), return_exceptions=True)

    async def aclose(self) -> None:
        await self.drain()
        for e in self.engines.values():
            await e.aclose()

    async def reload(self) -> None:
        async with self._registry_lock:
            await self._reload()

    async def _reload(self) -> None:
        specs, errors = load_registry(self.cfg.decisions_dir)
        chains: dict[str, list[str]] = {}
        for did, spec in list(specs.items()):
            chain = effective_chain(spec.chain, self.cfg)
            missing = [e for e in chain if e not in self.engines]
            if missing:
                bad = {m: self.cfg.engine_errors.get(m, "not configured") for m in missing}
                # A missing engine drops out of the chain; a decision with no
                # engine left is invalid. Both are visible on /decisions.
                chain = [e for e in chain if e in self.engines]
                errors.setdefault(f"{did}#engines", json.dumps(bad, sort_keys=True))
            for e in list(chain):
                b = self.cfg.engines[e]
                if b.allow_primary and spec.policy.primary_use not in ("async", "substitute"):
                    chain = [x for x in chain if x != e]
                    why = (f"{e} is the primary; the decision's primary_use is none "
                           "(want async|substitute)")
                    k = f"{did}#engines"
                    errors[k] = f"{errors[k]}; {why}" if k in errors else why
            if not chain:
                errors[did] = "no usable engine in chain"
                specs.pop(did)
                continue
            chains[did] = chain
        self.specs, self.spec_errors, self.chains = specs, errors, chains
        self.demotions.load()
        for did in self.demotions.cleared:
            # undemoted: a fresh window, or the next call re-demotes it
            self.autodemoter.reset(did)
        if self.demotions.cleared:
            self.demotions.save_auto()
        for name, eng in self.engines.items():
            relevant = [s for s in specs.values() if name in chains.get(s.id, [])]
            locks = await self._attach(eng, relevant) if relevant else {}
            self.states[name].locks = locks
            if eng.caps.needs_render:
                self._write_locks(name, locks)
            if not eng.caps.needs_render:
                self.states[name].healthy = True
        before = dict(self.hashes)
        # Off the event loop: a passed gate record costs two `git` calls
        # (git_committed), and a SIGHUP reload must not stall every decide()
        # in flight behind them.
        await asyncio.to_thread(self.refresh_records)
        self._expire_auto_demotions(before)

    def _expire_auto_demotions(self, before: dict) -> None:
        """An auto-demotion survives a reload (any `demote` of another decision
        sends SIGHUP) AND a restart (it is persisted) unless what it judged
        changed: a decision whose chain or engine hashes differ is a new thing
        and starts un-demoted. A hash that is unknown right now (the engine is
        down, so its label lock failed) is not a change — that is exactly the
        flapping engine the demotion is about."""
        for did in list(self.demotions.auto):
            stored = self.demotions.auto[did].get("hashes")
            if not isinstance(stored, dict):
                # legacy / in-memory record: compare with the pre-reload maps
                stored = {k[1]: v for k, v in before.items() if k[0] == did} or None
            if stored is None:
                continue
            cur = self.hashes_of(did)
            changed = set(cur) != set(stored) or any(
                cur[n] is not None and stored.get(n) is not None and cur[n] != stored[n]
                for n in cur)
            if changed:
                self.demotions.drop_auto(did)
                self.autodemoter.reset(did)

    @staticmethod
    async def _attach(eng: Engine, specs: list[DecisionSpec]) -> dict[str, LockResult]:
        """Engine.attach, contained: whatever an engine does wrong (an
        unexpected /tokenize shape, a squatter), the result is a failed lock
        for THIS engine's decisions — never an exception out of start/reload."""
        try:
            locks = await eng.attach(specs)
            if not isinstance(locks, dict):
                raise TypeError("attach returned no lock map")
        except Exception as exc:  # noqa: BLE001
            why = f"label_lock_failed: attach crashed: {exc.__class__.__name__}"
            return {s.id: LockResult(False, reason=why) for s in specs}
        return {s.id: locks.get(s.id) or LockResult(False, reason="label_lock_failed: no lock")
                for s in specs}

    def _write_locks(self, engine: str, locks: dict[str, LockResult]) -> None:
        if self.read_only:
            return
        d = Path(self.cfg.state_dir) / "locks"
        try:
            d.mkdir(parents=True, exist_ok=True)
            for did, lk in locks.items():
                p = d / f"{did}@{engine}.json"
                fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w") as fh:
                    json.dump({"decision": did, "engine": engine, "ok": lk.ok,
                               "ids": lk.ids, "reason": lk.reason}, fh, sort_keys=True)
        except OSError:
            pass

    def engine_hash(self, did: str, name: str) -> str | None:
        spec, eng = self.specs[did], self.engines[name]
        lk = self.states[name].locks.get(did)
        if eng.caps.needs_render:
            if lk is None or not lk.ok:
                return None
            return decision_hash(spec, eng.hash_identity(), lk.ids)
        return decision_hash(spec, eng.hash_identity(), None)

    def refresh_records(self) -> None:
        # NEW maps, never cleared in place: a decide() in flight holds a
        # snapshot of the old ones (B-instinct-05) and must finish on them.
        hashes: dict[tuple[str, str], str | None] = {}
        calib: dict[tuple[str, str], dict | None] = {}
        gates: dict[tuple[str, str], bool] = {}
        for did, chain in self.chains.items():
            for name in chain:
                h = self.engine_hash(did, name)
                hashes[(did, name)] = h
                if h is None:
                    calib[(did, name)] = None
                    gates[(did, name)] = False
                    continue
                cpath = calibrate.calib_path(self.cfg.records_dir, did, h)
                crec = calibrate.load_record(cpath, h)
                if crec is not None:
                    crec["_sha256"] = calibrate.file_sha256(cpath)
                    eng = self.engines[name]
                    if eng.adapter == "linear":
                        # retraining without recalibrating must not stay calibrated
                        want = crec.get("model_file_sha256")
                        if not want or want != getattr(eng, "model_sha", {}).get(did):
                            crec = None
                    if crec is not None and not isinstance(crec.get("T"), (int, float)):
                        crec = None
                calib[(did, name)] = crec
                gpath = calibrate.gate_path(self.cfg.records_dir, did, h)
                grec = calibrate.load_record(gpath, h)
                ok = gate_record_ok(grec, h, crec)
                if ok and self.cfg.require_committed_gate:
                    ok = git_committed(gpath, self.repo_root)
                gates[(did, name)] = ok
        self.hashes, self.calib, self.gates = hashes, calib, gates

    def view(self) -> "View":
        """The registry + records a single call runs on, captured once: a
        SIGHUP reload replaces these maps and never mutates them, so a call in
        flight finishes on the registry it started with (one ledger row, no
        KeyError when its decision vanished — B-instinct-05)."""
        return View(self.specs, self.chains, self.hashes, self.calib, self.gates)

    def hashes_of(self, did: str) -> dict[str, str | None]:
        return {name: h for (d, name), h in self.hashes.items() if d == did}

    def next_probe_delay(self) -> float:
        interval = self.cfg.probe_interval_s
        return min(interval, PROBE_BUSY_RETRY_S) if self.probe_deferred else interval

    def _probe_due(self, name: str) -> bool:
        """For the periodic loop: an engine is re-probed when its last probe
        was deferred (busy slot) or is about a full interval old — NOT every
        PROBE_BUSY_RETRY_S just because the primary was busy (that re-ran the
        CPU scorer's 14-completion probe every 15 s)."""
        last = self.states[name].last_probe
        if name in self._deferred or last is None:
            return True
        return self.clock() - last >= self.cfg.probe_interval_s - PROBE_BUSY_RETRY_S

    async def probe_all(self, *, due_only: bool = False) -> None:
        """Probe every LLM engine (start, SIGHUP, CLI) or, with `due_only`
        (the periodic loop), only the ones `_probe_due` names."""
        async with self._registry_lock:
            await self._probe_all(due_only)

    async def _probe_all(self, due_only: bool) -> None:
        changed = False
        deferred: set[str] = set()
        for name, eng in self.engines.items():
            relevant = [s for s in self.specs.values() if name in self.chains.get(s.id, [])]
            if not eng.caps.needs_render:
                self.states[name].healthy = True
                self.states[name].last_probe = self.clock()
                continue
            if not relevant:
                continue
            if due_only and not self._probe_due(name):
                continue
            try:
                res = await eng.probe(relevant)
            except EngineBusy:
                # The engine is the primary and its slot is serving a user: the
                # probe is DEFERRED, never allowed to queue in front of them.
                # State is untouched; a probe that stays deferred goes stale
                # and the engine drops to shadow (fail safe). The loop retries
                # THIS engine in PROBE_BUSY_RETRY_S, not probe_interval_s.
                deferred.add(name)
                continue
            except Exception as exc:  # a probe must never take the service down
                res = ProbeResult(False, {}, f"probe crashed: {exc.__class__.__name__}")
            st = self.states[name]
            st.probe, st.healthy, st.last_probe = res, res.ok, self.clock()
            forced = res.exec_forced if res.ok else None
            if getattr(eng, "exec_forced", None) != forced and hasattr(eng, "exec_forced"):
                eng.exec_forced = forced
                changed = True
            # Repair every decision of this engine whose lock failed OR is
            # missing (a decision added by a reload), merged per decision.
            need = [s for s in relevant if not getattr(st.locks.get(s.id), "ok", False)]
            if res.ok and need:
                fresh = await self._attach(eng, need)
                st.locks = {**st.locks, **fresh}
                self._write_locks(name, fresh)
                changed = True
            # A decision whose own [probe].known pairs failed loses THIS
            # engine (its lock fails, so it has no hash and is skipped);
            # the engine stays healthy for every other decision. The next
            # passing probe repairs it through `need` above.
            ids = {s.id for s in relevant}
            bad = {did: LockResult(False, reason=why)
                   for did, why in (res.decision_failures if res.ok else {}).items()
                   if did in ids}
            if bad:
                st.locks = {**st.locks, **bad}
                self._write_locks(name, bad)
                changed = True
        self._deferred = deferred
        self.probe_deferred = bool(deferred)
        if changed:
            await asyncio.to_thread(self.refresh_records)

    # ---------------------------------------------------------------- helpers
    def _sem_get(self, shadow: bool = False) -> asyncio.Semaphore:
        """Two pools (A-instinct-6): calls a caller may ACT on get
        max_concurrency slots of their own; shadow work gets a separate,
        smaller pool, so queued shadow work can never sit in front of an
        enforce-target call and eat its deadline."""
        if shadow:
            if self._shadow_sem is None:
                self._shadow_sem = asyncio.Semaphore(max(1, self.cfg.max_concurrency // 2))
            return self._shadow_sem
        if self._sem is None:
            self._sem = asyncio.Semaphore(max(1, self.cfg.max_concurrency))
        return self._sem

    def _probe_fresh(self, name: str) -> bool:
        st = self.states[name]
        if not self.engines[name].caps.needs_render:
            return True
        if st.last_probe is None:
            return False
        interval = self.cfg.probe_interval_s
        # probe_interval_s = 0 turns periodic conformance OFF; then no probe
        # is ever "fresh" for an LLM engine, so it can never enforce (one
        # startup probe must not vouch for an engine forever).
        return interval > 0 and (self.clock() - st.last_probe) <= 2 * interval

    def lifecycle(self, did: str, name: str, ceiling: str,
                  view: View | None = None) -> tuple[str, str | None]:
        v = view or self.view()
        spec, eng = v.specs[did], self.engines[name]
        return effective_mode(LifecycleInputs(
            spec_mode=spec.policy.mode,
            gate_ok=v.gates.get((did, name), False),
            calib_ok=v.calib.get((did, name)) is not None,
            engine_healthy=self.states[name].healthy,
            probe_fresh=self._probe_fresh(name),
            probabilistic=eng.caps.probs,
            demoted=self.demotions.reason(did),
            ceiling=ceiling))

    def _thresholds(self, did: str, name: str, crec: dict | None) -> dict | None:
        if not crec:
            return None
        th = dict(crec.get("thresholds") or {})
        st = self.states[name]
        if st.probe is not None and st.probe.nondeterministic:
            sd = max((v for k, v in st.probe.checks.items() if k.startswith("replay_std")
                      and isinstance(v, (int, float))), default=0.0)
            th = {k: (min(1.0, v + 2 * sd) if isinstance(v, (int, float)) else v)
                  for k, v in th.items()}
        return th

    # ---------------------------------------------------------------- cascade
    async def _evaluate(self, spec: DecisionSpec, name: str, res, items_in,
                        view: View | None = None) -> Outcome:
        eng = self.engines[name]
        crec = (view or self.view()).calib.get((spec.id, name))
        calibrated = bool(crec) and eng.caps.probs
        T = float(crec["T"]) if calibrated else None
        thresholds = self._thresholds(spec.id, name, crec) if calibrated else None

        def one(row) -> tuple[Answer, str, str | None]:
            q, logits = mask_mechanical(spec, row.q, row.logits, row.mechanical)
            ok_cal = calibrated and not row.defer
            try:
                ans = build_answer(spec, q=q, logits=logits, label_mass=row.label_mass,
                                   truncated=row.truncated, temperature=T, calibrated=ok_cal)
            except ValueError:
                raise EngineError("engine returned an all-zero label distribution") from None
            ans.mechanical = bool(row.mechanical)
            action, reason = decide_action(spec, ans, thresholds=thresholds,
                                           head_engine=eng.caps.head, ood=row.ood)
            return ans, action, reason

        if spec.type != "rank":
            ans, action, reason = one(res.rows[0])
            return Outcome(name, ans, action, reason, None, res.exec_used, res.engine_ms)
        if len(res.rows) != len(items_in):
            raise EngineError("rank: engine returned the wrong number of rows")
        out_items, reasons = [], []
        pos = spec.positive
        for it, row in zip(items_in, res.rows):
            ans, action, reason = one(row)
            p = ans.probabilities.get(pos) if ans.probabilities else None
            out_items.append({"id": it["id"], "p": p, "label_mass": row.label_mass,
                              "action": action})
            if reason in ("uncalibrated", "labels_truncated", "low_label_mass", "ood_input"):
                reasons.append(reason)
        if not calibrated or any(i["p"] is None for i in out_items):
            # An uncalibrated rank never "acts", whatever its items' labels
            # (all-no_fit rows used to aggregate to act — B-instinct-08).
            action, reason = "abstain", "uncalibrated"
        elif reasons:
            action, reason = "abstain", reasons[0]
        else:
            action, reason = "act", None
        return Outcome(name, None, action, reason, out_items, res.exec_used, res.engine_ms)

    def _primary_skip(self, spec: DecisionSpec, eng: Engine, ceiling: str,
                      baseline: Any) -> str | None:
        """Runtime half of the primary rule (the loader only checks the chain):
        a primary binding may score an `async` decision only when nobody acts
        on the verdict, and a `substitute` decision only on a request whose
        caller declares it would make the substituted primary call anyway."""
        if not eng.binding.allow_primary:
            return None
        use = spec.policy.primary_use
        if use == "async":
            return "primary_async_only" if MODE_ORDER[ceiling] >= _ACTABLE else None
        if use == "substitute":
            return None if baseline == SUBSTITUTE_BASELINE else "primary_not_substitute"
        return "primary_not_substitute"   # "none" never reaches a chain; belt and braces

    async def _cascade(self, spec: DecisionSpec, inputs: dict, items_in: list[dict] | None,
                       deadline_at: float, ceiling: str = "enforce", *,
                       view: View | None = None, baseline: Any = None,
                       released: asyncio.Event | None = None,
                       progress: dict | None = None,
                       ) -> tuple[Outcome | None, list[dict], str | None]:
        """Walk the chain under the deadline (plan §5.5).

        The answer is the first `act` whose engine's lifecycle reaches the
        request's target mode (min of spec mode and ceiling): an `act` from an
        engine that could only ever shadow (no gate yet — `linear` as the
        McNemar baseline, typically) must not hide a later engine that can
        enforce. With no such act, the answer is the first act (it is what
        the service WOULD have done), else the FIRST result from a
        probabilistic engine — chain order is tier order, so a row nobody
        acted on is credited to the highest tier that answered (the 27B, not
        its 0.6B fallback or `linear`; R-instinct-2) — else `rules`, so
        shadow rows carry the model's distribution, not rules' one-hot.
        Every attempted engine's own view (label, probabilities, label_mass)
        is kept in its cascade entry.

        When the target can act (canary/enforce), a probabilistic engine
        whose lifecycle reaches the target and that SCORED the row is
        terminal even when it does not act: a later, lower tier never
        overrides it (the 0.6B answers only when the 27B is skipped or
        fails). The walk stops at that answer. Below that (shadow/off) nothing is acted on, so the walk goes
        on through the whole chain under the deadline: shadow data must
        measure EVERY engine, including on the rows an earlier engine was
        confident about (A-instinct-2).

        `released`, when given, is set as soon as every engine bound to the
        PRIMARY (allow_primary) has been attempted — the moment the walk no
        longer touches the caller's own model — and `progress` then holds the
        live `cascade`/`results` lists, so decide() can answer a shadow
        caller early and finish the walk in the background (R-instinct-1).
        """
        v = view or self.view()
        cascade: list[dict] = []
        final: Outcome | None = None
        results: list[Outcome] = []
        target = min_mode(spec.policy.mode, ceiling)
        walk_all = MODE_ORDER[target] < _ACTABLE
        last_err: str | None = None
        chain = list(v.chains.get(spec.id, []))
        if spec.mechanical and mechanical_label(spec, inputs):
            # Mechanical facts are computed, never judged: only rules answer.
            chain = [e for e in chain if self.engines[e].adapter == "rules"]
            if not chain and "rules" in self.engines:
                chain = ["rules"]
        texts = [it["text"] for it in items_in] if items_in is not None else None
        if progress is not None:
            progress["cascade"], progress["results"] = cascade, results
        last_primary = max((i for i, n in enumerate(chain)
                            if self.engines[n].binding.allow_primary), default=-1)
        ran = False   # an earlier engine already spent part of the deadline
        for i, name in enumerate(chain):
            if released is not None and i > last_primary:
                released.set()
            eng, st = self.engines[name], self.states[name]
            is_rules = eng.adapter == "rules"
            remaining_ms = (deadline_at - self.clock()) * 1000
            if released is not None and released.is_set():
                # Background half of a shadow walk: the caller already has its
                # answer and nobody waits on this engine, so it gets its OWN
                # budget, not what the primary left of the caller's deadline —
                # or the later tiers are only ever measured on short prompts.
                remaining_ms = float(eng.binding.timeout_ms) if eng.caps.needs_render \
                    else max(remaining_ms, 1000.0)
            lk = st.locks.get(spec.id)
            if eng.adapter != "rules" and (lk is None or not lk.ok):
                lr = (lk.reason or "") if lk is not None else ""
                why = ("label_lock_failed" if lr.startswith("label_lock_failed")
                       else "conformance_failed" if lr.startswith("known_answer")
                       else "engine_unavailable")
                cascade.append({"engine": name, "action": "skipped", "reason": why, "ms": 0.0})
                last_err = last_err or why
                continue
            if not is_rules and not st.healthy:
                cascade.append({"engine": name, "action": "skipped",
                                "reason": "engine_unavailable", "ms": 0.0})
                last_err = last_err or "engine_unavailable"
                continue
            why = self._primary_skip(spec, eng, ceiling, baseline)
            if why:
                cascade.append({"engine": name, "action": "skipped", "reason": why,
                                "ms": 0.0})
                last_err = last_err or why
                continue
            if not is_rules and remaining_ms < eng.p95_ms():
                cascade.append({"engine": name, "action": "skipped", "reason": "deadline",
                                "ms": 0.0})
                last_err = last_err or "deadline"
                continue
            t0 = self.clock()
            starved = ran and eng.caps.needs_render and remaining_ms < eng.binding.timeout_ms
            ran_before, ran = ran, ran or eng.caps.needs_render
            try:
                timeout = max(0.001, remaining_ms / 1000) if not is_rules else None
                req = ScoreReq(spec=spec, inputs=inputs, items=texts,
                               label_ids=lk.ids if lk else None,
                               deadline_s=max(0.001, remaining_ms / 1000))
                res = await asyncio.wait_for(eng.score(req), timeout=timeout)
                out = await self._evaluate(spec, name, res, items_in, v)
            except EngineBusy:
                # The primary's slot is serving someone: skip in ~1 ms, never
                # queue behind them. Not an engine fault (no auto-demotion,
                # no latency sample), just "not now".
                ran = ran_before          # and it spent none of the deadline
                cascade.append({"engine": name, "action": "skipped", "reason": "engine_busy",
                                "ms": round((self.clock() - t0) * 1000, 3)})
                last_err = last_err or "engine_busy"
                continue
            except asyncio.TimeoutError:
                ms = (self.clock() - t0) * 1000
                eng.record_latency(ms)
                # Starved: an earlier engine spent the shared deadline and this
                # one got less than its own timeout — that is the deadline, not
                # an engine fault, so it never feeds auto-demotion.
                why = "deadline" if starved else "engine_timeout"
                cascade.append({"engine": name, "action": "fallback",
                                "reason": why, "ms": round(ms, 3)})
                last_err = why
                continue
            except InputError as exc:
                # The CALLER's input (validated at the boundary; this is the
                # belt): not an engine fault, so it never feeds auto-demotion
                # (_observe counts only "fallback" entries).
                cascade.append({"engine": name, "action": "skipped", "reason": "input_error",
                                "ms": round((self.clock() - t0) * 1000, 3),
                                "error": str(exc)[:200]})
                last_err = last_err or "engine_unavailable"
                continue
            except (EngineError, OSError) as exc:
                cascade.append({"engine": name, "action": "fallback",
                                "reason": "engine_unavailable", "ms": round(
                                    (self.clock() - t0) * 1000, 3),
                                "error": str(exc)[:200]})
                last_err = "engine_unavailable"
                continue
            except Exception as exc:  # noqa: BLE001 - engine trouble is a fallback, never a 500
                cascade.append({"engine": name, "action": "fallback",
                                "reason": "engine_unavailable", "ms": round(
                                    (self.clock() - t0) * 1000, 3),
                                "error": f"{exc.__class__.__name__}: {str(exc)[:160]}"})
                last_err = "engine_unavailable"
                continue
            entry = {"engine": name, "action": out.action, "reason": out.reason,
                     "ms": round(out.engine_ms, 3),
                     # which exact thing scored this row: the shadow soak a
                     # promotion needs is counted per engine AND hash
                     "hash": (v.hashes.get((spec.id, name)) or "")[:16] or None}
            if out.answer is not None and out.answer.confidence:
                # per-engine view for shadow analysis (the final answer may be
                # a later engine's)
                entry["label"] = out.answer.label
                entry["p_top"] = round(out.answer.confidence["p_top"], 6)
                if eng.caps.probs:
                    entry["probabilities"] = {k: round(v, 6) for k, v in
                                              (out.answer.probabilities or {}).items()}
                    entry["label_mass"] = out.answer.label_mass
            cascade.append(entry)
            results.append(out)
            if out.action == "act":
                mode, _ = self.lifecycle(spec.id, name, ceiling, v)
                entry["mode"] = mode
                if final is None and MODE_ORDER[mode] >= MODE_ORDER[target]:
                    final = out
                    if not walk_all:
                        break
            elif not walk_all and final is None and eng.caps.probs and (
                    MODE_ORDER[self.lifecycle(spec.id, name, ceiling, v)[0]]
                    >= MODE_ORDER[target] if eng.adapter == "linear"
                    else self._judged(spec, out)):
                # A full-model tier SCORED the row and declined to act (spawn,
                # below threshold, ...): its verdict is the answer, whatever
                # its own lifecycle (a stale probe, a gate for an older hash).
                # A later, lower tier (the 0.6B behind the 27B) only answers
                # when this one is skipped or FAILS (no usable row) — it never
                # outranks it. Stopping only ever REDUCES enforcement: the
                # fail-safe side. `linear` is the tier-0 baseline, not a full
                # model: its non-act ends the walk only when it could enforce.
                # The answer is still _pick_final's (an earlier shadow-only
                # act stays the "would" answer); nothing later is consulted.
                break
        if released is not None:
            released.set()
        if final is None:
            final = self._pick_final(results)
        return final, cascade, last_err

    @staticmethod
    def _judged(spec: DecisionSpec, out: Outcome) -> bool:
        """The engine gave a VERDICT on this row, not a failure: it answered,
        its label set was not cut, the input was in distribution and its
        probability mass stayed on the labels."""
        a = out.answer
        if a is None or a.label is None:
            return False
        if out.reason in _ENGINE_FAILED or a.labels_truncated:
            return False
        return a.label_mass is None or a.label_mass >= spec.policy.min_label_mass

    def _pick_final(self, results: list[Outcome]) -> Outcome | None:
        """No act reached the target: the first act, else the FIRST
        probabilistic result (chain order = tier order), else the last."""
        if not results:
            return None
        acts = [o for o in results if o.action == "act"]
        if acts:
            return acts[0]
        probs = [o for o in results if self.engines[o.engine].caps.probs]
        return probs[0] if probs else results[-1]

    # ----------------------------------------------------------------- decide
    def _validate_items(self, spec: DecisionSpec, items: Any) -> list[dict] | None:
        if spec.type != "rank":
            if items is not None:
                raise InputError("items are only valid for rank decisions")
            return None
        if not isinstance(items, list) or not items:
            raise InputError("rank decisions need a non-empty items list")
        if len(items) > spec.rank_max_items:
            raise InputError(f"at most {spec.rank_max_items} items")
        ids = set()
        out = []
        for it in items:
            if not isinstance(it, dict) or set(it) - {"id", "text"} or not isinstance(
                    it.get("id"), str) or not isinstance(it.get("text"), str):
                raise InputError("items must be [{id: str, text: str}]")
            if it["id"] in ids:
                raise InputError(f"duplicate item id {it['id']!r}")
            ids.add(it["id"])
            out.append({"id": it["id"], "text": it["text"]})
        return out

    async def decide(self, req: dict[str, Any]) -> dict[str, Any]:
        t_start = self.clock()
        did = req["decision"]
        v = self.view()
        spec = v.specs.get(did)
        trace_id = new_trace_id()
        ceiling = req.get("ceiling") or "enforce"
        context = req.get("context") or {}
        if spec is None:
            if did in self.spec_errors:
                return self._respond(None, req, trace_id, t_start, outcome=None, cascade=[],
                                     mode=min_mode("shadow", ceiling), reason="registry_invalid",
                                     view=v)
            raise UnknownDecision(did)
        inputs = validate_inputs(spec, req.get("inputs"))
        items_in = self._validate_items(spec, req.get("items"))
        deadline_ms = min(int(req.get("deadline_ms") or spec.policy.deadline_ms),
                          spec.policy.deadline_ms)
        target = min_mode(spec.policy.mode, ceiling)
        common = dict(spec=spec, req=req, trace_id=trace_id, t_start=t_start, inputs=inputs,
                      items_in=items_in, deadline_ms=deadline_ms, view=v)
        if any(context.get(c) is True for c in spec.forbidden_contexts):
            return self._respond(outcome=None, cascade=[], mode=target, reason="eval_context",
                                 **common)
        if spec.policy.mode == "off":
            return self._respond(outcome=None, cascade=[], mode="off", reason="lifecycle_off",
                                 **common)
        shadowish = target in ("off", "shadow")
        # shadow_queue bounds shadow work WAITING as well as running: it is
        # counted from here, so a burst beyond it is dropped, never queued.
        if shadowish and self.shadow_inflight >= self.cfg.shadow_queue:
            return self._respond(outcome=None, cascade=[], mode=target, reason="overload",
                                 **common)
        deadline_at = t_start + deadline_ms / 1000
        if shadowish:
            self.shadow_inflight += 1
        run = self._run(spec, req, ceiling, target, shadowish, deadline_at, common)
        if not (shadowish and req.get("return_after") == "primary"):
            return await run()
        # R-instinct-1: a shadow caller that serializes with its own primary
        # call (the router's classify) waits only until the walk has left
        # the primary; the rest of the chain is measured in the background
        # and ledgered under the same trace_id. Never on an actable target:
        # a caller that may act always gets the whole answer.
        released = asyncio.Event()
        progress: dict = {}
        task = asyncio.get_running_loop().create_task(run(released, progress))
        self._bg.add(task)            # held from birth: a caller that goes away
        task.add_done_callback(self._bg_done)   # must not orphan the walk
        waiter = asyncio.get_running_loop().create_task(released.wait())
        try:
            await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            waiter.cancel()
        if task.done():
            return task.result()
        results = list(progress.get("results") or [])
        outcome = self._pick_final(results)
        mode = (self.lifecycle(spec.id, outcome.engine, ceiling, v)[0]
                if outcome is not None else target)
        resp = self._build(spec=spec, req=req, trace_id=trace_id, t_start=t_start,
                           outcome=outcome, cascade=list(progress.get("cascade") or []),
                           mode=mode, reason="shadow_pending", view=v, partial=True)
        return resp

    def _bg_done(self, task: asyncio.Task) -> None:
        self._bg.discard(task)
        if not task.cancelled():
            task.exception()   # retrieved: a crash here must not warn at exit

    def _run(self, spec: DecisionSpec, req: dict, ceiling: str, target: str,
             shadowish: bool, deadline_at: float, common: dict):
        """The queued + cascaded + ledgered half of decide(). The caller has
        already counted this call in shadow_inflight when shadowish."""
        t_start, v = common["t_start"], common["view"]

        async def go(released: asyncio.Event | None = None,
                     progress: dict | None = None) -> dict:
            sem = self._sem_get(shadow=shadowish)
            try:
                try:
                    await asyncio.wait_for(sem.acquire(),
                                           timeout=max(0.0, deadline_at - self.clock()))
                except asyncio.TimeoutError:
                    return self._respond(outcome=None, cascade=[], mode=target,
                                         reason="overload", **common)
                t_queue = self.clock()
                try:
                    outcome, cascade, err = await self._cascade(
                        spec, common["inputs"], common["items_in"], deadline_at, ceiling,
                        view=v, baseline=req.get("baseline"), released=released,
                        progress=progress)
                finally:
                    sem.release()
            finally:
                if shadowish:
                    self.shadow_inflight -= 1
                if released is not None:
                    released.set()
            if outcome is None:
                return self._respond(outcome=None, cascade=cascade, mode=target,
                                     reason=err or "engine_unavailable",
                                     queue_ms=(t_queue - t_start) * 1000, **common)
            mode, mode_reason = self.lifecycle(spec.id, outcome.engine, ceiling, v)
            return self._respond(outcome=outcome, cascade=cascade, mode=mode,
                                 reason=mode_reason, queue_ms=(t_queue - t_start) * 1000,
                                 **common)
        return go

    def _respond(self, spec: DecisionSpec | None, req: dict, trace_id: str, t_start: float, *,
                 outcome: Outcome | None, cascade: list[dict], mode: str, reason: str | None,
                 inputs: dict | None = None, items_in: list | None = None,
                 deadline_ms: int | None = None, queue_ms: float = 0.0,
                 view: View | None = None) -> dict:
        v = view or self.view()
        resp = self._build(spec, req, trace_id, t_start, outcome=outcome, cascade=cascade,
                           mode=mode, reason=reason, queue_ms=queue_ms, view=v)
        ans = outcome.answer if outcome else None
        self._ledger(resp, spec, req, inputs, items_in, deadline_ms, ans, v)
        return resp

    def _build(self, spec: DecisionSpec | None, req: dict, trace_id: str, t_start: float, *,
               outcome: Outcome | None, cascade: list[dict], mode: str, reason: str | None,
               queue_ms: float = 0.0, view: View | None = None,
               partial: bool = False) -> dict:
        """The response body (no ledger). `partial` marks an early shadow
        answer: never enforced, and its ledger row is written by the
        background walk under the same trace_id."""
        v = view or self.view()
        did = req["decision"]
        request_id = req.get("request_id")
        if outcome is None:
            action, enforce = "fallback", False
            fb_reason = reason or "engine_unavailable"
        else:
            action = outcome.action
            in_canary = canary_bucket(request_id, spec.policy.canary_pct) if spec else False
            enforce = is_enforced(mode, in_canary, action) and not partial
            if partial:
                fb_reason = reason
            elif enforce:
                fb_reason = None
            elif action != "act":
                fb_reason = outcome.reason or "below_threshold"
            elif mode == "canary" and not in_canary:
                fb_reason = "canary_out"
            elif self.demotions.reason(did):
                # A demoted decision says so, whichever engine answered and
                # whatever other cap also held it (B-instinct-06).
                fb_reason = "demoted"
            else:
                fb_reason = reason or "lifecycle_shadow"
        ans = outcome.answer if outcome else None
        eng_name = outcome.engine if outcome else None
        dhash = v.hashes.get((did, eng_name)) if eng_name else None
        eng_obj = None
        if eng_name:
            e = self.engines[eng_name]
            b = e.binding
            lk = self.states[eng_name].locks.get(did)
            eng_obj = {"id": eng_name, "adapter": e.adapter, "model": b.model or None,
                       "model_sha256": (b.model_sha256 or None) if e.caps.needs_render else None,
                       "exec": outcome.exec_used,
                       "label_token_ids": (lk.ids if (lk and lk.ids) else None)}
        answer = None
        if spec is not None and ans is not None:
            answer = {"type": spec.type, "label": ans.label,
                      "probabilities": ans.probabilities,
                      "raw_probabilities": ans.raw_probabilities,
                      "calibrated": ans.calibrated, "confidence": ans.confidence,
                      "label_mass": ans.label_mass, "labels_truncated": ans.labels_truncated,
                      "expected_value": ans.expected_value}
        total_ms = (self.clock() - t_start) * 1000
        resp = {
            "contract": "instinct/1",
            "decision": did,
            "decision_version": spec.version if spec else None,
            "decision_hash": dhash,
            "trace_id": trace_id, "request_id": request_id,
            "mode": mode, "enforce": enforce, "action": action,
            "answer": answer,
            "items": outcome.items if outcome else None,
            "would": {"label": ans.label if ans else None,
                      "action": action} if outcome else None,
            "fallback": {"used": not enforce, "reason": fb_reason},
            "engine": eng_obj,
            "cascade": cascade,
            "latency_ms": {"queue": round(queue_ms, 3),
                           "engine": round(sum(c.get("ms", 0.0) for c in cascade), 3),
                           "total": round(total_ms, 3)},
        }
        if partial:
            resp["partial"] = True
        return resp

    def _ledger(self, resp: dict, spec: DecisionSpec | None, req: dict, inputs, items_in,
                deadline_ms, ans: Answer | None, v: View | None = None) -> None:
        baseline = req.get("baseline")
        agree = None
        blabel = baseline_label(spec, baseline) if spec is not None else None
        if ans is not None and blabel is not None:
            agree = ans.label == blabel
        row = {
            "ts": self.wall(), "kind": "decide", "trace_id": resp["trace_id"],
            "request_id": resp["request_id"],
            "caller": (req.get("context") or {}).get("caller"),
            "decision": resp["decision"], "version": resp["decision_version"],
            "decision_hash": (resp["decision_hash"] or "")[:16] or None,
            "mode": resp["mode"], "enforce": resp["enforce"], "action": resp["action"],
            "label": ans.label if ans else None,
            "probabilities": ans.probabilities if ans else None,
            "raw_probabilities": ans.raw_probabilities if ans else None,
            "label_mass": ans.label_mass if ans else None,
            "confidence": ans.confidence if ans else None,
            "truncated": ans.labels_truncated if ans else [],
            "calibrated": ans.calibrated if ans else False,
            "fallback_reason": resp["fallback"]["reason"],
            "engine": resp["engine"], "exec": (resp["engine"] or {}).get("exec"),
            "model_sha256": (resp["engine"] or {}).get("model_sha256"),
            "cascade": resp["cascade"], "latency_ms": resp["latency_ms"],
            "deadline_ms": deadline_ms, "baseline": baseline, "agree": agree,
            "input_sha256": input_sha256(req.get("inputs"), req.get("items")),
        }
        if resp["items"] is not None:
            row["items"] = resp["items"]
        mode = (spec.log_inputs if spec and spec.log_inputs else self.cfg.log_inputs)
        if mode == "excerpt" and isinstance(req.get("inputs"), dict):
            row["input_excerpt"] = excerpt(req["inputs"])
        elif mode == "full":
            row["input_full"] = {"inputs": req.get("inputs"), "items": req.get("items")}
        self._safe_write(row)
        if spec is not None:
            self._observe(spec, resp, v)

    def _safe_write(self, row: dict, *, feedback: bool = False) -> None:
        """Every ledger write goes through here: a full disk or a vanished
        ledger dir must never turn into a caller-visible error (decide,
        route, debug score and feedback alike)."""
        try:
            (self.ledger.feedback if feedback else self.ledger.write)(row)
        except OSError:
            pass

    def _observe(self, spec: DecisionSpec, resp: dict, view: View | None = None) -> None:
        """Feed auto-demotion (plan §5.7). A call counts as failed when ANY
        engine it attempted timed out or errored, or it was shed — not only
        when the whole chain failed: `rules` is last in every chain and
        always answers, so "final action is fallback" would never fire.
        label_mass is watched per engine against THAT engine's calibration
        reference, from every row it scored (not just rows that acted)."""
        cascade = resp["cascade"] or []
        failed = any(c.get("action") == "fallback" and c.get("reason") != "deadline"
                     for c in cascade) or (
            resp["action"] == "fallback" and resp["fallback"]["reason"] in (
                "engine_timeout", "engine_unavailable", "overload"))
        self.autodemoter.observe(spec.id, failed=failed, label_mass=None, mass_ref_p50=None)
        for c in cascade:
            m = c.get("label_mass")
            if not isinstance(m, (int, float)) or isinstance(m, bool):
                continue
            crec = (view or self.view()).calib.get((spec.id, c["engine"]))
            ref = ((crec or {}).get("label_mass_ref") or {}).get("p50")
            self.autodemoter.observe_mass(spec.id, c["engine"], float(m), ref)

    # ------------------------------------------------------------------ route
    async def route(self, req: dict[str, Any]) -> dict[str, Any]:
        t0 = self.clock()
        f = req["features"]
        spec = self.specs.get(TASK_CLASS)
        base = {"contract": "instinct-route/1", "request_id": req.get("request_id"),
                "pool_fit": None}
        if spec is None:
            trace = new_trace_id()
            self._safe_write({"ts": self.wall(), "kind": "route", "trace_id": trace,
                              "request_id": req.get("request_id"), "decision": TASK_CLASS,
                              "action": "fallback", "fallback_reason": "registry_invalid",
                              "mode": "off", "enforce": False})
            return {**base, "trace_id": trace, "action": "fallback", "enforce": False,
                    "mode": "off", "task_class": None, "reason": "registry_invalid",
                    "latency_ms": round((self.clock() - t0) * 1000, 3)}
        inputs = {k: f[k] for k in spec.inputs if k in f}
        d = await self.decide({"contract": "instinct/1", "decision": TASK_CLASS,
                               "request_id": req.get("request_id"), "inputs": inputs,
                               "ceiling": "enforce", "deadline_ms": req.get("deadline_ms"),
                               "context": {"caller": "hydra", "eval": False}})
        ans = d["answer"]
        task_class = None
        if ans is not None:
            mech = bool(spec.mechanical) and mechanical_label(spec, inputs) is not None
            task_class = {"label": ans["label"], "probabilities": ans["probabilities"],
                          "calibrated": ans["calibrated"], "mechanical": mech,
                          "decision_hash": d["decision_hash"]}
        action = d["action"] if d["action"] in ("act", "abstain", "fallback") else "abstain"
        return {**base, "trace_id": d["trace_id"], "action": action, "enforce": d["enforce"],
                "mode": d["mode"], "task_class": task_class,
                "reason": None if d["enforce"] else d["fallback"]["reason"],
                "latency_ms": round((self.clock() - t0) * 1000, 3)}

    # ------------------------------------------------------------------ views
    def decisions_view(self) -> dict:
        out = []
        for did, spec in sorted(self.specs.items()):
            engines = []
            for name in self.chains[did]:
                mode, reason = self.lifecycle(did, name, "enforce")
                lk = self.states[name].locks.get(did)
                h = self.hashes.get((did, name))
                engines.append({"engine": name, "decision_hash": h[:16] if h else None,
                                "lock_ok": (lk.ok if lk else self.engines[name].adapter ==
                                            "rules"),
                                "lock_reason": lk.reason if lk else None,
                                "calibrated": self.calib.get((did, name)) is not None,
                                "gate_passed": self.gates.get((did, name), False),
                                "healthy": self.states[name].healthy,
                                "effective_mode": mode, "reason": reason})
            out.append({"id": did, "version": spec.version, "type": spec.type,
                        "target_mode": spec.policy.mode, "chain": self.chains[did],
                        "demoted": self.demotions.reason(did), "engines": engines,
                        "warnings": self.chain_warnings(did)})
        return {"decisions": out, "invalid": dict(sorted(self.spec_errors.items()))}

    def chain_warnings(self, did: str) -> list[str]:
        """An endpoint the chain scores on whose bindings ALL failed the
        identity probe: the model served there matches no binding (a default
        swap the config was not updated for), so that tier is silently
        skipped and a lower one decides. Fail safe, but worth saying."""
        by_url: dict[str, list[str]] = {}
        for name in self.chains.get(did, []):
            e = self.engines[name]
            if e.caps.needs_render and e.binding.url:
                by_url.setdefault(e.binding.url.rstrip("/"), []).append(name)
        out = []
        for url, names in sorted(by_url.items()):
            probes = [self.states[n].probe for n in names]
            if not all(p is not None and not p.ok and (p.reason or "").startswith("identity")
                       for p in probes):
                continue
            served = probes[0].checks.get("identity")
            out.append(f"no binding in the chain matches the model served at {url} "
                       f"(serving {served!r}; tried {', '.join(names)})")
        return out

    def engines_view(self) -> dict:
        out = []
        used = {n for chain in self.chains.values() for n in chain}
        for name, e in sorted(self.engines.items()):
            st, b = self.states[name], e.binding
            out.append({
                "id": name, "adapter": e.adapter, "caps": e.caps.__dict__,
                # in no decision's chain: never attached or probed (the stub
                # bindings outside the stub smoke), so `healthy` means nothing
                "unused": name not in used,
                "healthy": st.healthy,
                "last_probe_age_s": (round(self.clock() - st.last_probe, 3)
                                     if st.last_probe is not None else None),
                "probe": ({"ok": st.probe.ok, "reason": st.probe.reason,
                           "nondeterministic": st.probe.nondeterministic,
                           "exec_forced": st.probe.exec_forced}
                          if st.probe else None),
                "p50_ms": e.p50_ms(), "p95_ms": e.p95_ms(),
                "pins": {"url": b.url or None, "model": b.model or None,
                         "model_sha256": b.model_sha256 or None,
                         "model_revision": b.model_revision or None,
                         "image_digest": b.image_digest or None,
                         "sglang_commit": b.sglang_commit or None,
                         "exec": getattr(e, "exec", None)}})
        return {"engines": out, "invalid": dict(sorted(self.cfg.engine_errors.items()))}

    def metrics_text(self) -> str:
        eff = {}
        cal = {}
        for did in self.specs:
            eff[did] = any(self.lifecycle(did, n, "enforce")[0] == "enforce"
                           for n in self.chains[did])
            cal[did] = any(self.calib.get((did, n)) is not None for n in self.chains[did])
        return self.ledger.prometheus(
            engines_up={n: st.healthy for n, st in self.states.items()},
            calibrated=cal, effective_enforce=eff)

    async def score_raw(self, engine: str, query: str, items: list[str],
                        label_ids: dict[str, int]) -> dict:
        """Debug only (INSTINCT_DEBUG_SCORE=true): raw rows, no policy."""
        eng = self.engines.get(engine)
        if eng is None or not eng.caps.needs_render:
            raise InputError("debug score needs an LLM engine")
        from .render import Rendered
        r = Rendered("raw", query=query, items=list(items)) if items else Rendered(
            "raw", prompt=query)
        rows, exec_used, usage = await eng._score_rendered(r, label_ids,
                                                           eng.binding.timeout_ms / 1000)
        out = {"engine": engine, "exec": exec_used,
               "rows": [{"q": r.q, "label_mass": r.label_mass, "truncated": r.truncated}
                        for r in rows]}
        self._safe_write({"ts": self.wall(), "kind": "raw", "engine": {"id": engine},
                          "decision": None, "action": None, "mode": None,
                          "input_sha256": input_sha256(query, items)})
        return out

    def feedback(self, body: dict) -> dict:
        row = {"ts": self.wall(), **body}
        self._safe_write(row, feedback=True)
        return {"ok": True}
