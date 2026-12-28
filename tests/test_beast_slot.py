#!/usr/bin/env python3
"""beast-slot /api/slot contract tests (docs/BEAST_SLOT.md).

The dashboard extension's slot_status() is the discovery surface clients
depend on: real loaded model, slots busy/total, context, capacity, health,
auth mode. These tests pin the JSON shape against canned upstream bodies so a
llama-server or dashboard refactor can't silently break remote clients.

Contracts v2 and v3 are additive over v1 — the v1 compatibility test below
is the guard that keeps it that way.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SPEC = importlib.util.spec_from_file_location(
    "dashboard", os.path.join(REPO, "extensions", "dashboard", "dashboard.py"))
dashboard = importlib.util.module_from_spec(_SPEC)
sys.modules["dashboard"] = dashboard
_SPEC.loader.exec_module(dashboard)


# /props carries the per-slot context as default_generation_settings.n_ctx
# (server-context.cpp: meta->slot_n_ctx) — the same number /slots reports as
# n_ctx, and the only source left when the server runs --no-slots.
_PROPS = {"total_slots": 1, "model_alias": "heretic-v2-27b-mtp-q6",
          "model_path": "/weights/x.gguf",
          "default_generation_settings": {"n_ctx": 212992}}
# Current llama-server slot shape (is_processing); older builds used state.
_SLOTS_CURRENT = [{"id": 0, "n_ctx": 212992, "is_processing": True}]
_SLOTS_LEGACY = [{"id": 0, "n_ctx": 65536, "state": 1}]
_MODELS = {"data": [{"id": "heretic-v2-27b-mtp-q6"}]}
# llama-server's Prometheus text (--metrics); 501 without it.
_METRICS = ("# HELP llamacpp:requests_processing Number of requests processing.\n"
            "# TYPE llamacpp:requests_processing gauge\n"
            "llamacpp:requests_processing 1\n"
            "# HELP llamacpp:requests_deferred Number of requests deferred.\n"
            "# TYPE llamacpp:requests_deferred gauge\n"
            "llamacpp:requests_deferred 4\n")

# Every key a v1 client parses, with the nested shape it expects. v2 must keep
# all of them, identically named.
_V1_KEYS = {"beast_slot", "healthy", "model", "slots", "services", "auth"}


def _pin_engine(test, engine="llama"):
    """Pin dashboard._ENGINE for one test and restore it after. It is frozen
    from the ambient OPENBEAST_INFERENCE_BACKEND at import, BEFORE the fold
    to llama, so a Basalt / Maya / Spark-backed shell otherwise turned the
    llama answers' "mtp-single-slot" into "single-slot" plus a `backend` key."""
    saved = dashboard._ENGINE
    test.addCleanup(setattr, dashboard, "_ENGINE", saved)
    dashboard._ENGINE = engine


def _tmpdir(test):
    """tempfile.mkdtemp() that the test removes again."""
    d = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, d, ignore_errors=True)
    return d


def _fake_get(responses):
    """responses: dict of url-suffix -> (status, body-dict-or-str)."""
    def get(url, timeout=2, auth=False):
        for suffix, (st, body) in responses.items():
            if url.endswith(suffix):
                return st, body if isinstance(body, str) else json.dumps(body)
        return None, ""
    return get


class TestSlotContract(unittest.TestCase):
    def setUp(self):
        self._real_get = dashboard._get
        # _API_KEY is frozen from the ambient env at import — pin it here so
        # the auth assertions test the CODE, not whoever's shell ran pytest
        # (conf.sh exports OPENBEAST_API_KEY on every keyed rig).
        self._real_key = dashboard._API_KEY
        dashboard._API_KEY = ""
        # _kv_unified() reads the REAL repo's .run/serve-script; pin it per
        # test so capacity assertions don't depend on what this box is serving.
        self._real_kv = dashboard._kv_unified
        # Same for the backend: a shell that sourced conf.sh on a Spark-backed
        # rig exports OPENBEAST_INFERENCE_BACKEND/URL. These are llama tests.
        self._real_backend = (dashboard._BACKEND, dashboard._INFER)
        dashboard._BACKEND, dashboard._INFER = "llama", "http://127.0.0.1:8080"
        _pin_engine(self)

    def tearDown(self):
        dashboard._get = self._real_get
        dashboard._API_KEY = self._real_key
        dashboard._kv_unified = self._real_kv
        dashboard._BACKEND, dashboard._INFER = self._real_backend

    def _status(self, responses, kv=None):
        dashboard._get = _fake_get(responses)
        dashboard._kv_unified = lambda: kv
        return dashboard.slot_status()

    def test_full_healthy_contract(self):
        out = self._status({
            "/health": (200, "ok"), "/v1/models": (200, _MODELS),
            "/props": (200, _PROPS), "/slots": (200, _SLOTS_CURRENT),
            "/metrics": (200, _METRICS),
            "/api/version": (200, "version x"), "8888/": (200, ""),
        }, kv=True)
        self.assertEqual(out["beast_slot"], 3)
        self.assertEqual(out["min_client"], 1)
        self.assertTrue(out["healthy"])
        self.assertEqual(out["model"]["id"], "heretic-v2-27b-mtp-q6")
        self.assertEqual(out["model"]["ctx"], 212992)
        self.assertEqual(out["slots"], {"total": 1, "busy": 1})
        self.assertEqual(out["capacity"], {
            "ctx_shared": True, "ctx_total": 212992,
            "queue_deferred": 4, "serving_profile": "mtp-single-slot"})
        self.assertEqual(out["auth"], "open")
        # Contract keys are exactly these — clients parse this shape.
        self.assertEqual(
            set(out), {"beast_slot", "min_client", "release", "healthy", "model", "slots",
                       "capacity", "services", "auth"})

    def test_v1_client_compatibility(self):
        # v2 is additive: a v1 parser must still find every field it reads,
        # under its v1 name and with its v1 meaning.
        out = self._status({
            "/health": (200, "ok"), "/v1/models": (200, _MODELS),
            "/props": (200, _PROPS), "/slots": (200, _SLOTS_CURRENT),
        }, kv=True)
        self.assertTrue(_V1_KEYS <= set(out))
        self.assertEqual(set(out["model"]), {"id", "ctx"})
        self.assertEqual(set(out["slots"]), {"total", "busy"})
        self.assertIn(out["auth"], ("key", "open"))
        self.assertGreaterEqual(out["beast_slot"], 1)
        # ...and the rig still serves clients that old.
        self.assertLessEqual(out["min_client"], out["beast_slot"])

    def test_ctx_shared_true_means_ctx_total_is_ctx(self):
        # --kv-unified: every slot advertises the FULL n_ctx while all slots
        # draw on ONE pool. 6 × 58000 would be a 6x lie.
        many = [{"id": i, "n_ctx": 58000, "is_processing": False}
                for i in range(6)]
        out = self._status({
            "/health": (200, "ok"),
            "/props": (200, {"total_slots": 6, "model_alias": "m"}),
            "/slots": (200, many),
        }, kv=True)
        self.assertTrue(out["capacity"]["ctx_shared"])
        self.assertEqual(out["capacity"]["ctx_total"], out["model"]["ctx"])
        self.assertEqual(out["capacity"]["ctx_total"], 58000)

    def test_ctx_shared_false_multiplies_by_slots(self):
        # --no-kv-unified: llama.cpp splits n_ctx per sequence, so the
        # advertised per-slot ctx really does add up across slots.
        many = [{"id": i, "n_ctx": 58000, "is_processing": False}
                for i in range(6)]
        out = self._status({
            "/health": (200, "ok"),
            "/props": (200, {"total_slots": 6, "model_alias": "m"}),
            "/slots": (200, many),
        }, kv=False)
        self.assertFalse(out["capacity"]["ctx_shared"])
        self.assertEqual(out["capacity"]["ctx_total"], 58000 * 6)

    def test_ctx_shared_unknown_leaves_ctx_total_null(self):
        # Launch path unreadable → report null, never a guessed budget.
        out = self._status({
            "/health": (200, "ok"), "/props": (200, _PROPS),
            "/slots": (200, _SLOTS_CURRENT),
        }, kv=None)
        self.assertIsNone(out["capacity"]["ctx_shared"])
        self.assertIsNone(out["capacity"]["ctx_total"])
        self.assertEqual(out["model"]["ctx"], 212992)   # still reported

    def test_serving_profile_naming(self):
        many = [{"id": i, "n_ctx": 58000, "is_processing": i < 3}
                for i in range(6)]
        multi = self._status({
            "/health": (200, "ok"),
            "/props": (200, {"total_slots": 6, "model_alias": "m"}),
            "/slots": (200, many),
        }, kv=True)
        self.assertEqual(multi["capacity"]["serving_profile"],
                         "batched-multi-slot")
        single = self._status({
            "/health": (200, "ok"), "/props": (200, _PROPS),
            "/slots": (200, _SLOTS_CURRENT),
        }, kv=True)
        self.assertEqual(single["capacity"]["serving_profile"],
                         "mtp-single-slot")
        self.assertEqual(self._status({})["capacity"]["serving_profile"],
                         "unknown")

    def test_single_slot_engine_neutral_off_llama(self):
        # Basalt (Inkling 2 Mini on the RTX 5090) answers the llama-server
        # API and is probed as llama, but it has no llama.cpp MTP: its one
        # slot is "single-slot", not "mtp-single-slot" (rig, 2026-11-25).
        saved = dashboard._ENGINE
        try:
            dashboard._ENGINE = "basalt"
            out = self._status({
                "/health": (200, "ok"), "/props": (200, _PROPS),
                "/slots": (200, _SLOTS_CURRENT),
            }, kv=True)
            self.assertEqual(out["capacity"]["serving_profile"], "single-slot")
            # ...and it names itself: Basalt 404s an id it does not serve, so
            # clients must not get the llama catalog (client_rigs.catalog).
            self.assertEqual(out["backend"], "basalt")
            self.assertEqual(out["slots"], {"total": 1, "busy": 1})
        finally:
            dashboard._ENGINE = saved

    def test_legacy_state_field_counts_busy(self):
        out = self._status({
            "/health": (200, "ok"), "/props": (200, _PROPS),
            "/slots": (200, _SLOTS_LEGACY),
        })
        self.assertEqual(out["slots"]["busy"], 1)
        self.assertEqual(out["model"]["ctx"], 65536)

    def test_slots_endpoint_disabled_falls_back_to_props(self):
        # --no-slots on the server: busy must be null, never a guess — but ctx
        # is NOT lost, /props still carries it (default_generation_settings).
        out = self._status({
            "/health": (200, "ok"), "/v1/models": (200, _MODELS),
            "/props": (200, _PROPS), "/slots": (501, "disabled"),
        }, kv=True)
        self.assertIsNone(out["slots"]["busy"])
        self.assertEqual(out["slots"]["total"], 1)     # from /props
        self.assertEqual(out["model"]["ctx"], 212992)  # from /props
        self.assertEqual(out["capacity"]["ctx_total"], 212992)

    def test_metrics_disabled_leaves_queue_deferred_null(self):
        # /metrics answers 501 unless llama-server was started with --metrics.
        out = self._status({
            "/health": (200, "ok"), "/props": (200, _PROPS),
            "/slots": (200, _SLOTS_CURRENT), "/metrics": (501, "disabled"),
        }, kv=True)
        self.assertIsNone(out["capacity"]["queue_deferred"])

    def test_metrics_missing_entirely_leaves_queue_deferred_null(self):
        out = self._status({
            "/health": (200, "ok"), "/props": (200, _PROPS),
            "/slots": (200, _SLOTS_CURRENT),
        }, kv=True)
        self.assertIsNone(out["capacity"]["queue_deferred"])

    def test_queue_deferred_read_from_prometheus_text(self):
        out = self._status({
            "/health": (200, "ok"), "/props": (200, _PROPS),
            "/slots": (200, _SLOTS_CURRENT), "/metrics": (200, _METRICS),
        }, kv=True)
        # requests_deferred, not requests_processing — the queue, not the work.
        self.assertEqual(out["capacity"]["queue_deferred"], 4)

    def test_model_down_still_answers(self):
        out = self._status({})
        self.assertFalse(out["healthy"])
        self.assertIsNone(out["model"]["id"])
        self.assertIsNone(out["slots"]["total"])
        self.assertIsNone(out["capacity"]["ctx_total"])
        self.assertEqual(out["beast_slot"], 3)

    def test_no_prompt_or_key_material_in_output(self):
        os.environ["OPENBEAST_API_KEY"] = "super-sekrit"
        try:
            # _API_KEY is read at import; simulate a keyed dashboard.
            saved = dashboard._API_KEY
            dashboard._API_KEY = "super-sekrit"
            props = dict(_PROPS, chat_template="You are {{ system }}",
                         default_generation_settings={
                             "n_ctx": 212992,
                             "params": {"temperature": 0.7, "seed": 42}})
            slots = [dict(_SLOTS_CURRENT[0], prompt="the user's secret prompt",
                          params={"temperature": 0.7})]
            out = self._status({
                "/health": (200, "ok"), "/props": (200, props),
                "/slots": (200, slots), "/metrics": (200, _METRICS),
            }, kv=True)
            self.assertEqual(out["auth"], "key")
            blob = json.dumps(out)
            for leak in ("super-sekrit", "secret prompt", "temperature",
                         "chat_template", "seed"):
                self.assertNotIn(leak, blob)
        finally:
            dashboard._API_KEY = saved
            del os.environ["OPENBEAST_API_KEY"]

    def test_slot_count_agnostic(self):
        # Future multi-slot serving profile: same shape, bigger numbers.
        many = [{"id": i, "n_ctx": 58000,
                 "is_processing": i < 3} for i in range(6)]
        out = self._status({
            "/health": (200, "ok"),
            "/props": (200, {"total_slots": 6, "model_alias": "m"}),
            "/slots": (200, many),
        })
        self.assertEqual(out["slots"], {"total": 6, "busy": 3})


# vLLM's Prometheus text: per-engine labels, several samples per gauge
# (vllm/v1/metrics/loggers.py). kv_cache_usage_perc is a 0..1 FRACTION.
_VLLM_METRICS = (
    "# HELP vllm:num_requests_running Number of requests in model execution batches.\n"
    "# TYPE vllm:num_requests_running gauge\n"
    'vllm:num_requests_running{engine="0",model_name="q"} 3.0\n'
    'vllm:num_requests_running{engine="1",model_name="q"} 2.0\n'
    'vllm:num_requests_waiting{engine="0",model_name="q"} 4.0\n'
    'vllm:num_requests_waiting_by_reason{engine="0",model_name="q",reason="capacity"} 99.0\n'
    'vllm:kv_cache_usage_perc{engine="0",model_name="q"} 0.25\n'
    'vllm:kv_cache_usage_perc{engine="1",model_name="q"} 0.5\n')
_VLLM_MODELS = {"object": "list", "data": [
    {"id": "Qwen3.8 27B NVFP4 (vLLM TP2)", "object": "model",
     "max_model_len": 262144}]}


class TestRemoteBackends(unittest.TestCase):
    """INFERENCE_BACKEND=vllm|tensorfold (docs/DGX_SPARK_PLAN.md): the same
    contract version, plus `backend` and `capacity.kv_usage`, which appear
    ONLY there — a llama rig's answer is unchanged (pinned by
    TestSlotContract.test_full_healthy_contract's exact key sets)."""

    def setUp(self):
        self._saved = (dashboard._get, dashboard._API_KEY, dashboard._kv_unified,
                       dashboard._BACKEND, dashboard._INFER, dashboard._EDGE_GATE,
                       os.environ.get("OPENBEAST_INFERENCE_SLOTS"))
        dashboard._API_KEY = ""
        dashboard._EDGE_GATE = False
        dashboard._INFER = "http://10.0.0.5:8000"
        # A llama-only probe must never be consulted on these branches.
        dashboard._kv_unified = lambda: self.fail("_kv_unified read on a remote backend")
        _pin_engine(self)

    def tearDown(self):
        (dashboard._get, dashboard._API_KEY, dashboard._kv_unified,
         dashboard._BACKEND, dashboard._INFER, dashboard._EDGE_GATE, slots) = self._saved
        if slots is None:
            os.environ.pop("OPENBEAST_INFERENCE_SLOTS", None)
        else:
            os.environ["OPENBEAST_INFERENCE_SLOTS"] = slots

    def _status(self, backend, responses, slots=None):
        dashboard._BACKEND = dashboard._ENGINE = backend   # as configured: no fold
        if slots is None:
            os.environ.pop("OPENBEAST_INFERENCE_SLOTS", None)
        else:
            os.environ["OPENBEAST_INFERENCE_SLOTS"] = str(slots)
        seen = []

        def get(url, timeout=2, auth=False):
            seen.append(url)
            return _fake_get(responses)(url, timeout, auth)
        dashboard._get = get
        out = dashboard.slot_status()
        self.seen = seen
        return out

    def test_vllm_maps_models_and_metrics(self):
        out = self._status("vllm", {
            "8000/health": (200, ""), "/v1/models": (200, _VLLM_MODELS),
            "8000/metrics": (200, _VLLM_METRICS),
        }, slots=8)
        self.assertEqual(out["beast_slot"], 3)
        self.assertEqual(out["min_client"], 1)
        self.assertTrue(out["healthy"])           # an EMPTY 200 is healthy
        self.assertEqual(out["backend"], "vllm")
        self.assertEqual(out["model"], {"id": "Qwen3.8 27B NVFP4 (vLLM TP2)",
                                        "ctx": 262144})
        self.assertEqual(out["slots"], {"total": 8, "busy": 5})   # summed engines
        self.assertEqual(out["capacity"], {
            "ctx_shared": True, "ctx_total": None, "queue_deferred": 4,
            "kv_usage": 0.5, "serving_profile": "batched-multi-slot"})
        self.assertTrue(out["services"]["model"])
        self.assertEqual(
            set(out), {"beast_slot", "min_client", "release", "healthy", "backend", "model",
                       "slots", "capacity", "services", "auth"})
        # Every probe went to INFERENCE_URL, none to llama's /props or /slots.
        self.assertFalse(any(u.endswith(("/props", "/slots")) for u in self.seen))
        self.assertTrue(all(u.startswith("http://10.0.0.5:8000")
                            for u in self.seen if "8000" in u))

    def test_vllm_is_v1_compatible(self):
        out = self._status("vllm", {"8000/health": (200, ""),
                                    "/v1/models": (200, _VLLM_MODELS)})
        self.assertTrue(_V1_KEYS <= set(out))
        self.assertEqual(set(out["model"]), {"id", "ctx"})
        self.assertEqual(set(out["slots"]), {"total", "busy"})

    def test_vllm_without_metrics_or_slots_is_null_not_zero(self):
        out = self._status("vllm", {"8000/health": (200, ""),
                                    "/v1/models": (200, _VLLM_MODELS),
                                    "8000/metrics": (404, "")})
        self.assertIsNone(out["slots"]["total"])
        self.assertIsNone(out["slots"]["busy"])
        self.assertIsNone(out["capacity"]["queue_deferred"])
        self.assertIsNone(out["capacity"]["kv_usage"])
        self.assertEqual(out["capacity"]["serving_profile"], "unknown")

    def test_vllm_prefix_sharing_metric_is_not_counted(self):
        # num_requests_waiting_by_reason shares the waiting gauge's prefix.
        body = 'vllm:num_requests_waiting_by_reason{reason="capacity"} 7.0\n'
        out = self._status("vllm", {"8000/health": (200, ""),
                                    "8000/metrics": (200, body)})
        self.assertIsNone(out["capacity"]["queue_deferred"])

    def test_vllm_pre_v1_kv_metric_name(self):
        body = 'vllm:gpu_cache_usage_perc{model_name="q"} 0.75\n'
        out = self._status("vllm", {"8000/health": (200, ""),
                                    "8000/metrics": (200, body)})
        self.assertEqual(out["capacity"]["kv_usage"], 0.75)

    def test_vllm_down(self):
        out = self._status("vllm", {"8000/health": (503, "")}, slots=4)
        self.assertFalse(out["healthy"])
        self.assertFalse(out["services"]["model"])
        self.assertIsNone(out["model"]["id"])

    def test_wrong_url_404_is_not_up(self):
        out = self._status("vllm", {"8000/health": (404, "not found")})
        self.assertFalse(out["healthy"])
        self.assertFalse(out["services"]["model"])

    def test_mia4_full_slots_and_live_gauges(self):
        from unittest.mock import patch
        with patch.dict(os.environ, OPENBEAST_MIA4="1"):
            out = self._status("tensorfold", {
                "8000/health": (200, "ok"),
                "/v1/models": (200, {"data": [{"id": "fp8", "max_model_len": 1048576}]}),
                "8000/metrics": (200, "tensorfold:requests_running 2\ntensorfold:requests_waiting 0"),
            }, slots=4)
        self.assertEqual(out["slots"], {"total": 4, "busy": 2})
        self.assertEqual(out["capacity"]["queue_deferred"], 0)
        self.assertIs(out["capacity"]["ctx_shared"], False)
        self.assertEqual(out["capacity"]["ctx_total"], 4194304)

    def test_tensorfold_reports_health_model_and_conf_slots(self):
        out = self._status("tensorfold", {
            "8000/health": (200, {"ok": True}),
            "/v1/models": (200, {"object": "list", "data": [{"id": "local-model"}]}),
            "8000/metrics": (200, _VLLM_METRICS),   # must NOT be read
        }, slots=1)
        self.assertTrue(out["healthy"])
        self.assertEqual(out["backend"], "tensorfold")
        self.assertEqual(out["model"], {"id": "local-model", "ctx": None})
        self.assertEqual(out["slots"], {"total": 1, "busy": None})
        self.assertEqual(out["capacity"], {
            "ctx_shared": None, "ctx_total": None, "queue_deferred": None,
            "kv_usage": None, "serving_profile": "single-slot"})
        self.assertFalse(any(u.endswith("/metrics") for u in self.seen))

    # The live GLM pair's /health (spark-1, 2026-11-15), trimmed.
    _TF_HEALTH = {"ok": True, "backend": "tensorfold", "busy": True,
                  "requests_running": 2,
                  "streams": {"decoding": 1, "prefilling": 1, "max": 4,
                              "filling": 0, "paused": 0},
                  "pool_tokens": 2582528, "pool_free_tokens": 1291264,
                  "kept_prompts": 32, "iteration_s": 0.4,
                  "context_length": 1048576}

    def test_tensorfold_capacity_comes_from_its_health(self):
        # ops review: /health carries the window, the pool and the load, and
        # /api/slot served nulls for a 1M-token server.
        out = self._status("tensorfold", {
            "8000/health": (200, self._TF_HEALTH),
            "/v1/models": (200, {"data": [{"id": "GLM-5.3-Flash-EXL3"}]}),
        }, slots=4)
        self.assertTrue(out["healthy"])
        self.assertEqual(out["model"], {"id": "GLM-5.3-Flash-EXL3", "ctx": 1048576})
        self.assertEqual(out["slots"], {"total": 4, "busy": 2})
        self.assertEqual(out["capacity"], {
            "ctx_shared": True, "ctx_total": 2582528, "queue_deferred": None,
            "kv_usage": 0.5, "serving_profile": "batched-multi-slot"})

    def test_tensorfold_streams_max_fills_unset_slots(self):
        out = self._status("tensorfold", {"8000/health": (200, self._TF_HEALTH)})
        self.assertEqual(out["slots"]["total"], 4)

    def test_tensorfold_stalled_iteration_is_not_healthy(self):
        # A frozen spark-2 leaves rank 0 answering ok:true while its current
        # iteration never ends: iteration_s is the stall signal.
        stuck = dict(self._TF_HEALTH, iteration_s=400.0)
        out = self._status("tensorfold", {"8000/health": (200, stuck)}, slots=4)
        self.assertFalse(out["healthy"])
        self.assertFalse(out["services"]["model"])

    def test_tensorfold_garbage_health_fields_stay_null(self):
        bad = {"ok": True, "context_length": "lots", "requests_running": -1,
               "pool_tokens": 0, "pool_free_tokens": 5, "iteration_s": "x"}
        out = self._status("tensorfold", {"8000/health": (200, bad)}, slots=4)
        self.assertTrue(out["healthy"])
        self.assertIsNone(out["model"]["ctx"])
        self.assertIsNone(out["slots"]["busy"])
        self.assertIsNone(out["capacity"]["ctx_total"])
        self.assertIsNone(out["capacity"]["kv_usage"])

    def test_bad_slots_value_is_ignored(self):
        out = self._status("tensorfold", {"8000/health": (200, {"ok": True})},
                           slots="eight")
        self.assertIsNone(out["slots"]["total"])

    def test_key_sent_to_vllm_and_tensorfold(self):
        # The real _get, with its opener captured: vLLM (--api-key) and native
        # TensorFold (--api-key-file) both guard /v1, so both get the key.
        dashboard._get = self._saved[0]
        dashboard._API_KEY = "k-secret"
        seen = []

        class R:
            status = 200

            def read(self):
                return b"{}"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Opener:
            def open(self, req, timeout=2):
                seen.append(req.get_header("Authorization"))
                # never on a redirect: the key is an unredirected header
                assert "Authorization" not in req.headers
                return R()

        real = dashboard._OPENER
        dashboard._OPENER = Opener()
        try:
            for backend, want in (("tensorfold", "Bearer k-secret"), ("vllm", "Bearer k-secret")):
                seen.clear()
                dashboard._BACKEND = backend
                dashboard._get("http://10.0.0.5:8000/v1/models", auth=True)
                self.assertEqual(seen, [want], backend)
        finally:
            dashboard._OPENER = real

    def test_llama_backend_has_no_backend_field(self):
        # The llama answer stays byte-identical: no `backend`, no kv_usage.
        dashboard._kv_unified = lambda: True
        out = self._status("llama", {"/health": (200, "ok"),
                                     "/props": (200, _PROPS),
                                     "/slots": (200, _SLOTS_CURRENT)})
        self.assertNotIn("backend", out)
        self.assertNotIn("kv_usage", out["capacity"])


class TestKvUnifiedDerivation(unittest.TestCase):
    """capacity.ctx_shared comes from the recorded launch path, not a guess."""

    def _repo(self, serve_script, model_src, serve_src="exec llama-server \\\n"
                                                       "  --kv-unified \\\n"):
        d = _tmpdir(self)
        os.makedirs(os.path.join(d, ".run"))
        os.makedirs(os.path.join(d, "scripts"))
        if serve_script is not None:
            with open(os.path.join(d, ".run", "serve-script"), "w") as fh:
                fh.write(serve_script + "\n")
        if model_src is not None:
            with open(os.path.join(d, "scripts", serve_script), "w") as fh:
                fh.write(model_src)
        with open(os.path.join(d, "scripts", "serve.sh"), "w") as fh:
            fh.write(serve_src)
        return d

    def setUp(self):
        self._real_repo = dashboard.REPO_DIR

    def tearDown(self):
        dashboard.REPO_DIR = self._real_repo

    def _kv(self, **kw):
        dashboard.REPO_DIR = self._repo(**kw)
        return dashboard._kv_unified()

    def test_serve_sh_flag_detected(self):
        self.assertTrue(self._kv(serve_script="serve-x.sh",
                                 model_src='exec "$SCRIPT_DIR/serve.sh" -c 1\n'))

    def test_model_script_can_opt_out(self):
        # --no-kv-unified lands after serve.sh's flag; llama.cpp takes the last.
        self.assertFalse(self._kv(
            serve_script="serve-x.sh",
            model_src='exec "$SCRIPT_DIR/serve.sh" --no-kv-unified\n'))

    def test_commented_flag_does_not_count(self):
        # serve.sh documents the flag in prose; a deleted flag that is still
        # explained must not read as "in use".
        self.assertFalse(self._kv(
            serve_script="serve-x.sh", model_src="exec serve.sh\n",
            serve_src="# with --kv-unified the KV cache is shared\n"
                      "exec llama-server -c 1\n"))

    def test_unrecorded_serve_script_is_null(self):
        self.assertIsNone(self._kv(serve_script=None, model_src=None))

    def test_missing_scripts_are_null(self):
        d = _tmpdir(self)
        os.makedirs(os.path.join(d, ".run"))
        with open(os.path.join(d, ".run", "serve-script"), "w") as fh:
            fh.write("serve-ghost.sh\n")
        dashboard.REPO_DIR = d
        self.assertIsNone(dashboard._kv_unified())

    def test_path_in_serve_script_record_is_rejected(self):
        d = _tmpdir(self)
        os.makedirs(os.path.join(d, ".run"))
        with open(os.path.join(d, ".run", "serve-script"), "w") as fh:
            fh.write("../../etc/passwd\n")
        dashboard.REPO_DIR = d
        self.assertIsNone(dashboard._kv_unified())

    def test_live_repo_derivation_is_boolean_or_null(self):
        # Against the real checkout: whatever it answers must be one of the
        # three honest values — never a crash, never a string.
        self.assertIn(dashboard._kv_unified(), (True, False, None))


class TestEdgeAuthMode(unittest.TestCase):
    """`auth: anon` promises a keyless client it will be served. beast-gate
    honours ALLOW_ANON only while NO device is enrolled — past that a keyless
    caller gets 401 — so the contract must say "device" there too."""

    def setUp(self):
        self._saved = (dashboard.REPO_DIR, dashboard._EDGE_GATE,
                       dashboard._EDGE_ANON, dashboard._API_KEY,
                       dashboard._get, dashboard._kv_unified, dashboard._BACKEND)
        dashboard._BACKEND = "llama"
        _pin_engine(self)
        dashboard._EDGE_GATE = True
        dashboard._API_KEY = ""
        dashboard._get = _fake_get({"/health": (200, "ok")})
        dashboard._kv_unified = lambda: None
        self.repo = _tmpdir(self)
        os.makedirs(os.path.join(self.repo, ".run"))
        dashboard.REPO_DIR = self.repo

    def tearDown(self):
        (dashboard.REPO_DIR, dashboard._EDGE_GATE, dashboard._EDGE_ANON,
         dashboard._API_KEY, dashboard._get, dashboard._kv_unified,
         dashboard._BACKEND) = self._saved

    def _auth(self, anon, registry=None):
        dashboard._EDGE_ANON = anon
        if registry is not None:
            with open(os.path.join(self.repo, ".run", "clients.json"), "w") as f:
                f.write(registry if isinstance(registry, str)
                        else json.dumps(registry))
        return dashboard.slot_status()["auth"]

    def test_anon_with_enrolled_device_is_device(self):
        reg = {"version": 1, "devices": [{"id": "laptop",
                                          "key_sha256": "ab" * 32}]}
        self.assertEqual(self._auth(True, reg), "device")

    def test_anon_with_only_revoked_devices_is_still_device(self):
        # The gate counts revoked entries as "configured" (a revoked key is
        # refused, it does not reopen the anon door).
        reg = {"version": 1, "devices": [{"id": "old", "key_sha256": "cd" * 32,
                                          "revoked_at": "2026-09-01T00:00:00Z"}]}
        self.assertEqual(self._auth(True, reg), "device")

    def test_corrupt_registry_does_not_claim_anon(self):
        self.assertEqual(self._auth(True, "{ half-written"), "device")

    def test_anon_holds_only_while_no_registry_has_existed(self):
        # Negative control: no file at all — the gate really does serve
        # keyless callers as "anon" then.
        self.assertEqual(self._auth(True), "anon")

    def test_emptied_registry_is_not_anon(self):
        # What `clients.sh remove` of the last device leaves: the gate keeps
        # ignoring ALLOW_ANON (401 no_registry), so advertising "anon" sent
        # keyless clients into a guaranteed 401 (review 2026-11-15).
        self.assertEqual(self._auth(True, {"version": 1, "devices": []}),
                         "device")

    def test_deleted_registry_with_marker_is_not_anon(self):
        # The gate's sticky clients.enrolled marker survives the registry.
        open(os.path.join(self.repo, ".run", "clients.enrolled"), "w").close()
        self.assertEqual(self._auth(True), "device")

    def test_registry_with_unkeyed_devices_is_device(self):
        reg = {"version": 1, "devices": [{"id": "half", "key_sha256": ""}]}
        self.assertEqual(self._auth(True, reg), "device")

    def test_gate_without_anon_is_device(self):
        self.assertEqual(self._auth(False), "device")

    def _admission(self, **env):
        keys = ("OPENBEAST_EDGE_MAX_INFLIGHT", "OPENBEAST_INFERENCE_SLOTS", "OPENBEAST_EDGE_RATE_LIMIT",
                "OPENBEAST_GATE_DEFAULT_MAX_TOKENS")
        saved = {k: os.environ.get(k) for k in keys}
        try:
            for k in keys:
                os.environ.pop(k, None)
            os.environ.update(env)
            dashboard._EDGE_ANON = False
            return dashboard.slot_status().get("admission")
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_admission_published_with_the_gate(self):
        # Review 2026-11-16: slots.total said 4 on the Spark pair while the
        # gate admitted 2 per device; clients learned it only from 429s.
        self.assertEqual(self._admission(OPENBEAST_INFERENCE_SLOTS="4"),
                         {"per_device_inflight": 4, "per_device_rate_per_min": 120})
        self.assertEqual(self._admission(OPENBEAST_INFERENCE_SLOTS="4", OPENBEAST_EDGE_MAX_INFLIGHT="3",
                                         OPENBEAST_EDGE_RATE_LIMIT="60"),
                         {"per_device_inflight": 3, "per_device_rate_per_min": 60})
        self.assertEqual(self._admission()["per_device_inflight"], 2)

    def test_admission_carries_the_gate_default_max_tokens_only_when_on(self):
        # additive: absent while off, so an older answer is unchanged
        self.assertNotIn("max_tokens_default", self._admission(OPENBEAST_INFERENCE_SLOTS="4"))
        self.assertEqual(self._admission(OPENBEAST_GATE_DEFAULT_MAX_TOKENS="8192")["max_tokens_default"], 8192)
        self.assertEqual(self._admission(OPENBEAST_GATE_DEFAULT_MAX_TOKENS="8192  # deepseek")["max_tokens_default"], 8192)
        for off in ("0", "", "lots", "-5"):
            self.assertNotIn("max_tokens_default", self._admission(OPENBEAST_GATE_DEFAULT_MAX_TOKENS=off), off)

    def test_admission_follows_the_live_override(self):
        # .run/gate-limits.json (scripts/limits.sh) wins over the env, as in the gate
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".run"))
            saved = dashboard.REPO_DIR
            dashboard.REPO_DIR = d
            try:
                f = os.path.join(d, ".run", "gate-limits.json")
                with open(f, "w") as fh:
                    fh.write('{"max_tokens_default": 32768}')
                self.assertEqual(self._admission(OPENBEAST_GATE_DEFAULT_MAX_TOKENS="8192")["max_tokens_default"], 32768)
                with open(f, "w") as fh:
                    fh.write('{"max_tokens_default": 0}')
                self.assertNotIn("max_tokens_default", self._admission(OPENBEAST_GATE_DEFAULT_MAX_TOKENS="8192"))
                with open(f, "w") as fh:
                    fh.write("{broken")
                self.assertEqual(self._admission(OPENBEAST_GATE_DEFAULT_MAX_TOKENS="8192")["max_tokens_default"], 8192)
            finally:
                dashboard.REPO_DIR = saved

    def test_admission_matches_the_gate_rule(self):
        sys.path.insert(0, os.path.join(REPO, "agents"))
        try:
            import edge
        except ImportError as e:                          # the gate's deps are not installed here
            self.skipTest(f"agents/edge.py not importable: {e}")
        for env in ({}, {"OPENBEAST_INFERENCE_SLOTS": "4"}, {"OPENBEAST_EDGE_MAX_INFLIGHT": "1"},
                    {"OPENBEAST_EDGE_MAX_INFLIGHT": "6", "OPENBEAST_INFERENCE_SLOTS": "4"},
                    {"OPENBEAST_INFERENCE_SLOTS": "0"},
                    {"OPENBEAST_EDGE_MAX_INFLIGHT": "0", "OPENBEAST_INFERENCE_SLOTS": "4"},
                    {"OPENBEAST_EDGE_MAX_INFLIGHT": "two", "OPENBEAST_INFERENCE_SLOTS": "4"}):
            self.assertEqual(self._admission(**env)["per_device_inflight"],
                             edge.default_max_inflight(env), env)

    def test_no_admission_field_with_the_gate_off(self):
        dashboard._EDGE_GATE = False
        self.assertNotIn("admission", dashboard.slot_status())


class TestRelease(unittest.TestCase):
    """Contract v3's additive `release`: VERSION + the short HEAD commit,
    each null when unreadable, read at most once per TTL, and nothing else
    about the checkout (no path, branch or remote) in the document."""

    def setUp(self):
        saved = dict(dashboard._release_cache)
        self.addCleanup(dashboard._release_cache.update, saved)
        dashboard._release_cache.update({"t": None, "v": None})

    def test_this_checkout(self):
        rel = dashboard._read_release(REPO)
        with open(os.path.join(REPO, "VERSION")) as fh:
            self.assertEqual(rel["version"], fh.read().strip())
        self.assertEqual(set(rel), {"version", "commit"})
        if rel["commit"] is not None:
            self.assertRegex(rel["commit"], r"^[0-9a-f]{12}$")

    def test_unreadable_is_null_not_a_guess(self):
        d = _tmpdir(self)
        self.assertEqual(dashboard._read_release(d)["version"], None)
        with open(os.path.join(d, "VERSION"), "w") as fh:
            fh.write("/home/someone/openbeast\n")
        self.assertIsNone(dashboard._read_release(d)["version"])

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_head_read_from_git_files_matches_git(self):
        # Loose ref, packed ref, detached HEAD and a linked worktree: the
        # dashboard reads git's files (a request never forks) and must agree
        # with `git rev-parse`.
        import subprocess
        d = _tmpdir(self)
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

        def git(*a, cwd=d):
            return subprocess.run(["git", "-C", cwd, *a], check=True, env=env,
                                  capture_output=True, text=True).stdout.strip()
        git("init", "-q", "-b", "main")
        git("commit", "-q", "--allow-empty", "-m", "one")
        head = lambda c=d: git("rev-parse", "--short=12", "HEAD", cwd=c)
        self.assertEqual(dashboard._read_release(d)["commit"], head())
        git("pack-refs", "--all")
        self.assertFalse(os.path.exists(os.path.join(d, ".git", "refs", "heads", "main")))
        self.assertEqual(dashboard._read_release(d)["commit"], head())
        git("commit", "-q", "--allow-empty", "-m", "two")
        git("checkout", "-q", "--detach")
        self.assertEqual(dashboard._read_release(d)["commit"], head())
        wt = os.path.join(_tmpdir(self), "wt")
        git("worktree", "add", "-q", "-b", "side", wt, "HEAD~1")
        self.assertEqual(dashboard._read_release(wt)["commit"], head(wt))
        self.assertNotEqual(head(wt), head())

    def test_cached_for_the_ttl(self):
        calls = []
        real = dashboard._read_release
        self.addCleanup(setattr, dashboard, "_read_release", real)
        dashboard._read_release = lambda repo: calls.append(repo) or {
            "version": "9.9.9", "commit": None}
        a, b = dashboard._release(), dashboard._release()
        self.assertEqual(a, {"version": "9.9.9", "commit": None})
        self.assertEqual(a, b)
        self.assertEqual(len(calls), 1)
        a["version"] = "mutated"   # a caller's copy cannot poison the cache
        self.assertEqual(dashboard._release()["version"], "9.9.9")
        dashboard._release_cache["t"] -= dashboard._RELEASE_TTL_S
        dashboard._release()
        self.assertEqual(len(calls), 2)


class TestServicesInstinct(unittest.TestCase):
    """beast-instinct (INSTINCT=true): services.instinct is a plain bool,
    added INSIDE `services`; the top-level contract key set is unchanged.
    With instinct off the key is absent — a default rig's /api/slot is
    byte-identical — and its port is never probed."""

    _HEALTHY = {"8094/health": (200, '{"status":"ok"}'),
                "/health": (200, "ok"), "/v1/models": (200, _MODELS),
                "/props": (200, _PROPS), "/slots": (200, _SLOTS_CURRENT),
                "/api/version": (200, "version x"), "8888/": (200, "")}
    _TOP = {"beast_slot", "min_client", "release", "healthy", "model", "slots",
            "capacity", "services", "auth"}

    def setUp(self):
        self._saved = (dashboard._get, dashboard._API_KEY, dashboard._kv_unified,
                       dashboard._BACKEND, dashboard._INFER,
                       dashboard._INSTINCT, dashboard._INSTINCT_PORT)
        dashboard._API_KEY = ""
        dashboard._BACKEND, dashboard._INFER = "llama", "http://127.0.0.1:8080"
        _pin_engine(self)

    def tearDown(self):
        (dashboard._get, dashboard._API_KEY, dashboard._kv_unified,
         dashboard._BACKEND, dashboard._INFER,
         dashboard._INSTINCT, dashboard._INSTINCT_PORT) = self._saved

    def _with(self, on, responses):
        dashboard._INSTINCT, dashboard._INSTINCT_PORT = on, 8094
        seen = []
        fake = _fake_get(responses)

        def get(url, timeout=2, auth=False):
            seen.append(url)
            return fake(url, timeout, auth)
        dashboard._get = get
        dashboard._kv_unified = lambda: True
        return dashboard.slot_status(), seen

    def test_on_and_up_is_true(self):
        out, _ = self._with(True, self._HEALTHY)
        self.assertIs(out["services"]["instinct"], True)
        self.assertEqual(set(out), self._TOP)

    def test_on_and_down_is_false_not_missing(self):
        resp = dict(self._HEALTHY)
        resp["8094/health"] = (None, "")
        out, _ = self._with(True, resp)
        self.assertIs(out["services"]["instinct"], False)
        self.assertEqual(set(out), self._TOP)

    def test_off_is_absent_and_never_probed(self):
        out, seen = self._with(False, self._HEALTHY)
        self.assertNotIn("instinct", out["services"])
        self.assertFalse([u for u in seen if ":8094/" in u])
        self.assertEqual(set(out["services"]), {"model", "tools", "webui", "search"})
        self.assertEqual(set(out), self._TOP)


class TestServicesDen(unittest.TestCase):
    """beast-den (BEAST_DEN=true; docs/BEAST_DEN.md): services.den is a plain
    bool inside `services`, the same rule as services.instinct. The den has
    no port of its own (its routes live inside beast-chat), so it is up when
    beast-chat is on and its den health route (/api/den/health, asked with
    the locality token) answers enabled. Never a count, a
    role or a terminal id: /api/slot is unauthenticated. With the den off
    the key is absent and beast-chat is not probed for it."""

    _HEALTHY = {"3003/api/chat/health": (200, '{"status":"ok"}'),
                "3003/api/den/health": (200, {"enabled": True, "live": 2}),
                "/health": (200, "ok"), "/v1/models": (200, _MODELS),
                "/props": (200, _PROPS), "/slots": (200, _SLOTS_CURRENT),
                "/api/version": (200, "version x"), "8888/": (200, "")}
    _TOP = TestServicesInstinct._TOP

    def setUp(self):
        self._saved = (dashboard._get, dashboard._API_KEY, dashboard._kv_unified,
                       dashboard._BACKEND, dashboard._INFER, dashboard._INSTINCT,
                       dashboard._DEN)
        self._env = {k: os.environ.get(k) for k in
                     ("OPENBEAST_BEAST_CHAT", "BEAST_CHAT", "OPENBEAST_CHAT_PORT")}
        dashboard._API_KEY = ""
        dashboard._INSTINCT = False
        dashboard._BACKEND, dashboard._INFER = "llama", "http://127.0.0.1:8080"
        _pin_engine(self)
        for k in self._env:
            os.environ.pop(k, None)

    def tearDown(self):
        (dashboard._get, dashboard._API_KEY, dashboard._kv_unified,
         dashboard._BACKEND, dashboard._INFER, dashboard._INSTINCT,
         dashboard._DEN) = self._saved
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _with(self, den, chat, responses):
        dashboard._DEN = den
        if chat:
            os.environ["OPENBEAST_BEAST_CHAT"] = "true"
        seen = []
        self.auths = {}
        fake = _fake_get(responses)

        def get(url, timeout=2, auth=False):
            seen.append(url)
            self.auths[url] = auth
            return fake(url, timeout, auth)
        dashboard._get = get
        dashboard._kv_unified = lambda: True
        return dashboard.slot_status(), seen

    def test_on_and_chat_up_is_true(self):
        out, _ = self._with(True, True, self._HEALTHY)
        self.assertIs(out["services"]["den"], True)
        self.assertEqual(set(out), self._TOP)

    def test_on_and_chat_down_is_false_not_missing(self):
        resp = dict(self._HEALTHY)
        resp["3003/api/chat/health"] = (None, "")
        resp["3003/api/den/health"] = (None, "")
        out, _ = self._with(True, True, resp)
        self.assertIs(out["services"]["den"], False)
        self.assertEqual(set(out), self._TOP)

    def test_chat_up_without_den_routes_is_false(self):
        # A beast-chat started before BEAST_DEN=true: chat answers, the den
        # route does not exist.
        resp = dict(self._HEALTHY)
        resp["3003/api/den/health"] = (404, '{"detail":"Not Found"}')
        out, _ = self._with(True, True, resp)
        self.assertIs(out["services"]["den"], False)

    def test_local_auth_sends_the_chat_locality_token_not_the_api_key(self):
        d = _tmpdir(self)
        with open(os.path.join(d, "chat-local.token"), "w") as fh:
            fh.write("LOCALTOK\n")
        old_run, old_opener = os.environ.get("OPENBEAST_RUN_DIR"), dashboard._OPENER
        got = {}

        class Opener:
            def open(self, req, timeout=2):
                got.update({k.lower(): v for k, v in req.unredirected_hdrs.items()})
                raise OSError("no server")
        try:
            os.environ["OPENBEAST_RUN_DIR"] = d
            dashboard._API_KEY = "APIKEY"
            dashboard._OPENER = Opener()
            self._saved[0]("http://127.0.0.1:9/api/den/health", auth="local")
        finally:
            dashboard._OPENER = old_opener
            if old_run is None:
                os.environ.pop("OPENBEAST_RUN_DIR", None)
            else:
                os.environ["OPENBEAST_RUN_DIR"] = old_run
        self.assertEqual(got, {"x-openbeast-local": "LOCALTOK"})

    def test_den_probe_uses_the_locality_token_only(self):
        _, seen = self._with(True, True, self._HEALTHY)
        den_urls = [u for u in seen if u.endswith("/api/den/health")]
        self.assertTrue(den_urls)
        self.assertEqual({self.auths[u] for u in den_urls}, {"local"})

    def test_on_without_beast_chat_is_false_and_chat_never_probed(self):
        out, seen = self._with(True, False, self._HEALTHY)
        self.assertIs(out["services"]["den"], False)
        self.assertFalse([u for u in seen if "/api/chat/health" in u
                          or "/api/den/health" in u])

    def test_off_is_absent_and_never_probed(self):
        out, seen = self._with(False, True, self._HEALTHY)
        self.assertNotIn("den", out["services"])
        self.assertFalse([u for u in seen if "/api/chat/health" in u
                          or "/api/den/health" in u])
        self.assertEqual(set(out["services"]), {"model", "tools", "webui", "search"})
        self.assertEqual(set(out), self._TOP)

    def test_value_is_only_a_bool(self):
        out, _ = self._with(True, True, self._HEALTHY)
        self.assertIs(type(out["services"]["den"]), bool)
        # Nothing else about the den anywhere in the document.
        self.assertEqual([k for k in out["services"] if "den" in k], ["den"])
        self.assertFalse([k for k in out if "den" in k])

    def test_service_list_row_only_when_on(self):
        dashboard._DEN = False
        names = [r["name"] for r in dashboard.service_list({}, {})]
        self.assertNotIn("den", names)
        dashboard._DEN = True
        rows = {r["name"]: r for r in dashboard.service_list({"den": True}, {})}
        self.assertEqual(rows["den"]["state"], "up")
        self.assertIsNone(rows["den"]["port"])
        rows = {r["name"]: r for r in dashboard.service_list({"den": False}, {})}
        self.assertEqual(rows["den"]["state"], "down")

    def test_conf_off_exports_nothing_the_dashboard_reads(self):
        # The module-level switch reads only OPENBEAST_BEAST_DEN, which
        # scripts/lib/conf.sh exports only when BEAST_DEN=true.
        src = open(os.path.join(REPO, "extensions", "dashboard", "dashboard.py")).read()
        self.assertIn('_DEN = os.environ.get("OPENBEAST_BEAST_DEN", "").strip().lower() == "true"', src)


if __name__ == "__main__":
    unittest.main()
