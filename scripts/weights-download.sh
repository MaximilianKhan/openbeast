#!/bin/bash
# weights-download: fetch a Hugging Face model's weights from a URL into one
# known folder, every file verified against the Hub's own hash.
#
#   scripts/weights-download.sh https://huggingface.co/ORG/REPO            # -> ~/Documents/weights/ORG/REPO
#   scripts/weights-download.sh https://huggingface.co/ORG/REPO ~/models/x # -> exactly ~/models/x
#   scripts/weights-download.sh URL --dry-run                              # what, how big, where; writes nothing
#   scripts/weights-download.sh --verify ~/Documents/weights/ORG/REPO      # re-hash, offline
#   scripts/weights-download.sh --help                                     # every URL form and option
#
# The one entry point for "download this model" on any OpenBeast machine (the
# Mac, the rig, either Spark). Re-running the same command resumes a broken
# download, or re-verifies a finished one. docs/WEIGHTS_DOWNLOAD.md
#
# Settings: WEIGHTS_DOWNLOAD_ROOT (default ~/Documents/weights), HF_TOKEN or
# HF_TOKEN_FILE for gated repos (else ~/.cache/huggingface/token if present),
# HF_ENDPOINT, OFFLINE. On a Spark, spark.env supplies them too.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=backends/lib.sh
source "$HERE/backends/lib.sh"
sp_backends_hub_env "$HERE/backends"
# OPENBEAST_PYTHON is the name every other entry point reads; OPENBEAST_PY
# (this script's old name) still wins when set, for compatibility.
PY="${OPENBEAST_PY:-${OPENBEAST_PYTHON:-python3}}"
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null ||
  { echo "Error: $PY is missing or older than 3.9 (set OPENBEAST_PYTHON)" >&2; exit 1; }
# The implicit fallback: the token `hf auth login` writes. huggingface_hub
# creates it with the process umask (often 0644), and the python helpers refuse
# any HF_TOKEN_FILE that group or others can read. A file we picked ourselves
# must not block a public download, so a too-open one is skipped with a
# warning. An HF_TOKEN_FILE the user set stays strict (refused, never skipped).
HF_CACHE_TOKEN="$HOME/.cache/huggingface/token"
if [[ -z "${HF_TOKEN:-}" && -z "${HF_TOKEN_FILE:-}" && -f "$HF_CACHE_TOKEN" ]]; then
  if "$PY" -c 'import os, sys; sys.exit(1 if os.stat(sys.argv[1]).st_mode & 0o077 else 0)' "$HF_CACHE_TOKEN"; then
    export HF_TOKEN_FILE="$HF_CACHE_TOKEN"
  else
    echo "Warning: $HF_CACHE_TOKEN is readable by group or others; not using it." \
         "Public repos still download; for a gated repo run: chmod 600 $HF_CACHE_TOKEN" >&2
  fi
fi
exec "$PY" "$HERE/backends/pylib/weights_download.py" "$@"
