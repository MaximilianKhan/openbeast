#!/bin/bash
# MTP draft-depth profiler for any llama.cpp serve script.
#
#   ./scripts/profile-mtp.sh serve-qwen4-35b-a3b-abl-mix33g.sh
#   SWEEP_CTX=131072 ./scripts/profile-mtp.sh serve-qwen38-27b-uncensored-mtp-q5.sh
#   SWEEP_N="none 2 4" ./scripts/profile-mtp.sh serve-heretic-v2-27b-mtp-q5.sh
#
# Sweeps --spec-draft-n-max over {none,1,2,4,6,8,10} (none = MTP off, the
# baseline) and reports, per config, the sustained DECODE tok/s, the draft
# acceptance rate + mean accepted length, and VRAM used. Greedy (temp 0, fixed
# seed) so the generated tokens are IDENTICAL across every n: a pure speed
# comparison. Pick the n with the highest decode tok/s that fits VRAM and set
# it in the serve script.
#
# The launch is the serve script's own. Its weight (-m), context (-c, unless
# SWEEP_CTX is set) and every flag it passes (-ub, -ot, -fa, the draft-cache
# types, --load-mode, ...) are read by running it against a stub serve.sh that
# only prints its arguments, then launched with serve.sh's own base flags
# (-ngl, --kv-unified, -ctk/-ctv with serve.sh's defaults: q4_0, a side not
# named following the other) and -np 1. Replaced per config: --spec-type and
# --spec-draft-n-max (the other --spec-* flags stay, and all of them go for
# the baseline). Left out: -a, -np, --host/--port (the sweep's own) and what
# serve.sh adds around a launch that does not change decode speed or the card
# (--metrics, the host prompt cache, the API key from openbeast.conf: the sweep
# mints its own).
#
# Options (the wrappers profile-qwen38-uncensored-mtp.sh, profile-heretic-v2-
# mtp.sh and profile-fable-fusion-mtp.sh pass them):
#   --tag <name>   results in .run/<name>-results.txt and .run/<name>-n<N>.log
#                  (default mtp-<serve script without serve- and .sh>)
#   --as <name>    the name used in messages and on the GPU lease
#
# Results: .run/<tag>-results.txt (+ per-n launch logs).
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ORIG_ARGS=("$@")
# --help is answered before anything else; every other argument is judged
# right after the backend check below and BEFORE anything is touched: a run
# stops the live stack and holds the GPU for a sweep, so a typo must never
# get that far.
case "${1:-}" in
  -h|--help)
    # shellcheck source=scripts/lib/usage.sh
    source "$SCRIPT_DIR/lib/usage.sh"
    ob_usage "$0"; exit 0 ;;
esac
AS="$(basename "$0")"; TAG=""; SERVE=""; ARG_ERR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --as)  [[ $# -ge 2 ]] || { ARG_ERR="--as needs a name"; break; }; AS="$2"; shift 2 ;;
    --tag) [[ $# -ge 2 ]] || { ARG_ERR="--tag needs a name"; break; }; TAG="$2"; shift 2 ;;
    -*)    ARG_ERR="Unknown option: $1 (see --help)"; break ;;
    *)     if [[ -n "$SERVE" ]]; then ARG_ERR="Unknown option: $1 (see --help) — one serve script only"; break; fi
           SERVE="$1"; shift ;;
  esac
done
# llama-only: drives a local llama-server, so it has nothing to do on a
# stack whose INFERENCE_BACKEND is not llama (lib/backend.sh).
if [[ -f "$SCRIPT_DIR/lib/backend.sh" ]]; then
  source "$SCRIPT_DIR/lib/backend.sh"
  ob_llama_only "$AS" || exit 0
fi
[[ -z "$ARG_ERR" && -z "$SERVE" ]] && ARG_ERR="Usage: $0 <serve-*.sh>   (the serve script whose launch to profile; see --help)"
if [[ -n "$ARG_ERR" ]]; then echo "$ARG_ERR" >&2; exit 2; fi
[[ "$TAG" =~ ^[A-Za-z0-9._-]*$ ]] || { echo "Error: --tag '$TAG' must be letters, digits, . _ -" >&2; exit 2; }
SERVE_PATH="$SERVE"
[[ "$SERVE" == */* ]] || SERVE_PATH="$SCRIPT_DIR/$SERVE"
[[ -f "$SERVE_PATH" ]] || { echo "Error: serve script not found: $SERVE_PATH" >&2; exit 2; }
SERVE_NAME="$(basename "$SERVE_PATH")"
if [[ -z "$TAG" ]]; then TAG="${SERVE_NAME#serve-}"; TAG="mtp-${TAG%.sh}"; fi
cd "$REPO_DIR" || exit 1
source "$SCRIPT_DIR/lib/weights.sh"

# --- the serve script's launch, read by running it against a stub serve.sh --
_RT="$(mktemp -d "${TMPDIR:-/tmp}/ob-profile-mtp-XXXXXX")" || { echo "Error: mktemp failed" >&2; exit 1; }
trap 'rm -rf "$_RT"' EXIT
cp "$SERVE_PATH" "$_RT/$SERVE_NAME"
ln -s "$SCRIPT_DIR/lib" "$_RT/lib"
printf '#!/bin/bash\nprintf "%%s\\0" "$@"\n' > "$_RT/serve.sh"
chmod +x "$_RT/serve.sh"
SERVE_ARGV=()
while IFS= read -r -d '' _a; do SERVE_ARGV+=("$_a"); done \
  < <(OPENBEAST_WEIGHTS_DIR="$WEIGHTS_DIR" bash "$_RT/$SERVE_NAME" 2>/dev/null)
rm -rf "$_RT"; trap - EXIT
[[ ${#SERVE_ARGV[@]} -gt 0 ]] || { echo "Error: $SERVE_NAME did not hand serve.sh any arguments" >&2; exit 1; }

MODEL=""; SERVE_CTX=65536; KV_K=""; KV_V=""; GPU_LAYERS=99; HAS_MTP=0
KEEP=(); SPEC_KEEP=()
_i=0; _n=${#SERVE_ARGV[@]}
while [[ $_i -lt $_n ]]; do
  _a="${SERVE_ARGV[$_i]}"; _v=""
  [[ $((_i + 1)) -lt $_n ]] && _v="${SERVE_ARGV[$((_i + 1))]}"
  case "$_a" in
    -m)                    MODEL="$_v"; _i=$((_i + 2)) ;;
    -c)                    SERVE_CTX="$_v"; _i=$((_i + 2)) ;;
    -ctk|--cache-type-k)   KV_K="$_v"; _i=$((_i + 2)) ;;
    -ctv|--cache-type-v)   KV_V="$_v"; _i=$((_i + 2)) ;;
    -ngl)                  GPU_LAYERS="$_v"; _i=$((_i + 2)) ;;
    -a|--alias|-np|--parallel|--host|-p|--port|--spec-draft-n-max)
                           _i=$((_i + 2)) ;;
    --spec-type)           [[ "$_v" == "draft-mtp" ]] && HAS_MTP=1; _i=$((_i + 2)) ;;
    --spec-*)              SPEC_KEEP+=("$_a" "$_v"); _i=$((_i + 2)) ;;
    *)                     KEEP+=("$_a"); _i=$((_i + 1)) ;;
  esac
done
[[ -z "$KV_K" ]] && KV_K="${KV_V:-q4_0}"
[[ -z "$KV_V" ]] && KV_V="$KV_K"
[[ -n "$MODEL" ]] || { echo "Error: $SERVE_NAME passes no -m" >&2; exit 1; }
[[ -f "$MODEL" ]] || { echo "Error: model not found: $MODEL" >&2
                       echo "  (fetch it first: ./scripts/fetch-weight.sh $(basename "$MODEL"))" >&2; exit 1; }
[[ $HAS_MTP -eq 1 ]] || echo "Note: $SERVE_NAME ships without --spec-type draft-mtp; the sweep adds it (a GGUF with no MTP head fails to start)."

LS="$REPO_DIR/llama.cpp/build/bin/llama-server"
[[ -x "$LS" ]] || { echo "Error: llama-server not built ($LS)" >&2; exit 1; }
export LD_LIBRARY_PATH="$(dirname "$LS")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

CTX="${SWEEP_CTX:-$SERVE_CTX}"
PORT=8080
RESULTS="$REPO_DIR/.run/$TAG-results.txt"
mkdir -p "$REPO_DIR/.run"

# THE CARD MUST BE OURS. stop.sh deliberately leaves llama-server alone while
# a GPU lease is HELD, so on a campaign's card the old "stop the stack, then
# launch" left the campaign's server on :$PORT, ours failed to bind, and
# wait_health took the campaign's /health as ours: the sweep's requests went
# into the campaign's timed cells, and its VRAM was recorded as this model's.
# So: someone else's lease is a hard stop; the stack is stopped only when no
# lease is held; anything still answering on the port is a refusal; and the
# sweep itself runs under its own lease (re-exec under gpu-lease.sh run).
LEASE_RC=0
LEASE_MSG="$("$SCRIPT_DIR/gpu-lease.sh" check 2>&1)" || LEASE_RC=$?
if [[ "$LEASE_RC" -ne 0 && "$LEASE_RC" -ne 3 ]]; then
  echo "Error: the GPU lease is ${LEASE_MSG:-unreadable (unknown is not free)}" >&2
  echo "  Refusing to profile on a card another job is using — wait for it (scripts/gpu-lease.sh status)." >&2
  exit 4
fi
if [[ "$LEASE_RC" -eq 3 ]] && curl -s -m 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
  echo "A server is already on :$PORT — stopping the stack for the sweep (restart with ./start.sh -d after)."
  "$REPO_DIR/stop.sh" >/dev/null 2>&1 || true
  sleep 3
fi
PROBE_RC=0
curl -s -o /dev/null -m 2 "http://127.0.0.1:$PORT/health" 2>/dev/null || PROBE_RC=$?
if [[ "$PROBE_RC" -ne 7 ]]; then     # 7 = connection refused: nobody is there
  echo "Error: something still answers on :$PORT — its numbers would be recorded as this model's." >&2
  echo "  Stop it first (./stop.sh; scripts/gpu-lease.sh status if a job holds the card)." >&2
  exit 4
fi
if [[ "$LEASE_RC" -eq 3 ]]; then
  exec "$SCRIPT_DIR/gpu-lease.sh" run "$AS $SERVE_NAME" -- "$SCRIPT_DIR/profile-mtp.sh" ${ORIG_ARGS[@]+"${ORIG_ARGS[@]}"}
fi

# Only now, with the card ours, is the previous sweep's file replaced: the
# refusals above used to run AFTER it was truncated, so a run refused under
# someone else's lease erased the evidence docs/MODELS.md cites and measured
# nothing.
: > "$RESULTS"

# The sweep's llama-server is keyed, with a key minted for this run. It is
# started directly on :$PORT, not through serve.sh, so it used to run with NO
# key — and in the shared-key topology (LLAMA_API_KEY set, no beast-gate)
# setup-tailscale.sh publishes :8443 straight at :$PORT, trusting
# llama-server to check that key. stop.sh leaves that mapping up, so for the
# whole sweep every tailnet device had keyless use of the GPU and every
# route. llama-server reads LLAMA_API_KEY from its environment (owner-only
# /proc/<pid>/environ); curl gets it on stdin (-K -), never argv.
SWEEP_KEY="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
[[ ${#SWEEP_KEY} -eq 64 ]] || { echo "Error: could not mint a sweep key from /dev/urandom" >&2; exit 1; }
export LLAMA_API_KEY="$SWEEP_KEY"

# Deterministic ~700-token high-structure technical generation: realistic
# coding/reasoning draft acceptance (the workload MTP is bought for).
PROMPT='Write a detailed, step-by-step technical explanation of how speculative decoding with multi-token prediction (MTP) accelerates transformer inference. Cover the draft step, verification, acceptance, and why it preserves output quality.'
REQ() { # $1 = max_tokens
  printf 'header = "Authorization: Bearer %s"\n' "$SWEEP_KEY" | \
  curl -s -K - "http://127.0.0.1:$PORT/v1/chat/completions" -H 'Content-Type: application/json' \
    -d "{\"model\":\"sweep\",\"messages\":[{\"role\":\"user\",\"content\":\"$PROMPT\"}],\"max_tokens\":$1,\"temperature\":0,\"seed\":42,\"chat_template_kwargs\":{\"enable_thinking\":false}}" \
    -o /dev/null
}

wait_health() { # $1 = server PID
  # Liveness FIRST, and again after the probe: a server that died on bind
  # leaves /health to whoever holds the port, and that answer is not ours.
  # (Captured, not `curl | grep -q`: under pipefail the early-exiting grep
  # can SIGPIPE curl and turn a match into a failure.)
  local body
  for _ in $(seq 1 180); do
    kill -0 "$1" 2>/dev/null || return 1
    body="$(curl -s "http://127.0.0.1:$PORT/health" 2>/dev/null || true)"
    [[ "$body" == *'"ok"'* ]] && kill -0 "$1" 2>/dev/null && return 0
    sleep 1
  done
  return 1
}

run_one() { # $1 = n-max ("none" = MTP off, the baseline)
  local N="$1" logf="$REPO_DIR/.run/$TAG-n${1}.log"
  local SPEC=(--spec-type draft-mtp --spec-draft-n-max "$N" ${SPEC_KEEP[@]+"${SPEC_KEEP[@]}"})
  [[ "$N" == "none" ]] && SPEC=()
  echo ">>> n-max=$N (ctx=$CTX) launching..."
  "$LS" -m "$MODEL" -a sweep -ngl "$GPU_LAYERS" -c "$CTX" -np 1 --kv-unified \
    -ctk "$KV_K" -ctv "$KV_V" ${KEEP[@]+"${KEEP[@]}"} ${SPEC[@]+"${SPEC[@]}"} \
    --host 127.0.0.1 --port "$PORT" > "$logf" 2>&1 &
  local PID=$!
  if ! wait_health "$PID"; then
    if grep -qiE "couldn'?t bind|failed to bind|address already in use" "$logf" 2>/dev/null; then
      echo "n=$N  PORT_CONFLICT (see $logf — :$PORT was taken; nothing was measured)" | tee -a "$RESULTS"
      kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; return
    fi
    echo "n=$N  FAILED_TO_START (see $logf — likely VRAM OOM at ctx=$CTX; lower SWEEP_CTX)" | tee -a "$RESULTS"
    kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; return
  fi
  REQ 64  >/dev/null   # warmup: CUDA graph capture
  REQ 700 >/dev/null   # measured run 1
  REQ 700 >/dev/null   # measured run 2 (warmed — this is what the log reports)
  local vram toks acc
  vram=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)
  toks=$(grep 'tokens per second' "$logf" | grep -v 'prompt eval' | tail -1 | sed -E 's/.*, *([0-9.]+) tokens per second.*/\1/')
  # llama-server renamed this field: it printed "mean acceptance length" when
  # these profilers were written and prints "mean len" as of build 10254. The
  # old pattern silently failed to substitute, so `acc` kept the WHOLE log line
  # and the results table came out garbled (caught 2026-08-19). Accept both.
  acc=$(grep 'draft acceptance' "$logf" | tail -1 | sed -E 's/.*draft acceptance = ([0-9.]+).*mean (acceptance length|len) = *([0-9.]+).*/acc=\1 meanlen=\3/')
  printf 'n=%-4s  decode=%-7s tok/s  %-28s VRAM=%s MiB\n' "$N" "${toks:-?}" "${acc:-acc=n/a}" "${vram:-?}" | tee -a "$RESULTS"
  kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null
  sleep 2
}

echo "=== MTP profile: $SERVE_NAME (model: $(basename "$MODEL"), ctx=$CTX) ==="
for N in ${SWEEP_N:-none 1 2 4 6 8 10}; do run_one "$N"; done
echo ""
echo "=== SWEEP COMPLETE — $RESULTS ==="
cat "$RESULTS"
echo ""
echo "n=none is the no-MTP baseline; the speedup is peak-n / none."
echo "Pick the n with the highest decode tok/s that fits VRAM (leave ~2 GB"
echo "headroom); set --spec-draft-n-max in scripts/$SERVE_NAME,"
echo "and use scripts/measure-vram.sh to check the card peak under a long prompt."
echo "If the best acc= stays below ~0.50, MTP is not paying off: prefer the non-MTP build."
echo "Restart the stack: ./start.sh -d"
