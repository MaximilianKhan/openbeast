#!/usr/bin/env bash
# Regenerate scripts/video/requirements.lock from scripts/video/requirements.txt
# (online, any box with uv: the resolve is for the rig's target, not this box).
#
#   scripts/video/lock.sh
#
# The closure is resolved for CPython 3.12 on linux x86_64 from PyPI plus
# PyTorch's CUDA 12.8 index, wheels only (an sdist would run its build code
# during the resolve), and from nothing published after LOCK_DATE: a release
# from the last few days is the usual window for a hijacked upload, so move it
# on purpose, to a date at least 14 days old.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
LOCK_DATE="${LOCK_DATE:-2026-11-28}"
command -v uv >/dev/null || { echo "lock.sh: needs uv (https://docs.astral.sh/uv/)" >&2; exit 1; }
tmp="$(mktemp)"; trap 'rm -f "$tmp"' EXIT
uv pip compile requirements.txt -o "$tmp" --quiet --no-header \
  --python-platform x86_64-manylinux_2_28 --python-version 3.12 \
  --generate-hashes --only-binary :all: \
  --index-url https://pypi.org/simple --extra-index-url https://download.pytorch.org/whl/cu128 \
  --index-strategy unsafe-best-match --exclude-newer "$LOCK_DATE"
{
  echo "# GENERATED — do not edit. Regenerate: scripts/video/lock.sh"
  echo "#"
  echo "# beast-diffusion's engine venv: the closure of scripts/video/requirements.txt"
  echo "# for CPython 3.12 on linux x86_64, every file pinned by sha256. scripts/video.sh"
  echo "# installs it with pip --require-hashes --no-deps --only-binary :all:, so the"
  echo "# index (or a wheelhouse from \`video.sh stage\`) cannot substitute bytes."
  echo "#"
  echo "# resolver: $(uv --version | awk '{print $1, $2}'), wheels only, nothing newer than $LOCK_DATE"
  echo "# packages: $(grep -cE '^[A-Za-z0-9]' "$tmp")"
  echo
  cat "$tmp"
} > requirements.lock
echo "wrote scripts/video/requirements.lock ($(grep -cE '^[A-Za-z0-9]' requirements.lock) packages)"
