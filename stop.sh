#!/bin/bash
# Stop the full OpenBeast stack — gracefully.
#
# Prefers the supervisor pidfile (written by start.sh): SIGTERM lets the
# supervisor's trap shut the tool server and llama-server down in order, then we verify
# and only escalate to pkill for anything orphaned (e.g. a stack started
# before pidfiles existed, or a supervisor that was SIGKILLed).
#
# Usage:
#   ./stop.sh           stop the stack. Also records that the stop was on
#                       purpose (.run/stopped), so the watchdog timer leaves
#                       it down until the next ./start.sh
#   ./stop.sh --help    this text; nothing is stopped
set -euo pipefail
# Arguments are parsed BEFORE anything is touched. This script took none and
# looked at none, so `./stop.sh --help` (or any typo) took the whole stack
# down and disabled watchdog recovery on the way.
case "${1:-}" in
  "") ;;
  -h|--help|help)
    awk 'NR > 1 && !/^#/ {exit} NR > 1 {sub(/^# ?/, ""); print}' "$0"; exit 0 ;;
  *)
    echo "Unknown option: $1 — ./stop.sh takes no arguments (see --help). Nothing was stopped." >&2
    exit 2 ;;
esac
# Not as root (R4-06): on a checkout with no openbeast.conf, sourcing conf.sh
# as root mints a root-owned, mode-600 conf, and from then on every script
# run as the user — ./stop.sh included — cannot read its own config.
# `id -u`, not $EUID (read-only in bash, so a test could not stub it).
if [[ "$(id -u)" -eq 0 ]]; then
  echo "Error: do not run ./stop.sh as root (or with sudo) — OpenBeast lives in your user account." >&2
  echo "  A root run leaves a root-owned openbeast.conf that you then cannot read. Run it as your normal user." >&2
  exit 1
fi
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RUN_DIR="$SCRIPT_DIR/.run"
# Resolve user config before `docker compose down` below — compose
# interpolates docker-compose.yml (including the required
# OPENBEAST_SEARXNG_SECRET) for EVERY subcommand, down included.
REPO_DIR="$SCRIPT_DIR"
# An unreadable conf (conf.sh says why and how to fix it) must not stop the
# stop: the kills below need no config, and compose down falls back to a
# warning without its secret. Which engine serves is then unknown, so only
# the llama.cpp path runs (a managed vLLM / TensorFold is not reached).
if [[ -e "$SCRIPT_DIR/openbeast.conf" && ! -r "$SCRIPT_DIR/openbeast.conf" ]]; then
  source "$SCRIPT_DIR/scripts/lib/conf.sh" || true    # prints the diagnosis
  echo "Warning: continuing WITHOUT openbeast.conf — stopping by pidfile and path only." >&2
  INFERENCE_BACKEND="${INFERENCE_BACKEND:-llama}"; INFERENCE_URL="${INFERENCE_URL:-}"
else
  source "$SCRIPT_DIR/scripts/lib/conf.sh"
fi
source "$SCRIPT_DIR/scripts/lib/extensions.sh"
source "$SCRIPT_DIR/scripts/lib/proc.sh"   # ob_py_ere, ob_bin_ere, ob_pid_matches
source "$SCRIPT_DIR/scripts/lib/backend.sh" # ob_inference_managed, ob_backend_label

# beast-den (BEAST_DEN=true; docs/BEAST_DEN.md): den terminals are NOT part
# of the stack, and nothing below ends them. Their tmux server is reached by
# no pidfile and no path pattern here. Read the den's state BEFORE anything
# is stopped, so the closing line can say what happened: on a Linux host
# whose tmux server was started inside the stack unit, stopping that unit
# ends it, and saying "left alone" there would be false.
_DEN_FACTS=""
if [[ "${BEAST_DEN:-false}" == "true" ]]; then
  source "$SCRIPT_DIR/scripts/lib/den_report.sh"
  _DEN_FACTS="$(ob_den_facts)"
fi

# Record that this stop is ON PURPOSE, before anything is signalled (so a
# watchdog tick landing mid-stop already sees it). healthcheck.sh --restart
# relaunches nothing while .run/stopped exists; ./start.sh removes it.
# Without it the watchdog timer brought the whole stack back within five
# minutes of every ./stop.sh. OPENBEAST_STOP_REASON names the caller.
mkdir -p "$RUN_DIR"
printf '%s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "${OPENBEAST_STOP_REASON:-./stop.sh}" > "$RUN_DIR/stopped"

# Identity-checked: never TERM — and 20s later KILL — an unrelated process
# that recycled a stale pidfile's PID. The supervisor records its start time
# (ob_pid_record), which is exact; 'start\.sh' in a command line is not (any
# project's ./start.sh matches it) and is only the fallback for a pidfile
# written before the start time was recorded.
# The model server this stack recorded, read BEFORE the supervisor is
# signalled: its trap kills llama-server without waiting and deletes the
# record, so afterwards nothing here would know which process to wait for
# (see "Wait for llama-server to exit" below).
_LLAMA_ERE='^([^ ]*/)?llama-server( |$)'
_llama_pid0="$(cat "$RUN_DIR/llama.pid" 2>/dev/null || true)"
ob_pid_matches "$_llama_pid0" "$_LLAMA_ERE" || _llama_pid0=""

if ob_recorded_pid_ours "$RUN_DIR/supervisor.pid" 'start\.sh'; then
  SUP_PID=$(cat "$RUN_DIR/supervisor.pid")
  echo "Stopping supervisor (pid $SUP_PID) gracefully..."
  kill -TERM "$SUP_PID" 2>/dev/null || true
  for _i in $(seq 1 20); do
    kill -0 "$SUP_PID" 2>/dev/null || break
    sleep 1
  done
  if kill -0 "$SUP_PID" 2>/dev/null; then
    echo "Supervisor did not exit in 20s — escalating to SIGKILL."
    kill -KILL "$SUP_PID" 2>/dev/null || true
  else
    echo "Supervisor stopped cleanly (its trap shut down the tool server + llama-server)."
  fi
fi
# Clear the daemon scope if one exists (memory-capped systemd-run unit).
systemctl --user stop openbeast-stack 2>/dev/null || true

# Keep going even if docker is stopped/absent (--minimal installs) — the
# whole point of stop.sh is to reach the fallback kills below.
# Reap any process-kind extensions the supervisor launched (belt-and-braces —
# the supervisor's own trap also reaps them; this covers a SIGKILLed supervisor).
# Identity-checked (lib/proc.sh ob_ext_reap), like every other pid this
# script signals: .run/ survives a reboot, and a bare `kill $(cat ext-*.pid)`
# SIGTERMed whatever process had inherited the number.
for _pf in "$RUN_DIR"/ext-*.pid; do
  [[ -e "$_pf" ]] || continue
  _n="$(basename "$_pf" .pid)"
  ob_ext_reap "$_pf" "$SCRIPT_DIR/extensions/${_n#ext-}"
done

echo "Stopping Open WebUI..."
if command -v docker >/dev/null 2>&1; then
  # Include enabled compose-extension fragments so their services come down too.
  COMPOSE_FILES=(-f "$SCRIPT_DIR/docker-compose.yml")
  while IFS= read -r _cf; do [[ -n "$_cf" ]] && COMPOSE_FILES+=("$_cf"); done < <(ob_ext_compose_args)
  # ...and every OTHER compose fragment on disk. `ext.sh disable x` edits the
  # conf first and then says "./stop.sh && ./start.sh -d", so the fragment
  # of the extension just disabled is exactly the one an enabled-only list
  # leaves out — and compose leaves its containers running, ports bound.
  ALL_FILES=("${COMPOSE_FILES[@]}")
  while IFS= read -r _e; do
    [[ -n "$_e" ]] || continue
    _cf="$SCRIPT_DIR/extensions/$_e/compose.yaml"
    [[ -f "$_cf" && "$(ob_ext_meta "$_e" KIND 2>/dev/null || true)" == "compose" ]] || continue
    [[ " ${ALL_FILES[*]} " == *" $_cf "* ]] || ALL_FILES+=(-f "$_cf")
  done < <(ob_ext_available)
  # A broken fragment of an extension nobody enabled must not keep the CORE
  # up: if the full list fails, fall back to the enabled-only one.
  docker compose "${ALL_FILES[@]}" down \
    || { [[ ${#ALL_FILES[@]} -ne ${#COMPOSE_FILES[@]} ]] && docker compose "${COMPOSE_FILES[@]}" down; } \
    || echo "Warning: docker compose down failed (daemon not running?)"
else
  echo "Docker not installed — skipping containers."
fi

# Fallback sweep for anything the supervisor didn't own. Patterns are
# anchored to THIS repo's path so we never kill an unrelated llama-server
# or router the user runs for another project on the same box — and to the
# INVOCATION (lib/proc.sh ob_py_ere / ob_bin_ere), so an editor, `tail -f` or
# `less` that merely names one of these files is not killed either.
#
# RECORDED PID FIRST for the services that record one (router, gate,
# artifact, chat). The pattern is anchored to this repo's path, so it was
# never going to reap a sibling worktree — but v1.3.0's health-check path
# already kills these by recorded pid, with the reasoning written into it (a
# pattern kill destroyed a live measurement run on this box on 2026-09-14),
# and shipping two different rules for the same hazard is one rule too many.
# The pattern stays as the fallback for an instance started outside
# start.sh, which records no pid. The router and the gate swept by pattern
# only until 2026-12-25, though start.sh recorded both.
_stop_recorded() {                 # _stop_recorded <label> <pidfile> <script-path>
  local label="$1" pidfile="$2" pattern pid=""
  # ERE-quoted: pkill -f takes a regex, and a `+` or `(` in the repo path made
  # every pattern below match nothing — stop.sh then "stopped" a stack whose
  # llama-server kept the VRAM.
  pattern="$(_ob_ere "$3")"
  echo "Stopping $label..."
  [[ -f "$pidfile" ]] && pid="$(cat "$pidfile" 2>/dev/null || true)"
  # IDENTITY-checked, like start.sh's _pid_alive: .run/ survives a reboot and
  # a recycled pid is a stranger. `kill -0 && kill` on the bare number
  # SIGTERMed whatever had inherited it, reported "stopped", and RETURNED —
  # skipping the path fallback that would have found the real orphan.
  # A start-time sidecar (ob_pid_record) makes the check exact; without one
  # the command line has to match (lib/proc.sh ob_recorded_pid_ours).
  if ob_recorded_pid_ours "$pidfile" "$pattern"; then
    kill "$pid" 2>/dev/null && echo "$label stopped (pid $pid)." && return 0
  fi
  pkill -f "$(ob_py_ere "$3")" 2>/dev/null \
    && echo "$label stopped (by path; no live recorded pid)." \
    || echo "$label was not running."
}

# start.sh and healthcheck.sh --restart record both with their start time
# (ob_pid_record); the anchored sweep stays the fallback for one with no
# live record.
_stop_recorded "agent router" "$RUN_DIR/router.pid" "$SCRIPT_DIR/agents/router.py"
_stop_recorded "beast-gate" "$RUN_DIR/edge.pid" "$SCRIPT_DIR/agents/edge.py"
# beast-island: the watcher, then its state file — a stopped stack must not
# leave web tools refusing (OpenCode's MCP server reads the same file).
# Quiet when there was none: ISLAND=off and older stacks never had one.
# Wait (bounded) for it to exit before removing the file: a tick that was
# mid-probe would otherwise write it back.
if pkill -f "$(_ob_ere "$SCRIPT_DIR/agents/island.py") watch" 2>/dev/null; then
  for _i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    pgrep -f "$(_ob_ere "$SCRIPT_DIR/agents/island.py") watch" >/dev/null 2>&1 || break
    sleep 0.2
  done
  echo "beast-island watcher stopped."
fi
rm -f "${OPENBEAST_RUN_DIR:-$RUN_DIR}/island.json" "$RUN_DIR/island.json" \
      "$RUN_DIR/island.pid" "$RUN_DIR/island.start" 2>/dev/null || true

# beast-instinct, then its CPU scorer (the reverse of the start order), then
# beast-hydra. Only when they are on, or left a pidfile behind (a stack
# started with them, stopped after the conf flipped them off) — a default
# stack's stop is unchanged. instinct.sh kills by pidfile AND cmdline; the
# scorer by its IDENTITY-checked recorded pid only (it runs the repo's
# llama-server binary, so a pattern would also match the primary).
if [[ "${INSTINCT:-false}" == "true" || -f "$RUN_DIR/instinct.pid" ]]; then
  echo "Stopping beast-instinct..."
  INSTINCT_RUN_DIR="$RUN_DIR" "$SCRIPT_DIR/scripts/instinct.sh" down 2>/dev/null \
    || echo "beast-instinct: instinct.sh down failed (see scripts/instinct.sh status)."
fi
if [[ "${INSTINCT_SCORER:-false}" == "true" || -f "$RUN_DIR/instinct-scorer.pid" ]]; then
  echo "Stopping beast-instinct CPU scorer..."
  if ob_recorded_pid_ours "$RUN_DIR/instinct-scorer.pid" '(^|/)llama-server( |$)|serve-instinct-scorer\.sh|serve\.sh'; then
    _isc_pid="$(cat "$RUN_DIR/instinct-scorer.pid")"
    kill "$_isc_pid" 2>/dev/null && echo "beast-instinct scorer stopped (pid $_isc_pid)."
  else
    echo "beast-instinct scorer was not running."
  fi
  rm -f "$RUN_DIR/instinct-scorer.pid" "$RUN_DIR/instinct-scorer.start"
fi
if [[ "${HYDRA:-false}" == "true" || -f "$RUN_DIR/hydra.pid" ]]; then
  # It never contacts a node on the way down: hydra holds no node state.
  echo "Stopping beast-hydra..."
  # By its recorded pid first (start.sh and the watchdog record it with its
  # start time), then the invocation-anchored sweep for one with no record.
  if ob_recorded_pid_ours "$RUN_DIR/hydra.pid" "$(_ob_ere "$SCRIPT_DIR/agents/hydra.py")"; then
    _hy_pid="$(cat "$RUN_DIR/hydra.pid")"
    kill "$_hy_pid" 2>/dev/null && echo "beast-hydra stopped (pid $_hy_pid)."
  fi
  pkill -f "$(ob_py_ere "$SCRIPT_DIR/agents/hydra.py")" 2>/dev/null && echo "beast-hydra stopped." \
    || [[ -n "${_hy_pid:-}" ]] || echo "beast-hydra was not running."
  rm -f "$RUN_DIR/hydra.pid" "$RUN_DIR/hydra.start"
fi

_stop_recorded "artifact server" "$RUN_DIR/artifact.pid" \
  "$SCRIPT_DIR/agents/artifact_server.py"
_stop_recorded "chat server" "$RUN_DIR/chat.pid" \
  "$SCRIPT_DIR/agents/chat_server.py"

if [[ -n "$_DEN_FACTS" ]]; then
  _den_live="$(ob_den_fact "$_DEN_FACTS" live)"
  if [[ "$(ob_den_fact "$_DEN_FACTS" in_stack)" == "1" ]]; then
    echo "beast-den: its tmux server ran inside the stack unit (openbeast-stack) on this host,"
    echo "  so stopping the stack ended its ${_den_live:-0} live terminal(s). Start it outside the"
    echo "  stack next time: docs/BEAST_DEN.md (Linux hosts)."
  else
    echo "beast-den: leaving den terminals alone (${_den_live:-0} live) — they are not part of the stack."
    echo "  List them: ./scripts/den.sh ls    end one: ./scripts/den.sh kill <tid>"
  fi
  if [[ "${DEN_OPENCODE:-false}" == "true" ]]; then
    echo "beast-den: leaving the den's OpenCode service alone (a den terminal or its own user unit)."
    echo "  Stop it: ./scripts/den.sh opencode stop"
  fi
fi

echo "Stopping tool server..."
pkill -f "$(ob_py_ere "$SCRIPT_DIR/agents/openapi_tools.py")" 2>/dev/null && echo "Tool server stopped." || echo "Tool server was not running."
# (No `pkill -f "mcpo --port"` any more: nothing here has launched mcpo since
# 2026-07-09, so that unanchored pattern could only reach ANOTHER project's
# mcpo proxy — against this file's own rule above.)

if ! ob_inference_managed; then
  # INFERENCE_MANAGED=false (always for vLLM / TensorFold): the inference
  # server runs elsewhere, in containers this stack did not start. Stopping
  # the stack must not reach for it — and the repo-anchored llama-server
  # sweep below has nothing of ours to find.
  echo "Leaving the inference server alone: $(ob_backend_label) at $INFERENCE_URL is not managed by this stack."
  echo "  (stop it where it runs — docs/SPARK_HYDRA.md for the Spark pair, docs/ENGINES.md otherwise)"
# >>> engine-plane hook (docs/ENGINES.md) — a MANAGED vLLM / TensorFold of
# this checkout: its adapter stops it (the container by its per-checkout
# name, a native server by its recorded pid). Never the llama path below.
elif [[ "$INFERENCE_BACKEND" != "llama" ]]; then
  source "$SCRIPT_DIR/scripts/lib/engine.sh"
  echo "Stopping $(ob_backend_label) (managed by this stack)..."
  ob_engine_stop_managed
# <<< engine-plane hook
else
echo "Stopping llama.cpp server..."
# The supervisor's own llama-server is already gone by now (its trap stopped
# it). What is left for this sweep is anything ELSE running the repo's binary
# — and while a GPU lease is held that is a campaign's server, mid-measurement,
# on a card it claimed on purpose. A pattern kill like this one destroyed a
# live run here on 2026-09-14. Skip it and say so.
# ...but the RECORDED llama-server is ours whatever the lease says (it is on
# record because this stack launched it: a supervisor that was SIGKILLed above,
# or healthcheck's no-supervisor relaunch). Skipping it too left it holding the
# VRAM with its pidfile deleted a few lines below.
_llama_pid="$(cat "$RUN_DIR/llama.pid" 2>/dev/null || true)"
_llama_wait=()
[[ -n "$_llama_pid0" ]] && _llama_wait+=("$_llama_pid0")
if ob_pid_matches "$_llama_pid" "$_LLAMA_ERE"; then
  kill "$_llama_pid" 2>/dev/null && echo "llama.cpp server stopped (pid $_llama_pid)."
  [[ "$_llama_pid" == "$_llama_pid0" ]] || _llama_wait+=("$_llama_pid")
fi
_llama_bin_ere="$(ob_bin_ere "$SCRIPT_DIR/llama.cpp/build/bin/llama-server")"
if [[ -x "$SCRIPT_DIR/scripts/gpu-lease.sh" ]] \
   && _lease="$("$SCRIPT_DIR/scripts/gpu-lease.sh" status 2>/dev/null | head -n1 || true)" \
   && [[ "$_lease" == HELD* ]]; then
  echo "GPU lease is $_lease"
  echo "  leaving llama-server processes alone — stop that job first (scripts/gpu-lease.sh status)."
else
  while IFS= read -r _p; do
    [[ "$_p" =~ ^[0-9]+$ && " ${_llama_wait[*]-} " != *" $_p "* ]] && _llama_wait+=("$_p")
  done < <(pgrep -f "$_llama_bin_ere" 2>/dev/null || true)
pkill -f "$_llama_bin_ere" 2>/dev/null && echo "llama.cpp server stopped." || echo "llama.cpp server was not running."
fi

# Wait for llama-server to exit. Nothing above waited for it — the
# supervisor's trap sends TERM and moves on, and so did the kills here — so
# stop.sh returned while a ~28 GB server was still releasing port 8080 and
# its VRAM, and `./start.sh restart` went straight into a preflight that
# found the port taken (stack down, .run/stopped written, watchdog idle) or
# a load that OOMed against memory not yet freed. Bounded: TERM gets
# OPENBEAST_STOP_WAIT seconds (default 30), then KILL. Only processes this
# script signalled are waited for, each re-identified on every look.
if [[ ${#_llama_wait[@]} -gt 0 ]]; then
  _sw="${OPENBEAST_STOP_WAIT:-30}"; [[ "$_sw" =~ ^[0-9]+$ ]] || _sw=30
  _llama_alive() {
    local p out=()
    for p in "${_llama_wait[@]}"; do ob_pid_matches "$p" "$_LLAMA_ERE" && out+=("$p"); done
    [[ ${#out[@]} -gt 0 ]] && printf '%s ' "${out[@]}"   # (printf with no args still prints once)
    return 0
  }
  _left="$(_llama_alive)"
  if [[ -n "$_left" ]]; then
    echo "Waiting for llama-server to exit (pid ${_left% })..."
    for (( _i = 0; _i < _sw * 5; _i++ )); do
      _left="$(_llama_alive)"; [[ -z "$_left" ]] && break
      sleep 0.2
    done
    if [[ -n "$_left" ]]; then
      echo "llama-server still running after ${_sw}s — escalating to SIGKILL (pid ${_left% })."
      # shellcheck disable=SC2086  # a list of pids
      kill -KILL $_left 2>/dev/null || true
      for (( _i = 0; _i < 25; _i++ )); do
        [[ -z "$(_llama_alive)" ]] && break
        sleep 0.2
      done
    fi
    [[ -z "$(_llama_alive)" ]] && echo "llama-server has exited (port and VRAM released)." \
      || echo "Warning: llama-server pid $(_llama_alive)is still alive — check: ps -p $(_llama_alive)" >&2
  fi
fi
fi

rm -f "$RUN_DIR/supervisor.pid" "$RUN_DIR/supervisor.start" "$RUN_DIR/llama.pid" "$RUN_DIR/mcpo.pid" \
      "$RUN_DIR/mcpo-guest.pid" "$RUN_DIR/router.pid" "$RUN_DIR/router.start" \
      "$RUN_DIR/edge.pid" "$RUN_DIR/edge.start" "$RUN_DIR/artifact.pid" "$RUN_DIR/chat.pid" 2>/dev/null || true
