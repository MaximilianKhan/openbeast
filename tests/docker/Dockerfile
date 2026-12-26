# The Linux test image of the local merge gate: `scripts/gate.sh --linux`.
#
#   scripts/gate.sh --build-image            # build it (ONLINE), tagged
#                                            # openbeast-gate:<hash of this file, the lock, test.txt>
#   scripts/gate.sh --build-image --linux    # build, then gate the commit in it
#
# gate.sh builds from a small context holding only this file,
# agents/requirements.lock and .github/ci-requirements/test.txt, so the tag
# names exactly what is inside. Before this file the image (then
# `ob-review1116-test`) was defined nowhere: it existed on the one box that
# had built it, with unpinned toolchains, and the Linux half of the gate
# could not be rebuilt on a new Mac, a new Spark, or offline.
#
# WHAT IS PINNED. The base by digest (ubuntu 24.04, noble-20261120.1: python
# 3.12, the Sparks' python); the python closure by hash (agents/requirements.lock
# and CI's pytest pins, pip --require-hashes, in a venv first on PATH); zig
# 0.16.0 by sha256, the same hashes as evals/toolchains.lock and ci.yml
# (tests/test_ci_workflow.py pins all three agree). The apt packages are the
# Ubuntu archive's on the day of the build: GNU userland, shellcheck,
# util-linux flock, nftables, netplan, go, rust, gcc, node, as on CI's runner.
#
# OFFLINE. The build needs the network (apt, PyPI, ziglang.org). Build on a
# connected box of the target's CPU and carry the image:
#   docker save openbeast-gate:<tag> | gzip > openbeast-gate-<tag>.tar.gz
#   docker load < openbeast-gate-<tag>.tar.gz     # on the offline box
# Keep the archive beside the bundle on the ark drive (beast-ark carries
# docker itself, not this image). On Apple Silicon and the Sparks the image is
# arm64 Linux; on the rig, amd64.
ARG BASE=ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391
FROM ${BASE}

ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8 LC_ALL=C.UTF-8
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      bash ca-certificates coreutils curl diffutils file findutils gawk git gnupg grep \
      iproute2 jq less make openssh-client openssl procps sed sqlite3 tar tmux \
      util-linux xz-utils \
      python3 python3-pip python3-venv \
      shellcheck nftables netplan.io \
      gcc g++ golang-go rustc cargo nodejs \
 && rm -rf /var/lib/apt/lists/*

# zig 0.16.0, sha256-checked (evals/toolchains.lock rows linux-x86_64 and linux-aarch64).
ARG ZIG_VERSION=0.16.0
ARG ZIG_SHA256_X86_64=70e49664a74374b48b51e6f3fdfbf437f6395d42509050588bd49abe52ba3d00
ARG ZIG_SHA256_AARCH64=ea4b09bfb22ec6f6c6ceac57ab63efb6b46e17ab08d21f69f3a48b38e1534f17
RUN set -e; \
    case "$(uname -m)" in \
      x86_64) a=x86_64 s="$ZIG_SHA256_X86_64" ;; \
      aarch64) a=aarch64 s="$ZIG_SHA256_AARCH64" ;; \
      *) echo "no zig pin for $(uname -m)" >&2; exit 1 ;; \
    esac; \
    f="zig-$a-linux-$ZIG_VERSION.tar.xz"; \
    curl -fsSL --retry 3 -o "/tmp/$f" "https://ziglang.org/download/$ZIG_VERSION/$f"; \
    echo "$s  /tmp/$f" | sha256sum -c -; \
    tar -xJf "/tmp/$f" -C /opt; rm -f "/tmp/$f"; \
    ln -s "/opt/zig-$a-linux-$ZIG_VERSION/zig" /usr/local/bin/zig; \
    zig version

# The python closure, hash-checked, in a venv that is python3 on PATH.
COPY agents/requirements.lock /opt/gate-req/requirements.lock
COPY .github/ci-requirements/test.txt /opt/gate-req/test.txt
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/python -m pip install -q --require-hashes -r /opt/gate-req/requirements.lock \
 && /opt/venv/bin/python -m pip install -q --require-hashes --no-deps -r /opt/gate-req/test.txt \
 && /opt/venv/bin/python -c "import pytest, openai"
ENV PATH=/opt/venv/bin:$PATH

# Not root: tests of file modes (0600 confs, 0700 dirs) mean nothing to root.
# (useradd without -u: the base image's own `ubuntu` user already holds uid 1000.)
# The account is `user`, a generic name the privacy scan allows
# (evals/privacy_scan.py HOME_OK): its home is /home/user (WORKDIR).
RUN useradd -m -s /bin/bash user
USER user
WORKDIR /home/user
