#!/bin/bash
# beast-instinct FALLBACK scorer: Qwen3-0.6B-Q8_0 on llama-server, 127.0.0.1:8082.
#
# Decisions run on a FULL model (plan revision 2026-09-30): the rig's own
# primary now — the `rig-qwen4` binding on the 5090 default (Qwen4-35B-A3B
# abliterated Mix-33G; shadow-only until re-validated), `rig-27b` on the
# Qwen3.8 27B fallback — and Open-Jev-27B on its own GPU host next. This 0.6B
# only answers when the primary is skipped (its slot busy, the deadline, a
# failed identity probe) — it never outranks a full model. start.sh runs it
# when INSTINCT_SCORER=true. CPU only — CUDA_VISIBLE_DEVICES is emptied and
# -ngl 0, so it takes no VRAM from the primary. The weight is pinned in
# scripts/weights.registry (9465e63a…, 639,446,688 bytes); serve.sh checks its
# SIZE only, and the identity probe checks the served NAME and that the served
# file's registry row carries the binding's sha256 — nothing hashes the file
# itself, so the model_sha256 in decision_hash is the registry's claim.
#
#   -c 8192 -np 2   serve.sh adds --kv-unified, so BOTH slots see the full
#                   8192 tokens from ONE pool — never divide by -np.
#   -t              physical cores / 2 by default (INSTINCT_SCORER_THREADS);
#                   [HW] the ROUTER_SIDECAR_PLAN placement matrix decides.
#   key             .run/instinct-scorer.key (0600, minted here) reaches
#                   llama-server through its ENVIRONMENT (serve.sh exports
#                   LLAMA_API_KEY) — never argv.
#
# Refusals (fail closed):
#   * :8082 already held (pre-bind check — a squatter would BE the classifier);
#   * the scorer URL equals INFERENCE_URL (it would contend for the primary's
#     slot; the plan's launcher refuses that without --allow-primary, and this
#     one has no such flag — use a different port);
#   * a non-loopback host.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# weights.sh is sourced only AFTER --help and the refusals below: it exits
# when no weights directory exists, and a refusal must never depend on that.
# shellcheck source=lib/portown.sh
source "$SCRIPT_DIR/lib/portown.sh"

HOST="127.0.0.1"
PORT="${INSTINCT_SCORER_PORT:-8082}"
RUN_DIR="${INSTINCT_RUN_DIR:-$REPO_DIR/.run}"
KEY_FILE="${INSTINCT_SCORER_KEY_FILE:-$RUN_DIR/instinct-scorer.key}"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  sed -n '2,27p' "$0"
  exit 0
fi

# Extra arguments pass through to serve.sh, whose parser takes the LAST
# --host / -p it sees — so `--host 0.0.0.0` published the scorer on every
# interface (the non-loopback refusal above existed only in this header) and
# `-p 8080` skipped both port checks below, which ran against $PORT. The
# address is this script's to choose: INSTINCT_SCORER_PORT moves the port.
for _a in "$@"; do
  case "$_a" in
    --host|--host=*|-p|--port|--port=*)
      echo "Error: $_a is not accepted here — the scorer is loopback-only on \$INSTINCT_SCORER_PORT (default 8082); refusing" >&2
      exit 2 ;;
  esac
done

phys_cores() {
  local n
  n="$(lscpu -p=CORE 2>/dev/null | grep -v '^#' | sort -u | wc -l || true)"
  [[ "$n" =~ ^[0-9]+$ && "$n" -gt 0 ]] || n="$(nproc 2>/dev/null || echo 2)"
  echo "$n"
}
THREADS="${INSTINCT_SCORER_THREADS:-$(( $(phys_cores) / 2 ))}"
(( THREADS >= 1 )) || THREADS=1

# The scorer must never be the primary.
infer="${INFERENCE_URL:-${OPENBEAST_INFERENCE_URL:-http://127.0.0.1:8080}}"
infer_port="$(printf '%s' "$infer" | sed -nE 's#^https?://[^/:]+:([0-9]+).*#\1#p')"
infer_host="$(printf '%s' "$infer" | sed -nE 's#^https?://([^/:]+).*#\1#p')"
case "$infer_host" in localhost|127.0.0.1|::1|0.0.0.0) infer_host="127.0.0.1" ;; esac
if [[ "$infer_host" == "127.0.0.1" && "${infer_port:-}" == "$PORT" ]]; then
  echo "Error: scorer port $PORT is the primary INFERENCE_URL ($infer) — refusing" >&2
  exit 2
fi
if ob_port_listening "$PORT"; then
  echo "Error: port $PORT is already held — refusing (pre-bind check)" >&2
  exit 2
fi
if [[ -z "${INSTINCT_SCORER_MODEL:-}" ]]; then
  # shellcheck source=lib/weights.sh
  source "$SCRIPT_DIR/lib/weights.sh"
fi
MODEL="${INSTINCT_SCORER_MODEL:-$WEIGHTS_DIR/Qwen3-0.6B-Q8_0.gguf}"
[[ -f "$MODEL" ]] || { echo "Error: $MODEL not found — scripts/fetch-weight.sh Qwen3-0.6B-Q8_0.gguf" >&2; exit 1; }

mkdir -p "$RUN_DIR"
if [[ ! -f "$KEY_FILE" ]]; then
  ( umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$KEY_FILE" )
fi
[[ "$(stat -c '%a' "$KEY_FILE")" == "600" ]] || { echo "Error: $KEY_FILE must be 0600" >&2; exit 2; }

# serve.sh sources conf.sh, which takes LLAMA_API_KEY from OPENBEAST_API_KEY
# first — so the scorer's own key wins over the stack's, via the environment.
OPENBEAST_API_KEY="$(cat "$KEY_FILE")"
export OPENBEAST_API_KEY
export CUDA_VISIBLE_DEVICES=""
export OPENBEAST_AUTO_CONTEXT=0        # no VRAM-based scaling: this is a CPU server
export OPENBEAST_CONTEXT=8192
# Its own host prompt cache, not serve.sh's auto 35% of RAM: that is sized
# for the primary, and two of them sat in start.sh's one 75% memory scope.
# A full 8192-token f16 state of the 0.6B is ~0.9 GiB.
export OPENBEAST_PROMPT_CACHE_RAM_MB="${INSTINCT_SCORER_CACHE_RAM_MB:-1024}"
# Global reasoning overrides are for the primary; the scorer reads the answer
# boundary through /completion and never thinks. serve.sh re-reads the conf,
# so the unset alone does not keep them out: OB_PIN_REASONING=1 does.
unset REASONING REASONING_BUDGET
export OB_PIN_REASONING=1

exec "$SCRIPT_DIR/serve.sh" \
  -m "$MODEL" \
  -c 8192 \
  -np 2 \
  -ngl 0 \
  -ctk f16 \
  --host "$HOST" \
  -p "$PORT" \
  -t "$THREADS" \
  "$@"
