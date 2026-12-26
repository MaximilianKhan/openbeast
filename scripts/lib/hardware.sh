#!/bin/bash
# OpenBeast — GPU detection + hardware profile recommendation.
#
# Source this, then call ob_detect_gpu (sets the OB_GPU_* vars) and
# ob_profile_advice (prints a recommendation block for the detected card).
#
#   OB_GPU_VENDOR    nvidia | amd | intel | none
#   OB_GPU_NAME      marketing name of GPU 0 (best effort)
#   OB_GPU_COUNT     number of GPUs seen
#   OB_VRAM_MB       VRAM of the largest single GPU, in MiB (0 if unknown)
#   OB_VRAM_TOTAL_MB sum across GPUs, in MiB
#   OB_GPU_UNIFIED   1 when the GPU has no memory of its own (GB10 / DGX
#                    Spark): the OB_VRAM_* values are then host RAM
#
# Build backend selection (Phase 1, docs/HARDWARE_PROFILES.md): after
# ob_detect_gpu, call ob_resolve_backend to map GPU_BACKEND (lib/conf.sh)
# plus the detected vendor to a concrete llama.cpp build flavor:
#
#   OB_BACKEND       cuda | hip | sycl | cpu
#
# ob_backend_preflight checks the backend's toolchain is installed, and
# ob_cmake_flags echoes the cmake flags for it — bootstrap.sh and
# scripts/update.sh both build through these so they can never drift.
#
# Every shipped serve script is measured and tuned on ONE RTX 5090 (32 GB) —
# that stays the reference profile and the default assumption. Everything
# below 30 GB gets *advisory* recommendations (clearly labeled unmeasured).
# Two things in this file do change behaviour: ob_vram_floor_check makes
# bootstrap.sh refuse a card under OB_VRAM_FLOOR_MB (22000 MiB) unless
# OPENBEAST_FORCE_VRAM=1, and ob_scale_context lowers serve.sh's -c on cards
# smaller than the reference. See docs/HARDWARE_PROFILES.md.
#
# Overrides:
#   OPENBEAST_ASSUME_5090=1   skip the advice block entirely (CI, headless)

# Host RAM in MiB from MemTotal (0 when unreadable). OB_MEMINFO exists so
# the tests can hand it a GB10's meminfo without being on one.
ob_meminfo_total_mb() {
  local kb
  kb=$(awk '$1 == "MemTotal:" {print $2; exit}' "${OB_MEMINFO:-/proc/meminfo}" 2>/dev/null || true)
  [[ "$kb" =~ ^[0-9]+$ ]] && echo $((kb / 1024)) || echo 0
}

# MemAvailable in MiB (0 when unreadable). On unified memory (GB10) the
# model's GPU allocations come out of MemTotal, so this — not MemTotal — is
# what is left for everything else on the box.
ob_meminfo_available_mb() {
  local kb
  kb=$(awk '$1 == "MemAvailable:" {print $2; exit}' "${OB_MEMINFO:-/proc/meminfo}" 2>/dev/null || true)
  [[ "$kb" =~ ^[0-9]+$ ]] && echo $((kb / 1024)) || echo 0
}

# The stack's memory budget on a UNIFIED-memory box whose model runs beside
# it (a GB10 head node: TensorFold rank 0 + the command center). Measured
# AFTER the model is resident, so the numbers are what is really left.
#
#   ob_unified_mem_budget <stack_now_mb> <reserve_mb> <ceiling_mb>
#   -> "<stack_cap_mb> <chat_job_pct> <available_mb> <short>"
#
# The reserve stays free for the model (its prompt peaks, the desktop,
# Open WebUI's container — which runs outside the stack's cgroup). Of what
# is left, the chat jobs' slice (its own cgroup, outside the stack's) gets
# about half as a whole percent of RAM — at least 1 — and the stack gets the
# rest on top of what it already holds — never less than it holds (the
# jobs' slice shrinks to what is spare instead). The stack never goes below
# OB_STACK_FLOOR_MB (default 2048): under that it cannot even start.
# <short>=1 says there is no headroom: the floor eats into the reserve, or
# less than the jobs' 1% is spare beside the model. Never above <ceiling_mb> (the
# MEM_LIMIT_PCT cap). Returns 1, printing nothing, when meminfo is unreadable.
ob_unified_mem_budget() {
  local now="${1:-0}" reserve="${2:-3072}" ceiling="${3:-0}"
  local floor="${OB_STACK_FLOOR_MB:-2048}" avail total spare pct jobs cap short=0
  avail="$(ob_meminfo_available_mb)"; total="$(ob_meminfo_total_mb)"
  [[ "$avail" -gt 0 && "$total" -gt 0 ]] || return 1
  [[ "$now" =~ ^[0-9]+$ ]] || now=0
  spare=$(( avail - reserve )); (( spare < 0 )) && spare=0
  pct=$(( spare * 50 / total )); (( pct < 1 )) && pct=1
  jobs=$(( total * pct / 100 ))
  # The 1% floor on pct can ask for more than is spare (1246 MiB on a GB10
  # with 1 GiB spare, or with none at all). Taken out of what the stack
  # already holds, that set MemoryMax BELOW MemoryCurrent: forced reclaim or
  # a cgroup OOM kill in the stack, and no warning (review 2026-11-16). The
  # jobs' slice only ever comes out of spare, so the cap is never under
  # <stack_now_mb>; when spare cannot cover it, <short>=1 says so.
  if (( jobs > spare )); then jobs=$spare; short=1; fi
  cap=$(( now + spare - jobs ))
  if (( cap < floor )); then cap=$floor; short=1; fi
  (( ceiling > 0 && cap > ceiling )) && cap=$ceiling
  echo "$cap $pct $avail $short"
}

ob_detect_gpu() {
  OB_GPU_VENDOR="none"; OB_GPU_NAME=""; OB_GPU_COUNT=0
  OB_VRAM_MB=0; OB_VRAM_TOTAL_MB=0; OB_GPU_UNIFIED=0

  if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
    OB_GPU_VENDOR="nvidia"
    OB_GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1 || true)
    local mems
    mems=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null || true)
    local m
    while read -r m; do
      # UNIFIED MEMORY (GB10, DGX Spark): the GPU has no framebuffer of its
      # own, so nvidia-smi answers memory.total with a literal [N/A] — and
      # this loop skipped the card entirely, reporting "NVIDIA GB10 (0 MiB
      # VRAM, 0x)" on a box with 128 GB the GPU can address. What the GPU can
      # use is the host's RAM (shared with the OS), so that is the number.
      # Counted ONCE however many such rows appear: the pool is one pool, and
      # summing it per GPU would invent memory that does not exist.
      if [[ "$m" == "[N/A]" ]]; then
        OB_GPU_COUNT=$((OB_GPU_COUNT + 1))
        if [[ $OB_GPU_UNIFIED -eq 0 ]]; then
          OB_GPU_UNIFIED=1
          OB_VRAM_MB=$(ob_meminfo_total_mb)
          OB_VRAM_TOTAL_MB=$OB_VRAM_MB
        fi
        continue
      fi
      [[ "$m" =~ ^[0-9]+$ ]] || continue
      OB_GPU_COUNT=$((OB_GPU_COUNT + 1))
      OB_VRAM_TOTAL_MB=$((OB_VRAM_TOTAL_MB + m))
      [[ $m -gt $OB_VRAM_MB ]] && OB_VRAM_MB=$m
    done <<< "$mems"
    return 0
  fi

  # AMD: amdgpu exposes VRAM in sysfs (bytes); rocm-smi optional.
  local card total_b
  for card in /sys/class/drm/card[0-9]*/device/mem_info_vram_total; do
    [[ -r "$card" ]] || continue
    total_b=$(cat "$card" 2>/dev/null || echo 0)
    [[ "$total_b" =~ ^[0-9]+$ && "$total_b" -gt 0 ]] || continue
    OB_GPU_VENDOR="amd"
    OB_GPU_COUNT=$((OB_GPU_COUNT + 1))
    local mb=$((total_b / 1024 / 1024))
    OB_VRAM_TOTAL_MB=$((OB_VRAM_TOTAL_MB + mb))
    [[ $mb -gt $OB_VRAM_MB ]] && OB_VRAM_MB=$mb
  done
  if [[ "$OB_GPU_VENDOR" == "amd" ]]; then
    OB_GPU_NAME=$(command -v rocm-smi >/dev/null 2>&1 \
      && rocm-smi --showproductname 2>/dev/null | grep -oE 'Card series:.*' | head -1 | sed 's/Card series:[[:space:]]*//' || true)
    return 0
  fi

  # Intel dGPU (Arc): i915/xe driver, no simple VRAM sysfs — flag vendor only.
  if command -v lspci >/dev/null 2>&1 \
     && lspci 2>/dev/null | grep -qiE 'VGA.*Intel.*(Arc|Battlemage|Alchemist)'; then
    OB_GPU_VENDOR="intel"
    OB_GPU_NAME=$(lspci 2>/dev/null | grep -iE 'VGA.*Intel' | head -1 | sed 's/.*: //')
    OB_GPU_COUNT=1
  fi
}

ob_profile_advice() {
  [[ "${OPENBEAST_ASSUME_5090:-0}" == "1" ]] && return 0

  case "$OB_GPU_VENDOR" in
    nvidia)
      if [[ "${OB_GPU_UNIFIED:-0}" -eq 1 ]]; then
        # Not "5090-class": the number is RAM the OS shares, and no shipped
        # serve script was measured on it. A Spark's inference is vLLM or
        # TensorFold (docs/DGX_SPARK_PLAN.md), with INFERENCE_MANAGED=false.
        echo "  ${OB_GPU_NAME:-NVIDIA GPU}: unified memory — ${OB_VRAM_MB} MiB of host"
        echo "  RAM shared by the CPU and the GPU (GB10 / DGX Spark profile)."
        echo "  The shipped llama.cpp serve scripts are tuned for a discrete"
        echo "  32 GB card, not this; on a Spark serve vLLM or TensorFold and set"
        echo "  INFERENCE_BACKEND + INFERENCE_URL (docs/DGX_SPARK_PLAN.md)."
      elif [[ $OB_GPU_COUNT -gt 1 ]]; then
        echo "  Multi-GPU detected (${OB_GPU_COUNT}x, ${OB_VRAM_TOTAL_MB} MiB total)."
        echo "  llama.cpp splits the model across the cards, and serve.sh"
        echo "  budgets the context against their summed VRAM — but every"
        echo "  shipped config is measured on one 5090, so treat -c as"
        echo "  unmeasured here (docs/HARDWARE_PROFILES.md): watch nvidia-smi,"
        echo "  override with OPENBEAST_CONTEXT=<n>."
      elif [[ $OB_VRAM_MB -ge 30000 ]]; then
        echo "  ${OB_VRAM_MB} MiB VRAM — 5090-class (reference profile)."
        echo "  All shipped serve scripts apply as-is; contexts are measured."
        # The 5090's own default model is not what bootstrap installs.
        if [[ "${OB_GPU_NAME:-}" == *"RTX 5090"* ]]; then
          echo "  Its shipped default model is a second step after bootstrap:"
          echo "  bootstrap's closing banner names it (docs/INSTALL.md section 5)."
        fi
      elif [[ $OB_VRAM_MB -ge 22000 ]]; then
        echo "  ${OB_VRAM_MB} MiB VRAM (3090/4090-class). serve.sh AUTO-SCALES"
        echo "  the shipped 27B context down to your card's KV budget (Phase 2)"
        echo "  — no OOM, no hand-tuning. The 27B Q5 (19.5 GB) leaves little KV"
        echo "  room here, so a Q4 quant will give you far more context. Watch"
        echo "  'nvidia-smi'; override with OPENBEAST_CONTEXT=<n>."
      else
        echo "  ${OB_VRAM_MB} MiB VRAM — below the 24 GB floor: the 27B Q5"
        echo "  default (19.5 GB weights) does not fit. Unsupported; bootstrap"
        echo "  refuses it unless OPENBEAST_FORCE_VRAM=1."
      fi
      ;;
    amd)
      echo "  AMD GPU detected (${OB_GPU_NAME:-unknown}, ${OB_VRAM_MB} MiB)."
      echo "  bootstrap builds llama.cpp with ROCm/HIP (-DGGML_HIP=ON) for it,"
      echo "  but this path is UNTESTED by OpenBeast — the reference profile"
      echo "  is CUDA on a 5090. See docs/HARDWARE_PROFILES.md."
      ;;
    intel)
      echo "  Intel Arc GPU detected (${OB_GPU_NAME:-unknown})."
      echo "  bootstrap builds llama.cpp with SYCL (-DGGML_SYCL=ON, oneAPI),"
      echo "  UNTESTED by OpenBeast — see docs/HARDWARE_PROFILES.md."
      ;;
    none)
      echo "  No supported GPU detected — CPU-only llama.cpp works but is"
      echo "  10-50x slower; the 27B default is impractical without a GPU."
      ;;
  esac
}

# The opinionated VRAM floor: 24 GB — the 3090 / 4090 class (Max, 2026-09-17;
# it was 11 GB from 2026-07-09). OpenBeast exists to run the LARGEST models
# your hardware holds ("max intelligence, no compromise"); the shipped 27B Q5
# default is 19.5 GB of weights, and below 24 GB nothing we ship runs at a
# context worth the name — the result isn't the product we test or stand
# behind. Cards at the floor are plentiful secondhand. 22000 MiB, not 24000:
# a 24 GB card reports ~24.5 GB (a 3090: 24564 MiB), and the number has to
# admit the class it names. Returns 1 (and prints the verdict) when a
# detected GPU with KNOWN VRAM is under the floor; unknown VRAM (0) and
# CPU-only setups pass through to their own warnings. Escape hatch for
# people who accept an unsupported setup: OPENBEAST_FORCE_VRAM=1.
OB_VRAM_FLOOR_MB=22000

# Scale a reference-card context down to a smaller card's KV budget.
# Args: <ref_context> <card_vram_mib> <weights_mib>. Echoes the context to
# use — == ref_context on reference-class (or unknown-VRAM) cards, so the
# measured values stand there. Pure integer math, no I/O, so it's unit-
# testable. Return codes: 0 = ok, 2 = weights don't even fit (echoes the 8192
# floor so the caller can warn and still attempt a launch).
OB_REF_VRAM_MIB=32607   # the card the shipped -c values were tuned on
ob_scale_context() {
  local ref_ctx="$1" vram="$2" weights="$3"
  local headroom=2048 desktop=1500
  if ! [[ "$vram" =~ ^[0-9]+$ ]] || [[ "$vram" -le 0 || "$vram" -ge $((OB_REF_VRAM_MIB - 1000)) ]]; then
    echo "$ref_ctx"; return 0            # reference-class or unknown: unchanged
  fi
  local kv_ref=$(( OB_REF_VRAM_MIB - headroom - desktop - weights ))
  local kv_here=$(( vram - headroom - desktop - weights ))
  if [[ $kv_ref -le 0 || $kv_here -le 0 ]]; then
    echo 8192; return 2                  # weights don't fit the card
  fi
  local n=$(( ref_ctx * kv_here / kv_ref ))
  n=$(( (n / 4096) * 4096 ))             # floor to a 4K multiple
  [[ $n -lt 8192 ]] && n=8192
  [[ $n -gt $ref_ctx ]] && n="$ref_ctx"
  echo "$n"
}

# The VRAM ob_scale_context should budget against, in MiB.
# Args: <largest_single_gpu_mib> <total_mib> <gpu_count>.
# One card: that card. Several: llama.cpp splits the layers — and each
# layer's share of the KV cache — across all of them, so the budget is the
# SUM, less ob_scale_context's 2048 MiB headroom once more per extra card
# (every card keeps its own slack; the scaler subtracts it only once).
# Scaling by the largest single card, as serve.sh did, gave a 2x 24 GB node
# -c 57344 for a 27B Q5 whose shipped -c 262144 fits it: hydra then routed
# 100K-token prompts at a server it believed had 262144.
# Pure integer math, no I/O (unit-testable, like ob_scale_context).
ob_context_vram_mb() {
  local one="${1:-0}" total="${2:-0}" n="${3:-0}"
  if [[ "$n" =~ ^[0-9]+$ && "$total" =~ ^[0-9]+$ && "$n" -gt 1 && "$total" -gt 0 ]]; then
    echo $(( total - (n - 1) * 2048 ))
  else
    echo "$one"
  fi
}

# Size for llama-server's host-RAM prompt cache (--cache-ram, MiB) on a host
# with <mem_total_kb> of RAM: 35% of it, at most 48 GiB. Echoes 0 — "pass
# nothing, the server's own default stands" — when that would not be MORE
# than the default (8192 MiB), or when the RAM is unknown.
# Optional <limit_pct> <host_weights_mib>: a launch that keeps weights in host
# RAM (--n-cpu-moe, -ngl 0) shares start.sh's MemoryMax scope (limit_pct of
# RAM) with them, so the cache gets at most what that scope has left after
# the weights and OB_PROMPT_CACHE_RESERVE_MB for the rest of the stack.
# Flash-Next (--n-cpu-moe 35 --load-mode none, ~65 GB of RAM) plus 35% of a
# 122 GB rig came to ~107 GiB in a 91.5 GiB scope: the kernel OOM-killed
# llama-server once the cache filled.
# Why: with one slot, a second conversation taking it makes the server stash
# the first one's state in host RAM. 27B agent sessions at 100K+ tokens are
# 16–36 GiB each; 8 GiB holds none of them, so every return to a conversation
# reprocessed its whole prompt (555 "exceeds cache size limit" lines and
# ~20% of all GPU-busy time in this rig's log, 2026-07 to 10). 48 GiB covers
# every state seen; 35% sits inside start.sh's MEM_LIMIT_PCT scope beside ONE
# GPU-resident server — host-resident weights are subtracted (above), and a
# second llama-server (the instinct scorer) sizes its own cache.
# Pure integer math, no I/O.
OB_PROMPT_CACHE_DEFAULT_MB=8192
OB_PROMPT_CACHE_RESERVE_MB=8192
ob_prompt_cache_mb() {
  local kb="${1:-}" pct="${2:-}" host="${3:-0}" mb room
  [[ "$kb" =~ ^[0-9]+$ ]] || { echo 0; return 0; }
  mb=$(( kb / 1024 * 35 / 100 ))
  [[ $mb -gt 49152 ]] && mb=49152
  if [[ "$pct" =~ ^[0-9]+$ && "$host" =~ ^[0-9]+$ && "$host" -gt 0 ]]; then
    room=$(( kb / 1024 * pct / 100 - host - OB_PROMPT_CACHE_RESERVE_MB ))
    [[ $room -lt $mb ]] && mb=$room
  fi
  [[ $mb -le $OB_PROMPT_CACHE_DEFAULT_MB ]] && mb=0
  echo "$mb"
}

ob_vram_floor_check() {
  [[ "${OPENBEAST_FORCE_VRAM:-0}" == "1" ]] && return 0
  [[ "$OB_GPU_VENDOR" == "none" ]] && return 0
  [[ "${OB_VRAM_MB:-0}" -eq 0 ]] && return 0   # unknown VRAM: warn elsewhere
  if [[ "$OB_VRAM_MB" -lt "$OB_VRAM_FLOOR_MB" ]]; then
    echo "  ${OB_GPU_NAME:-GPU} has ${OB_VRAM_MB} MiB VRAM — below OpenBeast's"
    echo "  24 GB floor (3090 / 4090 class). This is an opinionated"
    echo "  distribution: we ship and test the largest models that earn their"
    echo "  VRAM — the default alone is 19.5 GB of weights — not survival configs"
    echo "  for smaller cards. It IS possible to run llama.cpp on less; that"
    echo "  path just isn't OpenBeast, and we won't pretend to support it."
    echo "  To proceed anyway, unsupported: OPENBEAST_FORCE_VRAM=1 ./bootstrap.sh"
    return 1
  fi
  return 0
}

# Map GPU_BACKEND (lib/conf.sh; auto | cuda | hip | sycl | cpu) plus the
# detected vendor to a concrete build backend in OB_BACKEND. A non-auto
# GPU_BACKEND always wins over detection. Call ob_detect_gpu first.
ob_resolve_backend() {
  local requested="${GPU_BACKEND:-auto}"
  if [[ "$requested" == "auto" ]]; then
    case "${OB_GPU_VENDOR:-none}" in
      nvidia) OB_BACKEND="cuda" ;;
      amd)    OB_BACKEND="hip"  ;;
      intel)  OB_BACKEND="sycl" ;;
      *)      OB_BACKEND="cpu"  ;;
    esac
  else
    OB_BACKEND="$requested"
  fi
}

# Check the toolchain for OB_BACKEND is installed. Prints what's missing
# (with install hints) and returns 1 if anything is absent; silent and 0
# when the backend is ready to build.
ob_backend_preflight() {
  local missing=0 t d
  case "${OB_BACKEND:-cpu}" in
    cuda)
      if ! command -v nvidia-smi >/dev/null 2>&1 || ! nvidia-smi >/dev/null 2>&1; then
        echo "  nvidia-smi not working — the CUDA backend needs the NVIDIA driver."
        echo "      → install the proprietary NVIDIA driver for your distro"
        missing=1
      fi
      # CUDA toolkit (nvcc), off PATH by default on most distros:
      # Arch /opt/cuda, NVIDIA-installer /usr/local/cuda, Ubuntu/Debian
      # nvidia-cuda-toolkit /usr/lib/cuda, some vendor repos /opt/nvidia/cuda.
      if ! command -v nvcc >/dev/null 2>&1; then
        for d in /opt/cuda/bin /usr/local/cuda/bin /usr/lib/cuda/bin /opt/nvidia/cuda/bin; do
          [[ -x "$d/nvcc" ]] && export PATH="$d:$PATH"
        done
      fi
      if ! command -v nvcc >/dev/null 2>&1; then
        echo "  nvcc (CUDA toolkit) missing — needed to build llama.cpp with GPU support."
        echo "      → install 'cuda' with your package manager (Arch: adds /opt/cuda/bin)"
        missing=1
      fi
      ;;
    hip)
      for t in hipcc rocminfo; do
        command -v "$t" >/dev/null 2>&1 && continue
        echo "  $t missing — the HIP backend needs ROCm >= 6."
        echo "      → Arch: 'sudo pacman -S rocm-hip-sdk'; Debian/Ubuntu/Fedora: see"
        echo "        https://rocm.docs.amd.com for the per-distro install"
        missing=1
      done
      ;;
    sycl)
      if ! command -v icpx >/dev/null 2>&1; then
        echo "  icpx missing — the SYCL backend needs the Intel oneAPI DPC++ compiler."
        echo "      → install intel-oneapi-basekit, then 'source /opt/intel/oneapi/setvars.sh'"
        echo "        in this shell and re-run"
        missing=1
      fi
      ;;
    cpu)
      : # no toolchain beyond the base compiler (checked separately)
      ;;
    *)
      echo "  unknown GPU_BACKEND '${OB_BACKEND}' — valid: auto | cuda | hip | sycl | cpu"
      missing=1
      ;;
  esac
  return "$missing"
}

# Echo the llama.cpp cmake flags for OB_BACKEND (empty for cpu; status 1 for
# an unknown backend). The cuda branch is the reference profile and must
# stay behavior-identical to the original bootstrap flags: -DGGML_CUDA=ON
# -DCMAKE_CUDA_ARCHITECTURES=<detected, fallback 120>.
ob_cmake_flags() {
  # OFFLINE: llama.cpp's cmake fetches a prebuilt Web UI, and on a closed
  # network that fetch stalls ~11 minutes and then fails, taking the build
  # with it. Disabling it offline is not a preference about upstream features
  # — the fetch cannot succeed there.
  #
  # HERE, in the SHARED function, because the flag was inlined in bootstrap.sh
  # only: scripts/update.sh calls this same function for its rebuild — the
  # path advertised as the offline work — and so re-armed the 11-minute stall.
  # This file's own header says bootstrap and update must never drift.
  local _ob_offline_flags=""
  if declare -F ob_offline >/dev/null 2>&1 && ob_offline; then
    _ob_offline_flags=" -DLLAMA_USE_PREBUILT_UI=OFF"
  fi
  case "${OB_BACKEND:-cpu}" in
    cuda)
      # || true: under pipefail a failing nvidia-smi would kill the caller
      # inside the substitution, never reaching the :-120 fallback.
      local cuda_arch
      cuda_arch=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 | tr -d '.' || true)
      cuda_arch="${cuda_arch:-120}"
      echo "-DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=$cuda_arch$_ob_offline_flags"
      ;;
    hip)
      # Auto-detect the gfx target so ROCm doesn't build for every arch
      # (gfx000 is the CPU agent — skip it). No target found → let llama.cpp
      # use its defaults.
      local gfx
      gfx=$(rocminfo 2>/dev/null | grep -oE 'gfx[0-9a-f]+' | grep -v '^gfx000$' | head -1 || true)
      if [[ -n "$gfx" ]]; then
        echo "-DGGML_HIP=ON -DAMDGPU_TARGETS=$gfx$_ob_offline_flags"
      else
        echo "-DGGML_HIP=ON$_ob_offline_flags"
      fi
      ;;
    sycl)
      echo "-DGGML_SYCL=ON -DCMAKE_C_COMPILER=icx -DCMAKE_CXX_COMPILER=icpx$_ob_offline_flags"
      ;;
    cpu)
      echo "${_ob_offline_flags# }"
      ;;
    *)
      return 1
      ;;
  esac
}

# ob_llama_build_number <src> — llama.cpp's build number (the NNNN of its
# bNNNN release tags) for the commit checked out in <src>, or empty when it
# cannot be known. Pass it as cmake -DLLAMA_BUILD_NUMBER=N.
#
# llama.cpp's cmake derives it itself from `git rev-list --count HEAD`, and
# its UI target (tools/ui/CMakeLists.txt) asks Hugging Face for the prebuilt
# assets of version b<number>. In a SHALLOW clone the count is the depth (1),
# so the build asked for b1, fell back to an incompatible "latest" and cmake
# failed (the rig's v1.0.0 upgrade, 2026-11-17). In order:
#   1. OB_LLAMA_BUILD_NUMBER — from the caller (engine.sh: a staged MANIFEST);
#   2. the commit count, when no shallow cut-off lies in HEAD's history (a
#      full clone, or a shallow one whose cut is on another line);
#   3. a bNNNN tag on HEAD (upstream names every build that way; engine.sh
#      and bootstrap.sh tag it locally when they fetch shallow).
ob_llama_build_number() {
  local src="$1" n="${OB_LLAMA_BUILD_NUMBER:-}" gd s cut=0
  if [[ "$n" =~ ^[0-9]+$ ]]; then printf '%s\n' "$n"; return 0; fi
  gd="$(git -C "$src" rev-parse --absolute-git-dir 2>/dev/null || true)"
  [[ -d "$gd" ]] || return 0
  if [[ -s "$gd/shallow" ]]; then
    while read -r s; do
      [[ -n "$s" ]] || continue
      if git -C "$src" merge-base --is-ancestor "$s" HEAD 2>/dev/null; then cut=1; break; fi
    done < "$gd/shallow"
  fi
  if [[ $cut -eq 0 ]]; then
    n="$(git -C "$src" rev-list --count HEAD 2>/dev/null || true)"
    if [[ "$n" =~ ^[0-9]+$ && "$n" -gt 0 ]]; then printf '%s\n' "$n"; return 0; fi
  fi
  n="$(git -C "$src" tag --points-at HEAD 2>/dev/null | sed -nE 's/^b([0-9]+)$/\1/p' | sort -n | tail -n1 || true)"
  [[ -n "$n" ]] && printf '%s\n' "$n"
  return 0
}
