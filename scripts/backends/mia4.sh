#!/usr/bin/env bash
# Run each role as a separate user service. See docs/MIA4.md.
set -euo pipefail
umask 077
if [[ -f "$(dirname "$0")/checkout" ]]; then
  cd "$(cat "$(dirname "$0")/checkout")"
else
  cd "$(dirname "$0")/../.."
fi
case ${MIA4_SLOTS-4} in 4|8|16) ;; *) exit 2;; esac
export OPENBEAST_REPO_DIR="$PWD"
export PORT=18080 LISTEN_ADDRS=127.0.0.1 FABRIC_MODE=ring DERISKED=1
# Keep the original four converted ranks. v1.10 changes its default to Blackfrost v2.
export HF_REPO=Blackfrost-Research/DeepSeek-V4.1-Flash-1214-DERISKED-FP8
export HF_REVISION=aa4197369d1c97db667bf5ae2f0cdd40b8489311
export API_KEY_FILE="$HOME/.config/mia4/api-key"
export INSTALL_CUDA_135=0 AUTO_DOWNLOAD=0 FORCE_PREPARE=0 SLOTS=${MIA4_SLOTS-4} BIG_SLOTS=${MIA4_SLOTS-4} MAX_CTX=1048576
export SESSION_MARGIN_GIB=8 SESSION_DISK=0 ATTIC=0 VISION=1 VISION_CACHE_MB=512
export VISION_MAX_IMAGES=50 VISION_MAX_ROWS=55000 VISION_MAX_ROWS_IN_FLIGHT=55000
export THINKING=1 PREDICTION=1 MAX_TOKENS=262144
case "${1:-}" in
  preflight|start|stop)
    cd "${MIA4_DIR:?Set MIA4_DIR to the prepared switchless recipe checkout}"
    [[ $(git rev-parse HEAD) == 277beedba39877b0e10c00121c728d6782bdf1d7 ]] || exit 1
    if [[ $1 == stop ]]; then exec ./stop.sh; fi
    [[ -s $API_KEY_FILE ]] || exit 1
    if [[ $1 == preflight ]]; then
      export DRY_RUN=1
      # shellcheck disable=SC1091
      source scripts/common.sh
      load_config
      weights_ready || { echo "Missing tokenizer or incompatible rank manifest" >&2; exit 1; }
      echo "Prepared ranks match $HF_REVISION"
      exit 0
    fi
    exec ./start-switchless.sh ;;
  gate|slot) ;;
  *) echo "usage: $0 preflight|start|stop|gate|slot" >&2; exit 2 ;;
esac
[[ -s .run/clients.json && -s $API_KEY_FILE ]] || exit 1
export OPENBEAST_BIND=127.0.0.1 OPENBEAST_INFERENCE_BACKEND=tensorfold
export OPENBEAST_INFERENCE_URL="http://127.0.0.1:$PORT" OPENBEAST_INFERENCE_SLOTS=$SLOTS
export OPENBEAST_LLAMA_UPSTREAM="$OPENBEAST_INFERENCE_URL"
OPENBEAST_API_KEY=$(<"$API_KEY_FILE")
[[ -n $OPENBEAST_API_KEY ]] || exit 1
export OPENBEAST_API_KEY
export EDGE_GATE=true OPENBEAST_EDGE_ALLOW_ANON=false OPENBEAST_EDGE_ALLOW_MEDIA_URLS=false
export OPENBEAST_EDGE_READ_TIMEOUT=3600 OPENBEAST_INFERENCE_THINKING=on
export OPENBEAST_MIA4=1 OPENBEAST_MIA4_TILES=1
if [[ $1 == gate ]]; then
  python3 -c 'from PIL import Image, ImageOps'
  exec python3 agents/edge.py
fi
exec bash extensions/dashboard/run.sh
