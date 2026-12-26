# Two DGX Sparks as the inference plane — plan and runbook

> **Current state (2026-12-25):** the pair serves **DeepSeek-V4.1-Flash-1214-DERISKED
> (Mia EXL3 v3, 2.9 bpw, abliterated)** by default since 2026-12-20 (Max's decision),
> on Mia's 1214 recipe v1.6.1 (`1035d44`) since 2026-12-24: the adopted recipe
> `dsv41-1214d`, unit `beast-recipe-dsv41-1214d`, 4 streams, 524,288 tokens per
> conversation, thinking on, selected with `beastdsd`. **DeepSeek-V4.1-Flash-1017
> (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)** is the one-command rollback (unit
> `deepseek-v41-inference`, `beastds`), the default from 2026-11-18 to 2026-12-20.
> GLM-5.3-Flash is the staged alternative (`beastglm`). Switching goes only
> through `beast-spark`. The v5 rows are on the board ([`RESULTS.md`](RESULTS.md)). How it actually runs,
> and how to operate it: [`SPARK_HYDRA.md`](SPARK_HYDRA.md). This plan is the
> design record; where the two differ, SPARK_HYDRA.md is what is deployed.
>
> History: on 2026-11-13 the pair went live as `spark-hydra` with GLM-5.3-Flash
> Ablit on Mia-AiLab's TensorFold v0.6.0 recipe, command center on spark-1 (T2).
> It served DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1, then EAQ v1.1-v2, 2.9 bpw)
> from 2026-11-17, GLM again for part of 2026-11-18, then DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) by Max's decision, its default until 2026-12-20. §15 records why GLM was the
> first choice.

**Status (2026-09-29): milestone 1 is built and tested hermetically. Nothing
here has run on a GB10 yet.** Every step marked **VERIFY ON HARDWARE** comes
from vendor docs, recipes or source reading, not from a measurement on our
boxes. Model onboarding is **model-agnostic**: the launchers know no model;
every per-model fact is read from the checkpoint, declared in a profile, or
measured against the live server (§14). The default path —
`INFERENCE_BACKEND=llama`, llama-server launched by `start.sh` on the
5090 — behaves exactly as before.

- [1. What milestone 1 is](#1-what-milestone-1-is)
- [2. Hardware facts](#2-hardware-facts)
- [3. Topology](#3-topology)
- [4. Rig configuration](#4-rig-configuration)
- [5. vLLM recipe](#5-vllm-recipe)
- [6. TensorFold recipe and its limits](#6-tensorfold-recipe-and-its-limits)
- [7. Security](#7-security)
- [8. Coupling inventory — status after this PR](#8-coupling-inventory--status-after-this-pr)
- [9. Runbook: the day the Sparks arrive](#9-runbook-the-day-the-sparks-arrive)
- [10. Eval policy](#10-eval-policy)
- [11. Open decisions for Max](#11-open-decisions-for-max)
- [12. Verify-on-hardware list](#12-verify-on-hardware-list)
- [13. Sources](#13-sources)
- [14. Onboarding a model you've never seen](#14-onboarding-a-model-youve-never-seen)
- [15. GLM-5.3-Flash on the Sparks](#15-glm-53-flash-on-the-sparks)

## 1. What milestone 1 is

The OpenBeast stack stays on the x86 5090 rig (the command center). The
model runs on two NVIDIA DGX Sparks, tensor-parallel across both, under
**vLLM** or **TensorFold**. The rig points at that server with four conf
keys and stops trying to own it.

| Piece | Where | File |
|---|---|---|
| Backend conf keys | rig | `scripts/lib/conf.sh`, `openbeast.conf.example`, `docs/REFERENCE.md` |
| Per-backend readiness | rig | `scripts/lib/backend.sh` |
| Unmanaged start / supervise / health / stop / doctor | rig | `start.sh`, `scripts/healthcheck.sh`, `stop.sh`, `scripts/doctor.sh` |
| `/api/slot` for vLLM / TensorFold | rig | `extensions/dashboard/dashboard.py`, [`BEAST_SLOT.md`](BEAST_SLOT.md) |
| Context-overflow detection | rig (and clients) | `agents/runner.py` |
| Rank launchers (`--profile`) | **Sparks** | `scripts/backends/{vllm,tensorfold}/spark-node.sh`, `scripts/backends/spark.env.example` (host settings only) |
| Model profiles | Sparks + rig | `scripts/backends/models/<name>.env`, `TEMPLATE.env`, `pylib/obprofile.py` |
| Inspect / fetch / conformance / use-model | anywhere / Sparks / rig / rig | `scripts/backends/{model-inspect,model-fetch,conformance,use-model}.sh`, `pylib/`, vendored engine lists in `data/` |
| Tests | CI | `tests/test_backends.sh`, `tests/test_model_{profiles,inspect,fetch}.py`, `tests/test_conformance.py`, `tests/test_use_model.py`, `tests/test_beast_slot.py`, `tests/test_harness_agentics.py` |

## 2. Hardware facts

| Fact | Consequence | Source |
|---|---|---|
| GB10 Grace Blackwell superchip, **aarch64**, one GPU per box, compute capability **sm_121** | Two boxes = TP 2 across the link, one rank per box. TensorFold compiles kernels for the device's own capability on first start (`cuda/build.py:25`) | NVIDIA playbook; TensorFold source |
| **128 GB unified memory** per box, shared by CPU and GPU | `--gpu-memory-utilization` is a fraction of the one pool the OS also lives in. `nvidia-smi --query-gpu=memory.*` reports **[N/A]** | NVIDIA vLLM playbook, "Troubleshooting" |
| **ConnectX-7** QSFP link between the boxes | NCCL over RDMA when the interface and HCA are pinned; TCP fallback otherwise (much slower) | build.nvidia.com/spark/connect-two-sparks |
| CUDA 13.0, Docker + NVIDIA Container Toolkit | Container images are the supported install; do not pip-install vLLM on the host | NVIDIA vLLM playbook, "Prerequisites" |

## 3. Topology

```
            tailnet / LAN                        ConnectX-7 (private link)
┌──────────────────────────────┐          ┌──────────────┐   NCCL    ┌──────────────┐
│  RIG (x86, RTX 5090)          │  HTTP    │  Spark 1     │◄────────►│  Spark 2     │
│  command center               │ ───────► │  rank 0      │  RDMA    │  rank 1      │
│  WebUI :3000  tools :3001     │ /v1/...  │  vLLM HTTP   │          │  headless    │
│  router :8088 gate :8090      │          │  :8000       │          │              │
│  SearXNG :8888  dashboard     │          └──────────────┘          └──────────────┘
│  (no llama-server)            │
└──────────────────────────────┘
```

- **Rig = command center.** Tools execute here (and on clients), as today.
  Only chat/completion calls cross to the Sparks.
- **Sparks = inference only.** Rank 0 serves the OpenAI API on a *specific*
  address (its tailnet or private-LAN IP). Rank 1 has no HTTP.
- **The GPU on the rig is free.** Nothing in M1 uses it; llama-server can
  still be run by hand (`INFERENCE_BACKEND=llama ./scripts/measure-vram.sh …`
  works) but the stack does not start one.
- **T2** (the whole stack on Spark 1, next to vLLM or TensorFold) is *not*
  M1. Its blockers — GB10 detection in `hardware.sh`, a bootstrap that
  builds llama.cpp and fetches a GGUF for a server it never starts, and the
  aarch64 python wheels — are handled (§8 rows 14, 19, 20; §8a). What is left
  is the air-gap bundle and the zig compiler, both outside the online path.

## 4. Rig configuration

```bash
# openbeast.conf on the rig
INFERENCE_BACKEND=vllm                    # or tensorfold
INFERENCE_URL=http://<spark-1-tailnet-addr>:8000 # rank 0's SPARK_SERVE_HOST:PORT, no /v1
INFERENCE_SLOTS=8                         # = MAX_NUM_SEQS (vLLM) / --parallel (TensorFold)
LLAMA_API_KEY=<the key in the Spark's VLLM_API_KEY_FILE>   # vLLM only
```

What follows from those four lines (all in `scripts/lib/conf.sh`):

- `INFERENCE_MANAGED` defaults to **false** for vLLM / TensorFold (and cannot
  be true), and for a llama `INFERENCE_URL` on another machine (a notice
  says so; an explicit `INFERENCE_MANAGED=true` there is warned about as
  conflicting config). `start.sh` launches nothing: it waits up to
  `OPENBEAST_LLAMA_LOAD_GRACE` seconds (900) for `INFERENCE_URL` to be ready,
  then brings up tools, WebUI, search, router, gate and extensions **either
  way** — a server still down after the grace gets a loud "inference backend
  NOT ready at <INFERENCE_URL>" warning, not a dead stack. `./start.sh -d`
  then prints "Stack is up — but inference is NOT ready" and exits 0; it
  never claims readiness it did not see. The supervisor only logs readiness
  transitions, so stack.log records the moment the Sparks come up.
- Readiness is per backend (`scripts/lib/backend.sh`): llama = 200
  `{"status":"ok"}` (503 `Loading model` is not ready); vLLM = any 200 (its
  body is empty); TensorFold = 200 `{"ok": true}`.
- `OPENBEAST_MODEL_URL` (WebUI), the router's and beast-gate's upstream, and
  spawned agents' `AGENT_INFERENCE_URL` all become `INFERENCE_URL[/v1]`.
- `healthcheck.sh --restart` (the 5-minute watchdog) reports the server and
  **never** restarts or kills it; `stop.sh` leaves it alone.
- Fast boot, model rollback, the weight-registry rows,
  `measure-vram.sh` and the MTP profilers print "not applicable". (KV
  warming was in this list until 2026-10-09; `start.sh` no longer does it on
  any backend.)

## 5. vLLM recipe

`scripts/backends/vllm/spark-node.sh --profile NAME --rank 0|1` builds one
rank's `docker run` from the host settings in `scripts/backends/spark.env`
(copy the `.example`) and the model settings in the profile
`scripts/backends/models/NAME.env` (§14). `--print` shows the exact command
and runs nothing. It is vLLM's **native multi-node** launch (no Ray), from the
Qwen3.6-27B DGX Spark recipe; a `TENSOR_PARALLEL_SIZE=1` profile runs on one
Spark with no multi-node flags. Rows marked *profile* come from the profile —
the values shown are the shipped example `models/qwen38-27b-nvfp4-vllm.env`:

| Setting | Value | Why / source |
|---|---|---|
| Image | `nvcr.io/nvidia/vllm:26.05-py3` pinned by digest (placeholder until pulled) | Two-Spark playbook pin. Upstream `vllm/vllm-openai:cu130-nightly` also runs (vLLM blog). A real run refuses an unpinned digest |
| Parallelism | `--tensor-parallel-size 2 --nnodes 2 --node-rank R --master-addr <rank0 link IP> --master-port 29501`, `--headless` on rank 1 | recipes.vllm.ai Qwen3.6-27B; docs.vllm.ai parallelism_scaling. One GPU per box, so TP spans the boxes |
| Link pinning | `NCCL_SOCKET_IFNAME` `GLOO_SOCKET_IFNAME` `TP_SOCKET_IFNAME` `UCX_NET_DEVICES` `OMPI_MCA_btl_tcp_if_include` = the CX-7 interface; `NCCL_IB_HCA` = its HCA; `NCCL_IB_DISABLE=0` | Same recipe + playbook |
| Model (*profile*) | `SOURCE` at `REVISION` (a commit SHA): the `model-fetch.sh`-verified copy in `MODELS_DIR`, mounted read-only; else the Hub at `--revision/--tokenizer-revision <sha>` with an "unverified" warning | No default model exists. GGUF in vLLM is "highly experimental" and out of tree — serve safetensors. See §11 |
| Reasoning (*profile*) | `--reasoning-parser` = `REASONING_PARSER` (example: `qwen3`) | docs.vllm.ai reasoning_outputs. vLLM returns it as **`reasoning`**, not `reasoning_content` |
| Tools (*profile*) | `--enable-auto-tool-choice --tool-call-parser` = `TOOL_CALL_PARSER` (example: `qwen3_xml`) | `model-inspect.sh` suggests one from the chat template; `conformance.sh` proves it. At the vendored vLLM commit `a96ee59` `qwen3_xml` and `qwen3_coder` are **one** parser class (`Qwen3EngineToolParser`) — the old "which one" question is moot there, **VERIFY** on the NGC image's vLLM |
| Model id | `VLLM_SKIP_MODEL_NAME_VALIDATION=1` | vLLM 404s an unknown request `model`; the stack (opencode.json, clients) assumes llama-server's "ignore it". Verified in `vllm/envs.py` and `serve/engine/serving.py` |
| API key | `VLLM_API_KEY` env, value read from a 0600 file, forwarded as `-e VLLM_API_KEY` | vLLM reads the env var natively (`vllm/envs.py`; `middleware/register.py` prefers `--api-key`, which we never pass). The key never reaches any argv |
| Memory (*profile*) | `--gpu-memory-utilization` = `GPU_MEMORY_UTILIZATION` (default 0.80) | Playbook 0.8, blog 0.85, Qwen3.6-27B TP2 recipe 0.5 — **VERIFY ON HARDWARE** |
| MTP (*profile*) | `SPECULATIVE_CONFIG` JSON (optional) | Qwen3.8 / 3.6 recipes; batches, unlike llama.cpp MTP |
| Extras (*profile*) | `EXTRA_ARGS` JSON array (example: `--kv-cache-dtype fp8 --enable-prefix-caching`) | Recipe. Only allow-listed flags (`data/vllm.json` `extra_args_allow`: performance, scheduling, logging); others need `EXTRA_ARGS_ACK=<REVISION>`; secrets, pins, code-import hooks and launcher-owned flags never pass — in any spelling (`_`/`-`, case, prefixes) |
| Remote code (*profile*) | `--trust-remote-code` only with `TRUST_REMOTE_CODE=true` **and** `TRUST_REMOTE_CODE_ACK=<REVISION>`; the code is the fetched, locked copy's (or `--code-revision <sha>` from the Hub) | It runs Python from the model repo in the container; binding the acknowledgement to the SHA voids it when the revision moves |

Endpoints vLLM gives the rig: `/health` (200, empty; 503 only on
EngineDeadError), `/v1/models` (with `max_model_len`), `/metrics`
(`vllm:num_requests_running`, `vllm:num_requests_waiting`,
`vllm:kv_cache_usage_perc` — read by `/api/slot`). The HTTP port opens only
after the engine is built; the playbook polls `/health` for up to 900 s,
which is what `start.sh` does too.

## 6. TensorFold recipe and its limits

`scripts/backends/tensorfold/spark-node.sh --profile NAME --rank 0|1 --master <rank0 link IP>`
runs NVIDIA's PyTorch container, pip-installs TensorFold **pinned by commit
SHA** (`TENSORFOLD_REF`, a full 40-hex commit — v0.5.0 is
`9cd52ab4daba68ddd09be89be8f23ad43175e821`, the same commit
`data/tensorfold.json` is vendored from; tags and branches are refused
because they can move) and execs `tensorfold serve /models/NAME --tp N --rank R
--no-update-check --drafter none|/models/NAME.drafter [--master IP --master-port 29551]`
(no phoning GitHub for releases), with `--name --host --port` on rank 0.
**The checkpoint must be fetched first** (`model-fetch.sh`): TensorFold's own
download (`hub.py pull` → `snapshot_download(repo)`) takes the latest commit
with no revision argument, so the launcher only hands it the verified
directory, read-only, with `HF_HUB_OFFLINE=1`. A drafter is pinned the same
way (`DRAFTER_SOURCE`/`DRAFTER_REVISION`); without one it passes `--drafter
none`, never `auto` (which would pick up any unpinned draft model in the HF
cache). A derived image built once
and pinned by digest would avoid the pip install at every start — later. **Start rank 1 first**, then rank 0 (RUNBOOK.md, "two ranks").

Limits — each one is a reason TensorFold is the *second* backend, not the
first:

| Limit | Detail |
|---|---|
| **Alpha** | PyPI "Development Status :: 3 - Alpha"; five releases in ~36 h around v0.3.7. The launcher accepts only a commit SHA |
| **No GGUF** | CUDA serves MLX-affine 4-bit safetensors (Vontra/* conversions), NVFP4 and EXL3 — and Qwen3.8-27B on **two** ranks only as MLX-4bit (NVFP4/EXL3 are one-GPU) |
| **No API key on the Python 0.x engine** (this section's container path, and the live GLM recipe's v0.6.0) | Must sit on loopback behind beast-gate (§7). The native >= 1.0 engine (`TENSORFOLD_ENGINE=native`, spark.env's default) is keyed with `--api-key-file` (`TENSORFOLD_API_KEY_FILE`) |
| **Unauthenticated rendezvous on 29551** (native: 29583, `NCCL_COMM_ID`; both use port + 1 too) | The listener binds every interface (`*:29551`, seen live) and its address is not configurable — `scripts/backends/spark-guard.sh` drops it unless it arrives on the ConnectX fabric (§7) |
| **No `/metrics`, `/props`, `/slots`** | `/api/slot` reports healthy + model id + `INFERENCE_SLOTS`, capacity null |
| **No thinking budget on CUDA** | `thinking_budget` / `reasoning_effort` are MLX-only; the runner's `max_tokens` is the only bound |
| **Serial by default** | `--parallel auto` = one request at a time on CUDA; set an integer for shared rounds (not with Flash Next at `--tp 2`) |
| **Restart both ranks** after a mid-stream error on two ranks | docs/api.md "Context and errors" |
| No `response_format` | The opt-in router's classifier falls through (it already catches the error) |

TensorFold's own numbers (not ours): one Spark `--parallel 16` 161.7 tok/s
aggregate vs vLLM NVFP4 MTP=3 132.1; single-stream ~50–57 tok/s; historical
two-rank 71–82 tok/s (docs/recipes/qwen3.8-27b.md). **VERIFY ON HARDWARE.**

## 7. Security

- **Bind to a specific address.** Rank 0's HTTP binds `SPARK_SERVE_HOST` —
  the Spark's tailnet or private-LAN IP. Both launchers refuse `0.0.0.0`/`::`
  without `SPARK_ALLOW_WILDCARD_BIND=true`. vLLM's `--api-key` guards only
  `/v1` (and `/v2`, `/inference`, `/cohere`): **`/health` and `/metrics` stay
  open** (`middleware/authenticate.py`); native TensorFold's key guards `/v1`
  and leaves `/health` open; the Python 0.x engine has no key at all. When
  the command center runs on the head Spark itself (§8a, spark-hydra), bind
  `127.0.0.1` and let beast-gate be the only network door.
- **Keep the rendezvous on the fabric: `sudo scripts/backends/spark-guard.sh`
  on every Spark.** vLLM's `--master-port` (29501), TensorFold's 29551 and
  native TensorFold's 29583 (each + 1) have no authentication and bind every
  interface. **Measured 2026-11-15:** ufw is installed but disabled on DGX OS,
  and Tailscale's `ts-input` chain accepts tailnet traffic before ufw would
  anyway — the live 29551 answered from a tailnet laptop. spark-guard loads
  its own nftables table (input, priority `filter - 10`, ahead of ufw and
  Tailscale) that drops TCP to those ports, and to the fabric addresses
  (NCCL's ephemeral bootstrap listeners), unless it arrives on loopback or a
  ConnectX netdev; it never flushes the ruleset and persists through its own
  unit. Operation and verification: SPARK_HYDRA.md "Firewall: spark-guard".
  (The single `nft add rule inet filter …` this bullet used to suggest assumed
  a table that does not exist on DGX OS.)
- **Key the API, and present the key from the rig.** vLLM:
  `VLLM_API_KEY_FILE`; native TensorFold (>= 1.0): `TENSORFOLD_API_KEY_FILE`
  (`--api-key-file`). Either file is 0600 and checked by the launcher; put the
  **same value in the rig's `LLAMA_API_KEY`** — WebUI, the runner, the router,
  the gate, the dashboard, `ob_backend_models`, conformance, use-model, hydra
  and doctor all present it, to TensorFold as to vLLM (since v1.9.0). A keyed
  native engine with an empty `LLAMA_API_KEY` answers every consumer 401.
  `doctor.sh` warns when a non-loopback `INFERENCE_URL` is reached with no
  key. The Python 0.x container engine (and the GLM recipe's v0.6.0) has **no
  key at all**: keep it on loopback behind beast-gate, as spark-hydra does
  (`INFERENCE_URL=http://127.0.0.1:8000`); a key the rig sends it is ignored,
  and doctor cannot tell the two engines apart, so a green row does not mean
  it is keyed.
- **Remote clients go through beast-gate.** `EDGE_GATE=true`: the gate's
  upstream follows `INFERENCE_URL`, so per-device keys, the path allowlist and
  the inference audit keep working. The *raw* `:8443` publish
  (`setup-tailscale.sh` with the gate off) still points at the rig's own
  `:8080`, where nothing listens in M1 — use the gate.
- **Two identity layers stay separate** (AGENTS.md): the gate identifies
  devices; the vLLM key only proves "is the rig". Never hand the vLLM key to
  a client.

## 8. Coupling inventory — status after this PR

From the 2026-09-29 research pass. **done** = handled here; **n/a msg** =
prints "not applicable" instead of failing; **later** = not needed for M1.

| # | Coupling | Status |
|---|---|---|
| 1 | `ob_llama_ready` demanded `{"status":"ok"}` — vLLM (empty 200) and TensorFold (`{"ok":true}`) never "ready" | **done** — `ob_backend_ready`, llama semantics unchanged |
| 2 | `start.sh` launch / rollback / supervisor own a local child | **done** — `INFERENCE_MANAGED=false` launches, rolls back and kills nothing |
| 3 | `healthcheck.sh --restart` + watchdog would kill/relaunch a local llama-server | **done** — reports only; tested with a recording `pkill` |
| 4 | `MODEL_URL` + ~88 `:8080` literals | **done** for the conf-derived consumers (WebUI, router + gate upstream, health probes, dashboard, spawned agents). `opencode.json`: `use-model.sh` prints a provider entry for the user-level config (the tracked file is era-hashed and left alone). **later**: raw `:8443` in `setup-tailscale.sh`, `evals/run_eval.py` defaults |
| 5 | Request `model` id assumed ignored | **done** — `VLLM_SKIP_MODEL_NAME_VALIDATION=1` in the launcher; TensorFold ignores it; and `INFERENCE_MODEL` (`use-model.sh`) makes the runner send the served id anyway, `doctor.sh` checks it |
| 6 | `/api/slot` read `/props` `/slots` `llamacpp:` metrics | **done** — vLLM/TensorFold branch; llama answer byte-identical |
| 7 | beast-gate allowlist / `id_slot` / upstream | OK — upstream follows `INFERENCE_URL`; `id_slot` "ignored with a warning" by vLLM is **unverified** |
| 8 | Reasoning field: vLLM `reasoning` vs `reasoning_content` | **measured per model** by `conformance.sh` (which field, or inline `<think>`); Open WebUI rendering stays a live check (acceptance list) |
| 9 | Runner context-overflow regex was llama-only | **done** — vLLM (both wordings) and TensorFold (CUDA + MLX) |
| 10 | `REASONING_BUDGET` maps to llama's `--reasoning-budget` | **later** — runner already bounds `max_tokens`; vLLM has per-request `thinking_token_budget`; TensorFold CUDA has none |
| 11 | Router `response_format` | OK on vLLM, degrades cleanly on TensorFold |
| 12 | `doctor.sh` VRAM rows / llama probe | **done** — backend probe, key warnings, n/a rows |
| 13 | Weights, serve scripts, `WEIGHT_ENFORCE` (GGUF) | **n/a msg** in doctor. **done** for the Sparks: profiles pin `SOURCE@REVISION` (commit SHA only); `model-fetch.sh` verifies every file against the Hub's LFS sha256 / git blob id and writes `models/<name>.lock` |
| 14 | `hardware.sh` GB10 (`memory.total` N/A) | **done** — an `[N/A]` row is a unified-memory GPU: counted (it was `0x`), sized by `/proc/meminfo` MemTotal once (not per GPU), `OB_GPU_UNIFIED=1`, its own advice ("GB10 / DGX Spark profile", not "5090-class"); passes the 24 GB floor. Discrete cards byte-identical (tests/test_scripts.sh). **later**: the dashboard's `/api/status` GPU tile parses `int("[N/A]")` and shows "no GPU" on a Spark |
| 15 | `gpu-lease.sh` busy check silently fail-open on `[N/A]` | **done** — says "not applicable" |
| 16 | `stop.sh` llama sweep | **done** — leaves an unmanaged server alone |
| 17 | Eval provenance (`capture_server_config`, `/props` jobs clamp) | **later** — see §10 |
| 18 | `measure-vram.sh`, `profile-*-mtp.sh` | **n/a msg**. `evals/profile_mtp.py` **later** |
| 19 | `bootstrap.sh` / `update.sh --llama` | **done** for bootstrap — `INFERENCE_MANAGED=false` (any vLLM / TensorFold, a remote llama) skips cmake/g++/nvcc checks, the llama.cpp build, the `GPU_BACKEND` pin, the GGUF disk check and download, and the github/HF probes; the GPU is reported, never failed; `--minimal` (llama-server only) is refused. `update.sh --llama` unchanged (it needs a clone, which such a box does not have) |
| 20 | aarch64 (pydeps lock, zig tarball, air-gap bundle) | **pydeps: no change needed** — the lock already lists every file of each release; on spark-1 a `--require-hashes` download got all 43 (7 native `manylinux_*_aarch64` cp312/abi3 wheels) and a fresh resolve names the same 43 packages. Cross-built wheelhouse flags in `pydeps.sh` (§8a). **zig: see §8a.** **air-gap bundle: later** — `bundle.sh build` saves the BUILD host's wheels and image platform, so a bundle for a Spark must be built on an aarch64 box |
| 21 | `MEM_LIMIT_PCT` scope | N/A in T1 (containers on other boxes). **T2 (command center + rank 0 on one GB10) needs it:** 75 % of a MemTotal the model holds protects nothing, so the supervisor re-sizes the scope to MemAvailable − `MEM_RESERVE_GB` once the model is up (start.sh `fit_unified_mem_cap`) |
| 22 | `client.sh` reads `/props` `n_ctx` | **later** — falls back cleanly; could read `max_model_len` |

### 8a. T2 — the command center on a Spark

Measured on spark-1 (2026-11-13): aarch64, Ubuntu 24.04, python 3.12.3,
Docker 29.6, GB10 `compute_cap` 12.1, `nvidia-smi --query-gpu=memory.*`
= `[N/A]`, MemTotal 127598416 kB.

- **Config.** `INFERENCE_BACKEND=tensorfold`, `INFERENCE_URL=http://127.0.0.1:8000`
  with the server bound to loopback (`HOST=127.0.0.1` in the GLM recipe,
  `SPARK_SERVE_HOST=127.0.0.1` for `spark-node.sh`): the command center is on
  the same box, so the model needs no network address at all, and
  `EDGE_GATE=true` publishes the one keyed door (SPARK_HYDRA.md, deployed
  2026-11-13). Bind the tailnet IP instead only for a *keyed* engine that
  another box must reach directly. `INFERENCE_MANAGED` is forced false for TensorFold, so
  `./bootstrap.sh` builds no llama.cpp and downloads no GGUF (row 19).
- **Images.** All three compose images are multi-arch at the pinned digest
  (`docker manifest inspect` on spark-1): open-webui (amd64 + arm64),
  searxng (amd64, arm64, arm/v7), ntfy (amd64, arm64, arm v6/v7). The pins
  are index digests, so the same `docker-compose.yml` pulls arm64 there.
- **Python.** The committed lock installs as-is (row 20). For a closed
  Spark, build the wheelhouse elsewhere with every manylinux tag spelled out
  (`./scripts/pydeps.sh wheelhouse` prints the line); one
  `--platform manylinux_2_39_aarch64` alone misses cffi.
- **zig.** Nothing in the stack downloads a zig *compiler* (the rig's comes
  from mise; CI pins the x86_64 tarball). `lang-library.sh acquire zig`
  fetches the `x86_64-linux` tarball on any host, which is fine: it is read
  as a std-source corpus, never executed. For `language_reference` and the
  zig variants on a Spark, install the compiler by hand, pinned like CI's:
  `zig-aarch64-linux-0.16.0.tar.xz`, sha256
  `ea4b09bfb22ec6f6c6ceac57ab63efb6b46e17ab08d21f69f3a48b38e1534f17`
  (ziglang.org index, read 2026-11-13; the x86_64 entry there matches CI's
  pin `70e49664…`). No zig is installed on spark-1 today.

## 9. Runbook: the day the Sparks arrive

**A. Cable and network** (build.nvidia.com/spark/connect-two-sparks)

1. QSFP cable between the two CX-7 ports. Update both Sparks (DGX OS).
2. On each: `ibdev2netdev` — note the port that is **Up** (e.g.
   `rocep1s0f1 port 1 ==> enp1s0f1np1 (Up)`): HCA left, interface right.
3. Static IPs on that interface (playbook), e.g. `192.168.100.10` (Spark 1)
   and `.11` (Spark 2); `ping` across. Passwordless SSH Spark 1 → Spark 2.
4. Keep the rendezvous ports on the fabric: `sudo scripts/backends/spark-guard.sh`
   on each Spark (§7; `spark-root-setup.sh --guard` runs it). Put each Spark
   on the tailnet (or the rig's LAN) for the HTTP side.

**B. Prove the link is RDMA, not TCP**

5. `docker pull nvcr.io/nvidia/vllm:26.05-py3` on both; record the digest
   (`docker inspect --format '{{index .RepoDigests 0}}' …`) in `spark.env`.
6. Fill `scripts/backends/spark.env` on both (identical but `SPARK_NODE_IP`):
   interface, HCA, `SPARK_HEAD_IP`, `SPARK_SERVE_HOST` (Spark 1's tailnet IP),
   `MODELS_DIR`, key file (`(umask 077; openssl rand -hex 32 > ~/.config/openbeast/vllm-api-key)`).
   The model is NOT set here: pick or write a profile and fetch it on both
   Sparks (§14 steps 1–3).
7. First bring-up with tracing: `NCCL_DEBUG=TRACE` in the shell (forwarded by
   name). In `docker logs openbeast-vllm-rank0` look for
   **`NET/IB`** (e.g. `[send] via NET/IB/GDRDMA`). **`NET/Socket` means the
   TCP fallback** — fix the interface/HCA before measuring anything
   (docs.vllm.ai parallelism_scaling).

**C. Start the ranks**

8. `--print` first on each node and read the command.
9. vLLM: rank 1 (`spark-node.sh --profile NAME --rank 1`) on Spark 2, then
   rank 0 on Spark 1 (either order works for vLLM's rendezvous; keep one
   habit). TensorFold: **rank 1 first, always.**
10. On Spark 1: `curl -fsS http://<SPARK_SERVE_HOST>:8000/health` → 200
    (vLLM: empty body; TensorFold: `{"ok": true}`), and
    `curl -fsS -H "Authorization: Bearer $(cat <keyfile>)" http://…:8000/v1/models`.

**D. Point the rig at it**

11. On the rig: `./stop.sh`, then set §4's keys in `openbeast.conf`
    (`INFERENCE_BACKEND`, `INFERENCE_URL`, `INFERENCE_SLOTS`, `LLAMA_API_KEY`;
    `EDGE_GATE=true` if clients will use it).
12. `./start.sh -d` — expect "Waiting for vLLM at … (not managed here)", no
    llama-server, then "Stack is up" with the Spark URL as the model server.
    "Stack is up — but inference is NOT ready" means the rig is fine and the
    Sparks are not answering yet: go back to C.
13. `scripts/backends/conformance.sh` then `scripts/backends/use-model.sh
    --profile NAME` (§14 steps 5–6).
    `./scripts/doctor.sh` — expect the vLLM row ready and serving the model,
    `INFERENCE_MODEL` matching it, weight rows "not applicable", no keyless
    warning.
14. `./scripts/healthcheck.sh` — expect `OK vLLM (vllm @ …)`.

**E. Acceptance checklist** (all must pass before calling M1 done)

- [ ] `./start.sh -d` green; `./start.sh --status` shows no llama pid.
- [ ] Open WebUI lists the model; a chat **streams**, and thinking renders
      (vLLM sends `reasoning`, not `reasoning_content` — watch this one).
- [ ] A WebUI tool call through `:3001` round-trips (web_search, then bash).
- [ ] `./agent.sh "…create a file, edit it, run it…"` completes (proves the
      tool-call parser; switch `qwen3_xml` ↔ `qwen3_coder` if not).
- [ ] `opencode` with an arbitrary model id works (model-name validation off).
- [ ] `curl localhost:3002/api/slot` → `healthy: true`, `backend: "vllm"`,
      `model.ctx` = `MAX_MODEL_LEN`, `slots.busy` moves under load.
- [ ] Pull the cable / stop rank 0: `healthcheck.sh --restart` reports DOWN
      and restarts **nothing**; stack.log logs one "NOT ready" line; restoring
      rank 0 logs "ready again".
- [ ] `./stop.sh` on the rig leaves both Spark containers running.
- [ ] With `EDGE_GATE=true`, an enrolled client completes a chat through
      `:8443`.

## 10. Eval policy

- **Any vLLM or TensorFold row is a new eval era**, never paired with a llama
  row — different engine, different weights (NVFP4/MLX-4bit, not our GGUF),
  different sampling and tokenizer paths. Compare within the era only.
- **Provenance gap.** `evals/run_eval.py capture_server_config` inspects a
  *local* llama-server (`pgrep`, `/proc/net/tcp`, `--version`). Against a
  remote backend it records nothing and the cache era falls back with a
  WARNING. Before any leaderboard row: stamp backend, image digest, model
  `repo@revision`, TensorFold tag and the serve flags into the era (M2).
- `--jobs` must be explicit (the `/props` `total_slots` clamp is llama-only).
- `runner.py`'s overflow patterns changed in this PR, which rotates the era
  hash for *every* backend (runner.py is one of the six era files at the time). Llama rows
  from before and after this merge are not paired across it.
- **Model onboarding rotates the era again** (`4360ba71a5cc88b5` → the hash
  printed by `python3 -c "import sys; sys.path.insert(0,'evals'); import
  cache; print(cache.context_hash())"` after merge). Two hashed files change:
  `agents/runner.py` reads its default model id from
  `OPENBEAST_INFERENCE_MODEL` (exported only for vllm/tensorfold, so a llama
  run sends the same id as before) and coerces tool arguments by schema
  before calling a tool; `agents/tools.py` gains `coerce_args`. Accepted
  deliberately (no campaign running). Behaviour on llama is unchanged unless
  a model sends a string where the schema says integer/number/boolean — that
  call used to fail with a TypeError and now runs; pair nothing across this
  merge.
- **Tool-argument coercion.** Servers that do no schema coercion
  (TensorFold's CUDA XML parser, vLLM parsers that keep XML parameter values
  as text) send `{"timeout": "30"}`, and the runner's direct
  `bash(timeout="30")` failed with *"unsupported operand type(s) for +:
  'float' and 'str'"*. `tools.coerce_args` now converts string values to the
  integer/number/boolean TOOL_SCHEMAS declares (never a string-typed field;
  an unconvertible value is left for the tool to report). The MCP server and
  the `:3001` tool server already coerced through their pydantic argument
  models (pinned by `tests/test_tool_coercion.py`).

## 11. Open decisions for Max

1. **Which model.** *Decided 2026-09-30: GLM-5.3-Flash, uncensored — see
   §15 for the variant and the engine.* The original question: vLLM and TensorFold cannot serve the benchmarked
   uncensored GGUF (JonathanColetti Qwen3.8-27B-Uncensored, capability 98.4).
   Options: stock `nvidia/Qwen3.8-27B-NVFP4` (the launcher default — censored,
   unbenchmarked here) or an unvetted uncensored build
   (`orcarouter/Qwen3.8-27B-Uncensored-{NVFP4,FP8,MLX}` — a *different*
   abliteration, needs a full eval pass and a supply-chain pin). TensorFold's
   family check accepting the orcarouter MLX layout is unverified. With
   profiles the choice is a data file, not a code change: `model-inspect.sh`
   answers the family/quantization question for any candidate before a
   byte of weights moves.
2. **Is 2-box TP worth it for a 27B?** A 27B fits one Spark. TP 2 buys
   aggregate throughput and context, and pays a CX-7 hop per token. The pair
   earns its keep on models **larger than one Spark's 128 GB**: Qwen3.8 Flash
   Next (177B MoE — shelved on the 5090 as too slow at 38 tok/s with CPU
   offload) or GLM-5.3-Flash (TensorFold *requires* two ranks for it).
   Recommendation to decide against: bring up the 27B first because it is the
   known quantity for acceptance, then measure Flash Next on two ranks.
3. **Where the command center lives.** T1 (rig stays x86, this PR) vs T2
   (stack on Spark 1: frees the rig, but needs aarch64 work in §8 rows 14/20
   and puts the tool plane on the inference box).

## 12. Verify-on-hardware list

- Interface/HCA names from `ibdev2netdev`; NCCL shows `NET/IB`.
- `--gpu-memory-utilization` that leaves the OS healthy (0.8?).
- `qwen3_xml` vs `qwen3_coder` for our tool round-trip (one class at vLLM
  `a96ee59`; the NGC 26.05 image predates or postdates that — `conformance.sh`
  on the real server decides).
- Non-privileged `docker run` (`--device /dev/infiniband --cap-add IPC_LOCK
  --ulimit memlock=-1`) is enough for RDMA; the vLLM recipe uses
  `--privileged`. If NCCL falls back to sockets, try that before anything else.
- `--entrypoint vllm … serve` works on the NGC image (it does on
  `vllm/vllm-openai`, whose entrypoint is `vllm serve`).
- vLLM ignores the stack's extra request fields (`id_slot` from beast-gate).
- Open WebUI renders vLLM's `reasoning` field.
- TensorFold: the rendezvous listener's bind address (`ss -ltnp | grep 29551`)
  and whether the orcarouter MLX checkpoint passes its family check.
- vLLM `/metrics` label set and `kv_cache_usage_perc` scale on this build.
- Model onboarding, none of it run against a real Spark or a real engine yet:
  vLLM serving a read-only `/models/<name>` directory with `--served-model-name`;
  the `--revision/--tokenizer-revision` path for an unfetched profile;
  TensorFold serving a read-only mounted directory with `HF_HUB_OFFLINE=1`
  (does it write anything next to the checkpoint?) and `--drafter none`;
  `model-fetch.sh` throughput and resume against the real Hub/CDN (Xet-backed
  repos included — tested only against a stub that serves plain bytes);
  `model-inspect.sh`'s memory fit (5 GB/rank runtime overhead and 3 % TP slack
  are assumptions) against measured usage; `conformance.sh` against a real
  vLLM and TensorFold (the stubs emulate their documented shapes).

## 13. Sources

- NVIDIA DGX Spark vLLM playbook: https://github.com/NVIDIA/dgx-spark-playbooks/blob/main/nvidia/vllm/README.md
- Connect two Sparks: https://build.nvidia.com/spark/connect-two-sparks
- vLLM on DGX Spark (blog): https://vllm.ai/blog/2026-06-01-vllm-dgx-spark
- vLLM recipe, Qwen3.6-27B on DGX Spark: https://recipes.vllm.ai/Qwen/Qwen3.6-27B
- vLLM recipe, Qwen3.8-27B: https://recipes.vllm.ai/Qwen/Qwen3.8-27B
- vLLM parallelism & multi-node: https://docs.vllm.ai/en/latest/serving/parallelism_scaling.html
- vLLM tool calling: https://docs.vllm.ai/en/latest/features/tool_calling.html
- vLLM reasoning outputs: https://docs.vllm.ai/en/latest/features/reasoning_outputs.html
- vLLM GGUF: https://docs.vllm.ai/en/latest/features/quantization/gguf.html
- vLLM metrics: https://docs.vllm.ai/en/latest/design/metrics.html
- vLLM source read 2026-09-29 (main `df4dbe46`): `vllm/envs.py` (`VLLM_API_KEY`,
  `VLLM_SKIP_MODEL_NAME_VALIDATION`), `vllm/entrypoints/serve/middleware/register.py`
  and `authenticate.py`, `vllm/renderers/params.py` (context-length error),
  `vllm/v1/metrics/loggers.py` (gauge names), `vllm/engine/arg_utils.py`
  (`--nnodes/--node-rank/--master-addr/--master-port`)
- Vendored engine lists (`scripts/backends/data/`, regenerated by
  `pylib/vendor_lists.py`, which parses source with `ast` and imports nothing):
  vLLM `a96ee5935d769ab72ca5c4dea5ee9b9964c9a45e` (main, 2026-09-29) —
  `vllm/tool_parsers/__init__.py` `_TOOL_PARSERS_TO_REGISTER`,
  `vllm/reasoning/__init__.py` `_REASONING_PARSERS_TO_REGISTER`,
  `vllm/model_executor/models/registry.py` (generation / pooling /
  speculative / previously-supported architecture dicts),
  `vllm/model_executor/layers/quantization/__init__.py` `QuantizationMethods`;
  TensorFold `9cd52ab4daba68ddd09be89be8f23ad43175e821` (v0.5.0, 2026-09-29;
  was v0.3.7 `6b2e4c4`) — `src/tensorfold/families/*/__init__.py`
  (`MODEL_TYPES`, `QUANT_METHODS`, `CUDA_QUANTIZATION`, `EXL3_VARIANT`,
  `MODELS`, `cuda_engine`/`load`), with rank limits hand-read from the cited
  `raise` lines.
- TensorFold: https://github.com/ashhart/TensorFold (v0.3.7 read at HEAD
  6b2e4c4): `RUNBOOK.md`, `docs/recipes/qwen3.8-27b.md`, `docs/api.md`,
  `src/tensorfold/cli.py`, `src/tensorfold/cuda/server.py`, `src/tensorfold/cuda/comm.py`

## 14. Onboarding a model you've never seen

The launchers know no model. Everything model-specific is **read** from the
checkpoint's own files, **declared** in a profile
(`scripts/backends/models/<name>.env`), or **measured** against the live
server. Seven steps, in order; each one's report tells you whether to go on.

**1. Inspect** (anywhere with python3; the Hub read-only, or a local dir offline)

```bash
scripts/backends/model-inspect.sh <owner/repo>@<40-hex sha>      # or a local directory
```

It reads config.json, generation_config.json, the chat template
(tokenizer_config.json / chat_template.jinja), hf_quant_config.json, the
safetensors index and every safetensors *header* (one Range request each —
never the weights). Given `owner/repo` without `@sha` it resolves `main` to a
commit and warns: pin that SHA. How to read it:

| Line | Meaning / what to do |
|---|---|
| `Arch` | `architectures` + `model_type` (and the text model's). Decides engine support |
| `Weights` | the quantization scheme as the checkpoint declares it (FP8, ModelOpt NVFP4/FP8, compressed-tensors, AWQ/GPTQ, MXFP4, MLX affine, EXL3, bitsandbytes) and the exact safetensors bytes — the weight memory |
| `Params` | stored elements per dtype from the headers, and a *logical* estimate that unpacks packed dtypes (U8 ×2 for FP4, U32 ×8 for 4-bit) — an estimate, labelled |
| `Context` | `max_position_embeddings`, rope scaling, and a note when rope extension is declared |
| `MoE` | experts / active per token: total params decide memory, active params decide speed |
| `KV cache` | bytes per token from layer/head counts — hybrid (linear-attention / SSM) models count only full-attention layers; MLA counts the latent |
| `Fit` | 1 to 8 Sparks (TP = N), the smallest N that fits reported: weights/N × (1 + 3 % × (N-1) slack) + 5 GB runtime per rank, and whether vLLM can split the heads N ways against `GPU_MEMORY_UTILIZATION` × 128 GB; what is left is KV room, shown in tokens. **fits / tight / does not fit**, with every assumption printed |
| `Template` | does it render `tools`; which tool-call markers (`<tool_call>`, `<function=`, `<|python_tag|>`, `[TOOL_CALLS]`, …) and reasoning markers (`<think>`, …) appear |
| `Suggest` | `--tool-call-parser` / `--reasoning-parser` names **from vLLM's registry at the vendored commit**, each with a confidence and its evidence. A template that never renders `tools` gets "no parser": OpenBeast's tools will not work with that model |
| `vllm` / `tensorfold` | SUPPORTED / UNSUPPORTED / UNKNOWN at the vendored engine commits (`data/*.json`). "unknown to vLLM @a96ee59…" = needs a newer image, the Transformers backend, or trust_remote_code. TensorFold: family by `model_type`, a CUDA engine, a readable quant format, the ranks allowed for that format, tested vs untested checkpoint |

`--json` for machines. Refresh the vendored lists when the images move:
`python3 scripts/backends/pylib/vendor_lists.py vllm --commit <sha>` (and
`tensorfold --commit <sha> [--src <checkout>]`); the commit is recorded in the
file and printed on every verdict. After an edit to the `EXTRA_ARGS` policy
constants alone, `vendor_lists.py <engine> --policy-only` rewrites just
`extra_args_allow` / `extra_args_never` (and TensorFold's `native` block) of
the committed file, offline; `tests/test_vendor_lists.py` fails while the
committed lists and the constants disagree.

**2. Write the profile**

```bash
scripts/backends/model-inspect.sh <owner/repo>@<sha> --write-profile <name> [--backend vllm|tensorfold]
python3 scripts/backends/pylib/obprofile.py check <name>
```

The draft carries the suggestions with every uncertain line marked
`# VERIFY` (parsers with their confidence, TP from the fit verdict,
`MAX_MODEL_LEN` from the KV estimate, the served name). Every key is
documented in `models/TEMPLATE.env`. The parser is strict on purpose: an
unknown or repeated key, a branch or tag `REVISION`, `TRUST_REMOTE_CODE=true`
without `TRUST_REMOTE_CODE_ACK=<REVISION>`, a vLLM key in a TensorFold
profile, a `SPECULATIVE_CONFIG` draft `model` without a commit-SHA `revision`,
or an `EXTRA_ARGS` flag off the engine's allow list without
`EXTRA_ARGS_ACK=<REVISION>` is an error; flags that carry a secret, re-pin
the model or tokenizer, import code or override the launcher are refused
even with the ACK, however they are spelled (vLLM treats `_` as `-` and
accepts prefixes; so does the check). A TensorFold profile is checked
against native TensorFold's lists (`data/tensorfold.json` `native`) unless
`TENSORFOLD_ENGINE=container` is in the environment (spark-node.sh passes
spark.env's value): native never passes `--api-key-file`, `--kv-cache`
(`TENSORFOLD_KV_CACHE`), `--memory-reserve-gib`
(`TENSORFOLD_MEMORY_RESERVE_GIB`) or the 0.x `--kv-dtype`. vLLM's
`--load-format` and `--default-chat-template-kwargs` change what is loaded or
how the model behaves, so they need the ACK. Values are data — never sourced or
eval'd, and the draft `--write-profile` writes is re-parsed so checkpoint
text can only land in comments.

**3. Fetch and verify** (on each Spark that runs a rank)

```bash
scripts/backends/model-fetch.sh --profile <name>           # → MODELS_DIR/<name>, verified, locked
scripts/backends/model-fetch.sh --profile <name> --verify  # later: re-hash against the lock
```

Only `resolve/<REVISION>/…` is requested. Each file must match the Hub's LFS
sha256 (weights) or git blob id (small files) for that commit before it
counts. Downloads land in `MODELS_DIR/.<name>.partial` (resumable, same
filesystem), and one rename publishes the directory only when every file has
passed. The lock `models/<name>.lock` (file → size → sha256, plus source and
revision) is written on the first fetch and is the pin from then on: a later
fetch of that revision (the second Spark, a wiped directory, a mirror) must
reproduce its file set, sizes and sha256s exactly or it is refused, and the
lock is never rewritten — commit it with the profile. Re-runs verify instead
of downloading, an interrupted publish is completed by the next run, and a
changed `REVISION` never overwrites the old directory. Pickled weights, GGUF,
ONNX and `original/` are skipped unless `FETCH_INCLUDE` names them; a
disk-space preflight refuses before downloading. `HF_TOKEN_FILE` (0600) for
gated repos: the token is never on argv and never follows a redirect to
another host.

**4. Launch the ranks with `--profile`**

```bash
scripts/backends/vllm/spark-node.sh --profile <name> --rank 1 --print   # read it, then without --print
scripts/backends/vllm/spark-node.sh --profile <name> --rank 0
# TensorFold: rank 1 FIRST, both with --master <rank0 link IP>
```

The launcher mounts the fetched directory read-only and refuses one whose
sizes no longer match its lock. vLLM may serve an unfetched Hub profile at
its pinned revision (with an "UNVERIFIED" warning); TensorFold refuses,
because it cannot pin a revision itself.

**5. Conformance** (on the rig, or anywhere that reaches rank 0)

```bash
scripts/backends/conformance.sh --model <SERVED_MODEL_NAME> [--heavy] [--concurrency 4]
```

Black-box, through the OpenAI API, with OpenBeast's real `bash` and
`read_file` schemas. Reading the table:

- `*` rows are required (models, chat, stream, tools, tool_result) and
  decide the exit code.
- `unknown_id` says whether consumers must send the exact id.
- `reasoning` says which field Open WebUI and the runner will see:
  `reasoning_content`, vLLM's `reasoning`, or inline `<think>` (= set
  `REASONING_PARSER`).
- `tools` FAIL "as TEXT" = a wrong or missing `TOOL_CALL_PARSER`. A PASS
  "with a caveat" on string-valued arguments shows the server's raw
  behaviour; OpenBeast coerces those values itself (§10).
- `--heavy` sends a prompt past `max_model_len` and checks the error text
  against `agents/runner.py`'s own overflow detector.

Reports go to `.run/conformance/*.json|.txt` (`latest.json` feeds step 6).
Fix the profile, relaunch, and re-run until VERDICT: PASS.

**6. use-model** (on the rig)

```bash
scripts/backends/use-model.sh --profile <name>
```

It refuses without a passing conformance report for exactly that id at this
rig's `INFERENCE_URL` (`--force` overrides). It records
`INFERENCE_MODEL="<id>"` in openbeast.conf; conf.sh exports it for
vllm/tensorfold and `agents/runner.py` sends it. It prints the opencode
provider entry for `~/.config/opencode/opencode.json` (the repo's
`opencode.json` is tracked and shared by every rig, so it is not edited). Open WebUI
needs nothing: it lists `/v1/models`, which conformance proved.

**7. Doctor**

```bash
./scripts/doctor.sh
```

Expect the backend row ready and serving `<id>`, and
`INFERENCE_MODEL='<id>'` passing. "INFERENCE_MODEL is not set" or "is not
what … lists" means step 6 was skipped, or the Sparks now serve another
profile.

## 15. GLM-5.3-Flash on the Sparks

**Decision (Max, 2026-09-30):** the Sparks serve "GLM-5.3-Flash by
orcarouter, or an EXL3 variant", and *all of our models are uncensored* —
nothing stock is served or routed to. *(Superseded 2026-11-19: the pair's
default became DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), a **stock** pack (`ABLIT=0`),
chosen by Max after the v5 board (T2 65/71). The uncensored-only rule no
longer describes what the Sparks serve. Since 2026-12-20 the default is
DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw), an **abliterated** pack,
with 1017 the rollback ([SPARK_HYDRA.md](SPARK_HYDRA.md)), as the policy below
prefers. **Decided 2026-11-19 (Max, PR #245):
the fleet policy is now uncensored-preferred.** Stock models are allowed, and
an uncensored one is preferred when both could serve. beast-hydra's
`family_policy` defaults to it, and `"uncensored-only"` stays available as an
opt-in. See [BEAST_HYDRA.md "Family policy"](BEAST_HYDRA.md#family-policy).)* Profile:
[`scripts/backends/models/glm53-flash-unc-exl3-tensorfold.env`](../scripts/backends/models/glm53-flash-unc-exl3-tensorfold.env).
Nothing below has run on a GB10. Research notes behind it: the 2026-09-30
review side-check (model-inspect runs against the local dir and pinned Hub
repos, HF API metadata only — no weights downloaded).

### The model

| Fact | Value |
|---|---|
| Architecture | `Glm5NextForConditionalGeneration`, `model_type` `glm5_next` (text `glm5_next_text`), vision tower |
| Size | **320B total / 18B active** — 45 layers: 34 KDA linear-attention + 11 DeepSeek-style sparse MLA (kv_lora_rank 512, indexer top-k 2048), mHC hyper-connections, 3 dense MLP layers then MoE (288 routed experts, 8 active, 1 shared), one MTP layer |
| Context | 1,048,576 native |
| Sampling | temperature 1.0, top_p 0.95; `reasoning_effort` low / high / max (default max) |
| Tool / reasoning format | `<tool_call>name<arg_key>…</arg_key><arg_value>…</arg_value></tool_call>`, `<think>`; vLLM parsers `glm47` / `glm47` (official recipe, and `model-inspect` suggests the same) |

### The candidates, and what fits two Sparks

| Variant | Repo @ commit | Size | Uncensored | Fits 2×128 GB? | Engine |
|---|---|---|---|---|---|
| **EXL3 TR3 4-bit, uncensored** | `neko-legends/GLM-5.3-Flash-Uncensored-EXL3` @ `07135ec082f8f11f7a71e4244a4e5167a0f96277` (gated: auto) | 175.7 GB | yes (orcarouter FP8 → ShapleyMCG TR3) | **yes, ~95.5 GB/rank** | **TensorFold, TP 2** ← the profile |
| same, rank-sliced | `cbert33/GLM-5.3-Flash-Uncensored-EXL3-DGX-Sliced` @ `2674c6de…` | 176.0 GB | yes | yes | only its own vLLM 0.29 fork (`cbertucci33/vllm-v29-glm53flash-exl3-dgx`); TensorFold cannot read `experts.N.proj.rank0.trellis` |
| EXL3 TR3 4-bit, stock | `Mia-AiLab/GLM-5.3-Flash-EXL3-TR3-4bpw` @ `9eaebb7c…` (staged in `weights/GLM-5.3-Flash-EXL3-TR3-4bpw`) | 175.6 GB | **no** | yes | TensorFold (its tested checkpoint) — **out under the uncensored rule**; a plumbing smoke at most |
| orcarouter NVFP4 | `orcarouter/GLM-5.3-Flash-Uncensored-NVFP4` @ `ec0adf4f…` | 205.1 GB | yes | only at ≥ 0.9 utilization (above ~0.85 starves the OS) | stock vLLM **≥ v0.30.0** — compressed-tensors NVFP4 MoE on sm_121 unproven |
| orcarouter FP8 | `…-Uncensored-FP8` @ `3cec42d6…` | 328.3 GB | yes | **no** | — |
| stock-exllamav3 EXL3 (`mul1`, all layers) | `MikeRoz/…-Uncensored-{2.51,3.05,4.05}bpw-h6-exl3`, `turboderp/GLM-5.3-Flash-exl3` | 126–165 GB | MikeRoz yes | size yes | exllamav3/TabbyAPI only, and its TP launches every rank on one host (`model/model_tp.py`, master 127.0.0.1) → one Spark → only the ~2.0–2.3 bpw quants (85–98 GB) |

Memory arithmetic is `model-inspect.sh`'s `fit()` at `GPU_MEMORY_UTILIZATION`
0.8 (102.4 GB per Spark). Its KV estimate is **blank** for this model (it
counts only `full_attention` layers; GLM's are `linear_attention` /
`deepseek_sparse_attention`), so it prints "fits (KV size unknown)". The KV is
small: 11 sparse-MLA layers × (512 latent + 128 indexer) per token.

### Why TensorFold, and why not vLLM or NGC

- **TensorFold reads exactly one EXL3 layout for this family.**
  `EXL3_VARIANT = {"bits": 4, "codebook": "mcg", "scope":
  "glm53_routed_experts_only"}` (`families/glm5_next/__init__.py:21` at
  v0.5.0), checked against `quantization_config` at start
  (`:35-42`, `ValueError` otherwise), with the experts looked up as
  `…experts.N.{gate,up,down}_proj.{trellis,suh,svh}` (`cuda/weights.py:325-350`).
  It needs `--tp 2`, one GPU per machine (`:179-181`). Its recipe labels
  EXL3 **experimental**: speed, capacity and long context "TBD"; its MLX
  4-bit path on two Sparks is measured at 31–54 tok/s decode. The server
  converts GLM's `arg_key`/`arg_value` calls to OpenAI `tool_calls` itself,
  so a tensorfold profile takes no parser keys.
- **The uncensored TR3 is the same layout as the tested stock one.** neko's
  repo is gated and its `config.json` could not be read here, but the Hub
  reports identical per-dtype element counts for neko and Mia (I16
  77,913,391,104; BF16 9,669,171,456; F16 228,261,888; F32 295,518; I32
  37,152), cbert33's lossless re-slice of neko records 150,226 source
  tensors (Mia's index count), and cbert33's config — "storage layout only"
  — carries `bits 4 / codebook mcg / scope glm53_routed_experts_only`.
  **VERIFY** neko's own `config.json` after requesting access.
- **vLLM cannot load EXL3 at all** — no EXL3 quantization method upstream or
  at the vendored commit. EXL3-on-vLLM exists only in forks: Mia's
  `ghcr.io/miaai-lab/glm-5.3-flash-2x-dgx-sparks:exl3-instanttensor` (AGPL;
  TR3 on two Sparks, 850K context, ~36–92 tok/s), cbert33's runner, and
  r0b0tlab's 0.30.0rc1 build with an EXL3 plugin. None is pinned or reviewed
  here.
- **Upstream vLLM gained GLM-5.3-Flash in v0.30.0** (PR #53906, merged
  2026-09-03; absent in v0.28.0/v0.29.0). The only vLLM route to an
  uncensored build is orcarouter's NVFP4 at ≥ 0.9 utilization — too tight.
- **NGC is too old.** `spark.env.example` pins `nvcr.io/nvidia/vllm:26.05-py3`;
  26.08 ships vLLM 0.27.1. No NGC image through 26.08 knows `Glm5Next`. A
  vLLM profile for this model would need `vllm/vllm-openai:v0.30.0-aarch64`
  (cu129) or newer, digest-pinned.

### Day one

1. **Pin TensorFold.** `TENSORFOLD_REF=9cd52ab4daba68ddd09be89be8f23ad43175e821`
   (v0.5.0; `spark.env.example` already says so, and a test holds it equal to
   the vendored `data/tensorfold.json`). v0.4.0+ changed one default for the
   Qwen profile too: `--reasoning-effort` now follows the chat template
   (Qwen3.8: xhigh) instead of `medium`.
2. **Gate access.** Request access to `neko-legends/GLM-5.3-Flash-Uncensored-EXL3`
   on the Hub (auto-approved), put the token in a 0600 file, then
   `HF_TOKEN_FILE=<file> scripts/backends/model-inspect.sh
   neko-legends/GLM-5.3-Flash-Uncensored-EXL3@07135ec082f8f11f7a71e4244a4e5167a0f96277`
   → expect `tensorfold SUPPORTED … ranks: 2`. Anything else: stop.
   Read the ShapleyMCG License 1.0 (attribution required; not MIT).
3. **Fetch on both Sparks** (≈176 GB each):
   `scripts/backends/model-fetch.sh --profile glm53-flash-unc-exl3-tensorfold`.
4. **Launch rank 1 first, then rank 0:**
   `scripts/backends/tensorfold/spark-node.sh --profile glm53-flash-unc-exl3-tensorfold --rank 1 --master <rank0 link IP>`,
   then `--rank 0`. First start compiles kernels for sm_121.
5. **Prove it:** `conformance.sh` (tool round-trip through TensorFold's own
   GLM tool-call conversion, reasoning split), then `use-model.sh --profile
   glm53-flash-unc-exl3-tensorfold` on the rig and `doctor.sh`.
6. **Measure and write down:** decode tok/s single-stream, the context
   TensorFold admits at start (then set `MAX_MODEL_LEN`), and whether the
   checkpoint kept its MTP layer (the profile runs `--drafter none`;
   TensorFold's own GLM drafter `incoai/GLM-5.3-Flash-DFlash2` was CC
   BY-NC-ND then; Apache-2.0 since revision `6cc6c481`, 2026-11-10).

**Fallback if the TensorFold EXL3 path fails on hardware:** the one-Spark
exllamav3/TabbyAPI route needs a launcher and a `BACKEND` value OpenBeast
does not have yet (the profile grammar takes `vllm | tensorfold`); Hydra
already accepts an `engine = "openai"` node for it. The quant must be built
from the uncensored base (`base_model: orcarouter/GLM-5.3-Flash-Uncensored-FP8`
on the Hub card): the candidate at the right size is
`vcruz305/GLM-5.3-Flash-Uncensored-EXL3-K2` (97.7 GB, MIT, not gated, sha
`d425c9c4969b9931e0f3b0d573aedc393c44ec6b` on 2026-09-30). The other
~2.25 bpw EXL3 quants on the Hub (r0b0tlab, 0xSero) are built from the STOCK
model and are out under the uncensored rule.

**Hydra wiring until the hardware run:** the profile leaves `MAX_MODEL_LEN`
empty, which Hydra's `profile =` form reads as ctx 0 (and an explicit `ctx`
next to `profile` is a conflict). Keep the node's explicit
`upstream = "glm-5.3-flash-uncensored"` plus `ctx` until step 6 has measured
the admitted context and `MAX_MODEL_LEN` is set; only then switch the node to
`profile = "glm53-flash-unc-exl3-tensorfold"`.
