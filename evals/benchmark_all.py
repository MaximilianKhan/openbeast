#!/usr/bin/env python3
"""
Multi-model benchmark — run the full eval suite against every model and
produce a ranked leaderboard.

Before the first model: the GPU lease (scripts/gpu-lease.sh check). Held
by someone else (or unreadable) -> refuse, exit 4. Held by a `gpu-lease.sh
run` that wraps us -> ours. Free -> re-exec this sweep under `gpu-lease.sh
run`, so the whole sweep holds the card. (--cache-only never asks: it
starts no server.) Every model (re)start asks again.

For each model:
  1. Stop the llama-server this harness started (by PID; a server it did
     not start is refused, never killed)
  2. Start the model's serve script in the background
  3. Wait for /health to return ok
  4. Run the full eval suite (results tagged with model name + GPU info)
  5. Score the run and update leaderboard.json
  6. Stop the server cleanly
  7. Cool-off, then move to the next model

If a model crashes (won't start, dies mid-run, or all tasks fail), it is
SKIPPED and flagged — the sweep continues to the next model.

A bare sweep runs the current suite's manifest (evals/SUITE_VERSION: v5,
71 units) on every LOCAL entry of MODELS that does not say "sweep": False
(--list prints the count and marks the rest). Remote entries (the Spark
pair) and opt-in local entries (the RTX 5090 default, measured through its
campaign arms) run only when --models names them. A v5 cell is hours of
the GPU per model (far more at -np 1), so a bare sweep is days: pass
--models <slug> unless you mean it.

Usage:
  python evals/benchmark_all.py --list                 # entries, sweep membership, remote URLs
  python evals/benchmark_all.py --models qwen38-27b-uncensored-mtp-q5
  python evals/benchmark_all.py --models deepseek-v4.1-flash-1214-derisked  # remote: $OPENBEAST_SPARK_URL
  python evals/benchmark_all.py --tasks 21,22,23       # subset of tasks (no leaderboard row)
  python evals/benchmark_all.py --max-iter 30          # cap iterations per task
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from datetime import datetime

EVALS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(EVALS_DIR)
RESULTS_DIR = os.path.join(EVALS_DIR, "results")

sys.path.insert(0, EVALS_DIR)
import run_eval  # noqa: E402
import scoring   # noqa: E402

# ---------------------------------------------------------------------------
# Models to benchmark — slug, display name, serve script
# ---------------------------------------------------------------------------

MODELS = [
    {"slug": "qwen-27b-q5",
     "name": "Qwen 27B Q5_K_XL",
     "serve": "scripts/serve-qwen-27b-q5.sh"},
    {"slug": "qwen-35b-a3b",
     "name": "Qwen 35B-A3B MoE Q4_K_M",
     "serve": "scripts/serve-qwen-35b-a3b.sh"},
    {"slug": "gemma-4-31b-q5",
     "name": "Gemma 4 31B-it Q5_K_XL",
     "serve": "scripts/serve-gemma-4-31b-q5.sh"},
    # MTP + Qwopus rows added 2026-07-07. MTP models pin -np 1 (no parallel
    # slots) — irrelevant for the sweep, which runs tasks sequentially anyway,
    # and the tuned speculative decode makes them faster per token.
    {"slug": "qwen-27b-mtp-q5",
     "name": "Qwen 27B MTP Q5_K_XL",
     "serve": "scripts/serve-qwen-27b-mtp-q5.sh"},
    {"slug": "qwen-35b-a3b-mtp",
     "name": "Qwen 35B-A3B MTP MoE Q4_K_M",
     "serve": "scripts/serve-qwen-35b-a3b-mtp.sh"},
    {"slug": "qwopus-27b-v2-q5",
     "name": "Qwopus 27B v2 Q5_K_M",
     "serve": "scripts/serve-qwopus-27b-v2-q5.sh"},
    {"slug": "qwopus-27b-v2-mtp-q5",
     "name": "Qwopus 27B v2 MTP Q5_K_M",
     "serve": "scripts/serve-qwopus-27b-v2-mtp-q5.sh"},
    # NVFP4 + MTP rows added 2026-07-10 (neko-legends native llama.cpp
    # conversions of unsloth's NVFP4 checkpoints; Blackwell-native FP4 FFNs,
    # FP8->Q8_0 attention, bundled MTP). Configs tuned on the 5090 — see the
    # serve scripts. Speed loses to Q5 MTP at -np 1 (bandwidth-bound); the open
    # question these rows answer is accuracy-per-bit vs the K-quant siblings.
    {"slug": "qwen-27b-nvfp4-mtp",
     "name": "Qwen 27B NVFP4 MTP",
     "serve": "scripts/serve-qwen-27b-nvfp4-mtp.sh"},
    {"slug": "qwen-35b-a3b-nvfp4-mtp",
     "name": "Qwen 35B-A3B NVFP4 MTP",
     "serve": "scripts/serve-qwen-35b-a3b-nvfp4-mtp.sh"},
    # Qwen3.8-27B rows added 2026-08-14 (`--models qwen38-27b-q5,...` runs
    # just these; the Q5 row has a v4 leaderboard entry). New architecture,
    # not a Qwen3.6 respin: GGUF arch is `qwen35`, the hybrid Gated-DeltaNet
    # stack (16 x [3 x DeltaNet -> 1 x full attention]). Only 16
    # of 64 layers hold KV, so all four configs sit at or near the model's full
    # native 262K context — no context sacrifice, unlike the Qwen3.6 lineup.
    # MTP heads are baked into the SAME GGUF (blk.64.nextn.*), so the MTP rows
    # reuse the non-MTP weight file and differ only in launch flags. n-max
    # values are tuned per quant by measured sweep — see the serve scripts.
    {"slug": "qwen38-27b-q5",
     "name": "Qwen3.8 27B Q5_K_XL",
     "serve": "scripts/serve-qwen38-27b-q5.sh"},
    {"slug": "qwen38-27b-mtp-q5",
     "name": "Qwen3.8 27B MTP Q5_K_XL",
     "serve": "scripts/serve-qwen38-27b-mtp-q5.sh"},
    {"slug": "qwen38-27b-q6",
     "name": "Qwen3.8 27B Q6_K",
     "serve": "scripts/serve-qwen38-27b-q6.sh"},
    {"slug": "qwen38-27b-mtp-q6",
     "name": "Qwen3.8 27B MTP Q6_K",
     "serve": "scripts/serve-qwen38-27b-mtp-q6.sh"},
    # Community fine-tunes, registered 2026-08-15. These shipped as serve
    # scripts on 2026-07-17 but were never added here, so they could not be
    # benchmarked at all — and one of them is the DEFAULT the rig serves, which
    # doctor was warning about ("you are serving an unevaluated model
    # knowingly"). Contexts and tuned MTP depths are in the serve scripts.
    {"slug": "fable-fusion-27b-q5",
     "name": "Fable-Fusion 27B Q5_K_M",
     "serve": "scripts/serve-fable-fusion-27b-q5.sh"},
    {"slug": "fable-fusion-27b-mtp-q5",
     "name": "Fable-Fusion 27B MTP Q5_K_M",
     "serve": "scripts/serve-fable-fusion-27b-mtp-q5.sh"},
    {"slug": "fable-fusion-27b-q6",
     "name": "Fable-Fusion 27B Q6_K",
     "serve": "scripts/serve-fable-fusion-27b-q6.sh"},
    {"slug": "fable-fusion-27b-mtp-q6",
     "name": "Fable-Fusion 27B MTP Q6_K",
     "serve": "scripts/serve-fable-fusion-27b-mtp-q6.sh"},
    {"slug": "heretic-v2-27b-mtp-q5",
     "name": "Heretic v2 27B MTP Q5_K_M",
     "serve": "scripts/serve-heretic-v2-27b-mtp-q5.sh"},
    # heretic-v2-27b-mtp-q6 removed 2026-08-20: weights pruned (dominated by
    # its own Q5 twin — 262K native + 2.97 GB headroom vs Q6's 208K + 2.25 GB).
    # Qwen3.8-27B-Uncensored (JonathanColetti abliteration), added + profiled
    # 2026-08-19, and promoted to the shipped DEFAULT the same day. Same
    # `qwen35` arch and same baked-in MTP head as the stock Qwen3.8 rows above,
    # so the MTP row reuses the non-MTP weight file and differs only in launch
    # flags. Benchmarking the MTP row matters more than usual here: abliteration
    # is the one edit that plausibly costs capability, and this is now what
    # every fresh install serves (the Q5 row has a v4 leaderboard entry).
    {"slug": "qwen38-27b-uncensored-q5",
     "name": "Qwen3.8 27B Uncensored Q5_K_M",
     "serve": "scripts/serve-qwen38-27b-uncensored-q5.sh"},
    {"slug": "qwen38-27b-uncensored-mtp-q5",
     "name": "Qwen3.8 27B Uncensored MTP Q5_K_M",
     "serve": "scripts/serve-qwen38-27b-uncensored-mtp-q5.sh"},
    # Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) on llama.cpp, the
    # RTX 5090 default since 2026-12-14 (evals/boards/v5/board.json
    # "defaults"). OPT-IN ("sweep": False): it is measured on the v5 board
    # through its campaign arms (rows Q4-T2, Q4-T2-H11), so a bare sweep
    # skips it; `--models qwen4-35b-a3b-abl-mix33g` or `profile.py --model
    # qwen4-35b-a3b-abl-mix33g` runs it. `name` is the --model-name its
    # campaign ran under, so the result files and cache keys line up. The
    # 5090 rollback (SC117 Inkling 2 Mini) is served by Basalt, not a serve
    # script start_model can launch, so it has no entry: profile it with
    # --base-url / --model-name (docs/MODEL_CAMPAIGN.md).
    {"slug": "qwen4-35b-a3b-abl-mix33g",
     "name": "Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF)",
     "serve": "scripts/serve-qwen4-35b-a3b-abl-mix33g.sh",
     "sweep": False},
    # REMOTE entries (v5): a server this harness neither starts nor stops, so
    # never part of a bare sweep (--models names them). The Spark pair is
    # reached over the tailnet through beast-gate with a device key
    # (scripts/clients.sh). Neither the gate URL nor the key is written here:
    # the URL is read from `base_url_env` and the key from `api_key_env` at
    # run time (remote_base_url / remote_env), and an unset variable refuses
    # the entry with its name. `slots` clamps --jobs because /props is
    # llama.cpp-only; `reasoning_budget` is DECLARED, since no pgrep on this
    # host can see that server. Validators and diagnostics still run HERE:
    # the harness host needs the toolchains (evals/profile.py preflight
    # checks them). One gate serves one model at a time: the entry must
    # match what the pair serves (`beast-spark dsd` / `beast-spark ds`).
    #
    # DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated),
    # the pair's default since 2026-12-20. No reasoning_budget is declared:
    # its daily setup (T2, AGENT_PROFILE=deepseek-best) thinks with an
    # 8192-token per-turn cap that the HARNESS applies
    # (OPENBEAST_AGENT_MAX_TOKENS), not the server, so a plain run declares
    # it with --reasoning-budget 8192 and that variable set, or goes through
    # its campaign arm (evals/campaign.py); profile.py's preflight refuses an
    # undeclared budget.
    {"slug": "deepseek-v4.1-flash-1214-derisked",
     "name": "DeepSeek-V4.1-Flash-1214-DERISKED",
     "weights": "DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated)",
     "base_url_env": "OPENBEAST_SPARK_URL",
     "api_key_env": "OPENBEAST_SPARK_API_KEY",
     "slots": 4,
     "engine": "tensorfold"},
    # DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), the pair's
    # rollback (default 2026-11-18 to 2026-12-20), same T2 setup and the same
    # undeclared budget; it serves
    # 8 streams since the 2026-11-23 tuning (INFERENCE_SLOTS=8). Its `name`
    # stays "DeepSeek-V4.1-Flash", the --model-name every 1017 campaign arm
    # ran under: the campaign state directory and the cache keys are named
    # from it, so another name would start over instead of resuming.
    {"slug": "deepseek-v4.1-flash-1017",
     "name": "DeepSeek-V4.1-Flash",
     "weights": "DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)",
     "base_url_env": "OPENBEAST_SPARK_URL",
     "api_key_env": "OPENBEAST_SPARK_API_KEY",
     "slots": 8,
     "engine": "tensorfold"},
    # GLM-5.3-Flash (Mia EXL3 4 bpw, TensorFold-Ablit): the pair's first v5
    # model (docs/SPARK_HYDRA.md D1, the alternative deployment), no longer
    # what it serves by default; kept for its board rows and campaign. Its
    # profile config is thinking off ("0").
    {"slug": "glm-5.3-flash",
     "name": "GLM-5.3-Flash",
     "base_url_env": "OPENBEAST_SPARK_URL",
     "api_key_env": "OPENBEAST_SPARK_API_KEY",
     "slots": 4,
     "engine": "tensorfold",
     "reasoning_budget": "0"},
]


def is_remote(model: dict) -> bool:
    """A MODELS entry served elsewhere (no serve script to start or stop)."""
    return bool(model.get("base_url") or model.get("base_url_env")) and not model.get("serve")


def in_bare_sweep(model: dict) -> bool:
    """Does a bare `benchmark_all.py` (no --models) run this entry? Only a
    local entry that does not opt out with "sweep": False: a remote one is
    another host's server, and the opt-in rows are measured elsewhere."""
    return not is_remote(model) and model.get("sweep", True) is not False


def remote_base_url(model: dict, env=None) -> str:
    """A remote entry's base URL, resolved at run time: the value of its
    `base_url_env` (the gate's address is per install and never committed),
    else a literal `base_url`. KeyError naming the variable when it is unset."""
    env = os.environ if env is None else env
    var = model.get("base_url_env")
    if var:
        url = (env.get(var) or "").strip()
        if not url:
            raise KeyError(f"{model['slug']}: ${var} is empty (the endpoint's base URL, "
                           f"e.g. https://<gate host>:8443/v1)")
        return url
    return model["base_url"]


def remote_env(model: dict, env=None) -> dict:
    """The env a remote entry's agents need: its bearer key as
    OPENBEAST_API_KEY, and its URL marked as this install's inference
    endpoint so agents/runner.py sends the key there (it withholds an
    ambient key from any endpoint it was not configured for). KeyError
    when the URL or the key variable is unset."""
    env = os.environ if env is None else env
    url = remote_base_url(model, env)
    key_env = model.get("api_key_env")
    key = env.get(key_env, "") if key_env else ""
    if key_env and not key:
        raise KeyError(f"{model['slug']}: ${key_env} is empty (the endpoint's bearer key)")
    out = {"OPENBEAST_AGENT_INFERENCE_URL": url}
    if key:
        out["OPENBEAST_API_KEY"] = key
    return out


class _env_overlay:
    """While open: `values` in os.environ; on exit every key is put back as it
    was (unset again when it was unset). A remote entry's key and endpoint
    must not leak into the models a sweep runs after it (campaign.probe_auth
    is the same pattern)."""

    def __init__(self, values: dict):
        self.values = dict(values)

    def __enter__(self):
        self.saved = {k: os.environ.get(k) for k in self.values}
        os.environ.update(self.values)
        return self

    def __exit__(self, *exc):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return False

# Serve scripts deliberately NOT benchmarked, with the reason. This exists so
# that "missing from MODELS" is always a decision someone made rather than an
# oversight — tests/test_scripts.sh asserts every shipped serve script is
# either in MODELS or listed here. Removing a script from both is a test
# failure, which is how the Heretic v2 and Fable-Fusion gaps above went
# unnoticed for a month.
BENCH_EXCLUDED = {
    "scripts/serve-qwen38-flash-next-unc-iq4xs.sh":
        "Qwen3.8-Flash-Next-Uncensored IQ4_XS (177B MoE, CPU-offloaded experts, "
        "single slot, ~35 tok/s): a v5-fast row is a ~1-day GPU+CPU job that "
        "starves every other queue item. Baselined by hand 2026-09-11 (see "
        "docs/MODELS.md); register it when Max schedules the run.",
    "scripts/serve-glm53-flash-abl-q2kxl-big.sh":
        "BIG MODE: GLM-5.3-Flash abliterated UD-Q2_K_XL streamed from host "
        "RAM (target 20-30 tok/s), written 2026-11-15 with the rig offline "
        "and the weights not yet fetched. A full v5 cell at ~25 tok/s is 2-3 "
        "days of the GPU, and the 27B tops v4, so the first run is a held-out "
        "slice of tasks the 27B fails (docs/WEIGHT_STREAMING.md); register it "
        "when Max schedules it.",
    "scripts/serve-qwen38-flash-next-unc-iq4xs-moecache.sh":
        "the same Flash-Next weights with llama.cpp v1.0.0's MoE expert cache "
        "(target 55-70 tok/s), written 2026-11-15 while the rig was offline. "
        "Its tok/s acceptance check passed on 2026-11-17 (76.84 >= 55, "
        "docs/WEIGHT_STREAMING.md); only the v4/v5 SCORE row is outstanding, "
        "a docs/TODO.md PERFORMANCE MATRIX item, "
        "registered here once Max schedules the GPU time.",
    "scripts/serve-qwen38-27b-vision-q5.sh":
        "same weights as qwen38-27b-q5, differing only by --mmproj; our eval "
        "suite is text-only, so this would burn ~45 min to reproduce its "
        "twin's score. Register it when the suite gains vision tasks.",
    "scripts/serve-qwen38-27b-vision-mtp-q5.sh":
        "same as above against qwen38-27b-mtp-q5 (also runs at 224K, not the "
        "twin's 262K, so its numbers would not even be directly comparable).",
    "scripts/serve-instinct-scorer.sh":
        "not a chat model: beast-instinct's CPU decision scorer (Qwen3-0.6B, "
        "answer-boundary logprobs on :8082). Its quality is measured by "
        "evals/decisions/, never by the agentic suite.",
    "scripts/serve-openjev.sh":
        "not a chat model: Open-Jev-27B-v1.1, beast-instinct's decision engine "
        "(a scalar decision head on a dedicated host, POST /v1/systemone). Its "
        "quality is measured by evals/decisions/, never by the agentic suite.",
}

LLAMA_HEALTH_URL = "http://localhost:8080/health"
LLAMA_PORT = 8080
HEALTH_TIMEOUT = 180   # seconds to wait for model load
COOLOFF_SECONDS = 600  # thermal break between models: the ceiling, and the
                       # whole wait when the GPU temperature cannot be read
COOLOFF_MIN_SECONDS = 60     # never shorter: the core reading drops faster
                             # than the memory and VRMs it does not report
COOLOFF_POLL_SECONDS = 15
COOLOFF_TEMP_C = 50.0        # cooled: at or below this (OPENBEAST_BENCH_COOLOFF_TEMP_C)


def gpu_temperature_c() -> float | None:
    """The hottest GPU's core temperature in °C, or None when nvidia-smi
    cannot say (absent, failing, or `[N/A]`). The one place the cool-off
    touches the card, so a test stubs this and never runs nvidia-smi."""
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    temps = []
    for line in (r.stdout or "").splitlines():
        try:
            temps.append(float(line.strip()))
        except ValueError:
            continue
    return max(temps) if temps else None


def cooloff_target_c(env=None) -> float | None:
    """The temperature that ends the cool-off early, or None for the fixed
    wait: OPENBEAST_BENCH_COOLOFF_TEMP_C=off (or 0) keeps the old policy."""
    raw = (os.environ if env is None else env).get("OPENBEAST_BENCH_COOLOFF_TEMP_C", "").strip()
    if not raw:
        return COOLOFF_TEMP_C
    if raw.lower() in ("off", "no", "false"):
        return None
    try:
        target = float(raw)
    except ValueError:
        print(f"WARNING: OPENBEAST_BENCH_COOLOFF_TEMP_C={raw!r} is not a temperature — "
              f"using {COOLOFF_TEMP_C:g}°C (set a number, or `off` for the fixed wait)")
        return COOLOFF_TEMP_C
    return target if target > 0 else None


def cool_off() -> int:
    """The thermal break between two models. Returns the seconds waited.

    It used to be a flat COOLOFF_SECONDS: a 20-model sweep slept 190
    minutes whatever the card's temperature. Now it ends once the GPU is at
    or below the target, no sooner than COOLOFF_MIN_SECONDS and no later
    than COOLOFF_SECONDS. A temperature that cannot be read — up front or
    part-way — falls back to the full fixed wait, never to none."""
    target = cooloff_target_c()
    temp = gpu_temperature_c() if target is not None else None
    if temp is None:
        why = ("OPENBEAST_BENCH_COOLOFF_TEMP_C is off" if target is None
               else "GPU temperature unreadable")
        print(f"\nCool-off for {COOLOFF_SECONDS}s before next model ({why}: fixed wait)...")
        time.sleep(COOLOFF_SECONDS)
        return COOLOFF_SECONDS
    print(f"\nCool-off before next model: GPU at {temp:.0f}°C, waiting for <= {target:g}°C "
          f"({COOLOFF_MIN_SECONDS}-{COOLOFF_SECONDS}s)...")
    waited = 0
    while waited < COOLOFF_SECONDS and not (waited >= COOLOFF_MIN_SECONDS and temp <= target):
        step = min(COOLOFF_POLL_SECONDS, COOLOFF_SECONDS - waited)
        time.sleep(step)
        waited += step
        now = gpu_temperature_c()
        if now is None:
            rest = COOLOFF_SECONDS - waited
            print(f"  GPU temperature unreadable after {waited}s — waiting out the "
                  f"remaining {rest}s")
            if rest:
                time.sleep(rest)
            return COOLOFF_SECONDS
        temp = now
    print(f"  cooled to {temp:.0f}°C after {waited}s"
          + ("" if temp <= target else f" (ceiling reached; target was {target:g}°C)"))
    return waited


# ---------------------------------------------------------------------------
# Server lifecycle
# ---------------------------------------------------------------------------

# The serve script THIS process started (start_new_session=True, so its pid
# is its process group). The harness stops only this — never by name.
# `pkill -f llama-server` (what this used to run) SIGKILLed every process
# with that string in argv: the stack's model under its supervisor, a
# sibling worktree's measurement server mid-cell, a ChunkHound sidecar, even
# `tail -f ...llama-server.log` — the ops rule is "target by PID".
_own_server: dict = {"proc": None}


def stop_llama_server():
    """Stop the llama-server this harness started, by its process group:
    SIGTERM, a short grace, then SIGKILL. A no-op when we started none —
    a server someone else owns is not ours to kill."""
    proc = _own_server["proc"]
    _own_server["proc"] = None
    if proc is None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    # The group, not just the leader: anything the serve script left behind.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    # Let the kernel release the port before the next bind.
    for _ in range(10):
        if not _port_in_use(LLAMA_PORT):
            return
        time.sleep(0.5)


class SweepStopping(RuntimeError):
    """A signal handler is tearing the sweep down: start nothing new."""


class PortBusy(RuntimeError):
    """LLAMA_PORT is already served by a process this harness did not start."""


class GpuLeaseHeld(RuntimeError):
    """The GPU lease (scripts/gpu-lease.sh) is held by someone else, or
    cannot be read. Unknown is not free."""


# ---------------------------------------------------------------------------
# The GPU lease (scripts/gpu-lease.sh). Advisory: it only protects work that
# ASKS, and this harness is what campaigns run — so it asks before it loads
# anything. `check` answers 0 = ours (a `gpu-lease.sh run` is our ancestor),
# 3 = free, 4 = somebody else's; it walks the ancestry itself, so a campaign
# that runs us under its lease is not refused by its own lease.
# ---------------------------------------------------------------------------

GPU_LEASE_SH = os.path.join(REPO_DIR, "scripts", "gpu-lease.sh")
LEASE_OURS, LEASE_FREE, LEASE_HELD = 0, 3, 4


def _lease_env(env=None) -> dict:
    """The environment to ask the lease in. The lease file lives in the MAIN
    tree's .run/ (gpu-lease.sh: $SCRIPT_DIR/.run), so a git worktree asking
    its own copy of the script reads an empty directory and is told FREE
    while a campaign in the main tree holds the card. Pin OPENBEAST_RUN_DIR
    to the main tree's .run unless the operator already set it."""
    env = dict(os.environ if env is None else env)
    if env.get("OPENBEAST_RUN_DIR"):
        return env
    common = _git_common_dir(os.path.dirname(os.path.dirname(GPU_LEASE_SH)))
    if common and os.path.basename(common) == ".git":
        env["OPENBEAST_RUN_DIR"] = os.path.join(os.path.dirname(common), ".run")
    return env


def _git_common_dir(tree: str) -> str:
    """Absolute path of `tree`'s git common dir, or "" if unknown.

    Plain `--git-common-dir` (not `--path-format=absolute`, git >= 2.31:
    older git echoes an unknown flag as a line of output and still exits 0)
    and resolved against `tree` ourselves — git prints it relative to the
    -C directory in the main tree, absolute in a worktree. Anything but one
    line is refused rather than turned into a bogus run dir."""
    try:
        r = subprocess.run(["git", "-C", tree, "rev-parse", "--git-common-dir"],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    lines = r.stdout.strip().splitlines() if r.returncode == 0 else []
    if len(lines) != 1 or not lines[0].strip() or lines[0].startswith("-"):
        return ""
    return os.path.normpath(os.path.join(os.path.abspath(tree), lines[0].strip()))


def gpu_lease_check() -> tuple[int | None, str]:
    """(rc, message) from `gpu-lease.sh check`; rc None = could not ask."""
    try:
        r = subprocess.run(["bash", GPU_LEASE_SH, "check"], capture_output=True,
                           text=True, timeout=30, env=_lease_env())
    except (OSError, subprocess.SubprocessError) as e:
        return None, str(e)
    return r.returncode, (r.stdout.strip() or r.stderr.strip())


def require_gpu_lease() -> int:
    """Raise GpuLeaseHeld unless the card is ours or free. Returns the rc."""
    rc, msg = gpu_lease_check()
    if rc == LEASE_FREE and os.environ.get(_REEXEC_MARK):
        # We are the sweep ensure_gpu_lease re-exec'd under `gpu-lease.sh
        # run`, yet the lease reads FREE: that wrapper is no longer our
        # ancestor (a `kill -9` of the pid the operator holds hits only the
        # wrapper — `run` puts us in our own process group). Refuse the load
        # rather than keep putting models on a card the lease calls free.
        raise GpuLeaseHeld("this sweep was re-exec'd under `gpu-lease.sh run`, but the "
                           "lease now reads FREE (the wrapper is gone) — refusing to "
                           "run unleased.")
    if rc in (LEASE_OURS, LEASE_FREE):
        return rc
    if rc == LEASE_HELD:
        raise GpuLeaseHeld(
            f"the GPU lease is {msg}\n  Loading a model now would put a second "
            f"model on a card that job is measuring on. Wait for it "
            f"(scripts/gpu-lease.sh status), then rerun.")
    raise GpuLeaseHeld(f"could not read the GPU lease (gpu-lease.sh check: rc={rc}: "
                       f"{msg}) — unknown is not free.")


_REEXEC_MARK = "OPENBEAST_BENCH_UNDER_LEASE"


def ensure_gpu_lease(argv: list[str], exec_fn=os.execvpe) -> None:
    """Before a live sweep: refuse someone else's lease (GpuLeaseHeld); run
    on under a lease that already wraps us; and when the card is FREE,
    re-exec this sweep under `gpu-lease.sh run` (the measure-vram.sh
    pattern) so the whole sweep — every model load, every restart — holds
    the card, and a concurrent sweep or `stop.sh` sees it as taken."""
    rc = require_gpu_lease()
    if rc == LEASE_OURS:
        return
    env = _lease_env()
    if env.get(_REEXEC_MARK):  # require_gpu_lease refuses FREE under the mark
        raise GpuLeaseHeld("re-exec under `gpu-lease.sh run` did not take the lease "
                           "(check still says FREE) — refusing to run unleased.")
    env[_REEXEC_MARK] = "1"
    label = "benchmark_all " + " ".join(argv)
    print(f"GPU lease is free — taking it for this sweep: {label}")
    sys.stdout.flush()
    exec_fn("bash", ["bash", GPU_LEASE_SH, "run", label.strip(), "--",
                     sys.executable, *_interpreter_flags(),
                     os.path.abspath(__file__), *argv], env)


def _interpreter_flags() -> list[str]:
    """The interpreter options this process was started with (`-u`, `-X
    utf8`, `-W ...`), so the re-exec keeps them: dropping `-u` turns a
    `python3 -u benchmark_all.py > log` sweep block-buffered, and a SIGKILL
    or OOM kill then loses the log's tail — the crash diagnostic. Taken from
    sys.orig_argv: everything between the interpreter and the script. `-m`/
    `-c` and what follows are not options for a script path, so stop there."""
    orig = list(getattr(sys, "orig_argv", []) or [])
    n = len(orig) - len(sys.argv)
    flags = []
    for a in (orig[1:n] if n > 1 else []):
        if a[:2] in ("-m", "-c"):
            break
        flags.append(a)
    return flags


def _foreign_servers() -> str:
    """Read-only listing of llama-server processes, for the refusal message."""
    try:
        out = subprocess.run(["pgrep", "-ax", "llama-server"], capture_output=True,
                             text=True, timeout=5).stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        out = ""
    return out or "(no llama-server process visible — something else holds the port)"


def _port_in_use(port: int) -> bool:
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        result = s.connect_ex(("127.0.0.1", port))
        return result == 0
    finally:
        s.close()


def _server_log_path(slug: str) -> str:
    """Per-restart server log path. Distinct timestamp on every call so a
    mid-sweep restart leaves a separate file from the original boot."""
    os.makedirs(RESULTS_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    return os.path.join(RESULTS_DIR, f"server-{slug}-{ts}.log")


def start_model(serve_script: str, slug: str = "model") -> tuple[subprocess.Popen, str]:
    """Launch a serve script in the background. Returns (Popen, log_path).

    llama-server stdout+stderr are tee'd to evals/results/server-{slug}-{ts}.log
    so a silent crash mid-sweep leaves evidence (the v3.5 Gemma run had its
    server die at task 64 and 256 subsequent tasks logged 0 tokens with no
    crash trace anywhere — DEVNULL ate the cause)."""
    full_path = os.path.join(REPO_DIR, serve_script)
    if not os.path.isfile(full_path):
        raise FileNotFoundError(f"Serve script not found: {full_path}")
    # Asked on every (re)start, not just at launch: a mid-sweep recovery
    # after someone took the card with `acquire --force` must not load a
    # second model into their window.
    if run_eval.stopping():
        raise SweepStopping("sweep is stopping: not starting a server")
    require_gpu_lease()
    # Our own previous server is stopped by now, so a bound port belongs to
    # someone else (the stack, another worktree's campaign). Refuse rather
    # than kill it or, worse, measure it: wait_for_health would accept
    # whatever answers the port as "our model".
    if _port_in_use(LLAMA_PORT):
        raise PortBusy(
            f"port {LLAMA_PORT} is already serving and this harness did not start it. "
            f"Stop it by PID (or ./stop.sh for the stack), then rerun.\n"
            f"{_foreign_servers()}")
    log_path = _server_log_path(slug)
    log_fp = open(log_path, "wb", buffering=0)
    print(f"  Server log: {log_path}")
    try:
        proc = subprocess.Popen(
            ["bash", full_path],
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            cwd=REPO_DIR,
            start_new_session=True,
        )
    finally:
        # The child inherited the fd via Popen (when it succeeded); the
        # parent's copy is not needed either way and would otherwise leak
        # one fd per (re)start — including when Popen itself raises.
        log_fp.close()
    _own_server["proc"] = proc
    # The handler may have begun between the check above and the Popen,
    # and already run its stop_llama_server: this one is ours to stop.
    if run_eval.stopping():
        stop_llama_server()
        raise SweepStopping("sweep is stopping: stopped the server just started")
    return proc, log_path


def wait_for_health(timeout: int = HEALTH_TIMEOUT,
                    proc: subprocess.Popen | None = None) -> bool:
    """Poll /health until ok or timeout. With `proc` (the serve script we
    started), give up as soon as it exits: a script that dies in its first
    second (weight pruned, WEIGHT_ENFORCE=strict exit 3, OOM at load) used
    to cost the full timeout, and an unchecked poll would also accept some
    OTHER server answering the port as ours."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            print(f"  Serve script exited (rc {proc.returncode}) before /health came up.")
            return False
        try:
            with urllib.request.urlopen(LLAMA_HEALTH_URL, timeout=2) as resp:
                if b"ok" in resp.read():
                    return True
        except Exception:
            pass
        time.sleep(1)
    return False


def ping_health(timeout: float = 2.0, retries: int = 2, gap: float = 3.0) -> bool:
    """Health probe with cheap retry to absorb transient blips (a request
    saturating slots can briefly delay /health). Returns True if any attempt
    sees 'ok'; only declares the server unhealthy after `retries` consecutive
    misses."""
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(LLAMA_HEALTH_URL, timeout=timeout) as resp:
                if b"ok" in resp.read():
                    return True
        except Exception:
            pass
        if attempt < retries - 1:
            time.sleep(gap)
    return False


def restart_server(serve_script: str, slug: str,
                   health_timeout: int = HEALTH_TIMEOUT) -> bool:
    """Kill llama-server, restart it, wait for /health. Returns True on
    success. Used as the per-task recovery callback when a sweep encounters
    an unhealthy server mid-run."""
    print("  Server unhealthy — restarting...")
    stop_llama_server()
    try:
        proc, _ = start_model(serve_script, slug)
    except (FileNotFoundError, PortBusy, GpuLeaseHeld, SweepStopping) as e:
        print(f"  Restart failed: {e}")
        return False
    print(f"  Waiting for /health (up to {health_timeout}s)...")
    if not wait_for_health(timeout=health_timeout, proc=proc):
        print("  Server failed to come back healthy.")
        return False
    print("  Server recovered.")
    return True


# ---------------------------------------------------------------------------
# Per-model benchmark
# ---------------------------------------------------------------------------

def benchmark_model(model: dict, task_filter: list[str] | None,
                    max_iter_override: int | None,
                    use_cache: bool = True,
                    cache_only: bool = False,
                    jobs: int = 1,
                    suite: str | None = None,
                    reasoning_budget: str | None = None) -> dict:
    """Run the full eval suite against one model. Returns a dict with either
    'results' (success) or 'error' (skipped)."""
    print(f"\n{'#' * 60}")
    print(f"# Benchmarking: {model['name']} ({model['slug']})")
    where = model.get("serve") or (model.get("base_url") or f"${model.get('base_url_env')}")
    print(f"# Serve: {where}{'' if model.get('serve') else ' (remote)'}")
    print(f"{'#' * 60}\n")

    if is_remote(model) and not cache_only:
        return benchmark_remote(model, task_filter, max_iter_override, use_cache=use_cache,
                                jobs=jobs, suite=suite)

    if cache_only:
        # Cache-only mode never talks to the server. Skip start/health/stop.
        print("Cache-only: skipping server start; replaying cache hits…\n")
        try:
            results = run_eval.run_eval(
                task_filter=task_filter,
                max_iter_override=max_iter_override,
                model_name=model["name"],
                use_cache=True,
                cache_only=True,
                suite=suite,
                # A remote entry declares its budget (the live path passes
                # it): the replay must look up that era, not the uncapped one.
                reasoning_budget=(reasoning_budget if reasoning_budget is not None
                                  else model.get("reasoning_budget")),
            )
        except Exception as e:
            return {"slug": model["slug"], "name": model["name"],
                    "error": f"cache-only eval crashed: {e}"}
        if not results:
            return {"slug": model["slug"], "name": model["name"],
                    "error": "eval produced no results"}
        return {"slug": model["slug"], "name": model["name"], "results": results}

    print("Stopping this harness's llama-server (if any)...")
    stop_llama_server()

    print(f"Starting {model['serve']}...")
    try:
        proc, _ = start_model(model["serve"], model["slug"])
    except (FileNotFoundError, PortBusy, GpuLeaseHeld, SweepStopping) as e:
        return {"slug": model["slug"], "name": model["name"], "error": str(e),
                "gpu_work": False}

    print(f"Waiting for /health (up to {HEALTH_TIMEOUT}s)...")
    if not wait_for_health(proc=proc):
        stop_llama_server()
        return {"slug": model["slug"], "name": model["name"],
                "error": "model failed to become healthy within timeout",
                "gpu_work": False}

    # Per-task recovery: if /health stops responding mid-sweep, kill+restart
    # the serve script before the next task instead of letting the agent burn
    # 35 connection-error iterations × 5s for the rest of the run.
    def _recover() -> bool:
        return restart_server(model["serve"], model["slug"])

    print("Model healthy. Running eval suite...\n")
    try:
        results = run_eval.run_eval(
            task_filter=task_filter,
            max_iter_override=max_iter_override,
            model_name=model["name"],
            use_cache=use_cache,
            health_check=ping_health,
            recover_cb=_recover,
            jobs=jobs,
            suite=suite,
        )
    except Exception as e:
        stop_llama_server()
        return {"slug": model["slug"], "name": model["name"],
                "error": f"eval crashed: {e}"}
    finally:
        print(f"\nStopping {model['name']}...")
        stop_llama_server()

    if not results:
        return {"slug": model["slug"], "name": model["name"],
                "error": "eval produced no results"}

    return {"slug": model["slug"], "name": model["name"], "results": results}


def remote_alive(base_url: str, attempts: int = 3, gap: float = 2.0,
                 timeout: float = 5.0, sleep=time.sleep) -> bool:
    """Is the remote endpoint up? GET /v1/models, with retries.

    The health check used to be ONE detect_model() call: any exception,
    a 429 included, read as "down", and run_eval then aborted every
    remaining unit of the sweep (review 1116). beast-gate charges
    /v1/models a token from the same per-device bucket the agents'
    completions draw on, so four fast agents can drain it, and one tailnet
    or TLS blip is enough on its own. Now: 2xx or 429 (the gate answered)
    is alive; a 5xx, timeout or connection error is retried `attempts`
    times `gap` s apart; any other 4xx (a bad key) is down at once."""
    import urllib.error
    url = base_url.rstrip("/") + "/models"
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers=run_eval._auth_headers(base_url))
            with urllib.request.urlopen(req, timeout=timeout):
                return True
        except urllib.error.HTTPError as e:
            if e.code == 429:
                return True
            if e.code < 500:
                return False
        except Exception:  # noqa: BLE001 — URLError, timeout, TLS: retry
            pass
        if i < attempts - 1:
            sleep(gap)
    return False


def benchmark_remote(model: dict, task_filter, max_iter_override, use_cache: bool = True,
                     jobs: int = 1, suite: str | None = None) -> dict:
    """A remote entry: nothing to start, stop, lease or recover. Health is
    the endpoint answering /v1/models (remote_alive, with retries); --jobs
    is clamped to its slots, and by run_eval to beast-gate's per-device
    in-flight cap when the endpoint is a gate."""
    try:
        env = remote_env(model)
    except KeyError as e:
        return {"slug": model["slug"], "name": model["name"], "error": e.args[0],
                "gpu_work": False}
    base_url = env["OPENBEAST_AGENT_INFERENCE_URL"]

    def _alive() -> bool:
        return remote_alive(base_url)

    # The endpoint and key go into os.environ (the runner subprocesses
    # inherit them) only while this entry runs: a model the sweep runs next
    # must not carry the gate key or a stale endpoint marker (review U029-11).
    with _env_overlay(env):
        if not _alive():
            return {"slug": model["slug"], "name": model["name"],
                    "error": f"remote endpoint {base_url} did not answer /v1/models",
                    "gpu_work": False}
        try:
            results = run_eval.run_eval(
                task_filter=task_filter, base_url=base_url,
                max_iter_override=max_iter_override, model_name=model["name"],
                use_cache=use_cache, health_check=_alive, recover_cb=None,
                jobs=jobs, suite=suite, slots=model.get("slots"),
                reasoning_budget=model.get("reasoning_budget"))
        except Exception as e:
            return {"slug": model["slug"], "name": model["name"],
                    "error": f"eval crashed: {e}"}
    if not results:
        return {"slug": model["slug"], "name": model["name"],
                "error": "eval produced no results"}
    return {"slug": model["slug"], "name": model["name"], "results": results}


# ---------------------------------------------------------------------------
# Sweep orchestration
# ---------------------------------------------------------------------------

def run_sweep(models: list[dict], task_filter: list[str] | None,
              max_iter_override: int | None,
              use_cache: bool = True,
              cache_only: bool = False,
              update_leaderboard: bool = True,
              jobs: int = 1,
              suite: str | None = None,
              reasoning_budget: str | None = None) -> dict:
    sweep_start = datetime.now()
    sweep_summary = {
        "started_at": sweep_start.isoformat(),
        "models_attempted": len(models),
        "models_succeeded": 0,
        "models_skipped": 0,
        "scores": [],
        "skipped": [],
    }

    for i, model in enumerate(models, 1):
        print(f"\n[{i}/{len(models)}] Starting model")
        outcome = benchmark_model(model, task_filter, max_iter_override,
                                   use_cache=use_cache, cache_only=cache_only,
                                   jobs=jobs, suite=suite,
                                   reasoning_budget=reasoning_budget)

        if "error" in outcome:
            print(f"\n>>> SKIPPED {model['name']}: {outcome['error']}")
            sweep_summary["models_skipped"] += 1
            sweep_summary["skipped"].append({
                "slug": model["slug"], "name": model["name"],
                "reason": outcome["error"],
            })
        else:
            results = outcome["results"]
            entry = scoring.score_run(results)
            # Partial-run guard: an aborted run (e.g. server died mid-sweep)
            # has fewer recorded tasks than the suite total, and its accuracy
            # is computed only over the tasks that ran — inflated garbage.
            # Keep the results file, keep the sweep score for visibility, but
            # NEVER let it into the leaderboard.
            n_recorded = len(results.get("tasks", []))
            n_expected = (results.get("summary") or {}).get("total", 0)
            if n_recorded < n_expected:
                print(f"\n>>> ERROR: {model['name']} run is PARTIAL "
                      f"({n_recorded}/{n_expected} tasks recorded) — leaderboard "
                      f"NOT updated. Results file kept for inspection; its "
                      f"accuracy covers only the tasks that completed.")
                entry["partial_run"] = True
            elif update_leaderboard:
                scoring.update_leaderboard(entry)
            else:
                print("  (--no-leaderboard: score not recorded in leaderboard.json)")
            sweep_summary["scores"].append(entry)
            sweep_summary["models_succeeded"] += 1
            print(f"\n>>> {model['name']}: capability {entry.get('capability')} "
                  f"(solve {entry.get('problem_solving')} / lang {entry.get('language_breadth')}) "
                  f"| accuracy {entry['accuracy']} speed {entry['speed']}")

        if _hit_low_disk(outcome):
            # The disk floor holds for every model: loading the next one
            # only to abort on its first live unit (after a cool-off) is
            # ~11 model loads and ~100 idle minutes for zero units.
            rest = models[i:]
            print(f"\n>>> DISK FLOOR: stopping the sweep; {len(rest)} model(s) not started. "
                  f"Free space, then relaunch — the cache resumes every banked unit.")
            for m in rest:
                sweep_summary["models_skipped"] += 1
                sweep_summary["skipped"].append({"slug": m["slug"], "name": m["name"],
                                                 "reason": "low_disk (sweep stopped)"})
            break

        if i < len(models) and not cache_only and _did_gpu_work(outcome):
            # No thermal load in cache-only mode, for a model that never
            # loaded, or for a run that replayed every unit from cache —
            # skip the cool-off. (A resumed 11-model sweep paid 10 idle
            # minutes per fully-cached model before any new work.)
            cool_off()
        elif i < len(models) and not cache_only:
            print("\nNo live GPU work for this model — skipping the cool-off.")

    sweep_summary["finished_at"] = datetime.now().isoformat()
    sweep_summary["elapsed_seconds"] = round(
        (datetime.now() - sweep_start).total_seconds(), 1)
    return sweep_summary


def _hit_low_disk(outcome: dict) -> bool:
    """Whether a model's run stopped on the eval's free-space floor."""
    tasks = (outcome.get("results") or {}).get("tasks") or []
    return any(t.get("reason") == "low_disk" for t in tasks)


def _did_gpu_work(outcome: dict) -> bool:
    """Whether a model's run put thermal load on the GPU. Unknown = yes."""
    if "gpu_work" in outcome:
        return bool(outcome["gpu_work"])
    summary = (outcome.get("results") or {}).get("summary") or {}
    live = summary.get("live_units")
    return live is None or live > 0


def save_sweep_summary(summary: dict) -> str:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(RESULTS_DIR, f"sweep-{timestamp}.json")
    with open(path, "w") as f:
        json.dump(summary, f, indent=2)
    return path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def experiment_arms(env=None) -> list[str]:
    """Experiment modes active for this sweep, read from the same env that
    run_eval reads (so a conf-enabled BEAST_ASSIST=1 counts too). Each makes
    the rows leaderboard-ineligible; scoring enforces that as well."""
    env = os.environ if env is None else env
    arms = []
    if env.get("OPENBEAST_EVAL_GREEDY", "") == "1":
        arms.append("--greedy")
    if "1" in (env.get("BEAST_PACKS", "").strip(), env.get("OPENBEAST_PACKS", "").strip()):
        arms.append("--packs")
    if "1" in (env.get("OPENBEAST_DIAGNOSTICS", "").strip(), env.get("BEAST_ASSIST", "").strip()):
        arms.append("beast-assist diagnostics")
    if "1" in (env.get("BEAST_ESCALATE", "").strip(), env.get("OPENBEAST_ESCALATE", "").strip()):
        arms.append("--escalate")
    return arms


def _leaderboard_policy(args, arms: list[str], is_pin: bool = True) -> bool:
    """Whether this sweep may record into leaderboard.json, printing why not.

    --tasks IMPLIES --no-leaderboard, like --suite. The old NOTE said partial
    scores "will be recorded" — but scoring's 291-unit guard refuses every
    partial v4 entry, so it described something that could not happen
    (review finding campaign-evals); and that guard is v4-only, so the next
    suite would have let them in. One rule here, whatever the suite."""
    if args.no_leaderboard:
        return False
    if args.suite and is_pin:
        # A pinned subset (v4-fast) is an imputed readout. A suite MANIFEST
        # (--suite v5, or a bare sweep) is the full suite; it passes here, and
        # scoring.update_leaderboard then leaves it out of leaderboard.json
        # and prints where it goes: evals/v5_board.py is its board of record.
        print(f"NOTE: --suite {args.suite} implies --no-leaderboard (fast-suite "
              f"scores are imputed readouts, never leaderboard rows).")
        return False
    if args.tasks:
        print("NOTE: --tasks implies --no-leaderboard (a partial-suite score is "
              "not comparable with full-suite rows).")
        return False
    if arms:
        print(f"NOTE: {', '.join(arms)} implies --no-leaderboard (experiment "
              f"arms are leaderboard-ineligible; the board holds serving reality).")
        return False
    return True


def _on_signal(signum, _frame):
    """SIGTERM/SIGINT: reap the in-flight eval agents, stop our server, die.

    run_eval.run_agent spawns every agent with start_new_session=True, so a
    signal to this sweep's group never reaches them, and run_eval's own
    reaper (_install_signal_reaper) is installed only by run_eval.main() —
    never on this in-process path. Without the reap a stopped sweep left
    the runner and its bash-tool children running against the shared
    /tmp/eval_* fixtures (review finding campaign-evals: signal orphans).
    Agents first: they are what writes fixtures and holds a slot."""
    print(f"\n\nReceived signal {signum} — reaping eval agents, stopping "
          f"llama-server and exiting...")
    # begin_stop forbids new agents BEFORE the slow server stop: under
    # --jobs N the worker threads keep running through it, and one whose
    # agent was just reaped would otherwise Popen the next agent (or
    # restart the server) for os._exit to orphan.
    if not run_eval.begin_stop(signum):
        return      # mid-spawn on this thread: re-raised once registered
    stop_llama_server()
    # Again, for a spawn that raced the first pass: an agent registered
    # after begin_stop's snapshot kills itself, but a server a recovery
    # started mid-stop is ours to stop here.
    run_eval._reap_live_agents()
    stop_llama_server()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    # os._exit, as run_eval's handler: sys.exit would block joining --jobs
    # ThreadPoolExecutor workers, any of which may spawn a fresh agent.
    os._exit(128 + signum)


def _install_signal_handler() -> None:
    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)


def list_models(env=None) -> str:
    """--list: every entry, how it is served, and whether a bare sweep runs it."""
    env = os.environ if env is None else env
    sweep = [m for m in MODELS if in_bare_sweep(m)]
    out = [f"Configured models ({len(MODELS)}; a bare sweep runs {len(sweep)}, the rest "
           f"only with --models):", ""]
    for m in MODELS:
        tag = "" if in_bare_sweep(m) else "  [not in a bare sweep]"
        out.append(f"  {m['slug']:<34}  {m['name']}{tag}")
        if m.get("weights"):
            out.append(f"  {'':<34}  weights: {m['weights']}")
        if is_remote(m):
            var = m.get("base_url_env")
            url = (f"${var} [{'set' if (env.get(var) or '').strip() else 'unset'}]"
                   if var else m["base_url"])
            out.append(f"  {'':<34}  remote: {url}, slots {m.get('slots', '?')}, "
                       f"key ${m.get('api_key_env')}, reasoning budget "
                       f"{m.get('reasoning_budget', 'undeclared')}")
        else:
            out.append(f"  {'':<34}  serve: {m['serve']}")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description="Benchmark all local models")
    parser.add_argument("--models", help="Comma-separated model slugs to benchmark "
                        "(default: every local entry in the bare sweep; --list)")
    parser.add_argument("--tasks", help="Comma-separated task IDs (default: all)")
    parser.add_argument("--max-iter", type=int, help="Override max iterations per task")
    parser.add_argument("--list", action="store_true", help="List configured models and exit")
    parser.add_argument("--no-cache", action="store_true", help="Disable result cache (force live runs)")
    parser.add_argument("--no-leaderboard", action="store_true",
                        help="Do not record scores in leaderboard.json. Implied by "
                             "--tasks, --suite and experiment arms: the leaderboard must "
                             "only ever contain full-suite sweeps, or its accuracy numbers "
                             "become incomparable (a 13-task 100%% is not a full-suite 97%%).")
    parser.add_argument("--suite", help="Suite from evals/suites/ (default: the current "
                        "suite's manifest, v5). A pinned v4 subset (v4-fast) implies "
                        "--no-leaderboard: fast-suite scores are imputed readouts, "
                        "never leaderboard rows.")
    parser.add_argument("--jobs", type=int, default=1,
                        help="Parallel eval workers per model (default 1). run_eval clamps "
                             "to each server's /props total_slots, so MTP (-np 1) models "
                             "fall back to sequential automatically.")
    parser.add_argument("--greedy", action="store_true",
                        help="Low-churn eval mode: greedy decoding (own cache "
                             "era; leaderboard-ineligible experiment rows)")
    parser.add_argument("--packs", action="store_true",
                        help="Tier-3 language awareness packs: inject agents/packs/<lang>.md "
                             "into the agent system prompt for tasks whose language has a pack "
                             "(zig only today; own pack1-<sha8> cache era on those units; "
                             "leaderboard-ineligible experiment rows). Same as BEAST_PACKS=1.")
    parser.add_argument("--diag", action="store_true",
                        help="beast-assist push diagnostics for units in assist scope (compiled "
                             "languages + shell; own diag2 cache era on those units; "
                             "leaderboard-ineligible). Same as BEAST_ASSIST=1.")
    parser.add_argument("--escalate", action="store_true",
                        help="beast-lang escalation: attach the toolchain-confirmed fix when the "
                             "diagnostics checker reports a known-cause error (needs BEAST_ASSIST=1; "
                             "own esc1-<sha8 of the delivered treatment> cache era; leaderboard-ineligible). Same as BEAST_ESCALATE=1.")
    parser.add_argument("--cache-only", action="store_true",
                        help="Replay cache only — never start a server, never call the model. Cache misses recorded as 'skipped_cache_miss'.")
    parser.add_argument("--reasoning-budget",
                        help="--cache-only: the reasoning-budget era to replay (e.g. 20480; "
                             "-1 = uncapped). Default: each model's last live run.")
    parser.add_argument("--no-provision", action="store_true",
                        help="Do not install missing eval toolchains (scripts/eval-host.sh "
                             "setup) or re-exec under the eval venv; only report. Same as "
                             "OPENBEAST_EVAL_NO_PROVISION=1.")
    args = parser.parse_args()

    if args.list:
        print(list_models())
        return

    if args.models:
        slugs = {s.strip() for s in args.models.split(",")}
        models = [m for m in MODELS if m["slug"] in slugs]
        if not models:
            print(f"No models matched {slugs}. Use --list to see available.")
            sys.exit(1)
    else:
        # A bare sweep: the local entries that do not opt out (in_bare_sweep).
        # Remote and opt-in entries run only when --models names them.
        models = [m for m in MODELS if in_bare_sweep(m)]
        skipped = [m["slug"] for m in MODELS if not in_bare_sweep(m)]
        if skipped:
            print(f"Bare sweep: {len(models)} models; not in it (name them with --models): "
                  f"{', '.join(skipped)}")

    if args.greedy:
        os.environ["OPENBEAST_EVAL_GREEDY"] = "1"
    if args.packs:
        os.environ["BEAST_PACKS"] = "1"
    if args.diag:
        os.environ["BEAST_ASSIST"] = "1"
    if args.escalate:
        os.environ["BEAST_ESCALATE"] = "1"
    task_filter = args.tasks.split(",") if args.tasks else None

    # Cleanup handler — no agent, no llama-server left running.
    _install_signal_handler()

    if args.cache_only and args.no_cache:
        print("--cache-only and --no-cache are mutually exclusive.", file=sys.stderr)
        sys.exit(2)
    if not args.cache_only:
        # X03-1: no measured run while the keyless tool server answers on
        # loopback (evals/seal_preflight.py). A cache replay runs no agent.
        import seal_preflight  # noqa: PLC0415
        why = seal_preflight.open_tool_server()
        if why:
            print(f"Refusing to start: {why}", file=sys.stderr)
            sys.exit(2)
    if not args.cache_only:
        # The eval host's toolchains (evals/toolchains.lock), before the
        # first run_eval pins them: setup when missing, then a re-exec under
        # the eval venv (docs/SPARK_HYDRA.md F6).
        import eval_host  # noqa: PLC0415
        host_problems = eval_host.ensure_host(
            argv=[os.path.abspath(__file__)] + sys.argv[1:], no_provision=args.no_provision)
        if host_problems and not eval_host.no_provision_requested(args.no_provision):
            print("Refusing to start: the eval host is not ready (scripts/eval-host.sh check):",
                  file=sys.stderr)
            for p in host_problems:
                print(f"  - {p}", file=sys.stderr)
            sys.exit(2)
    if args.suite and args.tasks:
        print("--suite and --tasks are mutually exclusive.", file=sys.stderr)
        sys.exit(2)
    suite = args.suite
    is_pin = False
    if suite:
        try:
            with open(os.path.join(run_eval.SUITES_DIR,
                                   f"{run_eval.SUITE_ALIASES.get(suite, suite)}.json")) as f:
                is_pin = not run_eval.suite_manifest.is_manifest(json.load(f))
        except (OSError, ValueError):
            is_pin = True
    elif not task_filter:
        # A bare sweep runs the current suite's manifest (v5), not every
        # task file in evals/tasks/ (which still holds the dropped v4 units).
        suite = run_eval.default_suite()
    update_lb = _leaderboard_policy(args, experiment_arms(), is_pin)
    # The GPU lease, before anything touches the card. cache-only never
    # starts a server, so it neither needs nor takes the lease.
    if not args.cache_only and any(not is_remote(m) for m in models):
        try:
            ensure_gpu_lease(sys.argv[1:])
        except GpuLeaseHeld as e:
            print(f"Refusing to start: {e}", file=sys.stderr)
            sys.exit(4)

    summary = run_sweep(models, task_filter, args.max_iter,
                         use_cache=not args.no_cache,
                         cache_only=args.cache_only,
                         update_leaderboard=update_lb,
                         jobs=args.jobs,
                         suite=suite,
                         reasoning_budget=args.reasoning_budget)
    summary_path = save_sweep_summary(summary)

    # Final report
    print(f"\n{'=' * 60}")
    print(f"SWEEP COMPLETE — {summary['elapsed_seconds']:.0f}s total")
    print(f"  Succeeded: {summary['models_succeeded']}/{summary['models_attempted']}")
    if summary["skipped"]:
        print(f"  Skipped: {summary['models_skipped']}")
        for s in summary["skipped"]:
            print(f"    - {s['name']}: {s['reason']}")
    print(f"  Sweep summary: {summary_path}")
    print(f"{'=' * 60}\n")

    leaderboard = scoring.load_leaderboard()
    print("LEADERBOARD")
    print(scoring.format_leaderboard(leaderboard))
    print()


if __name__ == "__main__":
    main()
