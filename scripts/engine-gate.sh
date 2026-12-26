#!/bin/bash
# The engine gate (docs/WEIGHT_STREAMING.md "The engine gate"): is a
# candidate engine measurably faster than llama.cpp on THIS rig, on the SAME
# weights? Max's rule (2026-11-15): a single-author engine (Project Maya) is
# admitted as an opt-in engine only at >= 1.5x llama.cpp's decode tok/s.
#
#   scripts/engine-gate.sh <engine> --profile NAME --serve-script serve-X.sh
#                          [--runs 3] [--prompt short|long] [--max-tokens 256]
#                          [--load-timeout 1800] [--dry-run]
#
# What it does, in order (each step printed first; --dry-run stops there):
#   0. reads what the verdict will admit: the candidate adapter's binding
#      for --profile (Maya: the installed commit, the profile, its GGUF), and
#      refuses a --serve-script that does not load that GGUF (same weights)
#   1. refuses while someone else's gpu-lease.sh lease holds the GPU or an
#      eval arm holds the eval-arm lock (agents/eval_lock.py --check), then
#      TAKES the lease itself ("engine-gate <engine>", held by this shell
#      until it exits, released by the EXIT trap on every path), so a campaign
#      that asks the lease sees the card as busy while the gate stops,
#      launches and measures; under an outer `gpu-lease.sh run` it uses that
#      lease. Then it moves any earlier verdict aside (<engine>.json.prev): a
#      run that fails or is interrupted leaves the engine gated, never on an
#      old PASS
#   2. stops the stack, makes llama the engine (engine.sh use llama
#      --no-restart), starts `start.sh -d <serve-script>`, waits for it, and
#      measures it with scripts/tokps.py: the baseline
#   3. stops it, switches to <engine> with --profile (the same weights),
#      starts it with OPENBEAST_ENGINE_GATE=measuring (the one launch allowed
#      before a verdict exists), waits, measures: the candidate
#   4. stops it and switches back to llama (always, pass or fail); when the
#      conf was on another managed engine with a profile before the run (not
#      llama, not the candidate), that engine and profile are then written
#      back, and llama stays if that fails
#   5. tokps.py gate: candidate / baseline >= the bar (1.5, or a higher
#      ENGINE_GATE_RATIO from openbeast.conf / the environment) writes a PASS
#      verdict, bound to the host and step 0's binding, to
#      .engines/gate/<engine>.json and a history line; anything else FAIL
#   6. if the stack was running when this began, starts it again (llama's
#      default, or the engine step 4 wrote back)
# A failure, Ctrl-C or TERM anywhere after step 1 still runs steps 4 and 6
# (an EXIT trap): the conf is never left on the ungated candidate.
# Exit: 0 PASS, 1 FAIL, 2 usage, 3 a launch or a measurement failed,
# 130/143 interrupted.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
RUN_DIR="$REPO_DIR/.run"
usage() { awk 'NR > 1 && !/^#/ {exit} NR > 1 {sub(/^# ?/, ""); print}' "$0"; }

ENGINE="" PROFILE="" SERVE="" RUNS=3 PROMPT=short MAXTOK=256 LOAD_TIMEOUT=1800 DRY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile)      PROFILE="${2:?--profile needs a name}"; shift 2 ;;
    --serve-script) SERVE="${2:?--serve-script needs a name}"; shift 2 ;;
    --runs)         RUNS="${2:?}"; shift 2 ;;
    --prompt)       PROMPT="${2:?}"; shift 2 ;;
    --max-tokens)   MAXTOK="${2:?}"; shift 2 ;;
    --load-timeout) LOAD_TIMEOUT="${2:?}"; shift 2 ;;
    --dry-run|-n)   DRY=1; shift ;;
    -h|--help)      usage; exit 0 ;;
    -*)             echo "Unknown option: $1 (see --help)" >&2; exit 2 ;;
    *) [[ -z "$ENGINE" ]] || { echo "Unexpected argument: $1" >&2; exit 2; }; ENGINE="$1"; shift ;;
  esac
done
[[ -n "$ENGINE" && -n "$PROFILE" && -n "$SERVE" ]] || { usage >&2; exit 2; }
[[ "$ENGINE" != llama ]] || { echo "llama.cpp is the baseline, not a candidate" >&2; exit 2; }
[[ "$RUNS" =~ ^[1-9][0-9]*$ && "$MAXTOK" =~ ^[0-9]+$ && "$LOAD_TIMEOUT" =~ ^[0-9]+$ ]] \
  || { echo "--runs, --max-tokens and --load-timeout are whole numbers" >&2; exit 2; }

export OB_CONF_READONLY=1
# shellcheck source=lib/conf.sh
source "$SCRIPT_DIR/lib/conf.sh"
# shellcheck source=lib/engine.sh
source "$SCRIPT_DIR/lib/engine.sh"
# shellcheck source=lib/backend.sh
source "$SCRIPT_DIR/lib/backend.sh"
# shellcheck source=lib/proc.sh
source "$SCRIPT_DIR/lib/proc.sh"

die() { echo "engine-gate: $*" >&2; exit "${2:-3}"; }
ob_engine_host_class_pin          # once, for the binding and every engine.sh it runs
ob_engine_valid "$ENGINE" || die "no engine adapter '$ENGINE' (scripts/engines/)" 2
[[ -x "$REPO_DIR/scripts/$SERVE" ]] || die "scripts/$SERVE is not an executable serve script" 2

ENGINE_SH="${OB_GATE_ENGINE_SH:-$SCRIPT_DIR/engine.sh}"
TOKPS="${OB_GATE_TOKPS:-$SCRIPT_DIR/tokps.py}"
# Shown in the plan as strings; run as argv arrays, so a checkout path with a
# space stays one word. Only an OB_ENGINE_*_CMD override (a test stub, a
# wrapper with flags) is split on whitespace.
STOP="${OB_ENGINE_STOP_CMD:-$REPO_DIR/stop.sh}"
START="${OB_ENGINE_START_CMD:-$REPO_DIR/start.sh -d}"
if [[ -n "${OB_ENGINE_STOP_CMD:-}" ]]; then read -r -a STOP_ARGV <<< "$OB_ENGINE_STOP_CMD"; else STOP_ARGV=("$REPO_DIR/stop.sh"); fi
if [[ -n "${OB_ENGINE_START_CMD:-}" ]]; then read -r -a START_ARGV <<< "$OB_ENGINE_START_CMD"; else START_ARGV=("$REPO_DIR/start.sh" -d); fi
URL="${OB_GATE_URL:-http://127.0.0.1:8080}"
GDIR="$OB_ENGINE_STATE_DIR/gate"
BASE_REC="$GDIR/$ENGINE-baseline.json" CAND_REC="$GDIR/$ENGINE-candidate.json"
VERDICT="$(ob_engine_gate_file "$ENGINE")"
RATIO="$(ob_engine_gate_ratio)"

# What the verdict will admit, and the same-weights rule, before anything
# is stopped. An adapter without a binding (a test engine) binds the host only.
BIND="$(ob_engine_gate_binding "$ENGINE" "$PROFILE")" || die "profile '$PROFILE' is not valid for $ENGINE (above)" 2
_gguf="$(sed -n 's/^gguf=//p' <<< "$BIND")"
if [[ -n "$_gguf" ]] && ! grep -qF -- "$_gguf" "$REPO_DIR/scripts/$SERVE"; then
  die "scripts/$SERVE does not load $_gguf, the weights profile '$PROFILE' serves — the gate compares engines on the SAME weights" 2
fi
BIND_ARGS=()
while IFS= read -r _kv; do [[ -n "$_kv" ]] && BIND_ARGS+=(--bind "$_kv"); done <<< "$BIND"

# What the conf ran before, to write back in step 4: only another managed
# engine with a profile. llama needs nothing, and the candidate itself is
# never written back (the conf is never left on an ungated engine).
PREV_ENGINE="" PREV_PROFILE="" PREV_URL=""
if [[ "$INFERENCE_BACKEND" != llama && "$INFERENCE_BACKEND" != "$ENGINE" && "$INFERENCE_MANAGED" == true ]]; then
  PREV_PROFILE="$(ob_engine_conf_get ENGINE_PROFILE)"
  PREV_URL="$(ob_engine_conf_get INFERENCE_URL)"
  [[ -n "$PREV_PROFILE" ]] && PREV_ENGINE="$INFERENCE_BACKEND"
fi
PREV_ARGS=()
if [[ -n "$PREV_ENGINE" ]]; then
  PREV_ARGS=(use "$PREV_ENGINE" --profile "$PREV_PROFILE")
  [[ -n "$PREV_URL" ]] && PREV_ARGS+=(--url "$PREV_URL")
  PREV_ARGS+=(--no-restart)
fi

running=0
ob_recorded_pid_ours "$RUN_DIR/supervisor.pid" 'start\.sh' 2>/dev/null && running=1

echo "engine gate: $ENGINE ($PROFILE) vs llama.cpp ($SERVE), same weights, on $(hostname)"
echo "  1. GPU lease and eval-arm lock check; take the lease (engine-gate $ENGINE)"
echo "  2. baseline:  $STOP; $ENGINE_SH use llama --no-restart; $START $SERVE; measure"
echo "  3. candidate: $STOP; $ENGINE_SH use $ENGINE --profile $PROFILE --no-restart;"
echo "                OPENBEAST_ENGINE_GATE=measuring $START; measure"
echo "  4. $STOP; $ENGINE_SH use llama --no-restart"
[[ -n "$PREV_ENGINE" ]] && echo "     then back to what the conf ran: $ENGINE_SH ${PREV_ARGS[*]}"
echo "  5. tokps.py gate --ratio $RATIO -> $VERDICT  (bound to $(hostname)${BIND:+, ${BIND//$'\n'/, }})"
[[ $running -eq 1 ]] && echo "  6. $START  (the stack was running)"
echo "  measurement: $RUNS counted runs + 1 warm-up, prompt '$PROMPT', $MAXTOK tokens, at $URL"
[[ $DRY -eq 1 ]] && { echo "(dry run — nothing changed)"; exit 0; }

LEASE_SH="$SCRIPT_DIR/gpu-lease.sh"
_lease_rc=0
if [[ -x "$LEASE_SH" ]]; then
  _l="$("$LEASE_SH" check 2>/dev/null)" || _lease_rc=$?
  [[ $_lease_rc -ne 4 ]] || die "the GPU is leased — $_l. Nothing was changed."
fi
# An eval arm on this host (evals/profile.py, campaign.py) holds the eval-arm
# lock whether or not it took the GPU lease: the gate stops and restarts the
# very stack that arm is measuring.
if [[ -f "$REPO_DIR/agents/eval_lock.py" ]]; then
  _rc=0; _l="$(python3 "$REPO_DIR/agents/eval_lock.py" --check 2>&1)" || _rc=$?
  case "$_rc" in
    0) ;;
    4) die "an eval arm is running on this host — ${_l#live: }. Nothing was changed." ;;
    *) die "could not read the eval-arm lock (agents/eval_lock.py --check: rc=$_rc) — unknown is not free. Nothing was changed." ;;
  esac
fi
mkdir -p "$GDIR"

_run() { # _run stop|start [ARG...]
  local w="$1"; shift
  if [[ "$w" == stop ]]; then "${STOP_ARGV[@]}" "$@"; else "${START_ARGV[@]}" "$@"; fi
}
_wait_ready() { # _wait_ready <backend>
  local deadline=$(( SECONDS + LOAD_TIMEOUT ))
  while (( SECONDS < deadline )); do
    ob_backend_ready "$URL" "$1" 2>/dev/null && return 0
    sleep "${OB_GATE_POLL:-5}"
  done
  return 1
}
_restore() {
  _run stop >/dev/null 2>&1 || true
  "$ENGINE_SH" use llama --no-restart >/dev/null 2>&1 || echo "engine-gate: could not switch back to llama — run: scripts/engine.sh use llama" >&2
  # llama first, so a failure below leaves the conf on llama, never on the candidate.
  if [[ -n "$PREV_ENGINE" ]]; then
    "$ENGINE_SH" "${PREV_ARGS[@]}" >/dev/null 2>&1 \
      || echo "engine-gate: could not switch back to $PREV_ENGINE ($PREV_PROFILE); the conf is on llama.cpp — run: scripts/engine.sh use $PREV_ENGINE --profile $PREV_PROFILE" >&2
  fi
}
# From the first stop on, any exit that is not the normal path (a die, an
# unexpected error under set -e, Ctrl-C, TERM) switches back to llama.cpp
# and restarts a stack that was running: without this the conf stayed on the
# candidate, which every later plain start.sh refuses as gated.
_DIRTY=0 _LEASED=0
_on_exit() {
  local rc=$?
  trap - EXIT INT TERM
  if [[ $_DIRTY -eq 1 ]]; then
    echo "engine-gate: stopped before the end (exit $rc) — switching back to ${PREV_ENGINE:-llama.cpp}" >&2
    _restore
    if [[ $running -eq 1 ]]; then
      _run start >/dev/null 2>&1 || echo "engine-gate: restart failed — ./start.sh -d" >&2
    fi
  fi
  # Last, after the stack is back: the restart above ran under our lease.
  if [[ $_LEASED -eq 1 ]]; then
    "$LEASE_SH" release >/dev/null 2>&1 \
      || echo "engine-gate: could not release the GPU lease — scripts/gpu-lease.sh status" >&2
  fi
  exit "$rc"
}
trap _on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# TAKE THE LEASE (step 1). Checking it was not enough: for the whole stop /
# launch / measure window (up to 2 x --load-timeout plus the runs) anything
# that asks the lease was told FREE, and a campaign could start a cell on the
# card mid-measurement, contaminating both. acquire, called directly (never in
# $(...)), records ITS parent, this shell, as the holder; the EXIT trap above
# releases it. rc 0 from the check: an outer `gpu-lease.sh run` already holds
# it for us. The stack's own model on the card is not "an unclaimed user":
# the gate is about to stop it, so with the stack running the VRAM floor does
# not apply; with it stopped, a full card is somebody else's and refused.
if [[ -x "$LEASE_SH" && $_lease_rc -eq 3 ]]; then
  _rc=0
  if [[ $running -eq 1 ]]; then
    OPENBEAST_LEASE_VRAM_FLOOR=999999999 "$LEASE_SH" acquire "engine-gate $ENGINE" >/dev/null || _rc=$?
  else
    "$LEASE_SH" acquire "engine-gate $ENGINE" >/dev/null || _rc=$?
  fi
  case "$_rc" in
    0) _LEASED=1 ;;
    4) die "the GPU was leased by another job just now ($("$LEASE_SH" status 2>/dev/null | head -n1)). Nothing was changed." ;;
    5) die "the GPU is in use by something that holds no lease (above), and the stack is not running: stop it first. Nothing was changed." ;;
    *) die "could not take the GPU lease (gpu-lease.sh acquire: rc=$_rc). Nothing was changed." ;;
  esac
fi
_measure() { # _measure <label> <engine> <profile> <record>
  python3 "$TOKPS" measure --url "$URL" --runs "$RUNS" --prompt "$PROMPT" --max-tokens "$MAXTOK" \
    --label "$1" --engine "$2" --profile "$3" --record "$4"
}

# An earlier verdict goes aside now: if this run dies, the engine is gated
# (no verdict), not admitted by a measurement of something else.
if [[ -f "$VERDICT" ]]; then mv -f "$VERDICT" "$VERDICT.prev"; fi
rm -f "$BASE_REC" "$CAND_REC"
_DIRTY=1

echo "── baseline: llama.cpp, $SERVE"
_run stop >/dev/null 2>&1 || true
"$ENGINE_SH" use llama --no-restart >/dev/null || die "engine.sh use llama failed"
OPENBEAST_STOP_REASON="engine-gate baseline" _run start "$SERVE" || die "the baseline did not start ($START $SERVE)"
_wait_ready llama || die "llama.cpp was not ready within ${LOAD_TIMEOUT}s"
_measure llama llama "$SERVE" "$BASE_REC" || die "the baseline measurement failed"

echo "── candidate: $ENGINE, $PROFILE"
_run stop >/dev/null 2>&1 || true
OPENBEAST_ENGINE_GATE=measuring "$ENGINE_SH" use "$ENGINE" --profile "$PROFILE" --no-restart >/dev/null \
  || die "engine.sh use $ENGINE --profile $PROFILE failed"
OPENBEAST_ENGINE_GATE=measuring _run start || die "$ENGINE did not start"
_wait_ready "$ENGINE" || die "$ENGINE was not ready within ${LOAD_TIMEOUT}s"
_measure "$ENGINE" "$ENGINE" "$PROFILE" "$CAND_REC" || die "the $ENGINE measurement failed"

echo "── back to ${PREV_ENGINE:-llama.cpp}"
_restore
_DIRTY=0

rc=0
python3 "$TOKPS" gate --engine "$ENGINE" --candidate "$CAND_REC" --baseline "$BASE_REC" \
  --ratio "$RATIO" ${BIND_ARGS[@]+"${BIND_ARGS[@]}"} --out "$VERDICT" || rc=$?
_ratio="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["ratio"], "pass" if d["pass"] else "fail")' "$VERDICT" 2>/dev/null || echo "? fail")"
ob_engine_history_add "$ENGINE" gate "${_ratio%% *}x" "${_ratio##* }" "vs llama $SERVE, profile $PROFILE"
if [[ $running -eq 1 ]]; then
  echo "── the stack was running: starting it again"
  _run start || echo "engine-gate: restart failed — ./start.sh -d" >&2
fi
[[ $rc -eq 0 ]] && echo "PASS: $ENGINE may be used (scripts/engine.sh use $ENGINE --profile $PROFILE)." \
  || echo "FAIL: $ENGINE stays gated; ${PREV_ENGINE:-llama.cpp} remains the engine."
exit $rc
