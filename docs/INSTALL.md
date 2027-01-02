# Installation

[All guides](README.md) · [Requirements](#prerequisites) · [Start the stack](#5-start-the-stack) · [Verify](#6-verify) · [Troubleshoot](#troubleshooting)

OpenBeast runs local LLMs via llama.cpp on NVIDIA GPUs, with [Oh My Pi](OMP.md) and OpenCode (terminal
agents), Open WebUI (browser chat), an autonomous agent runner, and an MCP tool
server providing 19 tools for file I/O, shell, web search, agent management,
and a skills system (27 skills loaded on demand: 18 in-house plus 9 imported;
14 are on the always-on menu).

> **Already have a rig?** [Prepare it for clients](#rig-side-first), then [install a client](#8-install-a-client-device-optional).
> For four-Spark FP8 serving, see the [ring setup](MIA4.md).

> **Installing on DGX Sparks?** This page is the rig (x86_64 + one NVIDIA GPU,
> llama.cpp). For one to eight DGX Sparks — root setup, the firewall guard,
> weights, the TensorFold pair, the command center on spark-1, the Mac client,
> and a fully offline build — follow the linear runbook
> [SPARK_HYDRA.md](SPARK_HYDRA.md). Its two checklists are the short way in:
> [Install everything, fresh](SPARK_HYDRA.md#install-everything-fresh) and
> [Update everything](SPARK_HYDRA.md#g6-updating), each per host, online and
> offline. For the pair's own model maintaining OpenBeast, see
> [SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md).

The inference engine, model weights, and Docker volumes are not checked in —
follow the steps below to set them up. Everything else (configs, scripts,
SearXNG settings) lives in the repo and is portable across Linux boxes.

## TL;DR — Fresh box bootstrap

After cloning, start with the read-only environment check — it runs every
prerequisite probe (compiler toolchain, GPU + CUDA, Docker, disk space for
weights), prints a ✓/✗ report with per-distro install hints, and installs,
builds, downloads and writes **nothing**:

```bash
./bootstrap.sh --preflight   # exit 0 = ready, exit 1 = missing prereqs
```

Want the stack to start at boot? `scripts/openbeast.service` is a ready
systemd user unit — install instructions are in its header comment.

Then `./bootstrap.sh` automates everything in this TL;DR (recommended); the
steps below are the manual equivalent. Three things it decides for you:

- **Run it as yourself, not root.** `bootstrap.sh` and `start.sh` both refuse
  root (a root run leaves a root-owned `openbeast.conf`, `.run/` and weights
  that the next start as you cannot read). If `sudo` was for docker:
  `sudo usermod -aG docker <you>`, then log out and in. In a root-only
  container, `OPENBEAST_ALLOW_ROOT=1 ./bootstrap.sh` gets past bootstrap's
  check and warns in its preflight; `start.sh` has no such switch, so a root
  run never offers to launch the stack. Its closing lines say how to hand the
  checkout to a non-root user and start it as that user.
- **Python 3.11+, as `python3`.** The preflight asks the `python3` the stack
  runs, before the llama.cpp build. When it is older (Ubuntu 22.04 ships
  3.10) it stops; if a `python3.11` to `python3.14` sits beside it, it names
  it and the virtualenv to make from it (bootstrap installs into an active
  virtualenv; run `./start.sh` from the same shell).
- **No usable GPU is a stop, not a silent CPU build.** If `nvidia-smi` is
  installed but failing, or `lspci` shows an NVIDIA card with no driver, it
  stops before building and quotes the driver's own error. With no GPU at
  all it stops too; `./bootstrap.sh --cpu` (or `GPU_BACKEND=cpu` in
  `openbeast.conf`) is the explicit opt-in to a CPU-only build.
- **Which llama.cpp.** The commit is pinned in `scripts/llama.cpp.ref` (one
  40-hex upstream commit); a fresh install fetches exactly that. An existing
  `llama.cpp/` clone at another commit is never moved: with no `llama-server`
  yet it is built as it stands, with a warning; an already-built one is left
  alone, and bootstrap warns when its commit is not the pin ([UPDATING.md](UPDATING.md)).
  A missing or malformed pin file stops the install (restore it with
  `git checkout -- scripts/llama.cpp.ref`); `OPENBEAST_LLAMA_UNPINNED=1`
  is the explicit opt-in to building upstream master unpinned.
- **On an RTX 5090, the default model is a second step.** Bootstrap
  downloads and serves the llama.cpp fallback; on a 5090 its closing banner
  prints the commands for the card's shipped default (the weight, `engine.sh
  use default`, the agent profile), [section 5](#5-start-the-stack).

For a working stack on a fresh Linux machine with NVIDIA + Docker:

```bash
# System packages (Arch shown; adjust for your distro)
sudo pacman -S cuda cmake docker git python python-pip
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER" && newgrp docker

# Clone the repo
git clone https://github.com/MaximilianKhan/openbeast && cd openbeast

# Build llama.cpp with CUDA (set CMAKE_CUDA_ARCHITECTURES for your GPU),
# at the commit pinned in scripts/llama.cpp.ref — not upstream HEAD
git clone https://github.com/ggml-org/llama.cpp.git
git -C llama.cpp checkout "$(sed -n 's/^LLAMA_CPP_REF=//p' scripts/llama.cpp.ref)"
export PATH=/opt/cuda/bin:$PATH        # Arch; Debian/Ubuntu: /usr/local/cuda/bin
(cd llama.cpp && cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120 \
                 && cmake --build build --config Release -j$(nproc))

# Python deps + Hugging Face CLI — the hash-pinned closure (what bootstrap.sh
# and CI install; requirements.txt is only used with OPENBEAST_PIP_STRICT=0, see §3)
pip install --user --break-system-packages --require-hashes -r agents/requirements.lock
# pip installs the `hf` CLI to ~/.local/bin — make sure it's on PATH:
export PATH="$HOME/.local/bin:$PATH"   # add to your shell rc to persist

# Default model — Qwen3.8 27B Uncensored (abliterated, MTP head baked in).
# fetch-weight.sh downloads the registry entry into the resolved weights
# directory (../weights on a fresh clone) and checks its size and sha256.
./scripts/fetch-weight.sh Qwen3.8-27B-Uncensored-Q5_K_M.gguf
# Fallback only (no sha256 check; put it where WEIGHTS_DIR resolves):
#   hf download JonathanColetti/Qwen3.8-27B-Uncensored-GGUF \
#      Qwen3.8-27B-Uncensored-Q5_K_M.gguf --local-dir ../weights/

# Frontends (Open WebUI and SearXNG need no pull: compose fetches the
# digest-pinned images in docker-compose.yml when the stack first starts).
# OpenCode at the version pinned in scripts/opencode.ref, never "latest":
npm install -g "opencode-ai@$(sed -n 's/^OPENCODE_VERSION=//p' scripts/opencode.ref)"
# The exact digests docker-compose.yml pins (Open WebUI v0.13.3 today), not
# whatever the moving :main / :latest tags point at this minute.
docker pull "$(grep -oE 'ghcr.io/open-webui/open-webui[^[:space:]]+' docker-compose.yml)"
docker pull "$(grep -oE 'searxng/searxng[^[:space:]]+' docker-compose.yml)"

# Make scripts executable (in case clone didn't preserve the bit)
chmod +x start.sh stop.sh agent.sh scripts/*.sh tests/*.sh

# Launch
./start.sh
```

The detailed walkthrough below explains each step and lists alternate models.

## Prerequisites

### Core
- NVIDIA GPU with CUDA support and **≥ 24 GB VRAM** — the enforced floor
  (3090 / 4090 class; see docs/HARDWARE_PROFILES.md). Tested on RTX 5090
  (Blackwell SM 120), 32 GB, which the shipped defaults are tuned for
- NVIDIA driver installed (`nvidia-smi` should work)
- `cuda` and `cmake` installed
- `gcc`/`g++` installed
- Docker installed (for Open WebUI + SearXNG); user in `docker` group
- Python 3.11+ with `pip`

### Compiler toolchains for the eval suite (multi-language variants)

The eval suite (v5.0: 71 scored units over 34 base tasks; the task library
it draws on is larger, and `python3 evals/suite_stats.py` prints both — see
[`evals/README.md`](../evals/README.md) for the current distribution)
includes multi-language variant tasks
(Python / Go / C / C++ / Rust / Zig). To run those variants, all six
toolchains need to be available:

| Language | Used for | Install (Arch) |
|---|---|---|
| Python 3.11+ | always | `sudo pacman -S python` |
| Go ≥1.21 | variant `b` | `mise use -g go@latest` (or `sudo pacman -S go`) |
| C (gcc) | variant `c` | (already required for llama.cpp) |
| C++ (g++) | variant `d` | (already required for llama.cpp) |
| Rust (rustc) | variant `e` | `sudo pacman -S rust` |
| Zig | variant `f` | `mise use -g zig@0.16` (no sudo needed; pin it, see below) |

If you skip a toolchain, the variant tasks for that language will fail at
the build step — their pass/fail entries in the leaderboard will record
as failures. The other variants of the same task still run normally.

**The v5 harness provisions its own.** On the box that runs `evals/run_eval.py`
/ `profile.py` / `benchmark_all.py` (the harness host), the pinned versions
(zig 0.16.0, rustc 1.100.0 via rustup, go 1.23.3, a python 3.12 eval venv
from `agents/requirements.lock`; `evals/toolchains.lock`) install themselves
into `~/.local/opt/openbeast-eval`, sha256-checked, no sudo:
`./scripts/eval-host.sh check | setup | env`, and a live run does `setup` by
itself when something is missing (`--no-provision` turns that off). The
table above is the v4 hand-install; gcc, g++ and git stay yours to install.
Offline (`setup --from <ark drive or mirror>`) and the details:
[SPARK_HYDRA.md F6](SPARK_HYDRA.md#f6-the-eval-harness-host-benchmarking-the-pair).

### Arch Linux quick install

```bash
# Core
sudo pacman -S cuda cmake docker gcc

# Toolchains (skip any you already have)
sudo pacman -S go rust         # if installing system-wide
mise install zig@0.16 && mise use -g zig@0.16    # via mise (no sudo); pinned, not latest

# Daemons
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"   # log out/in or run `newgrp docker`
```

`mise` is a multi-language version manager (think `asdf` / `nvm`); already
on the user's box for Go and Node. Using mise for Zig avoids needing sudo
and lets you switch versions easily.

### GPU in Docker: the NVIDIA Container Toolkit

The default stack does not need it: llama-server runs on the host, and Open
WebUI and SearXNG use no GPU. Anything that runs a model **in a container**
does: `scripts/engine.sh use vllm` (its `docker run … --gpus all`,
`scripts/engines/vllm.sh`) and engine benches such as
[the Strata evaluation](reports/STRATA_INKLING_5090-2026-11-23.md). Without
the toolkit `docker run --gpus …` fails, because Docker has only `runc`.

**On the reference rig (RTX 5090, Arch, driver 615.78.08): installed
2026-11-23** by Max. The exact commands:

```bash
sudo pacman -S --needed nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
docker run --rm --gpus all ubuntu:24.04 nvidia-smi    # the check: prints the 5090's table from inside a container
```

What the rig recorded (read back the same evening):

- `/var/log/pacman.log`: `[2026-11-23T19:56:47-0800] Running 'pacman -S --needed
  nvidia-container-toolkit'`, then `installed libnvidia-container (1.20.1-1)`
  and `installed nvidia-container-toolkit (1.20.1-1)` at 19:56:48.
- `nvidia-ctk runtime configure` added the runtime to `/etc/docker/daemon.json`
  (its other keys, `bip`, `dns` and the log options, are unchanged):
  `"runtimes": {"nvidia": {"args": [], "path": "nvidia-container-runtime"}}`.
  The default runtime stays `runc`; `--gpus` selects the GPU per container.
  `/var/run/cdi/nvidia.yaml` exists as well (19:56).
- Docker restarted at 19:57:17 (`systemctl show docker -p ActiveEnterTimestamp`).
  `docker info | grep -i runtimes` now reads `io.containerd.runc.v2 nvidia runc`.

**Restarting Docker restarts the rig's containers.** Every running container
stops: Open WebUI, SearXNG, the maps stack, and any bench or eval container.
Those with `restart: unless-stopped` (Open WebUI and SearXNG in
`docker-compose.yml`, the maps stack) come back by themselves; containers
started with `--rm` or no restart policy do not. The model server is not in
Docker, so serving and the gate carry on. On 2026-11-23 the restart cut a
GPU bench container mid-run (`~/openbeast-runs/inkling-perf-2026-11-23/`),
which then resumed by hand. Restart Docker only when no bench or eval
container is running (`docker ps`), or accept re-running what it cuts.

**Offline reinstall.** pacman keeps the packages it installed in its cache.
On the rig (checked 2026-11-23):

```text
/var/cache/pacman/pkg/libnvidia-container-1.20.1-1-x86_64.pkg.tar.zst       (+ .sig)
/var/cache/pacman/pkg/nvidia-container-toolkit-1.20.1-1-x86_64.pkg.tar.zst  (+ .sig)
```

With no network, install both from there (the toolkit depends on exactly
`libnvidia-container=1.20.1`; the rest, `glibc libcap libelf libseccomp
libtirpc`, are base packages already present):

```bash
sudo pacman -U /var/cache/pacman/pkg/libnvidia-container-1.20.1-1-x86_64.pkg.tar.zst \
               /var/cache/pacman/pkg/nvidia-container-toolkit-1.20.1-1-x86_64.pkg.tar.zst
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
```

`paccache -r` or `pacman -Sc` would delete these files, so copy both (with
their `.sig`) to the ark drive before cleaning the cache. Rollback:
`sudo pacman -R nvidia-container-toolkit libnvidia-container`, remove the
`runtimes` block from `/etc/docker/daemon.json`, restart Docker.

## 1. Build llama.cpp

Clone llama.cpp at the pinned commit (`scripts/llama.cpp.ref`, the same one
`bootstrap.sh` checks out) and build it with CUDA support, from the repo root:

```bash
git clone https://github.com/ggml-org/llama.cpp.git
git -C llama.cpp checkout "$(sed -n 's/^LLAMA_CPP_REF=//p' scripts/llama.cpp.ref)"
cd llama.cpp
export PATH=/opt/cuda/bin:$PATH
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120
cmake --build build --config Release -j$(nproc)
cd ..
```

Adjust `CMAKE_CUDA_ARCHITECTURES` for your GPU:
- RTX 5090 (Blackwell): `120`
- RTX 4090 (Ada Lovelace): `89`
- RTX 3090 (Ampere): `86`

After building, verify the binaries exist:

```bash
ls llama.cpp/build/bin/llama-cli llama.cpp/build/bin/llama-server
```

## 2. Download model weights

Install the Hugging Face CLI if you don't have it:

```bash
pip install --user --break-system-packages huggingface-hub
export PATH="$HOME/.local/bin:$PATH"   # pip puts `hf` here — persist in your shell rc
```

(The `--break-system-packages` flag is Arch-specific; on Debian/Ubuntu use a
venv or `pipx` instead. If you later see `hf: command not found`, the PATH
line above is what's missing.)

Weights do not have to live inside the repo. OpenBeast resolves the weights
directory (env var → `openbeast.conf` → `./weights` → `../weights`) — see
**[§ Where weights live](#where-weights-live)** below to put them on an NVMe,
USB drive, or NAS. Every per-model block below fetches with
`./scripts/fetch-weight.sh <file>`: it downloads into the resolved weights
directory and verifies the result. The `hf download` lines under each one are
a commented fallback only (no size or sha256 check). They write to
`"$WEIGHTS_DIR"`, so set that first to the directory this box resolves, the
`weights dir:` line `./scripts/fetch-weight.sh --list` prints.

**If `bootstrap.sh` installed this box, the weights are in `../weights`** (a
sibling of the checkout). `fetch-weight.sh` already writes there. Do not
create `./weights`: an existing `./weights` takes precedence over
`../weights`, and the models already downloaded there are no longer found.

**Any other model from a Hugging Face URL:**
`scripts/weights-download.sh https://huggingface.co/ORG/REPO [DEST]`. Without
DEST, it downloads to `~/Documents/weights/ORG/REPO`, verified and resumable.
See [WEIGHTS_DOWNLOAD.md](WEIGHTS_DOWNLOAD.md).

**Fetching a single weight, verified.** `fetch-weight.sh` checks the result against
`scripts/weights.registry` (sha256 + byte size, the same pins `bootstrap.sh`
verifies the default model against):

```bash
./scripts/fetch-weight.sh --list                      # every registry weight, HAVE column
./scripts/fetch-weight.sh Qwen3.6-27B-UD-Q5_K_XL.gguf  # by local filename
```

It downloads into a staging directory inside the weights dir, verifies size
and sha256, and only then renames the file into place — a download that fails
verification is **deleted**, because a corrupt weight fails somewhere inside
inference while an absent one fails at load with a clear error. It creates the
weights directory if this box has none yet (the `hf download` fallbacks
need their `--local-dir` to exist first, and `verify-weights.sh` afterwards). This is
also how the `FAST_BOOT` bridge weight (`Qwen3-0.6B-Q8_0.gguf`) gets onto a
box.

### Qwen3.8-27B-Uncensored (JonathanColetti) -- Q5_K_M (~19.5GB) — DEFAULT

The one `bootstrap.sh` downloads automatically. Abliterated Qwen3.8-27B with
the MTP draft head baked into the same file — one download serves both the
default MTP config and its non-MTP twin.

```bash
./scripts/fetch-weight.sh Qwen3.8-27B-Uncensored-Q5_K_M.gguf
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download JonathanColetti/Qwen3.8-27B-Uncensored-GGUF \
#      Qwen3.8-27B-Uncensored-Q5_K_M.gguf --local-dir "$WEIGHTS_DIR"
#   rm -rf "$WEIGHTS_DIR/.cache"   # hf leaves a cache subdir behind
```

Serve with `serve-qwen38-27b-uncensored-mtp-q5.sh` (the default: 262K native
context, `--spec-draft-n-max 4`, **140 tok/s**, 4.76 GB VRAM free) or
`serve-qwen38-27b-uncensored-q5.sh` (same file, MTP off, 69.9 tok/s, but 6
parallel slots instead of the MTP-mandated 1). To re-profile on different
hardware: `./scripts/profile-qwen38-uncensored-mtp.sh` (or, for any serve
script with an MTP head, `./scripts/profile-mtp.sh <serve-script>`, which
sweeps that script's own launch), then `./scripts/measure-vram.sh` for the
context ceiling (it reads the card peak under a prompt of about 90% of the
context, not at idle). Do **not** grab the repo's
`-noMTP-` variants — this file is a strict superset of them.

### Qwen3.8-Flash-Next-Uncensored (orcarouter) -- IQ4_XS (~97 GB, 3 shards) — 177B MoE, needs ≥ 96 GB free RAM

The first model in the lineup that does not fit in VRAM: 177B-parameter MoE
whose expert weights live in system RAM (`--n-cpu-moe 35`). Requires ~97 GB of
disk, ≥ 96 GB of free RAM and the 5090; decodes at ~35 tok/s. Three shards —
keep all three together under their original names and point at shard 1 (the
serve script already does).

```bash
for n in 1 2 3; do
  ./scripts/fetch-weight.sh "Qwen3.8-Flash-Next-Uncensored-IQ4_XS-0000$n-of-00003.gguf"
done
# optional, both untested (see docs/MODELS.md): MTP draft head + vision projector
# (the projector's registry row is PENDING: it downloads, flagged UNVERIFIED)
./scripts/fetch-weight.sh Qwen3.8-Flash-Next-Uncensored-MTP-draft.gguf
./scripts/fetch-weight.sh mmproj-Qwen3.8-Flash-Next-Uncensored-F16.gguf
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download orcarouter/Qwen3.8-Flash-Next-Uncensored-GGUF \
#      --include 'Qwen3.8-Flash-Next-Uncensored-IQ4_XS-*.gguf' --local-dir "$WEIGHTS_DIR"
#   rm -rf "$WEIGHTS_DIR/.cache"
```

Serve with `serve-qwen38-flash-next-unc-iq4xs.sh` (262K native context, single
slot, ~38 tok/s decode / ~700 tok/s prompt, 23–27 GB VRAM, ~65 GB RAM).

**Get IQ4_XS, not Q4_K_M.** Q4_K_M was tested on the reference box and is
slower on every axis (31 vs 38 tok/s decode, 586 vs 714 tok/s prompt, 28 vs
27 GB VRAM, 79 vs 65 GB RAM, 119 vs 97 GB disk): this model is bound by RAM
bandwidth on the expert gather, so bytes per token decide speed and the
smallest 4-bit quant wins. Full numbers in [MODELS.md](MODELS.md).

### Qwen3.6-27B (standard) -- Q5_K_XL (~19GB) — top v4 SCORE (98.7%)

```bash
./scripts/fetch-weight.sh Qwen3.6-27B-UD-Q5_K_XL.gguf
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download unsloth/Qwen3.6-27B-GGUF Qwen3.6-27B-UD-Q5_K_XL.gguf --local-dir "$WEIGHTS_DIR"
```

### Qwen3.6-35B-A3B (standard MoE) -- Q4_K_M (~20GB)

```bash
./scripts/fetch-weight.sh Qwen3.6-35B-A3B-UD-Q4_K_M.gguf
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download unsloth/Qwen3.6-35B-A3B-GGUF Qwen3.6-35B-A3B-UD-Q4_K_M.gguf --local-dir "$WEIGHTS_DIR"
```

### Gemma 4 31B-it -- Q5_K_XL (~20.4GB)

```bash
./scripts/fetch-weight.sh gemma-4-31B-it-UD-Q5_K_XL.gguf
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download unsloth/gemma-4-31B-it-GGUF gemma-4-31B-it-UD-Q5_K_XL.gguf --local-dir "$WEIGHTS_DIR"
```

### Qwen3.6-27B **MTP** -- Q5_K_XL (~20.4GB)

Builds with Multi-Token Prediction (MTP) draft heads baked in. Pairs with
llama.cpp's `--spec-type draft-mtp` for faster inference — unsloth claims
~1.5–2×; we measured 1.46–2.75× depending on the model (up to 2.75× on this
dense 27B; see `docs/REFERENCE.md` "MTP variants").
Slightly heavier than the non-MTP build because of the embedded MTP head tensors.

```bash
./scripts/fetch-weight.sh Qwen3.6-27B-MTP-UD-Q5_K_XL.gguf   # saved under this name
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download unsloth/Qwen3.6-27B-MTP-GGUF Qwen3.6-27B-UD-Q5_K_XL.gguf \
#      --local-dir "$WEIGHTS_DIR/.mtp-staging-27b"
#   mv "$WEIGHTS_DIR/.mtp-staging-27b/Qwen3.6-27B-UD-Q5_K_XL.gguf" \
#      "$WEIGHTS_DIR/Qwen3.6-27B-MTP-UD-Q5_K_XL.gguf"
#   rm -rf "$WEIGHTS_DIR/.mtp-staging-27b"   # hf leaves a .cache/ subdir behind
```

The upstream file has the same name as the non-MTP build; the registry saves it
under a distinct name, so the MTP and non-MTP builds sit side by side.

### Qwen3.6-35B-A3B **MTP** (MoE) -- Q4_K_M (~22.7GB)

Same idea — MTP heads embedded for `--spec-type draft-mtp` use.

```bash
./scripts/fetch-weight.sh Qwen3.6-35B-A3B-MTP-UD-Q4_K_M.gguf   # saved under this name
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download unsloth/Qwen3.6-35B-A3B-MTP-GGUF Qwen3.6-35B-A3B-UD-Q4_K_M.gguf \
#      --local-dir "$WEIGHTS_DIR/.mtp-staging-35b"
#   mv "$WEIGHTS_DIR/.mtp-staging-35b/Qwen3.6-35B-A3B-UD-Q4_K_M.gguf" \
#      "$WEIGHTS_DIR/Qwen3.6-35B-A3B-MTP-UD-Q4_K_M.gguf"
#   rm -rf "$WEIGHTS_DIR/.mtp-staging-35b"   # hf leaves a .cache/ subdir behind
```

**MTP launch constraints (upstream llama.cpp limitations as of 2026-05-22):**
- `-np 1` is forced — MTP doesn't yet support more than one parallel slot.
  The MTP serve scripts pin this; concurrent requests serialize.
- `--mmproj` with MTP was an upstream limit in 2026-05. It was disproven for
  Qwen3.8 on 2026-08-14 (`serve-qwen38-27b-vision-mtp-q5.sh` ships; see
  [MODELS.md](MODELS.md)) and is untested on the Qwen3.6-era MTP builds.

### Qwopus3.6-27B-v2 (Jackrong SFT) -- Q5_K_M (~19.2GB)

Reasoning-enhanced fine-tune of Qwen3.6-27B trained on Trace Inversion
datasets distilled from Claude Opus 4.6/4.7 reasoning traces. Standard
(non-MTP) build.

```bash
./scripts/fetch-weight.sh Qwopus3.6-27B-v2-Q5_K_M.gguf
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download Jackrong/Qwopus3.6-27B-v2-GGUF Qwopus3.6-27B-v2-Q5_K_M.gguf \
#      --local-dir "$WEIGHTS_DIR"
#   rm -rf "$WEIGHTS_DIR/.cache"   # hf leaves a cache subdir behind
```

### Qwopus3.6-27B-v2 **MTP** (Jackrong SFT) -- Q5_K_M (~19.5GB)

Same fine-tune with MTP draft heads embedded — pairs with `--spec-type
draft-mtp`. Inherits the same `-np 1` / no-`mmproj` MTP constraints.

```bash
./scripts/fetch-weight.sh Qwopus3.6-27B-v2-MTP-Q5_K_M.gguf
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download Jackrong/Qwopus3.6-27B-v2-MTP-GGUF Qwopus3.6-27B-v2-MTP-Q5_K_M.gguf \
#      --local-dir "$WEIGHTS_DIR"
#   rm -rf "$WEIGHTS_DIR/.cache"   # hf leaves a cache subdir behind
```

**Context caveat for both Qwopus variants:** Jackrong's README cites
"32K/128K native context" — the YaRN extension that ships in the unsloth
Qwen3.6 GGUFs may or may not be intact in their conversion. The serve
scripts ship at our standard 416K (non-MTP) / 336K (MTP) contexts;
if outputs degrade past ~128K in practice, back the contexts down to
something within native limits.

### Fable-Fusion 711 (DavidAU) -- Q5_K_M / Q6_K, regular + MTP (~20.7–24GB each)

Community fine-tune: [DavidAU/Qwen3.6-27B-Fable-Fusion-711-Uncensored-Heretic-NM-DAU-NEO-MAX-MTP-GGUF](https://huggingface.co/DavidAU/Qwen3.6-27B-Fable-Fusion-711-Uncensored-Heretic-NM-DAU-NEO-MAX-MTP-GGUF)
— Qwen3.6-27B dense (reasoning ON), Heretic-uncensored, NEO imatrix quants.
The serve scripts expect DavidAU's **exact upstream filenames** (don't rename),
so fetch them under their own names:

```bash
# Pick any subset. Regular Q5_K_M and Q6_K + their MTP twins:
./scripts/fetch-weight.sh Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-Q5_K_M.gguf
./scripts/fetch-weight.sh Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-MTP-Q5_K_M.gguf
./scripts/fetch-weight.sh Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-Q6_K.gguf
./scripts/fetch-weight.sh Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-MTP-Q6_K.gguf
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download DavidAU/Qwen3.6-27B-Fable-Fusion-711-Uncensored-Heretic-NM-DAU-NEO-MAX-MTP-GGUF \
#      Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-Q5_K_M.gguf \
#      Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-MTP-Q5_K_M.gguf \
#      Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-Q6_K.gguf \
#      Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-MTP-Q6_K.gguf \
#      --local-dir "$WEIGHTS_DIR"
#   rm -rf "$WEIGHTS_DIR/.cache"   # hf leaves a cache subdir behind
```

Serve with `serve-fable-fusion-27b-q5.sh` / `-mtp-q5` / `-q6` / `-mtp-q6`.
**Contexts, VRAM, and MTP draft depth are measured on the 5090** (2026-07-17 —
see `docs/REFERENCE.md`): Q5 both hold native 262K; Q6 ships at 240K, Q6 MTP at
176K; both MTP builds peak at `--spec-draft-n-max 2` (~108/103 tok/s, a
1.6–1.8× speedup). To re-profile on different hardware: tune draft depth with
`./scripts/profile-fable-fusion-mtp.sh {q5,q6}` and find the largest safe
context with `./scripts/measure-vram.sh`. DavidAU's MTP rules: keep temperature
≤ 1.0 and repetition_penalty = 1.0, or switch to the non-MTP quant if draft
acceptance stays under ~50%.

### Heretic v2 (llmfan46) -- Q5_K_M MTP (~19.7GB)

Community fine-tune: [llmfan46/Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-GGUF](https://huggingface.co/llmfan46/Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-GGUF)
— Qwen3.6-27B, uncensored (Heretic v1.3.0 + MPOA), with the native MTP heads
preserved. One MTP variant ships; the serve script expects the exact
upstream filename:

```bash
./scripts/fetch-weight.sh Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-Q5_K_M.gguf
# Fallback only (no size or sha256 check), into the resolved weights dir:
#   hf download llmfan46/Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-GGUF \
#      Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-Q5_K_M.gguf \
#      --local-dir "$WEIGHTS_DIR"
#   rm -rf "$WEIGHTS_DIR/.cache"   # hf leaves a cache subdir behind
```

Serve with `serve-heretic-v2-27b-mtp-q5.sh`. **Measured on the 5090**
(2026-07-17 — see `docs/REFERENCE.md`): Q5 holds native 262K at n-max 8
(~136 tok/s). The Q6_K twin was pruned 2026-08-20 ([MODELS.md](MODELS.md)): its
serve script, registry pin and catalog row are gone, so do not download it.
To re-profile on different hardware: draft depth with
`./scripts/profile-heretic-v2-mtp.sh q5`, context ceiling with
`./scripts/measure-vram.sh`. MTP rules: temp ≤ 1.0, repetition_penalty = 1.0;
use a non-MTP quant if draft acceptance stays under ~50%.

You don't need all of these — download whichever models you plan to use.

### Where weights live

You do **not** have to keep weights inside the repo. Every launch script
resolves a weights directory via `scripts/lib/weights.sh`, checking these in
order (first match wins):

1. **`$OPENBEAST_WEIGHTS_DIR`** — environment variable (per-shell override):
   ```bash
   OPENBEAST_WEIGHTS_DIR=/mnt/nvme/gguf ./start.sh
   ```
2. **`WEIGHTS_DIR=` in `openbeast.conf`** — repo-root config, for a persistent
   choice. Gitignored, so your personal path is never committed:
   ```bash
   cp openbeast.conf.example openbeast.conf
   # edit: WEIGHTS_DIR=/mnt/nas/ai/weights   (NVMe, USB, NAS, ~ , or relative)
   ```
3. **`./weights/`** — an in-repo folder, used automatically if it exists
   (legacy; nothing above creates it). Do not
   create it on a box that already keeps its weights in `../weights`: it
   takes precedence.
4. **`../weights/`** — the default for a fresh clone with no `./weights`: a
   sibling folder next to the `openbeast` checkout. This is what
   `bootstrap.sh` creates and downloads into.

Paths accept `~` and may be relative (resolved against the repo root). If the
resolved directory is missing, the launch scripts tell you exactly how to set it.

## 3. Install Python dependencies

```bash
pip install --user --break-system-packages --require-hashes -r agents/requirements.lock
```

Installs `openai`, `mcp`, `fastapi`, `uvicorn`, `PyJWT`, `httpx` and the
`hf` CLI (`huggingface_hub`) — needed by the agent runner, the MCP server
(including long-running agent management), and the identity tool server
(`agents/openapi_tools.py`) that backs Open WebUI tool integration.

**The closure is hash-pinned.** `agents/requirements.txt` pins the seven direct
versions with `==`, which says nothing about the other ~36 packages that
actually get installed, nor about their *content* — `openai==X.Y.Z` accepts
whatever bytes an index serves under that name. `agents/requirements.lock`
(generated by `./scripts/pydeps.sh lock`) pins all 43 packages by sha256, so
`pip --require-hashes` refuses anything else; it is what `bootstrap.sh`,
`setup-client.sh` and CI install. **The install is strict by default:** when
the lock is stale against `requirements.txt`, missing, or cannot be satisfied
on this python, the installer stops and says why. `OPENBEAST_PIP_STRICT=0` is
the one opt-out — it then installs the version-only `requirements.txt`,
loudly — and it **never** applies to a hash mismatch, which is fatal under
every setting: that is the one event the lock exists to catch. (Before
2026-10-09 the fallback was the default and `OPENBEAST_PIP_STRICT=1` the
opt-in.)
`./scripts/pydeps.sh verify` says whether the lock is current;
`./start.sh doctor` reports it too.

## 4. Install frontends

### Oh My Pi (optional client terminal)

The managed binary supports Apple silicon and Linux x86-64 or ARM64.
After enrolling your device and running `scripts/setup-client.sh`, use
the client launcher from a trusted project directory.

```sh
openbeast-client omp install
openbeast-client omp doctor
openbeast-client omp --read-only
```

For interactive coding, run `openbeast-client omp`. You review edits,
commands and web requests by default. Try asking for a SearXNG search
with a link to the source. Use `--continue` in the same project with
the same rig and model to resume. Plain `omp` uses its own provider
settings. See [Oh My Pi](OMP.md) for vision, session metrics and
optional task helpers.

### OpenCode (terminal coding agent)

```bash
npm install -g "opencode-ai@$(sed -n 's/^OPENCODE_VERSION=//p' scripts/opencode.ref)"
```

The version is pinned in `scripts/opencode.ref` (2.3.2 today, what beast-den's
OpenCode service and the harness rows were built on), like the llama.cpp
commit in `scripts/llama.cpp.ref`; `./scripts/update.sh --opencode` moves an
older install to it and leaves a newer one alone. The vendor's `curl
https://opencode.ai/install | bash` installs whatever is latest that day.
`scripts/opencode-sessions.sh` drives opencode 1.x only and refuses on 2.x.
There is no offline (ark) path for OpenCode yet.

OpenCode reads `opencode.json` from the directory you launch it in. Our
`opencode.json` (committed in the repo root) wires up:
- The local llama.cpp server as an OpenAI-compatible provider on `localhost:8080`
- The catalogued models with their tuned context limits (models whose
  weights are absent from the reference rig are excluded — see
  [MODELS.md](MODELS.md) § What the opencode picker shows)
- The MCP tool server via stdio (auto-launched as a subprocess by OpenCode)

Run `opencode` from the repo root: the config is project-local, and its MCP
command is the relative path `agents/mcp_server.py`. Nothing on the rig writes
a global OpenCode config. To use the stack from other projects, copy the
`provider` and `mcp` blocks into `~/.config/opencode/opencode.json` and change
the MCP command to the absolute path of `agents/mcp_server.py`.

### Open WebUI (browser chat interface)

```bash
docker pull "$(grep -oE 'ghcr.io/open-webui/open-webui[^[:space:]]+' docker-compose.yml)"   # the pinned digest: v0.13.3
```

Open WebUI is configured by `docker-compose.yml` (in repo root). It:
- Runs in `network_mode: host` so it can reach `localhost:8080` (llama.cpp)
- Defaults to no login wall (`WEBUI_AUTH=false`) for local-only use — the
  full-tools demo works immediately. `scripts/setup-tailscale.sh` turns auth
  on (and RBAC tiers apply) when you expose the WebUI to your tailnet; see §7.
- Persists chat history to a Docker named volume (`open-webui-data`)
- Has its per-chat **tag and follow-up-suggestion generation switched off**
  by `configure-webui.sh` at every start (chat titles stay on): on a one-slot
  rig those two extra generations after every answer take the slot from your
  next turn. `WEBUI_BACKGROUND_TASKS=true` in `openbeast.conf` leaves
  WebUI's own switches alone — set it, restart, and re-enable them under
  Admin Settings → Interface
- Has a global **random seed filter** installed by `configure-webui.sh`
  (`agents/webui_functions/random_seed.py`, Admin Panel → Functions →
  "Random Seed"): every chat request that names no seed gets a fresh random
  one. Why: TensorFold (the spark-hydra server, DeepSeek or GLM) falls back to a *fixed*
  seed when a request has none, so **Regenerate** returned the same answer
  word for word. A seed set in the chat's Controls or the model's params
  still wins (reproducible on purpose); on llama.cpp, which already
  randomizes, nothing changes. Only WebUI chats pass through it — the eval
  runner and other clients never do. `WEBUI_RANDOM_SEED=false` in
  `openbeast.conf` switches it off at the next start

Available at http://localhost:3000 once the stack is running.

### SearXNG (private web search backend)

```bash
docker pull "$(grep -oE 'searxng/searxng[^[:space:]]+' docker-compose.yml)"   # the pinned digest
```

Used by the `web_search` MCP tool. Our `docker-compose.yml` mounts
`searxng/settings.yml` (committed in the repo) into the container with three
non-default settings:
- JSON format enabled (the stock image has only HTML, which breaks the MCP tool)
- Rate limiter disabled (for local use)
- Granian server bound to port 8888 (stock image defaults to 8080, which
  collides with llama.cpp)

The session-signing key is NOT in the mounted file — it's a per-install
random secret that the first `./start.sh` generates into `openbeast.conf`
(gitignored, mode 600) and injects via the `SEARXNG_SECRET` env var. If you
run `docker compose up` by hand, source `scripts/lib/conf.sh` first (with
`REPO_DIR` set to the repo root) or compose will refuse to start SearXNG.

No other manual config needed — the mounted file handles the rest.

## 5. Start the stack

**On an RTX 5090 the default model is Qwen4-35B-A3B abliterated
(OrcaRouter's Mix-33G GGUF) on llama.cpp at 262,144 context** since
2026-12-14: a second step after this one, [below](#rtx-5090-the-default-model-qwen4-35b-a3b-abliterated-mix-33g-on-llamacpp).
Inkling 2 Mini with SC117's abliteration on Basalt, the default from
2026-11-25 to 2026-12-14, is the rollback and the speed profile
([further below](#rtx-5090-the-rollback-and-speed-profile-inkling-2-mini-sc117-abliterated-on-basalt)).
`./start.sh` with an unset conf always serves the llama.cpp default of the
next paragraph, so a fresh box has a working model before the 33 GB Qwen4
weight is fetched.

The llama.cpp default model (the RTX 5090's fallback) is **Qwen3.8 27B Uncensored MTP Q5_K_M** (JonathanColetti
abliteration) — 140 tok/s at the full native 262K context, the fastest
uncensored config we ship and the roomiest default (4.76 GB free). It pins `-np 1` (an upstream MTP constraint: concurrent requests
serialize), so a multi-user rig wants `serve-qwen38-27b-uncensored-q5.sh`
instead — same weight file, MTP off, 6 slots back. Swap in any other model with
a single arg (below): the dense Qwen3.6-27B Q5 for top benchmarked accuracy, or
a 35B-A3B MoE when interactive speed matters more.

```bash
./start.sh                                       # default model (Qwen3.8 27B Uncensored MTP Q5) + identity tool server + Open WebUI + SearXNG
./start.sh serve-qwen-27b-q5.sh                  # dense 27B Q5 — top v4 SCORE (98.7%)
./start.sh serve-qwen-35b-a3b.sh                 # standard 35B-A3B MoE (30–50% faster tokens)
./start.sh serve-gemma-4-31b-q5.sh               # Gemma 4 31B
```

This launches:
1. **llama.cpp server** on port 8080 (OpenAI-compatible API)
2. **Identity tool server** on port 3001 (`agents/openapi_tools.py` — serves the
   19 MCP tools plus the WebUI-only `weather` as OpenAPI for Open WebUI, with per-user file shards, RBAC keys,
   and an audit trail)
3. **Open WebUI** on port 3000 (Docker container)
4. **SearXNG** on port 8888 (Docker container, used by `web_search`)
5. **configure-webui.sh** (auto-configures tool server + native function calling
   + system prompt for every detected model)
6. *(opt-in)* **agent-spawn router** on port 8088 — only when `AGENT_ROUTER=true`
   in `openbeast.conf`; the frontends then send chat through it
7. *(opt-in)* **beast-gate** on port 8090 — only when `EDGE_GATE=true` in
   `openbeast.conf` (`agents/edge.py`: the identity-aware inference edge for
   *remote* clients — per-device keys, an OpenAI-route allowlist, rate limits,
   audit). Local frontends are unaffected; it changes what the tailnet sees.
   See §8 and [BEAST_SLOT.md](BEAST_SLOT.md)

`start.sh` also creates `~/openbeast-files` (mode `0700`) — the private
workspace where files the chat model writes via the direct tools land
(configurable via `FILES_DIR` in `openbeast.conf`).

On first run, `configure-webui.sh` populates Open WebUI with:
- The identity tool server registered as an OpenAPI endpoint
- Native function calling mode for every model (required for Qwen tool use —
  the prompt-based default breaks with `<think>` tags)
- The system prompt (`system-prompt.md` + `system-prompt-tools.md`) written
  into each model's DB entry

OpenCode runs separately from the stack, **from the checkout** (its
`opencode.json` is project-local and starts the MCP server by the relative
path `agents/mcp_server.py`):

```bash
cd ~/openbeast         # the checkout, not another project directory
opencode
```

That config talks straight to llama-server on `localhost:8080`: it does not go
through the agent router or beast-hydra, and on a vLLM/TensorFold rig (any
`INFERENCE_URL` other than `:8080`) it has nothing to talk to. There, add the
provider entry `scripts/backends/use-model.sh` prints to
`~/.config/opencode/opencode.json`. To work in another project directory,
copy the `provider` and `mcp` blocks there with the absolute path of
`agents/mcp_server.py` (§ OpenCode above).

To stop everything:

```bash
./stop.sh
```

### RTX 5090: the default model, Qwen4-35B-A3B abliterated (Mix-33G) on llama.cpp

The RTX 5090's shipped default since 2026-12-14 (Max;
[DECISIONS-2026-12-14 §1](reports/DECISIONS-2026-12-14.md#1-qwen4-mix-33g-on-llamacpp-is-the-rtx-5090-default))
is Qwen4-35B-A3B abliterated in OrcaRouter's Mix-33G GGUF
(`orcarouter/Qwen4-35B-A3B-abliterated-GGUF` @ `b2a21ecd`, file
`Qwen4-35B-A3B-abliterated-Mix-33G.gguf`, 33.1 GB, sha256 `3f21677a…8811`,
pinned in `scripts/weights.registry`), served by llama.cpp at the repo's pin
(v1.1.1, `scripts/llama.cpp.ref`; the build §3 made) through
[`scripts/serve-qwen4-35b-a3b-abl-mix33g.sh`](../scripts/serve-qwen4-35b-a3b-abl-mix33g.sh)
with `AGENT_PROFILE=qwen4-best`. The shipped setup `Q4-T2-H11` scored
53/71, SCORE 75.7 on harness 11 (one seed). Its [five-seed estimate](RESULTS.md#v5-leaderboard--best-configuration-per-model)
is 54.2/71, SCORE 75.9. The board run `Q4-T2-J4-AL-H11` used four
concurrent evaluation units and added planning instructions. This setup serves one stream,
262,144 context, the in-file MTP head at 2 draft tokens, 290 tok/s decode
measured on the reference card. Any other GPU keeps the llama.cpp default
above. There is nothing to build: no container, no second engine.

**Read before switching: the card.** The rule for the reference card is
never past 30 GB (30,000 MiB). On the reference rig (switched 2026-12-14
21:10 PST) this script's launch peaked at 29,616 MiB with one
256,033-token prompt through the stack: 384 MiB of margin, with the desktop
session holding about 900 MiB of the card. That needs the script's `-ub
128`: at llama-server's default micro-batch the same launch reached 30,038
MiB while loading and a guard stopped it (the eval arm's sampled 29,560 MiB
missed that spike). It was not soaked (the owner waived the soak,
DECISIONS-2026-12-14). Serve it with nothing else on
the card: no ComfyUI, no second model, no bench. The n-gram embedding table
(11.5 GB of the file) is left on disk and read by row (`--load-mode mmap
--lazy-mode on -ot per_layer_token_embd=CPU`), so about 21.6 GB of weights
go on the card and the rest of the peak is the 262,144-token KV cache and
the MTP draft. If you want headroom or
speed more than this model, use the Inkling profile below (on Basalt
v0.7.3, the pin: a peak of 24,815 MiB at a 243K-token prompt, 469 / 287
tok/s code / prose on short prompts with thinking off; on v0.5.7, where its
board rows ran: 24,336 MiB over an eval arm, about 420 to 460 tok/s over
agent replies;
[speed report](reports/BASALT_V073_SPEED-2026-12-15.md)).

**Connected rig:**

```bash
./scripts/fetch-weight.sh Qwen4-35B-A3B-abliterated-Mix-33G.gguf   # 33.1 GB into WEIGHTS_DIR; size and sha256 checked against scripts/weights.registry
./scripts/engine.sh use default --dry-run     # on a 5090: llama, SERVE_SCRIPT=serve-qwen4-35b-a3b-abl-mix33g.sh
./scripts/engine.sh use default               # writes openbeast.conf (backup kept), restarts a running stack
# then one line in openbeast.conf, and a restart:
#   AGENT_PROFILE=qwen4-best
./stop.sh && ./start.sh -d
curl -s http://localhost:8080/v1/models       # lists qwen4-35b-a3b-abliterated-mix-33g (with the key, if LLAMA_API_KEY is set)
nvidia-smi --query-gpu=memory.used --format=csv   # after a long reply: stay under 30,000 MiB
```

`use default` refuses while the weight is not in `WEIGHTS_DIR` (the restart
would bring the stack back with no model); `--force` overrides. It writes
`SERVE_SCRIPT` even over a conf that names another serve script, and removes
Basalt's keys (`INFERENCE_URL`, `INFERENCE_MANAGED`, `INFERENCE_MODEL`,
`INFERENCE_SLOTS`, `ENGINE_PROFILE`) from a conf that had them. It does not
touch `AGENT_PROFILE`; it prints the line to set. On a conf that already
runs llama.cpp, `./start.sh serve-qwen4-35b-a3b-abl-mix33g.sh` serves the
model once without changing the conf. `use llama` (not `default`) keeps
whatever `SERVE_SCRIPT` the conf names.

**Closed rig (offline)**, per [the offline rule](#9-offline--air-gapped-install):

```bash
# on a connected machine with this checkout: one file, verified against the Hub's hash
./scripts/weights-download.sh https://huggingface.co/orcarouter/Qwen4-35B-A3B-abliterated-GGUF /media/usb/qwen4 \
  --include 'Qwen4-35B-A3B-abliterated-Mix-33G.gguf'
# on the rig
cp /media/usb/qwen4/Qwen4-35B-A3B-abliterated-Mix-33G.gguf "$WEIGHTS_DIR"/
./scripts/verify-weights.sh --file Qwen4-35B-A3B-abliterated-Mix-33G.gguf   # sha256 3f21677a… against scripts/weights.registry
./scripts/engine.sh use default        # then AGENT_PROFILE=qwen4-best, ./stop.sh && ./start.sh -d, as above
```

What the serve script passes, how that differs from the measured launch
(`serve.sh` adds `--kv-unified`, `--metrics` and a host-RAM prompt cache;
the KV type is named f16, as measured) and why there is no
`--reasoning-budget` in it: the script's header. The model's results and the
other Qwen4 builds that were measured:
[V5_QWEN4_RTX5090-2026-12-06.md](reports/V5_QWEN4_RTX5090-2026-12-06.md).

<a id="rtx-5090-the-default-model-inkling-2-mini-sc117-abliterated-on-basalt"></a>

### RTX 5090: the rollback and speed profile, Inkling 2 Mini (SC117 abliterated) on Basalt

The RTX 5090's shipped default from 2026-11-25 (Max;
[DECISIONS-2026-11-25 §7](reports/DECISIONS-2026-11-25.md#7-sc117s-abliterated-inkling-2-mini-is-the-rtx-5090-default))
to 2026-12-14, and since then its rollback and its speed profile (at one
stream against Qwen4's 290 tok/s and 29,616 MiB live: on Basalt v0.7.3, the
pin since 2026-12-15, 469 / 287 tok/s code / prose on short prompts with
thinking off and a peak of 24,815 MiB at a 243K-token prompt; on v0.5.7,
where its board rows ran, about 420 to 460 tok/s over agent replies and
24,336 MiB over an eval arm;
[speed report](reports/BASALT_V073_SPEED-2026-12-15.md)),
is Inkling 2 Mini with SC117's abliteration, as a Basalt NVFP4-MX8 pack
(`Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt`, sha256 `6eaa50d3…9b`,
19.6 GB), served by Basalt v0.7.3 (`fc721dec`, from 2026-12-15; v0.5.7 `400b411c` before it, kept as the rollback build) through
`scripts/engines/basalt.sh` (profile `inkling2-mini-sc117`) with
`AGENT_PROFILE=inkling-best`: the serve args and agent setup of board row
`INK-T2-SC117-H11` (52/71 scored, SCORE 74.8, single seed, five-seed
estimate 51.4/71, SCORE 71.2). The first run `INK-T2-SC117` scored
52/71, SCORE 73.1 on harness 9, within noise of the stock pack's 54/71
(`INK-T2-STOCK`). The launch uses a build of the pin **plus** the PR #632
patch (`scripts/engines/patches/`, DECISIONS-2026-11-24 §11), which that row
ran without ([ENGINES.md](ENGINES.md#basalt-the-rtx-5090-default)). From
2026-11-24 to 2026-11-25 the default was Basalt's stock pack (profile
`inkling2-mini-stock`, `jesdga/Inkling-2-Mini-Basalt` @ `c2afac3a`, sha256
`28ec7072…1b99`): still a profile, the rollback before it, below. Any other GPU keeps
llama.cpp. What you need beyond §1-§5: the NVIDIA Container Toolkit
([above](#gpu-in-docker-the-nvidia-container-toolkit); Basalt runs in a
container with `--gpus`), ~60 GB of free disk while the pack is built (the
release, a patched copy of it and the pack; ~20 GB after) and ~4 GB for the
env image.

**Basalt's default pack is built, not downloaded.** No Hub repo has it: it is
Thinking Machines' release with SC117's 20 edited attention-output matrices
written in (read as bytes from SC117's Strata pack), converted by Basalt's own
converter. [`scripts/engines/inkling-sc117-pack.sh`](../scripts/engines/inkling-sc117-pack.sh)
does it offline from three pinned downloads, checks every input and output
hash, and prints `OK` with the pinned sum
([report §2](reports/V5_INKLING2_MINI_SC117-2026-11-25.md#2-how-the-pack-was-made)).
It needs `zstd` and docker (the converter runs in the Basalt env image,
`--network none`).

**Connected rig** (the build pulls the CUDA base image by digest and the
Ubuntu packages from one archive snapshot; the compile itself runs with no
network):

```bash
./scripts/engine.sh install basalt                          # source @ fc721dec (v0.7.3) + its #588 patch, env image, offline compile; pins ENGINE_PIN_BASALT
# the three inputs of the SC117 pack (about 59 GB of downloads; keep them for a rebuild or delete them after),
# each pinned to its commit and verified against the Hub's hash; every DEST is a new folder (the downloader
# never writes another repo or revision into one that already holds a download)
./scripts/weights-download.sh https://huggingface.co/thinkingmachines/Inkling-2-Mini/tree/b85c3cfa615fc413cc9af3379f491b963f3b586a /data/ink/release
./scripts/weights-download.sh https://huggingface.co/strata-engine/Inkling-2-Mini-Strata/blob/04996a1e2c45009b6a04f2af126cb6bdb2ba3587/Inkling-2-Mini-SQ-20.strata /data/ink/strata-official
./scripts/weights-download.sh https://huggingface.co/SC117/Inkling-2-Mini-abliterated-Strata/blob/ae324ac3676b97a3f67b475ffc2534c7521ff7c4/Inkling-2-Mini-SQ-20-abliterated.strata /data/ink/sc117
# the transplant and the conversion, offline (BASALT_TREE: a git checkout of basalt at 400b411c, v0.5.7: its converter reproduces the pinned pack byte for byte; v0.7.3 serves it unchanged)
./scripts/engines/inkling-sc117-pack.sh /data/ink/release /data/ink/strata-official/Inkling-2-Mini-SQ-20.strata \
  /data/ink/sc117/Inkling-2-Mini-SQ-20-abliterated.strata BASALT_TREE /data/ink/work "$WEIGHTS_DIR"
./scripts/verify-weights.sh --file Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt   # sha256 6eaa50d3… against scripts/weights.registry
./scripts/engine.sh use basalt --profile inkling2-mini-sc117 --dry-run   # basalt, loopback :8080 (`use default` on a 5090 is Qwen4 since 2026-12-14)
./scripts/engine.sh use basalt --profile inkling2-mini-sc117             # writes openbeast.conf (backup kept), restarts a running stack
# then one line in openbeast.conf, and a restart:
#   AGENT_PROFILE=inkling-best
./stop.sh && ./start.sh -d
./scripts/backends/conformance.sh --url http://127.0.0.1:8080 --model inkling-2-mini   # key: LLAMA_API_KEY in the env
```

`use basalt` with no `--profile` keeps the profile `openbeast.conf` names
(`ENGINE_PROFILE=inkling2-mini-stock` on a rig switched on 2026-11-24) and
picks `inkling2-mini-sc117`, the adapter's default profile, when the conf
names none; `--profile` always wins. Until 2026-12-14 `use default` on a
5090 did this switch; it now selects Qwen4 (above).

**Closed rig (offline)**, per [the offline rule](#9-offline--air-gapped-install):

```bash
# on a connected x86_64 box with docker and this checkout
./scripts/engine.sh stage basalt --version v0.7.3 /media/usb/basalt      # bare repo of fc721dec + the env image (docker save) + MANIFEST (sha256, image id)
# the three weights-download.sh downloads above into /media/usb/ink/ (or build the pack there with the script and carry only the 19.6 GB pack)
# on the rig
OFFLINE=true ./scripts/engine.sh install basalt --from /media/usb/basalt  # commit vs the pin, Dockerfile hash vs this checkout, tarball sha256 + image id vs MANIFEST; compile with --network none
./scripts/engines/inkling-sc117-pack.sh /media/usb/ink/release … "$WEIGHTS_DIR"   # as above; or copy a built pack:
cp /media/usb/Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt "$WEIGHTS_DIR"/ && ./scripts/verify-weights.sh --file Inkling-2-Mini-SC117-abliterated-NVFP4-MX8.basalt
./scripts/engine.sh use basalt --profile inkling2-mini-sc117   # then AGENT_PROFILE=inkling-best, ./stop.sh && ./start.sh -d, as above
```

**Back to the stock pack** (the 2026-11-24 default; the rollback before SC117's):
`./scripts/fetch-weight.sh Inkling-2-Mini-NVFP4-MX8.basalt` (19.6 GB, or the
`scripts/weights-download.sh https://huggingface.co/jesdga/Inkling-2-Mini-Basalt/blob/c2afac3adb772e14d77b2ea2ac7068ad4460e932/Inkling-2-Mini-NVFP4-MX8.basalt DIR`
copy offline), then
`./scripts/engine.sh use basalt --profile inkling2-mini-stock` (the agent
setup stays `inkling-best`).

beast-ark also carries the Basalt source at the pin and the CUDA base image by
digest (`agents/ark/catalog.toml` entry `basalt`; [BEAST_ARK.md](BEAST_ARK.md)).

**Back to the default** (Qwen4, offline, instant once its weight is on
disk): `./scripts/engine.sh use default` and `AGENT_PROFILE=qwen4-best`.
**To the llama.cpp fallback** (Qwen3.8, offline, instant):
`./scripts/engine.sh use llama --serve-script serve-qwen38-27b-uncensored-mtp-q5.sh`
and `AGENT_PROFILE=qwen38-best`, then `./stop.sh && ./start.sh -d`. The full
switch and rollback steps, with what to check: [MODELS.md](MODELS.md#switching-the-rtx-5090-to-its-default-and-back).

## 6. Verify

- **Model server:** `curl http://localhost:8080/health` (returns `{"status":"ok"}`)
- **Identity tool server:** `curl http://localhost:3001/openapi.json | python3 -m json.tool | head` (lists all 20 tools, the 19 MCP ones plus `weather`; `curl http://localhost:3001/health` for liveness)
- **Open WebUI:** open http://localhost:3000 in a browser
- **SearXNG:** `curl 'http://localhost:8888/search?q=test&format=json' | head -c 200` (returns JSON results, not 403)
- **beast-gate** (only with `EDGE_GATE=true`): `curl http://127.0.0.1:8090/gate/health`
  — loopback callers are exempt from the device-key requirement; `"auth":"closed"`
  means no devices are enrolled yet (§8)
- **[beast-watch](BEAST_WATCH.md)** runs on the command center. With the stack
  running, use `./scripts/ext.sh enable dashboard` and
  `./scripts/ext.sh restart dashboard`, then open <http://127.0.0.1:3002/>.
  Check [phone access](BEAST_WATCH.md#on-a-phone) before publishing a port.
- **beast-slot discovery** (only with the dashboard extension enabled —
  `./scripts/ext.sh enable dashboard`): `curl http://127.0.0.1:3002/api/slot`
  — read-only JSON: loaded model, slots busy/total, context, service health
- **OpenCode:** run `opencode` from the OpenBeast checkout and select the `qwen*`/`heretic*` entry matching the model the rig is serving (llama-server on `:8080` only; on a vLLM/TensorFold rig use the `scripts/backends/use-model.sh` entry instead — see § 5)
- **Tool use:** `configure-webui.sh` attaches the tool servers to every model row, so a new chat in Open WebUI has tools without a per-chat toggle; ask something that needs one ("search the web for…")
- **Long-running agents:** ask the model to use `start_agent` to spawn a background agent, then `check_agent` to monitor
- **Health check:** `./scripts/healthcheck.sh` (services + GPU VRAM + slot usage; `--restart` to auto-recover)
- **Smoke test:** `./tests/test_smoke.sh` (end-to-end stack validation)
- **Eval harness:** `python3 evals/run_eval.py --list` (the task list; nothing runs), then one
  cheap live task: `python3 evals/run_eval.py --tasks 01_create_file --no-provision` (a minute or two;
  `--no-provision` reports missing eval toolchains instead of installing them). A bare
  `python3 evals/run_eval.py` is **not** a check: it runs the whole v5 suite (71 scored
  units over 34 base tasks, hours of GPU at one job) and provisions zig, rust, go and an
  eval venv first.
- **Optional, benchmark the rig:** a planned v5 profile of the served model is
  `python3 evals/profile.py --model <slug> --budget-h 4 --jobs 4`; size `--budget-h`
  to the host ([MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md) §2, [evals/README.md](../evals/README.md))
- **Log rotation (automatic on systemd):** `./start.sh` installs
  `openbeast-logrotate.timer` on every start where it is missing and a
  systemd `--user` manager is reachable — a daily user timer (no sudo) that
  applies `scripts/logrotate-openbeast.conf` to `stack.log`, every
  `*-audit.jsonl` and the extension logs in `.run/`, with `logrotate` if it is
  installed and its own size rotation otherwise. A failed install only warns.
  Opt out with `LOGROTATE_AUTOINSTALL=false` in `openbeast.conf`; without a
  user manager (macOS, containers) run `./scripts/logrotate.sh --install`
  yourself where it applies, or those files grow without bound.
  `./start.sh doctor` warns when the timer is missing or disabled.
  `systemctl --user list-timers openbeast-logrotate.timer` shows it;
  `./scripts/logrotate.sh --uninstall` (or `scripts/uninstall.sh --go`)
  removes it.

## 7. Remote access (optional, recommended)

Everything binds `127.0.0.1` by default, so the stack is unreachable from
other devices until you join a tailnet (or explicitly opt back into LAN-open
binds with `BIND_HOST=0.0.0.0`). Verified end-to-end 2026-07-07; the whole
flow is ~5 minutes.

**You need:** any Google/GitHub/Microsoft account for Tailscale's free plan
(100 devices, 3 users — plenty).

```bash
./scripts/setup-tailscale.sh
```

The script is idempotent (safe to re-run anytime) and stops for exactly two
browser moments, telling you precisely what to do at each:

1. **Tailnet login** — it prints a login URL; sign in with your SSO account.
   The machine joins as `beast` on a rig. Set `TS_HOSTNAME=<name>` in
   `openbeast.conf` (or the env) to choose another; a DGX Spark has no default
   and refuses to join until it is set. The name is used only for the first
   join: an already-joined machine is never renamed (the script prints a note
   with the `tailscale set --hostname=` command when the two differ).
2. **Two one-time tailnet toggles** — on first setup it sends you to
   <https://login.tailscale.com/admin/dns> to enable **MagicDNS** and
   **HTTPS Certificates**, then waits and continues automatically once you
   flip them. (The cert-transparency warning on the HTTPS toggle is
   expected: machine *names* become publicly logged, the services behind
   them stay tailnet-only.)

It finishes by printing your permanent URLs — the WebUI always, inference
when it is gated, keyed or acknowledged open (the note below the table), plus
one for each opt-in publish flag:

| URL | What | Published by |
|---|---|---|
| `https://beast.<tailnet>.ts.net` | Open WebUI (chat) | always |
| `https://beast.<tailnet>.ts.net:8443/v1` | OpenAI-compatible API | with `EDGE_GATE=true`, or `LLAMA_API_KEY`, or `--i-accept-open-inference` |
| `https://beast.<tailnet>.ts.net:8889` | SearXNG, for a client's `web_search` | `--publish-searxng` |
| `https://beast.<tailnet>.ts.net:8444/api/slot` | beast-slot discovery (what the rig is actually serving) | `--publish-slot` |
| `https://beast.<tailnet>.ts.net:8445` | beast-chat — the console for the rig's own agents and jobs; with `BEAST_DEN=true`, also beast-den's persistent terminals | `--publish-chat` |
| `https://beast.<tailnet>.ts.net:8446` | beast-artifact — the gallery and every page the model publishes | `--publish-artifact` |
| `https://beast.<tailnet>.ts.net:8447` | ntfy push notifications for beast-chat (needs `./scripts/ext.sh enable ntfy`) | `--publish-ntfy` |

`:8447` is ntfy's port by default. On the reference rig and spark-1 the
status dashboard is mounted on `:8447` by hand instead
([BEAST_SLOT.md](BEAST_SLOT.md)), and `setup-tailscale.sh --publish-ntfy`
refuses while the dashboard holds the port: on such a host, set
`NTFY_TS_PORT=8448` in `openbeast.conf` so ntfy is published on its own port
([extensions/ntfy/README.md § Port clash](../extensions/ntfy/README.md#port-clash-spark-1-and-the-rig-keep-the-dashboard-on-8447)),
or move the dashboard off `:8447` first.

The opt-in ones are for client devices (§8) and for a phone: watching and
steering the rig's sessions, and reading published pages. `--publish-chat`
needs `BEAST_CHAT=true` or it serves 502s (`doctor` reports that as a
failure); reads need your tailnet login on `CHAT_OPERATORS` (unlisted → 404,
and an empty list means every login on the tailnet can read every session),
while sending a message, stopping or starting an agent additionally needs a
device key enrolled with the `chat` scope (`./scripts/clients.sh enroll phone
--scope chat`) — starting an agent is a shell on the rig
([`BEAST_CHAT.md`](BEAST_CHAT.md)). beast-den (`BEAST_DEN=true`, off by
default) rides the same port with no publish step of its own: reading a
terminal needs a device key with `den-read` or `den`, typing into one needs
`den`, which `chat` never implies ([`BEAST_DEN.md`](BEAST_DEN.md)). `--publish-artifact` needs `BEAST_ARTIFACT=true` or it serves 502s;
reads are gated on your tailnet login against `ARTIFACT_OPERATORS` (unlisted →
404), and **publishing stays loopback-only**, so a phone can view a page and
never create one (pin, share, tag or delete it only with a device key enrolled
with `--scope artifact`). Pages the rig publishes — the CLI, campaigns,
background agents — are owned by the rig itself, and the first
`ARTIFACT_OPERATORS` entry (or `ARTIFACT_ADMINS`) administers them. **Leave
`ARTIFACT_OPERATORS` empty (and `CHAT_OPERATORS`, its fallback) and no tailnet
login can open a private page the rig published, your phone included** — any identified login can still read
pages marked `tailnet`, and `artifact.sh publish` warns about it every time.
Set `ARTIFACT_OPERATORS=you@example.com` before you publish the port.
`--publish-slot` needs the
dashboard extension (`./scripts/ext.sh enable dashboard` + a restart) or it
serves 502s; it mounts *only* `/api/slot`, so the dashboard page and
`/api/status` stay rig-local. Every `--publish-*` has an `--unpublish-*`
twin (`--unpublish-searxng`, `--unpublish-slot`, `--unpublish-chat`,
`--unpublish-artifact`, `--unpublish-ntfy`), and the script ends by printing the full mount table
(port, surface, published or not) so the whole published footprint is visible
at a glance.

> **`:8443` is published only when something guards it, or you say so.**
> On a fresh install — no gate, no key — `setup-tailscale.sh` prints three
> choices and leaves inference **unpublished**:
>
> 1. **Per-device keys (recommended).** Set `EDGE_GATE=true` in
>    `openbeast.conf`, restart the stack, enroll each device with
>    `./scripts/clients.sh enroll <id>`, and re-run `setup-tailscale.sh`.
>    `:8443` then points at **beast-gate** (`:8090`): per-device keys, an
>    OpenAI-route allowlist, rate limits, and an inference audit trail.
> 2. **One shared key.** Set `LLAMA_API_KEY=<secret>`, restart, re-run.
>    `:8443` maps straight at llama-server behind that key.
> 3. **Open on purpose.** Re-run with `--i-accept-open-inference`, which is
>    recorded as `ALLOW_OPEN_INFERENCE=true` in `openbeast.conf`.
>
> Raw llama-server (choices 2 and 3) publishes its *whole* route table, not
> just chat: `/slots` and `/props` (other sessions' metadata), `POST
> /lora-adapters` (global model mutation), `GET/DELETE /v1/stream/<id>`,
> `/infill`, `/metrics`. Keyless, that is fine only on a tailnet you fully
> own. **Upgrading an older rig:** a re-run with none of the three takes an
> existing raw `:8443` mount *down*, and `doctor` FAILs a keyless one until
> you choose. The script prints which state it published.
> → [`BEAST_SLOT.md`](BEAST_SLOT.md)

### Post-setup (one time, ~3 minutes)

1. Restart the stack so the loopback binds + WebUI auth take effect:
   `./stop.sh && ./start.sh`. If the stack was running when you ran
   `setup-tailscale.sh`, the script did **not** publish the WebUI (`:443`) —
   the running container still had auth off, which would have made every
   tailnet device an admin. It does not publish a stopped WebUI either: the
   default admin password can only be checked (and retired) on a WebUI that
   answers. Re-run `./scripts/setup-tailscale.sh` after the restart, once the
   WebUI is up, to publish it.
2. **Your admin account.** Any install that ever started with the default
   `WEBUI_AUTH=false` already has one: Open WebUI created `admin@localhost`
   as admin with its built-in password `admin`. The first auth-on start (and
   `setup-tailscale.sh`) rotates that password to a random one and saves it
   in `openbeast.conf` as `WEBUI_ADMIN_EMAIL=admin@localhost` /
   `WEBUI_ADMIN_PASSWORD=…` (the file is 0600); read it there to log in, then
   change it or create your own admin in Admin Panel → Users. New signups
   land as `pending` — the "first signup becomes admin" rule only applies to
   a WebUI database that has never had a user.
3. If you use a different admin account, put its credentials in
   `openbeast.conf` (`WEBUI_ADMIN_EMAIL` / `WEBUI_ADMIN_PASSWORD`) so
   `scripts/configure-webui.sh` can keep applying tool-server config on
   restarts. (It then saves the rotated built-in password as
   `WEBUI_DEFAULT_ADMIN_PASSWORD` instead of touching yours.)

### Add your devices (each ~1 minute)

- **Phone:** install the Tailscale app → sign in with the same account →
  open `https://beast.<tailnet>.ts.net` → browser menu → "Add to Home
  Screen". Open WebUI is a PWA — it installs like a native chat app and
  works anywhere you have signal, home or abroad.
- **Laptop:** install Tailscale ([tailscale.com/download](https://tailscale.com/download)),
  sign in, done — the WebUI URL works in any browser.
- **Coding agent from anywhere:** point OpenCode (or any OpenAI-compatible
  client) at the API URL. In `opencode.json`, use
  `"baseURL": "https://beast.<tailnet>.ts.net:8443/v1"` — full agent
  against your home GPU from a cafe. With the gate or a shared key in front
  (above), the client presents its key as the bearer.

### Verify the security boundary

- From a device **off** your home network (phone hotspot):
  `curl https://beast.<tailnet>.ts.net:8443/v1/models` → model list (add
  `-H "Authorization: Bearer <key>"` when the gate or `LLAMA_API_KEY` is on;
  without it the answer is 401).
- Same URL with Tailscale disconnected on that device → connection fails.
  That failure is the proof the perimeter works.
- `./scripts/healthcheck.sh` — the report includes a Tailscale row (and a
  beast-gate row when `EDGE_GATE=true`).
- Optional: `nmap <this-machine's-LAN-IP>` from a LAN device — ports 3000,
  8080, 3001, 8888, 8090, 3002 all closed. Everything is loopback-bound;
  devices arrive through the tailnet, never a raw LAN IP.

With `EDGE_GATE=true`, two more checks — both from a tailnet device:

- `curl https://beast.<tailnet>.ts.net:8443/v1/models` with **no** bearer →
  **401**. The gate fails closed: an empty device registry never means
  "everyone is welcome".
- `curl https://beast.<tailnet>.ts.net:8443/slots` → **404**, with or without a
  valid key. Counter-intuitive but correct: 404 (not 403) is the *success*
  signal — a blocked route must not exist for remote callers, so they learn
  nothing about what the rig runs. Same for `/props`, `/lora-adapters`,
  `/v1/stream/<id>`, `/infill`. The five allowed paths are `/health`,
  `/v1/models`, `/v1/chat/completions`, `/v1/completions`, `/v1/embeddings`.

See [REMOTE_ACCESS_PLAN.md](REMOTE_ACCESS_PLAN.md) for the full design
rationale (why Tailscale, the Headscale escape hatch, what's deliberately
out of scope) and the README "Remote access" section for day-to-day usage.

## 8. Install a client device (optional)

A browser or a bare `baseURL` gets you chat. **Client mode** gets you the whole
thing on a second machine: OpenCode plus the full tool arsenal running
*locally* — `bash`, `read_file`, `edit_file`, spawned agents all act on the
**client's** disk — while inference streams from the rig. The machine boundary
is one OpenAI-compatible HTTP call.

**Data flow, stated plainly:** file contents the client's agent *reads* are
sent to the rig as model context — the model must see data to reason about it.
Both machines are on your tailnet, so the promise is **"nothing leaves your
tailnet"**, not "nothing leaves this machine".

**On the client you need:** macOS or Linux (Windows/WSL2 untested), Tailscale
installed and signed in to the same tailnet, Python 3.11+, and
[OpenCode](https://opencode.ai) (the script writes its config either way, but
you need the binary to use it). The preflight checks all of these and changes
nothing if any fail.

### Rig side first

```bash
./scripts/ext.sh enable dashboard          # the slot API lives in the dashboard
./stop.sh && ./start.sh                    # picks up the extension
./scripts/setup-tailscale.sh --publish-searxng --publish-slot
```

Neither flag is required — without `--publish-searxng` the client's
`web_search` has no backend (use `--no-search` or `--local-search` below), and
without `--publish-slot` the client just can't see what model the rig has
loaded. Both are cheap; publish them.

If you enabled **beast-gate** (§7), enroll the device **before** you install
the client:

```bash
./scripts/clients.sh enroll laptop-air --label "MacBook Air"
```

It prints the key exactly once — only its SHA-256 is stored, and nothing on
the rig can print it again (lose it and you `rotate`). Enrollment is
hot-reloaded, so no restart is needed. **Do it first:** the gate fails closed,
so until at least one device is enrolled every remote request is a 401. The
client installer tells these apart: a 401/403 stops it before anything is
written and names the missing or refused key; nothing answering says
"not published on :8443" with the rig-side command; a 502/503/504 says the
rig is published but not serving. Also:
`clients.sh list|show|revoke|unrevoke|rotate|remove`.

### Client side

```bash
git clone https://github.com/MaximilianKhan/openbeast && cd openbeast
./scripts/setup-client.sh                  # auto-detects the tailnet peer named 'beast'
```

Auto-detect only considers peers under **your own** MagicDNS suffix — a node
named `beast` that was shared in from another tailnet is never picked, and a
`beast` owned by a *different* user of your tailnet (or a tagged node) is
used only after you confirm it, key or no key. When a key is given and the
host was auto-detected, the installer asks you to confirm the host on a
terminal and refuses without one; pass `--host` to name the rig yourself.
A key stored by an earlier install is re-sent only to the rig it was stored
for: re-running with a different `--host` drops it (pass `--api-key-stdin`
for the new rig). On a miss it lists the peers it can see. The install
is hash-pinned and strict like the rig's (`OPENBEAST_PIP_STRICT=0` opts out,
§3).

You can also fetch just `scripts/setup-client.sh` and run it — it makes its own
slim checkout. Flags:

| Flag | What |
|---|---|
| `--host <fqdn>` | rig's tailnet FQDN — for a second rig, or a `TS_HOSTNAME` other than `beast` |
| `--api-key <key>` | the enrolled device key (or the rig's `LLAMA_API_KEY`); also read from `$OPENBEAST_API_KEY` |
| `--api-key-stdin` | the same key, read from stdin (a hidden prompt on a terminal) so it never appears in `ps`; preferred on a shared machine |
| `--name <rig>` | the name this rig gets in the client's rig registry (default: the key file's name minus `-gate`, else the host's first label) |
| `--no-search` | skip search wiring entirely |
| `--local-search` | run SearXNG in a container on the client instead of using the rig's `:8889` (needs Docker Desktop/Engine with the compose plugin) |
| `--wheelhouse <dir>` | install the pinned Python deps from a wheelhouse made by `scripts/pydeps.sh wheelhouse <dir>` on a connected box, with no package index contacted; also read from `$OPENBEAST_WHEELHOUSE` |
| `--in-place` | run the client straight from this checkout instead of from its own copy: for developing OpenBeast itself (opencode then runs your working tree). Not usable on macOS from `~/Documents`, `~/Desktop`, `~/Downloads`, iCloud Drive or an external volume |
| `--uninstall` | remove everything below |
| `--purge-logs` | with `--uninstall`: also delete the agent transcripts an in-place install left in `agents/logs/` |

Offline: copy a checkout to the client, run the installer from inside it
with `--wheelhouse <dir>`; see
[BEAST_APPS.md § Offline client](BEAST_APPS.md#offline-client).

What lands on the client:

- `~/.openbeast-client/` — the client's own copy of the code
  (`~/.openbeast-client/repo`: a slim checkout of `agents/ skills/ scripts/
  searxng/`) and an isolated venv with the pinned deps. Run from a full clone,
  the installer makes that copy from the clone's checked-out commit, with no
  network; the clone itself is never what opencode runs, so it can live
  anywhere, be moved or be deleted. Uncommitted changes are not copied
  (`--in-place` runs the working tree instead). Work done inside the copy
  is kept: a re-run refuses to move a copy that has uncommitted edits, or
  a commit that neither the clone nor its upstream has, and says so
  (push or drop it there first). Why a copy: on macOS a
  background process, which is what starts the tool server, is denied
  `~/Documents` and similar folders, so a client run from a clone there loses
  its tools with "Operation not permitted". A client installed before this
  (2026-11-27) moves to the copy at its next `openbeast-client update`.
  The venv's `python3` is a link to the interpreter it was built with (on a
  Mac, usually Homebrew's `python@3.13`). If Homebrew removes that formula
  (`brew autoremove` or `brew cleanup` once nothing else depends on it), the
  link dangles: opencode reports `openbeast-tools` failed with `NotFound:
  ChildProcess.spawn`, and autosync stops updating the model list.
  `openbeast-client status` names the cause and prints the fix: `brew install
  python@3.13 && openbeast-client update` (installed on request, autoremove
  then keeps it), or re-run `setup-client.sh`, which rebuilds the venv.
  Restart opencode afterwards (`opencode service restart`).
- `~/.openbeast-client.env` (mode 0600) — the rig URLs and, if keyed, the bearer.
- A **non-clobbering merge** into `~/.config/opencode/opencode.json`: the
  `openbeast-rig` provider pointed at `https://<rig>:8443/v1`, the full model
  list, and the tool server as a **stdio subprocess** — no daemon, no open
  port, it dies with OpenCode. The id is deliberately `openbeast-rig`, not
  `llama-cpp`: the checkout's own `./opencode.json` ships a `llama-cpp` provider
  at `localhost:8080`, and running `opencode` from inside the repo would let
  that project config shadow a same-id global one (an instant "Unable to
  connect"). Your existing config is preserved; `--uninstall` removes only our
  entries. (Chmod'd 600 when it holds a key.)
- `~/.openbeast-client/prompts/` — copies of `system-prompt.md` and
  `system-prompt-tools.md`, listed first in the `instructions` of
  `~/.config/opencode/opencode.json`, so every opencode session on the client
  loads them. They are re-copied by `openbeast-client use`, `rig add`,
  `refresh-config` and `update`.
- `~/.local/bin/openbeast-client` — a symlink to `scripts/client.sh`. The
  directory is created if missing; when it isn't on `PATH` (the macOS default)
  the installer prints the exact line to add.
- **autosync**, on by default: a launchd agent on macOS (a systemd user timer
  on Linux) that checks the active rig every 30 s and re-syncs
  `opencode.json` when the rig switches models, so the model name and context
  window follow (`openbeast-client autosync status|run|uninstall`; log in
  `~/.openbeast-client/autosync.log`). `OPENBEAST_AUTOSYNC=0` at install
  skips it; then run `openbeast-client refresh-config` after a rig switches.

Choose [Oh My Pi](#oh-my-pi-optional-client-terminal) or run
`cd <any project> && opencode` and pick an `openbeast-rig` model — the
model you pick must be the one the rig is actually serving.

### The client CLI

```bash
openbeast-client status        # client doctor + live beast-slot view
openbeast-client agent "task"  # CLI agent HERE, thinking on the rig
openbeast-client search up     # local SearXNG lifecycle (--local-search only)
openbeast-client update        # refresh the checkout + pinned deps (offline: --no-pull --wheelhouse <dir>)
openbeast-client rigs          # every registered rig, reachable or not; * = active
openbeast-client use <rig>     # switch the active rig (env + opencode.json, atomically)
openbeast-client rig add <name> --host <fqdn>   # register another rig (below)
openbeast-client limits        # the reply cap in force; output-limit <tokens|16k|default> [rig] changes it (LIMITS.md)
openbeast-client relocate      # move a client that runs from a clone to its own copy
openbeast-client refresh-config   # re-sync the OpenCode model catalog from the active rig
openbeast-client autosync status  # the 30 s model follower (install|uninstall|status|run)
openbeast-client uninstall
```

**Several rigs** (e.g. `beast` and the `spark-hydra` pair): install once, then
`openbeast-client rig add <name> --host <fqdn> --api-key-stdin < <key file>`
per extra rig and `openbeast-client use <name>` to switch. OpenCode gets one
provider per rig (`openbeast-<name>`) next to `openbeast-rig`, the active one,
so each session can pick its rig. The full flow, and the end-to-end check
`scripts/client-e2e.sh`: [SPARK_HYDRA.md § F2](SPARK_HYDRA.md#f2-client-mode-one-or-several-rigs).

`status` is the one to run first: it checks the env file, venv packages,
tailscale, the rig's `/health` **and** `/v1/models` (so a wrong or revoked key
surfaces here instead of mid-conversation), beast-slot discovery, search, and
the OpenCode wiring.

### Uninstall

```bash
./scripts/setup-client.sh --uninstall     # or: openbeast-client uninstall
```

Removes `~/.openbeast-client`, the env file, the symlink, our `opencode.json`
entries (the two `instructions` entries included), the autosync job, and the
local SearXNG container if there is one.

The full architecture — the discovery contract, what `:8443` grants and
doesn't, beast-gate's controls, keyed mode, and the two-machine verification
walkthrough — is in **[BEAST_SLOT.md](BEAST_SLOT.md)**.

### If `openbeast-client` isn't found

`~/.local/bin` is not on `PATH` by default on macOS. The full path always works:

```bash
~/.openbeast-client/repo/scripts/client.sh status
```

To get the short command, add the directory (the installer prints the exact
line for your shell) and open a new terminal:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zprofile   # zsh (macOS default)
```

**Note the two scripts**: `setup-client.sh` *installs* (takes flags like
`--host`), `client.sh` *operates* (takes subcommands like `status`). Typing a
subcommand at the installer prints a redirect rather than a bare error.

### Uninstall and clean reinstall

```bash
./scripts/setup-client.sh --uninstall           # tear down
./scripts/setup-client.sh --host <rig-fqdn>     # reinstall fresh
```

Re-running the installer over an existing install is idempotent, so a full
cycle is only needed for a genuinely clean slate — a rebuilt venv, or after
changing which Python you use.

Uninstall removes `~/.openbeast-client`, the env file, the CLI symlink, our
`opencode.json` entries (the `instructions` entries that point into
`~/.openbeast-client/prompts/` included; any foreign keys are left
untouched), and the `--local-search` container. It deliberately leaves **your git checkout** and,
for in-place installs, **agent transcripts** in `agents/logs/` — those contain
prompts and file contents, so they are named in the output rather than deleted
silently. `--purge-logs` deletes them, and refuses to run against a rig
checkout. Full detail: [BEAST_SLOT.md](BEAST_SLOT.md).

## 9. Offline / air-gapped install

> **Lost the internet on an installed rig (power outage, router dark)?** That
> is not this section: see [BEAST_ISLAND.md](BEAST_ISLAND.md). The stack
> handles it at runtime by itself (`ISLAND=auto`), or start it with
> `./start.sh -d --offline`. This section is for a box that **never** has
> internet.

An installed rig serves fine with no internet at all. What needs the network
is a **first install** — exactly four fetches: the llama.cpp source, the
Python wheels, the ~20 GB weight, and the two container images — and an
**update**. The offline path stages those four on a connected box, carries
them over on a stick, and tells the rig it has no route so every step that
cannot succeed is refused up front instead of stalling on a connect timeout
and being misdiagnosed as something local.

**On a connected box** (a machine with this repo checked out and a
`llama.cpp/` clone inside it — a GPU is not needed; without the clone the
source component is skipped and the manifest says so). It must be the **same
OS, CPU architecture and Python version as the rig**: the wheels and saved
images are the build box's own, so `install` refuses a bundle built on, say,
a Mac or an aarch64 Spark for an x86_64 rig — before placing anything.

```bash
./scripts/bundle.sh build /media/usb/openbeast --with-weights   # or --with-weights=A.gguf,B.gguf; --no-images / --no-source
./scripts/bundle.sh sign  /media/usb/openbeast --key ~/.ssh/openbeast-bundle   # optional but see below
./scripts/bundle.sh show  /media/usb/openbeast
```

`build` writes a `git archive` of `llama.cpp/` at its current commit, fills
`wheels/` with the exact artifacts the lock names (it runs
`pydeps.sh wheelhouse` for you), saves the digest-pinned images (the core two, plus every
`extensions/*/compose.yaml` fragment's, such as ntfy — install rewrites
whichever compose file runs each one, keeping a `.pre-bundle` copy), and —
only when asked — copies weights; every file is recorded with its sha256 in
`MANIFEST.json`, alongside the repo commit and the eval era. Weights are
opt-in because a 20 GB copy is a different operation from a 60 MB one, and
the manifest says they were skipped rather than leaving install to discover
it. `build` refuses to run under `OFFLINE=true` (a bundle is built where the
network is).

**Sign it.** `MANIFEST.json` proves the bundle did not change in transit; it
proves nothing about *who built it* — anyone who can write to the stick can
rebuild the manifest around their own payload, and every hash then verifies
perfectly. `sign` closes that with `ssh-keygen -Y` (keys you already have, no
CA, no PKI decision, no key material in this repo; the signature namespace is
`openbeast-bundle` so a signature made for some other purpose can never be
replayed as a bundle signature). The closed box then needs an allowed-signers
file — the same one-line-per-key format ssh and git use — which `sign`
prints the exact command for. Wheels and weights have a second line of
defence that lives in the repo, not the bundle (`requirements.lock`,
`weights.registry`: a swapped wheel or weight is refused even by a rebuilt
manifest) — for weights, only those with a real (non-`PENDING`) registry
row. An unpinned weight has only the manifest, so an **unsigned** bundle
will not place one, nor replace an existing file, unless you pass
`--allow-unpinned-weights`. Images and the source tarball have **only** the
signature, which is why it exists.

**On the air-gapped rig** (clone or copy the repo there first):

```bash
./scripts/bundle.sh verify  /media/usb/openbeast --key ~/.config/openbeast/allowed-signers
./scripts/bundle.sh install /media/usb/openbeast --key ~/.config/openbeast/allowed-signers
echo 'OFFLINE=true' >> openbeast.conf
./bootstrap.sh
./scripts/doctor.sh          # reports offline self-sufficiency
```

`verify` re-hashes everything the manifest claims and, with `--key`, checks
the signature against it (without `--key` it *says* the bundle is unsigned
rather than letting silence imply trust). `install` verifies again before
using anything, refuses on a mismatch, lays down `llama.cpp/` as a source
tree (no git history — `update.sh --llama` will say so; the build does not
care), installs the hash-pinned closure from `wheels/` with no index
contacted (after confirming the bundle's lock matches this checkout's),
loads the images, and places the weights, which are checked against
`scripts/weights.registry`. Images need one rewrite: `docker-compose.yml`
pins them by *registry* digest, which `docker save/load` does not carry, so
`install` rewrites the compose reference to the loaded image's content ID
(the original file is kept, so it is reversible).

**What `bootstrap.sh` does differently under `OFFLINE=true`:**

- `--preflight` does not probe the network, and its verdict names the four
  fetches as *refused*, not *unreachable* — you configured it.
- The llama.cpp build passes `-DLLAMA_USE_PREBUILT_UI=OFF` (that fetch
  stalled ~11 minutes before failing; the stack serves Open WebUI, not
  llama.cpp's bundled UI) and builds a source tree without `.git` as-is. No
  source at all is fatal, with the bundle command in the message.
- Python deps are installed **only** from a wheelhouse — `./wheels`,
  `./wheelhouse` or `$OPENBEAST_WHEELHOUSE` — via `pydeps.sh install --from`,
  audited against the lock; no wheelhouse is fatal. The index is never
  contacted. The **lock does not travel with the wheels**: `install --from`
  accepts only the lock committed in this git checkout, or one whose sha256
  you vouch for (`--lock-sha256`, or `OPENBEAST_LOCK_SHA256`, with the hash
  `pydeps.sh wheelhouse` printed on the connected box; a signed bundle
  vouches for it when installed with `--key`). A lock copied off the same
  stick as the wheels would let the stick vouch for itself.
- A missing weight is fatal with the copy-and-verify instructions; any
  registry weight works, not just the default (set `SERVE_SCRIPT` to match
  what you brought).
- The image pull is skipped; images already in the local store are used as
  they are. Without them the model API (`:8080`) and the tool server still
  work; Open WebUI and SearXNG do not.

Afterwards `./scripts/update.sh` keeps working offline: it skips pulls,
digest bumps and index queries, reports what is on disk (for the bundle's
`llama.cpp/`: "source snapshot, no git history"), and `--force`
rebuilds llama.cpp without a pull (the only way to rebuild when there is
nothing to fetch). To move Python pins on a closed box, regenerate the lock
on a connected one (`pydeps.sh lock`), commit it and bring that commit
here, bring a fresh wheelhouse, and `pydeps.sh install --from wheels`. `doctor` distinguishes "serves offline"
(every installed rig) from "can be *maintained* offline" (source, a current
lock, and a wheelhouse that covers it) and says which you have.

## Architecture notes

### Why an OpenAPI tool server instead of direct MCP?

Identity. Open WebUI forwards the signed-in user's identity headers to an
OpenAPI "External Tools" server, and the **identity tool server**
(`agents/openapi_tools.py`, port 3001) needs them: it reads them to shard
each user's files into their own workspace, enforce the RBAC profile keys,
and write an audit trail. It replaced the generic MCPO proxy (v1.1,
2026-07-09) because MCPO dropped those headers. It imports the same 19 tool
functions as `agents/mcp_server.py`, so the two surfaces can't drift.

History: the OpenAPI route was first chosen because Open WebUI v0.9.x's
native MCP Streamable HTTP client had a known bug (it sent incorrect HTTP
requests to MCP endpoints). That was not re-tested against the v0.13.3 pin;
the identity reason above stands either way.

### Why native function calling?

Open WebUI has two function calling modes:
- **Default (prompt-based):** Injects tool descriptions as XML in the prompt and
  asks the model to output JSON. Breaks with Qwen's thinking mode (`<think>` tags
  interfere with JSON parsing), causing the UI to hang after tool execution.
- **Native:** Sends the standard `tools` array in the API request. llama.cpp
  returns proper `tool_calls` in the response, and tool results go back as
  `role: tool` messages. This is the correct flow for Qwen on llama.cpp.

`configure-webui.sh` sets native mode automatically for all models.

### System prompt (soul file)

The system prompt is split into two files to support different frontends cleanly:

- **`system-prompt.md`** — Persona and operating principles (the "soul"). Applied
  to all frontends. Contains no tool references.
- **`system-prompt-tools.md`** — Tool-use guidance for our MCP tools. Used by
  Open WebUI, where the model needs to know about `edit_file`, `web_search`,
  `start_agent`, etc. by name, and by OpenCode in client mode.

OpenCode has its own built-in tool system with different names (`edit` vs
`edit_file`, `view` vs `read_file`). On the rig its project config loads
neither file; in client mode it loads both (below).

How each frontend uses them:

- **Open WebUI:** `configure-webui.sh` concatenates both files and writes the
  result into each model's database entry. Every new chat inherits it.
- **OpenCode on the rig** (the project `opencode.json`): not wired. It
  auto-loads `AGENTS.md` and injects its own tool schemas; add
  `"instructions": ["system-prompt.md"]` to your OpenCode config if you want
  the persona there.
- **OpenCode in client mode:** `setup-client.sh` copies both files to
  `~/.openbeast-client/prompts/` and lists them first in `instructions`;
  `openbeast-client use`, `rig add`, `refresh-config` and `update` refresh
  the copies ([BEAST_SLOT.md](BEAST_SLOT.md)).
- **agent.sh / runner.py:** Reads `system-prompt.md` and appends its own
  inline agent instructions with tool guidance.
- **Interactive chat:** Not injected automatically — pass it manually with
  `--system-prompt-file system-prompt.md` if desired.

To change the prompt, edit `system-prompt.md` and/or `system-prompt-tools.md`
and re-run `./scripts/configure-webui.sh` (or restart the stack). Changes take
effect on the next new chat.

### Why OpenCode uses stdio, not the identity tool server

OpenCode runs locally and launches the MCP server as a child process via stdio
(configured in `opencode.json`). This is simpler and faster than HTTP — no
intermediary needed. The identity tool server only exists to bridge the gap for
Open WebUI's HTTP-based tool server integration (and to add the per-user
identity layer WebUI accounts need).

## Troubleshooting

**Renamed the repo directory → `start.sh` dies with `Conflict. The container
name "/open-webui" is already in use`** — Docker Compose derives its project
name from the directory, so containers created under the old name conflict
with the new project (and `start.sh`'s cleanup then stops llama/the tool server too,
leaving only the old container running). The compose file now pins
`name: openbeast`, so this can't recur — but if you're recovering from a
rename that predates the pin:

1. `docker rm -f open-webui searxng` — containers are disposable; data
   lives in volumes.
2. Check for a forked data volume: `docker volume ls | grep open-webui-data`.
   If both `<oldname>_open-webui-data` and `openbeast_open-webui-data`
   exist, your chats/config are in the old one. Migrate:
   ```bash
   docker stop open-webui
   docker run --rm -v <oldname>_open-webui-data:/old:ro \
     -v openbeast_open-webui-data:/new alpine \
     sh -c 'rm -rf /new/* ; cp -a /old/. /new/'
   ```
3. Rerun `./start.sh`. Note: a database from the `WEBUI_AUTH=false` era has
   an `admin@localhost` **admin** account with Open WebUI's built-in password
   `admin`. Under `WEBUI_AUTH=true`, `configure-webui.sh` rotates it on start
   and saves the new one in `openbeast.conf` (`WEBUI_ADMIN_PASSWORD`, or
   `WEBUI_DEFAULT_ADMIN_PASSWORD` if the conf already names another admin).

**`llama-cli not found`** — llama.cpp isn't built or the build directory structure
changed. Rebuild and check that `llama.cpp/build/bin/llama-cli` exists.

**`cudaMalloc failed: out of memory`** — not enough VRAM. Either another process is
using the GPU, or the context length is too high. Override with a smaller context:

```bash
./scripts/run-qwen-27b-q5.sh -c 262144
```

See `REFERENCE.md` for measured VRAM at different context lengths. The OS/desktop
compositor uses ~2GB of GPU VRAM — always leave at least 2GB headroom.

**`hf: command not found`** — two causes: the CLI isn't installed (step 2
above), or — most common — pip installed it to `~/.local/bin`, which isn't on
your PATH. Fix: `export PATH="$HOME/.local/bin:$PATH"` (add to your shell rc).
Note: `huggingface-cli` is deprecated, use `hf` instead.

**`permission denied: ./start.sh`** — clone didn't preserve the executable bit.
Fix: `chmod +x start.sh stop.sh agent.sh scripts/*.sh tests/*.sh`.

**Open WebUI can't connect to model** — make sure the llama.cpp server is running
first (`./start.sh` handles this automatically). The Docker container uses host
network mode, so it reaches llama.cpp via `localhost:8080`.

**Tools don't work in Open WebUI** — check these in order:
1. Is the identity tool server running? `curl http://localhost:3001/openapi.json`
   should return JSON (`curl http://localhost:3001/health` for liveness).
2. Is the tool server configured? Admin Settings > External Tools should show
   "Local Tools (privileged)" and "Web Search (all users)" with URL
   `http://localhost:3001`.
3. Is native function calling enabled? Admin Settings > Models > [your model] >
   Advanced > Function Calling should be set to "Native."
4. Are the tools attached to the model? `configure-webui.sh` sets them on
   every model row by default, so no per-chat toggle is needed. If the
   model's entry under Admin Settings > Models shows no tools, re-run
   `./scripts/configure-webui.sh`; if they were switched off in this chat's
   integrations menu, turn them back on there.

If all else fails, re-run `./scripts/configure-webui.sh` and restart Open WebUI
(`docker restart open-webui`).

**`web_search` returns "SearXNG is not running"** — the SearXNG container is
crashing (check `docker ps` for restart count). Two known causes, both already
patched in our `docker-compose.yml` and `searxng/settings.yml`:
1. Granian binds to its default port 8080 (clashes with llama.cpp) unless
   `GRANIAN_PORT=8888` is set.
2. The stock `settings.yml` only enables `formats: [html]`, so JSON queries get
   403 Forbidden. We mount our own with `formats: [html, json]`.

If you ever upgrade the SearXNG image and these break again, see
`searxng/settings.yml` and the `searxng` service in `docker-compose.yml`.

**OpenCode shows no local models** — run `opencode` from the repo root, where
the project-local `opencode.json` lives. For other projects, copy its
`provider` and `mcp` blocks into `~/.config/opencode/opencode.json` with the
MCP command changed to the absolute path of `agents/mcp_server.py` (a copied
`opencode.json` keeps the relative path and the tool server will not start).
The llama.cpp server must be running on port 8080.

**Docker permission denied** — your user isn't in the `docker` group. Run
`sudo usermod -aG docker "$USER"` and either log out/in or run `newgrp docker`.
