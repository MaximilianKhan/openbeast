#!/bin/bash
# Start the full OpenBeast stack:
#   1. llama.cpp server on http://localhost:8080 — by default the Qwen3.8 27B
#      Uncensored MTP Q5_K_M (serve-qwen38-27b-uncensored-mtp-q5.sh; set
#      SERVE_SCRIPT in openbeast.conf, or name a serve script, for another)
#   2. Tool server on http://localhost:3001 (agents/openapi_tools.py: the
#      model's tools as OpenAPI for Open WebUI, per-user identity + audit)
#   3. Open WebUI on http://localhost:3000 and SearXNG (web search) on :8888
#
# Usage:
#   ./start.sh                     # foreground (Ctrl+C stops the stack)
#   ./start.sh -d                  # background daemon: returns when ready,
#                                  #   stack keeps running; stop with ./stop.sh
#   ./start.sh status              # what's running (pids); health details via
#                                  #   ./scripts/healthcheck.sh (also --status)
#   ./start.sh stop                # stop the stack (same as ./stop.sh)
#   ./start.sh restart             # ./stop.sh, then start in the background
#   ./start.sh doctor              # diagnose config/security/service health
#                                  #   (fix-list; also ./scripts/doctor.sh)
#   ./start.sh help                # this text (also -h, --help)
#   ./start.sh version             # which release this checkout is (also
#                                  #   --version): VERSION + commit
#   ./start.sh serve-qwen-27b-q5.sh    # specific model (combines with -d);
#                                  #   the choices: ls scripts/serve-*.sh
#   ./start.sh -d --offline        # beast-island forced: islanded from launch
#                                  #   (no internet assumed; web tools answer
#                                  #   "offline"). Without it, ISLAND=auto
#                                  #   islands by itself when the route dies.
#                                  #   docs/BEAST_ISLAND.md
#
# Daemon mode runs inside a memory-capped systemd scope when available
# (MEM_LIMIT_PCT of this machine's RAM — default 75% — plus 8G swap) so a
# runaway process can only take down the stack — never the box. On a
# unified-memory box (GB10) running its own model beside the stack, the cap
# is re-sized once the model is up to MemAvailable minus MEM_RESERVE_GB: 75%
# of a MemTotal the model already holds would protect nothing. On OOM the
# supervisor shuts down what remains gracefully. Logs: .run/stack.log;
# pidfiles: .run/*.pid.
#
# OpenCode connects to the MCP server via stdio (configured in opencode.json),
# so it doesn't need the tool server — just run `opencode` in this checkout.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$SCRIPT_DIR"
RUN_DIR="$REPO_DIR/.run"
SUP_PID_FILE="$RUN_DIR/supervisor.pid"

# The header above IS the help text: everything up to the first non-comment
# line (a fixed line range went stale every time the header grew).
usage() { awk 'NR > 1 && !/^#/ {exit} NR > 1 {sub(/^# ?/, ""); print}' "$0"; }

# A bare word is a command or a serve script. It used to be a serve script
# whatever it said, so `./start.sh status` answered "scripts/status not found
# or not executable" and `./start.sh stop` did the same instead of stopping.
_unknown_command() {
  local w="$1" c hint=""
  case "$w" in
    start|up|run) hint=" — starting is the default: ./start.sh (foreground) or ./start.sh -d" ;;
    down|kill)    hint=" — did you mean: ./start.sh stop" ;;
    *)
      # Nearest command: the same first three letters (stat, sto, restrat…).
      for c in status stop restart doctor help version; do
        [[ ${#w} -ge 3 && "${c:0:3}" == "${w:0:3}" ]] && { hint=" — did you mean: ./start.sh $c"; break; }
      done ;;
  esac
  echo "Unknown command '$w'$hint" >&2
  echo "  Commands: status | stop | restart | doctor | help | version   (flags: -d, --offline, --status, --help, --version)" >&2
  echo "  A model is named by its serve script: ls scripts/serve-*.sh" >&2
  exit 2
}

DAEMON=0; STATUS=0; DAEMONIZED=0; RESTART=0; SERVE_SCRIPT=""
# `stop` and `doctor` hand off to their own scripts, WITH everything after
# the word: they used to `exec` the moment the loop reached them and pass
# nothing, so `./start.sh stop --help` ran a bare ./stop.sh — the whole stack
# down and watchdog recovery disabled — and `./start.sh doctor --quiet`
# printed the full report. The hand-off now happens after the root guard.
HANDOFF=""; HANDOFF_ARGS=()
_args=("$@")
for (( _ai = 0; _ai < ${#_args[@]}; _ai++ )); do
  arg="${_args[$_ai]}"
  case "$arg" in
    -d|--daemon)   DAEMON=1 ;;
    # beast-island forced for this launch. Exported BEFORE conf.sh is sourced
    # (it reads OPENBEAST_ISLAND), and the -d launcher forwards OPENBEAST_*
    # into the daemon's unit, so the supervisor sees it too.
    --offline|offline) export OPENBEAST_ISLAND=force ;;
    --status|status) STATUS=1 ;;
    doctor|stop)   # health/consistency report | stop the stack
      HANDOFF="$arg"; HANDOFF_ARGS=("${_args[@]:$((_ai + 1))}"); break ;;
    restart)       RESTART=1; DAEMON=1 ;;
    --_daemonized) DAEMONIZED=1 ;;   # internal: this process IS the detached supervisor
    -h|--help|help) usage; exit 0 ;;
    # Reads VERSION and git only: no conf.sh, no root guard, nothing created.
    -V|--version|version)
      # shellcheck source=scripts/lib/release.sh
      source "$SCRIPT_DIR/scripts/lib/release.sh"
      echo "OpenBeast $(ob_release_line "$SCRIPT_DIR" | sed 's/^release //')"; exit 0 ;;
    -*)            echo "Unknown option: $arg (see --help)" >&2; exit 2 ;;
    *)
      # A serve script: an executable in scripts/, or anything spelled like a
      # script (so a mistyped name still gets the "not found" error below).
      if [[ "$arg" == *.sh || ( -f "$SCRIPT_DIR/scripts/$arg" && -x "$SCRIPT_DIR/scripts/$arg" ) ]]; then
        SERVE_SCRIPT="$arg"
      else
        _unknown_command "$arg"
      fi ;;
  esac
done
# Not as root — and before conf.sh is sourced, because sourcing it can already
# create openbeast.conf. A newcomer blocked by docker permissions reaches for
# sudo; the start then leaves a root-owned conf (mode 600), .run/ and files
# dir behind, and the next ./start.sh as the user cannot read its own config.
# `id -u`, not $EUID: bash makes EUID read-only, so a test could not set it.
if [[ "$(id -u)" -eq 0 ]]; then
  echo "Error: do not run ./start.sh as root (or with sudo)." >&2
  echo "  OpenBeast lives in your user account: openbeast.conf, .run/, the Python" >&2
  echo "  packages and the weights. A root start leaves root-owned copies behind that" >&2
  echo "  a later ./start.sh as you cannot read. Run it again as your normal user." >&2
  echo "  If sudo was for docker: sudo usermod -aG docker <your-user>, then log out and in." >&2
  exit 1
fi
case "$HANDOFF" in
  stop)   exec "$SCRIPT_DIR/stop.sh" ${HANDOFF_ARGS[@]+"${HANDOFF_ARGS[@]}"} ;;
  doctor) exec "$SCRIPT_DIR/scripts/doctor.sh" ${HANDOFF_ARGS[@]+"${HANDOFF_ARGS[@]}"} ;;
esac
unset _args _ai
if [[ $RESTART -eq 1 && $STATUS -eq 0 ]]; then
  # stop.sh marks the stop as on purpose; the start below clears the marker.
  OPENBEAST_STOP_REASON="./start.sh restart" "$SCRIPT_DIR/stop.sh" \
    || { echo "Error: ./stop.sh failed — not starting on top of a half-stopped stack." >&2; exit 1; }
  echo ""
fi
source "$SCRIPT_DIR/scripts/lib/proc.sh"   # ob_recorded_pid_ours, ob_pid_record, ob_ext_reap
_pid_alive() { # _pid_alive <pidfile> [cmdline-pattern]
  # Alive AND identity-checked: a stale pidfile whose PID was recycled by an
  # unrelated process must not count as "running". A pidfile written with
  # ob_pid_record carries the process's start time, which is exact; the
  # cmdline pattern is the fallback for one that does not (lib/proc.sh).
  ob_recorded_pid_ours "$1" "${2:-start\.sh|llama|mcpo|openapi_tools|router|chat_server}"
}
# Expected cmdline marker per pidfile (bash ERE).
_pid_pattern() {
  case "$1" in
    supervisor) echo 'start\.sh' ;;
    llama)      [[ "${INFERENCE_BACKEND:-llama}" == llama ]] && echo 'llama-server' || echo 'llama-server|engine-serve\.sh|tensorfold' ;;   # engine-plane hook
    mcpo)       echo 'mcpo|openapi_tools\.py' ;;   # pidfile name kept; server replaced mcpo
    router)     echo 'router\.py' ;;
    edge)       echo 'edge\.py' ;;
    chat)       echo 'chat_server\.py' ;;
    artifact)   echo 'artifact_server\.py' ;;
    island)     echo 'island\.py' ;;
    hydra)      echo 'agents/hydra\.py' ;;
    instinct)   echo 'instinct\.server' ;;
    instinct-scorer) echo 'serve-instinct-scorer\.sh|serve\.sh|llama-server' ;;
    *)          echo 'start\.sh|llama|mcpo|openapi_tools|router|edge|chat_server|artifact_server' ;;
  esac
}

if [[ $STATUS -eq 1 ]]; then
  echo "OpenBeast stack status:"
  # An unmanaged backend has no llama pid to report; "llama: not running"
  # read as an outage on a stack that is fine. Say what actually serves.
  _st_managed=1
  # A status report writes nothing: without this, sourcing conf.sh on a fresh
  # checkout minted SEARXNG_SECRET and created openbeast.conf (lib/conf.sh).
  export OB_CONF_READONLY=1
  if [[ -f "$SCRIPT_DIR/scripts/lib/backend.sh" ]]; then
    # An unreadable conf (as in stop.sh): conf.sh says why and how to fix it,
    # and returns 1. With its stderr discarded and set -e on, status printed
    # the header and exited 1 with no diagnosis. Show it, then report by pid.
    if [[ -e "$SCRIPT_DIR/openbeast.conf" && ! -r "$SCRIPT_DIR/openbeast.conf" ]]; then
      source "$SCRIPT_DIR/scripts/lib/conf.sh" || true    # prints the diagnosis
      echo "  (openbeast.conf unreadable: showing recorded pids only)" >&2
      INFERENCE_BACKEND="${INFERENCE_BACKEND:-llama}"; INFERENCE_URL="${INFERENCE_URL:-}"
    else
      source "$SCRIPT_DIR/scripts/lib/conf.sh" 2>/dev/null
    fi
    source "$SCRIPT_DIR/scripts/lib/backend.sh"
    ob_inference_managed || _st_managed=0
  fi
  _st_names=(supervisor llama mcpo router edge chat artifact)
  # The opt-in services get a row only when they are on, so a default stack
  # reports exactly what it always did.
  [[ "${HYDRA:-false}" == "true" ]] && _st_names+=(hydra)
  [[ "${INSTINCT_SCORER:-false}" == "true" ]] && _st_names+=(instinct-scorer)
  [[ "${INSTINCT:-false}" == "true" ]] && _st_names+=(instinct)
  # The island row also when the conf says ISLAND=off but a watcher runs: a
  # one-off --offline launch, whose OPENBEAST_ISLAND=force this shell lacks.
  if [[ "${ISLAND:-auto}" != "off" ]] || _pid_alive "$RUN_DIR/island.pid" "$(_pid_pattern island)"; then
    _st_names+=(island)
  fi
  # The row label; the tool server's pidfile kept the name of the proxy it
  # replaced (mcpo.pid), which is not something to show a user.
  _st_label() {
    case "$1" in mcpo) echo "tool server" ;; island) echo "island watcher" ;; *) echo "$1" ;; esac
  }
  for name in "${_st_names[@]}"; do
    if [[ $name == llama && $_st_managed -eq 0 ]]; then
      if ob_backend_ready "$INFERENCE_URL"; then
        echo "  inference: $(ob_backend_label) at $INFERENCE_URL — ready (not managed here)"
      else
        echo "  inference: $(ob_backend_label) at $INFERENCE_URL — NOT ready (not managed here)"
      fi
      continue
    fi
    f="$RUN_DIR/$name.pid"
    if _pid_alive "$f" "$(_pid_pattern "$name")"; then
      echo "  $(_st_label "$name"): running (pid $(cat "$f"))"
    else
      echo "  $(_st_label "$name"): not running"
    fi
  done
  if [[ "${HYDRA:-false}" == "true" ]] && declare -F ob_hydra_ready >/dev/null 2>&1; then
    if ob_hydra_ready "http://127.0.0.1:${HYDRA_PORT:-8095}"; then
      echo "  hydra health: ok (default route routable)"
    elif ob_hydra_answering "http://127.0.0.1:${HYDRA_PORT:-8095}"; then
      echo "  hydra health: up, NO routable default route — scripts/hydra.sh status"
    else
      echo "  hydra health: not answering on :${HYDRA_PORT:-8095}"
    fi
  fi
  if [[ "${ISLAND:-auto}" != "off" || -f "${ISLAND_STATE_DIR:-$RUN_DIR}/island.json" ]]; then
    _st_isl="$(OPENBEAST_RUN_DIR="${ISLAND_STATE_DIR:-$RUN_DIR}" python3 "$SCRIPT_DIR/agents/island.py" status 2>/dev/null || true)"
    # ISLAND=off in the conf: only a LIVE watcher (a one-off --offline) gets
    # the line, so a default ISLAND=off box reports what it always did.
    if [[ "${ISLAND:-auto}" != "off" || ( -n "$_st_isl" && "$_st_isl" != "not watching"* ) ]]; then
      echo "  network: ${_st_isl:-unknown (agents/island.py did not answer)}"
    fi
  fi
  echo ""
  echo "Service health: ./scripts/healthcheck.sh   Logs: .run/stack.log"
  exit 0
fi

# The secret overrides the CALLER exported (ENV:CONF-KEY pairs), noted before
# conf.sh runs — it exports its own OPENBEAST_API_KEY & co. from the conf
# file, after which "who set this" can no longer be told. Used by the -d
# launcher, which cannot forward them. Every secret conf.sh takes from the
# environment belongs in this list.
_CALLER_SECRET_ENV=""
for _v in OPENBEAST_API_KEY:LLAMA_API_KEY OPENBEAST_MCPO_ADMIN_KEY:MCPO_ADMIN_KEY \
          OPENBEAST_MCPO_GUEST_KEY:MCPO_GUEST_KEY OPENBEAST_IDENTITY_JWT_SECRET:IDENTITY_JWT_SECRET \
          OPENBEAST_SEARXNG_SECRET:SEARXNG_SECRET OPENBEAST_CHAT_NOTIFY_URL:CHAT_NOTIFY_URL \
          WEBUI_ADMIN_PASSWORD:WEBUI_ADMIN_PASSWORD; do
  _e="${_v%%:*}"
  [[ -n "${!_e:-}" ]] && _CALLER_SECRET_ENV+=" $_v"
done
unset _v _e

# BIND_HOST (default 127.0.0.1 — loopback-only; remote devices come in via
# Tailscale Serve, see scripts/setup-tailscale.sh). lib/conf.sh also exports
# OPENBEAST_BIND / OPENBEAST_API_KEY for docker-compose interpolation, and
# resolves DEFAULT_SERVE_SCRIPT (conf SERVE_SCRIPT / env OPENBEAST_SERVE_SCRIPT).
source "$SCRIPT_DIR/scripts/lib/conf.sh"
source "$SCRIPT_DIR/scripts/lib/extensions.sh"   # optional-service system
source "$SCRIPT_DIR/scripts/lib/net.sh"          # ob_probe_host, ob_llama_ready
source "$SCRIPT_DIR/scripts/lib/backend.sh"      # ob_backend_ready, ob_inference_managed
source "$SCRIPT_DIR/scripts/lib/curl_auth.sh"    # ob_curl_hdr: tokens never on argv
source "$SCRIPT_DIR/scripts/lib/portown.sh"      # ob_port_listening, ob_pid_owns_port
source "$SCRIPT_DIR/scripts/lib/hardware.sh"     # ob_detect_gpu, ob_unified_mem_budget
SERVE_SCRIPT="${SERVE_SCRIPT:-$DEFAULT_SERVE_SCRIPT}"

# _port_busy <host> <port> — 0 when something accepts a TCP connection there,
# i.e. a server of ours told to bind that address would lose the bind. A
# connect, not `ss`: it asks about the ADDRESS this stack binds (a sibling on
# another loopback address is no conflict) and sees a holder of any user.
_port_busy() {
  local h="${1#[}"; h="${h%]}"
  # No `timeout` on this box: probe unbounded rather than return 127, which
  # every caller read as "port free".
  if command -v timeout >/dev/null 2>&1; then
    timeout 2 bash -c 'exec 3<>"/dev/tcp/$0/$1"' "$h" "$2" 2>/dev/null
  else
    bash -c 'exec 3<>"/dev/tcp/$0/$1"' "$h" "$2" 2>/dev/null
  fi
}
# _port_holder <port> — "pid N (command line)" of whoever listens on <port>,
# for an error message. Empty when it cannot be named (another user's
# process, or no ss / lsof / /proc on this box).
_port_holder() {
  local p cmd out=""
  while read -r p; do
    [[ "$p" =~ ^[0-9]+$ ]] || continue
    # (braces: a failed `<` is reported by the shell itself, before a
    # trailing 2>/dev/null on the same command would apply)
    cmd="$({ tr '\0' ' ' < "/proc/$p/cmdline"; } 2>/dev/null || ps -o command= -p "$p" 2>/dev/null || true)"
    cmd="${cmd% }"; [[ ${#cmd} -gt 90 ]] && cmd="${cmd:0:87}..."
    out+="${out:+, }pid $p${cmd:+ ($cmd)}"
  done < <(ob_port_pids "$1" 2>/dev/null || true)
  printf '%s' "$out"
}
# _port_refuse <port> <service> — the one message for "that port is taken".
_port_refuse() {
  local holder; holder="$(_port_holder "$1")"
  echo "Error: port $1 ($2) is already in use${holder:+ by $holder}." >&2
  echo "  A leftover of this stack: ./stop.sh, then ./start.sh again." >&2
  echo "  Anything else (a benchmark's server, another project): stop that process" >&2
  echo "  first — find it with: ss -ltnp 'sport = :$1'" >&2
}

# _spawn_ready <label> <pidname> <port> <health-url> <cmd…>
# Start one loopback helper server (beast-chat, beast-artifact) and wait for
# it. "Ready" means the health route answers AND the process we started is the
# one holding the port. The old loop checked only that our pid was alive and
# that SOMETHING answered: a spawn that loses the bind race is still alive for
# ~0.2 s, so an orphan or a sibling worktree's server on the same port made
# start.sh print "ready" and record a pid about to die (integration-ops-6).
#   0  ready, and the listener is ours                  (SPAWN_PID = its pid)
#   1  did not come up; SPAWN_PID is the pid if it is still alive, else empty
#      (and its pidfile is removed)
#   2  the port was already held — nothing spawned, no pidfile written
_spawn_ready() {
  local label="$1" pidname="$2" port="$3" url="$4" holder _t0 _h own
  shift 4
  SPAWN_PID=""
  if ob_port_listening "$port"; then
    holder="$(ob_port_pids "$port" 2>/dev/null | tr '\n' ' ' || true)"; holder="${holder% }"
    echo "WARNING: $label: port $port is already in use${holder:+ by pid $holder}, by a process" >&2
    echo "         this stack has no record of — a sibling worktree's server or an orphan of a" >&2
    echo "         killed stack. Not starting a second one (it could not bind). Stop that" >&2
    echo "         process, then: ./scripts/healthcheck.sh --restart" >&2
    return 2
  fi
  "$@" &
  SPAWN_PID=$!
  echo "$SPAWN_PID" > "$RUN_DIR/$pidname.pid"
  # Poll every 0.2 s against a 20 s deadline. These loops used to probe once
  # and then sleep a full second, so a server that is up in 0.4 s (the tool
  # server) cost every boot a second per service for nothing.
  _t0=$SECONDS
  while (( SECONDS - _t0 < 20 )); do
    kill -0 "$SPAWN_PID" 2>/dev/null || break
    # -f plus a body match: a 400 used to count as "ready" (curl -s exits 0
    # on any HTTP status).
    _h="$(curl -fsS -m 2 "$url" 2>/dev/null || true)"
    if [[ "$_h" == *'"status"'* ]]; then
      own=0; ob_pid_owns_port "$SPAWN_PID" "$port" || own=$?
      if [[ $own -eq 2 ]]; then
        # No ss / lsof / /proc to ask: outlive the bind-failure window, then
        # require that our process is still there.
        sleep 1
        if kill -0 "$SPAWN_PID" 2>/dev/null; then own=0; else own=1; fi
      fi
      [[ $own -eq 0 ]] && return 0
      # Something answered, but it is not the process we started: ours is
      # losing (or has lost) the bind. Keep looking; kill -0 ends the loop.
    fi
    sleep 0.2
  done
  if ! kill -0 "$SPAWN_PID" 2>/dev/null; then
    if [[ -n "${_h:-}" ]]; then
      echo "WARNING: $label exited, and a DIFFERENT process answers on port $port — not ours," >&2
      echo "         so not reported as ready. Find it with: ss -ltnp 'sport = :$port'" >&2
    fi
    rm -f "$RUN_DIR/$pidname.pid"
    SPAWN_PID=""
  fi
  return 1
}

# _ready_ours <pid> <port> — after a health probe answered: is <pid> the
# process holding <port>? The fatal core servers (tool server, router, gate)
# used the old shape _spawn_ready replaced: kill -0, then "something
# answered". Their first probe runs while our child is still importing, so a
# process that took the port during the model load was accepted as ready. It
# then received the admin key (WebUI, router) or every device key (tailscale
# serve -> the gate) while ours died on the bind (stack-lifecycle review).
# With nothing to name a holder (no ss / lsof / /proc): outlive the
# bind-failure window, then require that ours is still alive.
_ready_ours() {
  local own=0
  ob_pid_owns_port "$1" "$2" || own=$?
  if [[ $own -eq 2 ]]; then
    sleep 1
    kill -0 "$1" 2>/dev/null && own=0 || own=1
  fi
  return $own
}
# _lost_bind <label> <port> — our child exited during startup: say so, and
# name a different holder of its port if there is one.
_lost_bind() {
  echo "Error: $1 exited during startup — see output above" >&2
  if ob_port_listening "$2"; then
    local holder; holder="$(_port_holder "$2")"
    echo "  A DIFFERENT process answers on port $2${holder:+ ($holder)} — not ours, so not" >&2
    echo "  used. It took the port after the preflight. Stop it, then ./start.sh again." >&2
  fi
}

# INFERENCE_MANAGED=false (always, for vLLM / TensorFold): the inference
# server belongs to someone else — a cluster on other boxes. This stack
# launches, rolls back, supervises and kills NOTHING there; it waits for the
# server to answer at INFERENCE_URL and brings everything else up around it.
MANAGED=1
ob_inference_managed || MANAGED=0

# >>> engine-plane hook (docs/ENGINES.md) — a MANAGED vLLM / TensorFold (one
# host, `scripts/engine.sh use <engine> --profile NAME`) is launched through
# scripts/engine-serve.sh in place of a serve script, and everything below
# supervises it like a llama-server. Never entered for INFERENCE_BACKEND=llama.
unset _OB_READY_FN _OB_OWNS_FN _OB_ENGINE_LABEL _OB_ENGINE_URL   # never inherited
if [[ $MANAGED -eq 1 && "$INFERENCE_BACKEND" != "llama" ]]; then
  source "$SCRIPT_DIR/scripts/lib/engine.sh"
  # (engine-serve.sh is what the -d launcher itself passes to the daemon,
  # below: nobody named a serve script then.)
  if [[ "$SERVE_SCRIPT" != "$DEFAULT_SERVE_SCRIPT" && "$SERVE_SCRIPT" != "engine-serve.sh" ]]; then
    echo "Note: $SERVE_SCRIPT is a llama.cpp launcher; INFERENCE_BACKEND=$INFERENCE_BACKEND is active — ignoring it (scripts/engine.sh use llama to switch back)." >&2
  fi
  SERVE_SCRIPT="engine-serve.sh"
  FAST_BOOT=false            # the bridge is a llama.cpp GGUF
  MODEL_ROLLBACK=false       # last-good records serve scripts, not engines
  _OB_READY_FN=ob_backend_ready          # wait_llama_health asks THIS engine's question
  _OB_OWNS_FN=ob_engine_owns_port        # a container is not our child: ask the adapter
  _OB_ENGINE_LABEL="$(ob_backend_label)"
  _OB_ENGINE_URL="$INFERENCE_URL"
fi
# <<< engine-plane hook

# What this stack serves, in words, for the transient unit's description and
# the supervisor log. On an unmanaged backend (the Spark pair's TensorFold
# recipe) SERVE_SCRIPT is only the unused llama.cpp default, so naming it there
# would claim a model the stack does not run.
ob_stack_what() {
  if [[ $MANAGED -eq 0 ]]; then
    printf 'inference: %s at %s, not managed here' "$(ob_backend_label)" "$INFERENCE_URL"
  elif [[ "$INFERENCE_BACKEND" != "llama" ]]; then
    printf '%s via %s' "${_OB_ENGINE_LABEL:-$INFERENCE_BACKEND}" "$SERVE_SCRIPT"
  else
    printf 'llama.cpp: %s' "$SERVE_SCRIPT"
  fi
}

if [[ $MANAGED -eq 1 && ! -x "$SCRIPT_DIR/scripts/$SERVE_SCRIPT" ]]; then
  echo "Error: scripts/$SERVE_SCRIPT not found or not executable" >&2
  echo "  The serve scripts that ship: ls scripts/serve-*.sh" >&2
  exit 1
fi

# Probe where services actually listen: loopback answers for wildcard binds;
# a specific LAN/tailnet address must be probed directly; IPv6 comes back
# bracketed (lib/net.sh — the ONE mapping start/doctor/healthcheck share).
# Used by the daemon launcher's readiness probes AND the supervisor below.
HEALTH_HOST="$(ob_probe_host "$BIND_HOST")"
# INFERENCE_URL defaults to exactly http://$HEALTH_HOST:8080 (lib/conf.sh).
LLAMA_BASE="$INFERENCE_URL"
# The port our llama-server is probed on (and so must bind): from that URL.
LLAMA_PORT="${LLAMA_BASE##*:}"; LLAMA_PORT="${LLAMA_PORT%%/*}"
[[ "$LLAMA_PORT" =~ ^[0-9]+$ ]] || LLAMA_PORT=8080
# Where the stack's own consumers (router, beast-gate) send inference:
# beast-hydra when HYDRA=true, else exactly LLAMA_BASE. LLAMA_BASE keeps
# meaning the local engine (readiness, rollback).
# From THIS start's conf (HYDRA/HYDRA_URL), never an inherited export.
CONSUMER_BASE="$LLAMA_BASE"
[[ "${HYDRA:-false}" == "true" ]] && CONSUMER_BASE="$HYDRA_URL"

# beast-hydra: validate its config BEFORE anything is launched (both the
# daemon launcher and the supervisor pass through here). An invalid config
# is fatal — never silently bypass hydra, since every consumer now points at
# it. No hydra.toml = the implicit single-node config, validated the same way.
HYDRA_CLASSIFY_ROUTE=false
HYDRA_CHECK_SUMMARY=""
if [[ "${HYDRA:-false}" == "true" ]]; then
  _hy_check=(--check)
  [[ -f "$HYDRA_CONFIG" ]] && _hy_check+=("$HYDRA_CONFIG")
  if ! _hy_json="$(python3 "$SCRIPT_DIR/agents/hydra.py" "${_hy_check[@]}" --json 2>/dev/null)"; then
    echo "Error: HYDRA=true but the beast-hydra config does not validate:" >&2
    python3 "$SCRIPT_DIR/agents/hydra.py" "${_hy_check[@]}" >&2 || true
    echo "  Fix ${HYDRA_CONFIG} (scripts/hydra.sh check), or set HYDRA=false." >&2
    exit 1
  fi
  # `|| true`: a formatter hiccup must not abort a start whose config passed.
  read -r HYDRA_CLASSIFY_ROUTE HYDRA_CHECK_SUMMARY < <(printf '%s' "$_hy_json" | python3 -c '
import json, sys
d = json.load(sys.stdin)
for w in d.get("warnings") or []:
    print("WARNING: beast-hydra: %s" % w, file=sys.stderr)
print("true" if d.get("classify_route") else "false",
      "%s node(s), %s route(s), config %s" % (d.get("nodes"), d.get("routes"), d.get("config")))
') || true
  [[ "$HYDRA_CLASSIFY_ROUTE" == "true" ]] || HYDRA_CLASSIFY_ROUTE=false
  unset _hy_json _hy_check
fi
# How long a model may take to LOAD before the load counts as failed. The
# watchdog's bound on "Loading model" (healthcheck.sh) is the same knob, and
# both resolve it in lib/conf.sh (conf key LLAMA_LOAD_GRACE, env
# OPENBEAST_LLAMA_LOAD_GRACE wins): env-only, it reached this supervisor but
# not the watchdog unit, which then shot a slow load at the default.
[[ "${LLAMA_LOAD_GRACE:-}" =~ ^[0-9]+$ ]] || LLAMA_LOAD_GRACE=900

# ---- log rotation: installed on the default path, not by a manual step ----
# stack.log and the audit trails grow without bound unless
# openbeast-logrotate.timer runs; for a long time it existed only behind a
# manual `./scripts/logrotate.sh --install` that nothing on the default path
# ran (review storage-04). So every start makes sure it is there: a no-op
# when it is already enabled, when there is no reachable systemd --user
# manager (macOS, a container, a CI runner), or with LOGROTATE_AUTOINSTALL=
# false in openbeast.conf. Never fatal — rotation is housekeeping, and a
# failed install must not keep the model from starting.
ensure_logrotate_timer() {
  [[ "${LOGROTATE_AUTOINSTALL:-true}" == "true" ]] || return 0
  [[ -x "$SCRIPT_DIR/scripts/logrotate.sh" ]] || return 0
  command -v systemctl >/dev/null 2>&1 || return 0
  systemctl --user is-enabled --quiet openbeast-logrotate.timer 2>/dev/null && return 0
  # Reachable user manager? (`show-environment` answers only when it is.)
  systemctl --user show-environment >/dev/null 2>&1 || return 0
  echo "Installing daily log rotation (openbeast-logrotate.timer; opt out: LOGROTATE_AUTOINSTALL=false)..."
  "$SCRIPT_DIR/scripts/logrotate.sh" --install 2>&1 | sed 's/^/  /' \
    || echo "  Warning: log rotation not installed — run ./scripts/logrotate.sh --install" >&2
  return 0
}
[[ $DAEMONIZED -eq 1 ]] || ensure_logrotate_timer

# ---- the watchdog: installed for a daemon stack, not by a manual step ----
# openbeast-watchdog.timer runs healthcheck.sh --restart every 5 minutes —
# the only thing that brings a crashed tool server, beast-gate, beast-chat
# or beast-artifact back (the supervisor relaunches llama-server only, and
# an unmanaged supervisor nothing). It was a manual install from the timer's
# header, so spark-1 (rebuilt from the runbook) ran without one, and a dead
# :3001 or :8090 stayed dead (ops review). Same rules as log rotation: a
# no-op when enabled already, without a reachable user manager, or with
# WATCHDOG_AUTOINSTALL=false; only for `-d` (a stack meant to stay up); never
# fatal. healthcheck --restart never touches an unmanaged inference server,
# and does nothing after ./stop.sh (.run/stopped).
ensure_watchdog_timer() {
  [[ "${WATCHDOG_AUTOINSTALL:-true}" == "true" ]] || return 0
  [[ -f "$SCRIPT_DIR/scripts/openbeast-watchdog.service" ]] || return 0
  command -v systemctl >/dev/null 2>&1 || return 0
  systemctl --user is-enabled --quiet openbeast-watchdog.timer 2>/dev/null && return 0
  systemctl --user show-environment >/dev/null 2>&1 || return 0
  echo "Installing the 5-minute health watchdog (openbeast-watchdog.timer; opt out: WATCHDOG_AUTOINSTALL=false)..."
  local unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user" line pct exe
  # systemd expands %specifiers everywhere and $VARS, \escapes and quotes in
  # ExecStart's quoted path: escape each so the path stays literal (as
  # scripts/logrotate.sh does for its unit).
  pct="${SCRIPT_DIR//%/%%}"; exe="${pct//\\/\\\\}"; exe="${exe//\"/\\\"}"; exe="${exe//\$/\$\$}"
  if mkdir -p "$unit_dir" \
     && while IFS= read -r line || [[ -n "$line" ]]; do
          if [[ "$line" == ExecStart=* ]]; then printf '%s\n' "${line//@REPO@/$exe}"
          else printf '%s\n' "${line//@REPO@/$pct}"; fi
        done < "$SCRIPT_DIR/scripts/openbeast-watchdog.service" > "$unit_dir/openbeast-watchdog.service" \
     && cp "$SCRIPT_DIR/scripts/openbeast-watchdog.timer" "$unit_dir/openbeast-watchdog.timer" \
     && systemctl --user daemon-reload \
     && systemctl --user enable --now openbeast-watchdog.timer >/dev/null 2>&1; then
    echo "  installed: openbeast-watchdog.timer (journalctl --user -u openbeast-watchdog)"
  else
    echo "  Warning: watchdog not installed — see the header of scripts/openbeast-watchdog.timer" >&2
  fi
  return 0
}
[[ $DAEMONIZED -eq 1 || $DAEMON -ne 1 ]] || ensure_watchdog_timer

# ---- preflight: refuse BEFORE the multi-minute model load, not after it ----
# Run by the process the operator is looking at (the foreground start, or the
# -d launcher), once it knows no stack of ours is already up. Not by the
# detached supervisor: it is not a descendant of a lease holder that wrapped
# the launcher, and its answer would land in stack.log, not on a terminal.
preflight() {
  _preflight_model
  _preflight_scope
  _preflight_ports
}
# _preflight_scope_file — the file whose `# openbeast-scope:` line governs
# this launch: the serve script, or a managed engine's profile (its adapter's
# scope_file).
_preflight_scope_file() {
  if [[ "$SERVE_SCRIPT" == engine-serve.sh ]] && ob_engine_has "$INFERENCE_BACKEND" scope_file; then
    ob_engine_call "$INFERENCE_BACKEND" scope_file "$(ob_engine_conf_get ENGINE_PROFILE)" 2>/dev/null || true
  else
    printf '%s\n' "$SCRIPT_DIR/scripts/$SERVE_SCRIPT"
  fi
}
# A profile's host-class and min-mem-gib refusals (scripts/lib/memscope.sh)
# hold for EVERY launch mode. They used to run only where the systemd scope
# is built (start.sh -d with user systemd), so a foreground start, or -d on a
# box without user systemd, loaded a rig-only big profile (~95 GiB of pinned
# experts) on a Spark or a 64 GB box with no refusal and no cap. The raised
# percent and memlock still apply only where a scope exists (the -d branch).
_preflight_scope() {
  [[ $MANAGED -eq 1 ]] || return 0
  local f kb
  source "$SCRIPT_DIR/scripts/lib/memscope.sh"
  source "$SCRIPT_DIR/scripts/lib/engine.sh"
  f="$(_preflight_scope_file)"
  [[ -n "$(ob_scope_decl "$f")" ]] || return 0      # nothing declared, nothing to refuse
  kb="$(grep -m1 MemTotal "${OB_MEMINFO:-/proc/meminfo}" 2>/dev/null | awk '{print $2}' || true)"
  if ! ob_mem_scope "$f" "$(ob_engine_host_class)" "$kb" "${MEM_LIMIT_PCT:-75}" >/dev/null; then
    echo "  Nothing was started." >&2
    exit 1
  fi
  if [[ $DAEMON -ne 1 ]]; then
    echo "Note: $(basename "$f") declares its memory scope ($(ob_scope_decl "$f" | xargs)); a foreground start" >&2
    echo "      runs WITHOUT a memory cap. ./start.sh -d gives it the capped scope." >&2
  fi
}
_preflight_model() {
  [[ $MANAGED -eq 1 ]] || return 0     # no local model: no card, no port, of ours
  # The GPU lease (scripts/gpu-lease.sh): a campaign that claimed the card is
  # mid-measurement, and its llama-server sits on the very port ours needs.
  # check: 0 = the lease wraps this caller, 3 = free, 4 = somebody else's.
  local _lease _rc=0
  if [[ -x "$SCRIPT_DIR/scripts/gpu-lease.sh" ]]; then
    _lease="$("$SCRIPT_DIR/scripts/gpu-lease.sh" check 2>/dev/null)" || _rc=$?
    if [[ $_rc -eq 4 ]]; then
      echo "Error: the GPU is leased — $_lease" >&2
      echo "  Loading a model now would take the card from a job that claimed it." >&2
      echo "  Nothing was started. Wait for that job, or see it: ./scripts/gpu-lease.sh status" >&2
      echo "  (to start as part of it: ./scripts/gpu-lease.sh run <label> -- ./start.sh)" >&2
      exit 1
    fi
  fi
  if _port_busy "$HEALTH_HOST" "$LLAMA_PORT"; then
    _port_refuse "$LLAMA_PORT" "the model server"
    echo "  Nothing was started." >&2
    exit 1
  fi
}
# The other core ports are fixed (3001 tool server, 3000 Open WebUI, 8888
# SearXNG), and 3000 in particular is where half the world's dev servers
# live. Unchecked, a held 3001 surfaced as "tool server exited during
# startup" AFTER the model load, and a held 3000 still got its URL printed.
_preflight_ports() {
  local _spec _name _port _label
  if _port_busy "$HEALTH_HOST" 3001; then
    _port_refuse 3001 "the tool server"
    echo "  Nothing was started." >&2
    exit 1
  fi
  # The opt-in servers on the same fatal path (router hard-binds loopback).
  if [[ "${AGENT_ROUTER:-false}" == "true" ]] && _port_busy 127.0.0.1 "$ROUTER_PORT"; then
    _port_refuse "$ROUTER_PORT" "the agent router, ROUTER_PORT"
    echo "  Nothing was started." >&2
    exit 1
  fi
  if [[ "${EDGE_GATE:-false}" == "true" ]] && _port_busy "$HEALTH_HOST" "${EDGE_PORT:-8090}"; then
    _port_refuse "${EDGE_PORT:-8090}" "beast-gate, EDGE_PORT"
    echo "  Nothing was started." >&2
    exit 1
  fi
  for _spec in "open-webui:3000:Open WebUI" "searxng:8888:SearXNG"; do
    IFS=: read -r _name _port _label <<< "$_spec"
    _port_busy "$HEALTH_HOST" "$_port" || continue
    # Our own container, still up from the last run (Ctrl+C on a foreground
    # start leaves the containers running on purpose): not a conflict.
    [[ "$(docker inspect -f '{{.State.Running}}' "$_name" 2>/dev/null || true)" == "true" ]] && continue
    if [[ -n "$(_port_holder "$_port")" ]]; then
      _port_refuse "$_port" "$_label"
      echo "  Nothing was started." >&2
      exit 1
    fi
    # Held, but by a process this user cannot name — typically our own
    # container behind a docker daemon $(id -un) cannot reach. Not ours to
    # call: say so and let the frontend step report what it finds.
    echo "Warning: port $_port ($_label) is already in use, and docker reports no running" >&2
    echo "         '$_name' container to $(id -un). If it is not OpenBeast's, $_label will not" >&2
    echo "         come up: sudo ss -ltnp 'sport = :$_port' shows the holder." >&2
  done
}

# _webui_line [compose-failed] — the banner's "Open WebUI:" row, for the -d
# launcher and the foreground start alike, claiming only what can be told
# from here. The foreground banner used to print the URL unconditionally,
# also right under "frontend containers failed to start".
_webui_line() {
  if curl -s -m 2 -o /dev/null "http://$HEALTH_HOST:3000/health" 2>/dev/null; then
    echo "  Open WebUI:    http://localhost:3000"
    # Its DNS-rebinding Host guard fails open (scripts/webui/sitecustomize.py),
    # so ask the running container (lib/net.sh). Loud, not fatal: the chat UI
    # stays up, and doctor.sh FAILs the same row.
    if [[ "$(ob_webui_host_guard "http://$HEALTH_HOST:3000")" == "open" ]]; then
      echo "  WARNING:       Open WebUI SERVES requests for unknown Host names — its DNS-rebinding" >&2
      echo "                 guard did not load (an image change?). With login off, a web page that" >&2
      echo "                 rebinds its name to this box gets admin, with bash. ./scripts/doctor.sh" >&2
      echo "                 has the fix; until then, avoid browsing untrusted sites on this machine." >&2
    fi
  elif [[ "${1:-0}" -eq 1 ]]; then
    echo "  Open WebUI:    NOT UP — docker compose failed (the warning above has the reason)."
    echo "                 Fix docker, then: ./scripts/healthcheck.sh --restart"
  elif ! docker info >/dev/null 2>&1; then
    echo "  Open WebUI:    NOT STARTING — the docker daemon is not reachable by $(id -un)"
    echo "                 (is docker running? is $(id -un) in the docker group?)"
  else
    echo "  Open WebUI:    http://localhost:3000 (container still starting — ./start.sh --status)"
  fi
}

# One line for the banners: what beast-island decided (agents/island.py).
# `|| true` twice over: status exits 3 when islanded, and a banner line must
# never abort a start under set -e.
_island_line() {
  [[ "${ISLAND:-auto}" == "off" ]] && return 0
  local st; st="$(OPENBEAST_RUN_DIR="${ISLAND_STATE_DIR:-$RUN_DIR}" python3 "$SCRIPT_DIR/agents/island.py" status 2>/dev/null || true)"
  echo "  beast-island:  ${st:-unknown}"
  if [[ "$st" == ISLAND* ]]; then
    echo "                 everything local works; web_search/fetch/weather answer \"offline\""
  fi
  return 0
}

# The stack unit's stop timeout (start.sh -d sets it on openbeast-stack): what
# is left of the stack 30 s after its SIGTERM is SIGKILLed. Inside it: the
# supervisor's trap waits at most 3 s for beast-island, beast-chat and the
# uvicorn services give open connections 5 s, the dashboard's SIGTERM handler
# exits by 8 s. The OUTER budget is openbeast.service's: its ExecStop (stop.sh)
# waits up to 20 s for the supervisor, then up to this 30 s for the stack, then
# brings the containers down, all within the unit's TimeoutStopSec. The
# template (scripts/openbeast.service) sets 120 s; a unit installed before
# that has systemd's default 90 s.
OB_STACK_STOP_TIMEOUT_S=30

# _ob_stack_settle: wait until no openbeast-stack unit is still stopping. A
# unit in "deactivating" is a stop in progress whose processes have not all
# exited; it ends by itself at its TimeoutStopSec (90 s for a unit started
# before that was set). Bounded: past OB_STACK_SETTLE_S the remainder is
# SIGKILLed — it belongs to a stack that is already down.
_ob_stack_settle() {
  local st i waited=0 max="${OB_STACK_SETTLE_S:-40}"
  st="$(systemctl --user show -p ActiveState --value openbeast-stack 2>/dev/null || true)"
  [[ "$st" == deactivating ]] || return 0
  echo "  the previous openbeast-stack unit is still stopping: waiting up to ${max}s for it..."
  for (( i = 0; i < max * 5; i++ )); do
    st="$(systemctl --user show -p ActiveState --value openbeast-stack 2>/dev/null || true)"
    [[ "$st" == deactivating ]] || break
    sleep 0.2; waited=1
  done
  if [[ "$st" == deactivating ]]; then
    echo "  still stopping after ${max}s: SIGKILL to what is left of it (systemctl --user kill -s KILL openbeast-stack)" >&2
    systemctl --user kill -s KILL openbeast-stack 2>/dev/null || true
    for (( i = 0; i < 25; i++ )); do
      st="$(systemctl --user show -p ActiveState --value openbeast-stack 2>/dev/null || true)"
      [[ "$st" == deactivating ]] || break
      sleep 0.2
    done
  fi
  (( waited )) && echo "  the previous openbeast-stack unit is down ($st)."
  return 0
}

# ---- daemon launcher: spawn the detached supervisor, wait for readiness ----
if [[ $DAEMON -eq 1 ]]; then
  mkdir -p "$RUN_DIR"
  if _pid_alive "$SUP_PID_FILE" "$(_pid_pattern supervisor)"; then
    echo "Stack already running (supervisor pid $(cat "$SUP_PID_FILE"))." >&2
    echo "Check ./start.sh --status, or ./stop.sh first." >&2
    exit 1
  fi
  preflight
  if [[ $MANAGED -eq 1 ]]; then
    echo "Starting OpenBeast in the background ($SERVE_SCRIPT)..."
  else
    echo "Starting OpenBeast in the background (inference: $(ob_backend_label) at $INFERENCE_URL, not managed here)..."
  fi
  if command -v systemd-run >/dev/null 2>&1 \
     && systemd-run --user --scope --quiet true 2>/dev/null; then
    # Transient service in a memory-capped cgroup: if anything in the stack
    # runs away, the kernel OOM-kills inside the scope; the box survives and
    # the supervisor's trap shuts the remainder down cleanly. The cap is
    # MEM_LIMIT_PCT% (default 75) of THIS machine's RAM, resolved fresh at
    # every launch — override via openbeast.conf or OPENBEAST_MEM_LIMIT_PCT.
    if ! [[ "$MEM_LIMIT_PCT" =~ ^[0-9]+$ ]] || [[ "$MEM_LIMIT_PCT" -lt 1 || "$MEM_LIMIT_PCT" -gt 100 ]]; then
      echo "Warning: MEM_LIMIT_PCT='$MEM_LIMIT_PCT' invalid (need 1-100) — using 75" >&2
      MEM_LIMIT_PCT=75
    fi
    # OB_MEMINFO: the test hook lib/hardware.sh reads too.
    MEM_TOTAL_KB=$(grep -m1 MemTotal "${OB_MEMINFO:-/proc/meminfo}" 2>/dev/null | awk '{print $2}' || true)
    MEM_TOTAL_KB="${MEM_TOTAL_KB:-33554432}"   # fallback: assume 32 GB
    # >>> per-profile memory scope (scripts/lib/memscope.sh,
    # docs/WEIGHT_STREAMING.md). A big-mode serve script (or an engine
    # profile, through its adapter's scope_file) declares the scope it needs
    # in an `# openbeast-scope:` line; only that launch on that host class
    # gets it, every other launch keeps MEM_LIMIT_PCT. No declaration: no
    # change at all.
    source "$SCRIPT_DIR/scripts/lib/memscope.sh"
    source "$SCRIPT_DIR/scripts/lib/engine.sh"
    _scope_file="$(_preflight_scope_file)"
    _scope_rc=0
    _scope="$(ob_mem_scope "$_scope_file" "$(ob_engine_host_class)" "$MEM_TOTAL_KB" "$MEM_LIMIT_PCT" \
                "$([[ -n "${OPENBEAST_MEM_LIMIT_PCT:-}" ]] && echo "$MEM_LIMIT_PCT")")" || _scope_rc=$?
    if [[ $_scope_rc -ne 0 ]]; then
      echo "  Nothing was started." >&2
      exit 1
    fi
    read -r MEM_LIMIT_PCT _scope_memlock _scope_src <<< "$_scope"
    _SCOPE_PROPS=()
    _scope_note=""
    if [[ "$_scope_src" == profile:* ]]; then
      # The daemon re-sources conf.sh: carry the raised percent in, so its
      # own arithmetic (serve.sh's prompt-cache budget) uses the real scope.
      export OPENBEAST_MEM_LIMIT_PCT="$MEM_LIMIT_PCT"
      _scope_note=", raised for ${_scope_src#profile:}"
    fi
    if [[ "$_scope_memlock" == infinity ]]; then
      if [[ "$(ob_memlock_hard)" == unlimited ]]; then
        _SCOPE_PROPS+=(-p LimitMEMLOCK=infinity)
        _scope_note+=", memlock unlimited"
      else
        echo "Warning: $SERVE_SCRIPT asks for memlock=infinity, but this session's hard limit is $(ob_memlock_hard) KiB;" >&2
        echo "         a user unit cannot exceed it, so the scope keeps it. llama.cpp's pinned host experts" >&2
        echo "         do not need it; Maya's RAM tier may. One-time fix (root), then log out and in:" >&2
        echo "         docs/WEIGHT_STREAMING.md \"Memlock\"." >&2
      fi
    fi
    unset _scope _scope_rc _scope_file _scope_memlock
    # <<< per-profile memory scope
    MEM_MAX_BYTES=$(( MEM_TOTAL_KB * 1024 / 100 * MEM_LIMIT_PCT ))
    MEM_MAX_GB=$(( MEM_MAX_BYTES / 1024 / 1024 / 1024 ))
    # A previous stack unit still stopping (a child that has not exited yet)
    # makes systemd-run refuse the name, and this start exits 1 a second
    # later: what failed `systemctl --user restart openbeast` after a model
    # switch on 2026-11-23. No supervisor is alive (checked above), so it is
    # a leftover: wait for it, bounded by its own TimeoutStopSec, then KILL it.
    _ob_stack_settle
    systemctl --user reset-failed openbeast-stack 2>/dev/null || true
    # Forward the caller's OPENBEAST_* overrides (plus WebUI admin creds) into
    # the transient unit — systemd-run starts from a CLEAN environment, so
    # without this `OPENBEAST_BIND=... ./start.sh -d` silently reverts to
    # conf/defaults inside the daemon.
    # SECRETS ARE FILTERED (any *KEY* / *PASSWORD* / *SECRET* var): unit env
    # is readable via `systemctl --user show -p Environment`, so keys must
    # not travel this way. The daemonized start.sh re-sources conf.sh, which
    # reads them from openbeast.conf (mode 600) directly — secret overrides
    # therefore belong in openbeast.conf, not per-shell env, when using -d.
    # *NOTIFY_URL* too: an ntfy topic URL is a bearer secret with an innocent
    # name (conf.sh already unexported it; this is the second lock).
    #
    # ...which must not be SILENT. `OPENBEAST_API_KEY=… OPENBEAST_BIND=<LAN>
    # ./start.sh -d` forwarded the bind and dropped the key: the daemon found
    # no key in the conf and served the model on the LAN unauthenticated.
    # A secret the caller exported that the conf file has no value for is
    # refused here, before anything is spawned.
    _lost=""
    for _v in $_CALLER_SECRET_ENV; do
      [[ -n "$(_ob_conf_value "${_v#*:}" || true)" ]] || _lost+="    ${_v%%:*}  ->  ${_v#*:}="$'\n'
    done
    if [[ -n "$_lost" ]]; then
      echo "Error: ./start.sh -d cannot take these secrets from your environment:" >&2
      printf '%s' "$_lost" >&2
      echo "  The daemon runs in a systemd unit whose environment anyone on this account" >&2
      echo "  can read (systemctl --user show), so secrets are never forwarded to it — and" >&2
      echo "  openbeast.conf has no value for the keys on the right, so the stack would" >&2
      echo "  come up WITHOUT them (a dropped API key is an unauthenticated model server)." >&2
      echo "  Set them in openbeast.conf (mode 600), then run ./start.sh -d again." >&2
      echo "  Nothing was started." >&2
      exit 1
    fi
    SETENV_ARGS=()
    while IFS= read -r _var; do
      if [[ -n "$_var" && "$_var" != *KEY* && "$_var" != *PASSWORD* && "$_var" != *SECRET* \
            && "$_var" != *NOTIFY_URL* ]]; then
        SETENV_ARGS+=(--setenv="${_var}=${!_var}")
      fi
    done < <(compgen -e | grep '^OPENBEAST_' || true)
    if [[ -n "${WEBUI_ADMIN_EMAIL:-}" ]]; then
      SETENV_ARGS+=(--setenv="WEBUI_ADMIN_EMAIL=${WEBUI_ADMIN_EMAIL}")
    fi
    # TimeoutStopSec: a child that ignores SIGTERM is SIGKILLed after
    # OB_STACK_STOP_TIMEOUT_S (30 s), not systemd's default 90 s, which equals
    # openbeast.service's own stop timeout: stop.sh's
    # `systemctl --user stop openbeast-stack` then used all of the outer
    # unit's budget, and the outer stop timed out with it.
    systemd-run --user --quiet --collect --unit=openbeast-stack \
      --description="OpenBeast stack ($(ob_stack_what))" \
      -p MemoryMax="$MEM_MAX_BYTES" -p MemorySwapMax=8G \
      -p TimeoutStopSec="${OB_STACK_STOP_TIMEOUT_S}s" \
      ${_SCOPE_PROPS[@]+"${_SCOPE_PROPS[@]}"} \
      ${SETENV_ARGS[@]+"${SETENV_ARGS[@]}"} \
      "$SCRIPT_DIR/start.sh" --_daemonized "$SERVE_SCRIPT"
    echo "  (memory-capped scope 'openbeast-stack': ${MEM_LIMIT_PCT}% of RAM = ${MEM_MAX_GB}G, swap 8G${_scope_note})"
  else
    setsid nohup "$0" --_daemonized "$SERVE_SCRIPT" \
      >>"$RUN_DIR/stack.log" 2>&1 < /dev/null &
    echo "  (systemd-run unavailable — plain background process, no memory cap)"
  fi

  if [[ $MANAGED -eq 1 ]]; then
    echo "Waiting for the model to load (log: .run/stack.log)..."
  else
    echo "Waiting for $(ob_backend_label) at $INFERENCE_URL and the stack (log: .run/stack.log)..."
  fi
  # Deadline, not an iteration count: the supervisor gives a load up to
  # LLAMA_LOAD_GRACE, and a launcher that quits first reports a failure
  # while the model is still legitimately coming up.
  _ready_deadline=$(( SECONDS + LLAMA_LOAD_GRACE + 300 ))
  _launched_at=$SECONDS
  while (( SECONDS < _ready_deadline )); do
    # Readiness = llama + the tool server (+ router when enabled; it hard-binds
    # 127.0.0.1 — see agents/router.py — so probe it there like the
    # supervisor does). Without the router term "Stack is up" would print
    # before the supervisor's router gate has passed.
    ROUTER_READY=1
    if [[ "${AGENT_ROUTER:-false}" == "true" ]]; then
      curl -s -m 2 "http://127.0.0.1:${ROUTER_PORT}/health" >/dev/null 2>&1 || ROUTER_READY=0
    fi
    # Same reasoning for the gate: without this term, `-d` prints "Stack is
    # up" and exits 0 while the supervisor may still be failing its gate
    # check — the caller would think remote clients are served when they
    # are not. /gate/health needs no auth for liveness.
    EDGE_READY=1
    if [[ "${EDGE_GATE:-false}" == "true" ]]; then
      curl -s -m 2 "http://$HEALTH_HOST:${EDGE_PORT:-8090}/gate/health" >/dev/null 2>&1 || EDGE_READY=0
    fi
    # beast-hydra: every consumer points at it, so "up" needs its process
    # answering (a 503 "no routable default yet" still counts — the report
    # below says so; the supervisor gives it HYDRA_READY_GRACE to route).
    HYDRA_UP=1
    if [[ "${HYDRA:-false}" == "true" ]]; then
      ob_hydra_answering "$HYDRA_URL" || HYDRA_UP=0
    fi
    # ob_llama_ready, not `curl -s`: llama-server answers 503 "Loading
    # model" from the moment it binds, and curl -s exits 0 on a 503 — "Stack
    # is up" printed (and openbeast.service reported started) mid-load.
    # ob_backend_ready IS ob_llama_ready for llama; vLLM / TensorFold get
    # their own rule (lib/backend.sh).
    # Unmanaged: the supervisor brings the stack up even when the remote
    # server is still down after the grace (the Sparks may simply be off),
    # so the tool server answering is the "up" signal — and the report
    # below says plainly that inference is NOT ready, never that it is.
    INFER_READY=0
    ob_backend_ready "$LLAMA_BASE" && INFER_READY=1
    if [[ $INFER_READY -eq 1 || $MANAGED -eq 0 ]] \
       && curl -s -m 2 "http://$HEALTH_HOST:3001/health" >/dev/null 2>&1 \
       && [[ $ROUTER_READY -eq 1 ]] && [[ $EDGE_READY -eq 1 ]] && [[ $HYDRA_UP -eq 1 ]]; then
      echo ""
      if [[ $INFER_READY -eq 1 ]]; then
        echo "Stack is up:"
      else
        echo "Stack is up — but inference is NOT ready:"
      fi
      if [[ $MANAGED -eq 1 ]]; then
        # The engine's own URL (a managed vLLM / TensorFold), else the port
        # INFERENCE_URL names: a hard-coded :8080 was wrong for both.
        echo "  Model server:  ${_OB_ENGINE_URL:-http://localhost:$LLAMA_PORT}"
      elif [[ $INFER_READY -eq 1 ]]; then
        echo "  Model server:  $INFERENCE_URL ($(ob_backend_label), not managed here)"
      else
        echo "  Model server:  NOT READY at $INFERENCE_URL ($(ob_backend_label), not managed here)"
        echo "                 start it where it runs (docs/SPARK_HYDRA.md for the Spark"
        echo "                 pair, docs/ENGINES.md otherwise); .run/stack.log logs the"
        echo "                 moment it becomes ready. Chat fails until then."
      fi
      echo "  Tool server:   http://localhost:3001 (OpenAPI docs at /docs)"
      # The WebUI container starts AFTER this readiness point (the
      # supervisor brings the frontend up once the model is serving), so
      # this line cannot claim it is up. Say what we can actually tell:
      # an unreachable docker daemon means it will not come up at all.
      _webui_line
      if [[ "${AGENT_ROUTER:-false}" == "true" ]]; then
        echo "  Agent router:  http://localhost:${ROUTER_PORT} (Open WebUI routes through it)"
      fi
      if [[ "${EDGE_GATE:-false}" == "true" ]]; then
        echo "  beast-gate:    http://localhost:${EDGE_PORT:-8090} (remote clients arrive here)"
      fi
      if [[ "${HYDRA:-false}" == "true" ]]; then
        if ob_hydra_ready "$HYDRA_URL"; then
          echo "  beast-hydra:   $HYDRA_URL (${HYDRA_CHECK_SUMMARY:-?}) — consumers route through it"
        else
          echo "  beast-hydra:   $HYDRA_URL — up, but NO routable default route yet (scripts/hydra.sh status)"
        fi
      fi
      if [[ "${INSTINCT:-false}" == "true" ]]; then
        echo "  beast-instinct: http://127.0.0.1:${INSTINCT_PORT} (scripts/instinct.sh status)"
      fi
      _island_line
      echo "  Status:        ./start.sh --status    Stop: ./stop.sh"
      exit 0
    fi
    if (( SECONDS - _launched_at > 20 )) && ! _pid_alive "$SUP_PID_FILE" "$(_pid_pattern supervisor)"; then
      echo "Error: supervisor exited during startup. Last log lines:" >&2
      tail -20 "$RUN_DIR/stack.log" 2>/dev/null >&2 || true
      exit 1
    fi
    sleep 2
  done
  echo "Timed out after $(( LLAMA_LOAD_GRACE / 60 + 5 )) min — inspect ./start.sh --status and .run/stack.log" >&2
  if [[ $MANAGED -eq 0 ]] && ! ob_backend_ready "$LLAMA_BASE"; then
    echo "  The $(ob_backend_label) server at INFERENCE_URL=$INFERENCE_URL never became ready —" >&2
    echo "  it is not managed here: start it where it runs (docs/SPARK_HYDRA.md for the Spark pair, docs/ENGINES.md otherwise)." >&2
  fi
  exit 1
fi

# ---- supervisor (foreground, or detached when --_daemonized) ---------------
mkdir -p "$RUN_DIR"
# A plain foreground `./start.sh` while a daemon stack is live would clobber
# its pidfiles and fight it for ports/VRAM. (The internal --_daemonized
# re-exec IS the supervisor being started, so it skips the guard.)
if [[ $DAEMONIZED -eq 0 ]] && _pid_alive "$SUP_PID_FILE" "$(_pid_pattern supervisor)"; then
  echo "Stack already running (supervisor pid $(cat "$SUP_PID_FILE"))." >&2
  echo "Check ./start.sh --status, or ./stop.sh first." >&2
  exit 1
fi
[[ $DAEMONIZED -eq 1 ]] || preflight
if [[ $DAEMONIZED -eq 1 ]]; then
  exec >>"$RUN_DIR/stack.log" 2>&1
  echo "=== OpenBeast supervisor start: $(date '+%Y-%m-%d %H:%M:%S') ($(ob_stack_what)) ==="
fi
# Transient systemd units (daemon mode) start with a minimal PATH that lacks
# ~/.local/bin, where pip --user puts console scripts. Harmless everywhere else.
export PATH="$HOME/.local/bin:$PATH"
# With its start time: 'start\.sh' in a command line is not an identity (any
# project's ./start.sh matches), and stop.sh SIGKILLs what this record names.
ob_pid_record "$SUP_PID_FILE" "$$"
# Starting on purpose ends a stop on purpose: the watchdog may recover this
# stack again (stop.sh wrote .run/stopped; healthcheck.sh honours it), and
# its relaunch budget starts fresh.
rm -f "$RUN_DIR/stopped" "$RUN_DIR/watchdog-relaunches"
# STARTING. Until the "Stack is running" banner, the tool server, router and
# gate are down because they come up only after the model has loaded. A
# watchdog tick in that window used to relaunch them itself, outside this
# scope, onto the ports this supervisor was about to bind. Its relaunches
# then served under a pid nothing recorded. healthcheck.sh --restart reads
# this marker, while the supervisor it names is alive, as "report only".
# It is removed before the banner and by cleanup().
echo "$$" > "$RUN_DIR/starting"

# The supervisor giving up on a crash-looping model is a stop too: without
# the marker the watchdog relaunched it every five minutes, forever.
_mark_gave_up() {
  printf '%s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "supervisor gave up: $1" > "$RUN_DIR/stopped"
}
# Record which serve script this stack runs so healthcheck.sh --restart can
# relaunch the SAME model instead of assuming the default. An unmanaged stack
# runs none, and a stale record would have the dashboard describe a local
# launch path (capacity.ctx_shared) that is not in use.
if [[ $MANAGED -eq 1 ]]; then
  echo "$SERVE_SCRIPT" > "$RUN_DIR/serve-script"
else
  rm -f "$RUN_DIR/serve-script"
fi

# Fail fast on docker container-name conflicts BEFORE the multi-minute model
# load. Containers named ours but owned by another compose project (e.g.
# created before the repo was renamed) make `docker compose up` fail, and
# set -e would then tear the whole stack down mid-start.
for cname in open-webui searxng; do
  owner=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$cname" 2>/dev/null || true)
  if [[ -n "$owner" && "$owner" != "openbeast" ]]; then
    echo "Error: container '$cname' belongs to compose project '$owner', not 'openbeast'." >&2
    echo "  Its data lives in a docker volume and survives removal. Fix with:" >&2
    echo "    docker rm -f $cname     # then rerun ./start.sh" >&2
    echo "  If the old project had WebUI data, see docs/INSTALL.md troubleshooting" >&2
    echo "  ('renamed repo directory') for the volume-migration steps." >&2
    rm -f "$SUP_PID_FILE" "$RUN_DIR/supervisor.start"
    exit 1
  fi
done

# Cleanup on exit: stop the tool server and llama.cpp, drop pidfiles. Runs on Ctrl+C,
# ./stop.sh (SIGTERM), and after an OOM kill takes out llama-server.
# Idempotent: the TERM path exits, which fires the EXIT trap a second time.
CLEANED=0
STOPPING=0
# Did THIS start.sh spawn them? The [17] guard deliberately leaves a live
# chat/artifact server alone, which means their pidfiles belong to another
# process — and cleanup() was deleting those pidfiles anyway on exit,
# recreating the very no-recorded-pid state the guard exists to prevent.
CHAT_OWNED=0
ARTIFACT_OWNED=0

# _rm_own_pidfile <pidfile> <our-pid> — remove a pidfile (and its .start
# sidecar) only while it still names OUR child; see the note in cleanup().
_rm_own_pidfile() {
  [[ -n "${2:-}" && -f "$1" ]] || return 0
  [[ "$(cat "$1" 2>/dev/null || true)" == "$2" ]] && rm -f "$1" "${1%.pid}.start"
  return 0
}

cleanup() {
  [[ $CLEANED -eq 1 ]] && return 0
  CLEANED=1
  echo ""
  echo "Shutting down..."
  if [[ -n "${CONFIG_PID:-}" ]]; then
    kill "$CONFIG_PID" 2>/dev/null || true
  fi
  if [[ -n "${ROUTER_PID:-}" ]]; then
    kill "$ROUTER_PID" 2>/dev/null && echo "agent router stopped."
  fi
  if [[ -n "${EDGE_PID:-}" ]]; then
    kill "$EDGE_PID" 2>/dev/null && echo "beast-gate stopped."
  fi
  # beast-instinct: the service first (instinct.sh kills by pidfile AND
  # cmdline), then its CPU scorer — the reverse of the start order.
  if [[ ${INSTINCT_STARTED:-0} -eq 1 ]]; then
    "$SCRIPT_DIR/scripts/instinct.sh" down 2>/dev/null || true
  fi
  if [[ -n "${INSTINCT_SCORER_PID:-}" ]]; then
    kill "$INSTINCT_SCORER_PID" 2>/dev/null && echo "beast-instinct CPU scorer stopped."
    rm -f "$RUN_DIR/instinct-scorer.pid" "$RUN_DIR/instinct-scorer.start"
  fi
  if [[ -n "${HYDRA_PID:-}" ]]; then
    kill "$HYDRA_PID" 2>/dev/null && echo "beast-hydra stopped."
    # only while the file still names OUR hydra: healthcheck.sh --restart
    # records a replacement in the same file, and deleting that record
    # would orphan it (the next start then dies on "port already held")
    _rm_own_pidfile "$RUN_DIR/hydra.pid" "$HYDRA_PID"
  fi
  if [[ -n "${CHAT_PID:-}" ]]; then
    kill "$CHAT_PID" 2>/dev/null && echo "beast-chat console stopped."
  fi
  if [[ -n "${ARTIFACT_PID:-}" ]]; then
    kill "$ARTIFACT_PID" 2>/dev/null && echo "beast-artifact stopped."
  fi
  if [[ -n "${MCPO_PID:-}" ]]; then
    kill "$MCPO_PID" 2>/dev/null && echo "Tool server stopped."
  fi
  if [[ -n "${LLAMA_PID:-}" ]]; then
    kill "$LLAMA_PID" 2>/dev/null && echo "llama.cpp server stopped."
  fi
  if [[ -n "${IDLE_PID:-}" ]]; then
    kill "$IDLE_PID" 2>/dev/null || true
  fi
  # beast-island last: web tools keep refusing until the stack is truly down,
  # then the state file goes with it (a stale file is ignored anyway, but a
  # stopped stack should leave nothing to explain).
  # Wait for it (bounded): a tick mid-probe when TERM lands must finish
  # BEFORE the file is removed, or it is written back afterwards. The watcher
  # also skips writes once told to stop and removes its own file.
  if [[ -n "${ISLAND_PID:-}" ]]; then
    kill "$ISLAND_PID" 2>/dev/null || true
    for _i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
      kill -0 "$ISLAND_PID" 2>/dev/null || break
      sleep 0.2
    done
    _rm_own_pidfile "$RUN_DIR/island.pid" "$ISLAND_PID"
    rm -f "${ISLAND_STATE_DIR:-$RUN_DIR}/island.json"
  fi
  # Reap any process-kind extensions we launched — identity-checked. This
  # trap also fires on every early exit of a FRESH start, i.e. against
  # pidfiles a crashed run left behind, whose numbers may now be anyone's.
  for _pf in "$RUN_DIR"/ext-*.pid; do
    [[ -e "$_pf" ]] || continue
    _n="$(basename "$_pf" .pid)"
    ob_ext_reap "$_pf" "$REPO_DIR/extensions/${_n#ext-}"
  done
  rm -f "$RUN_DIR/supervisor.pid" "$RUN_DIR/supervisor.start"
  [[ "$(cat "$RUN_DIR/starting" 2>/dev/null || true)" == "$$" ]] && rm -f "$RUN_DIR/starting"
  # The tool server, router, gate and model: only while the file still names
  # the child WE spawned, like chat/artifact/hydra. healthcheck.sh --restart
  # replaces a crashed tool server (router, gate, model) and records the
  # replacement in the same file; an unconditional rm here erased that record
  # when the supervisor later exited, leaving an orphan on the port that
  # nothing could find by pid.
  _rm_own_pidfile "$RUN_DIR/llama.pid" "${LLAMA_PID:-}"
  _rm_own_pidfile "$RUN_DIR/mcpo.pid" "${MCPO_PID:-}"
  _rm_own_pidfile "$RUN_DIR/router.pid" "${ROUTER_PID:-}"
  _rm_own_pidfile "$RUN_DIR/edge.pid" "${EDGE_PID:-}"
  # ...but only the pidfiles of servers WE started. Removing a live server's
  # recorded pid is what makes an orphan unreapable, which is the whole point
  # of the [17] guard above.
  # ...and only while the file still names OUR child. healthcheck.sh --restart
  # replaces a crashed server and records the replacement's pid in the same
  # file; "we started one once" (CHAT_OWNED) is not "this pid is ours", and
  # deleting the replacement's record recreates the unreapable-orphan state.
  [[ ${CHAT_OWNED:-0} -eq 1 ]] && _rm_own_pidfile "$RUN_DIR/chat.pid" "${CHAT_PID:-}"
  [[ ${ARTIFACT_OWNED:-0} -eq 1 ]] && _rm_own_pidfile "$RUN_DIR/artifact.pid" "${ARTIFACT_PID:-}"
  return 0
}
trap cleanup EXIT
# A FOREGROUND stack told to stop was stopped on purpose, exactly like
# ./stop.sh — and must say so the same way. Without the marker the banner's
# own advice ("Press Ctrl+C to stop the servers") was undone by
# openbeast-watchdog.timer within five minutes: no supervisor, no marker, so
# healthcheck.sh --restart reloaded the model, unsupervised and outside the
# memory-capped scope. Not for the detached supervisor: stop.sh is how that
# one is stopped and it writes the marker first, and a TERM at logout or
# shutdown is not the operator's decision. A marker already there (stop.sh
# got in first) keeps its reason.
_mark_stopped() { # _mark_stopped <reason>
  [[ $DAEMONIZED -eq 0 && ! -e "$RUN_DIR/stopped" ]] || return 0
  printf '%s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$1" > "$RUN_DIR/stopped" 2>/dev/null || true
}
trap 'STOPPING=1; _mark_stopped "Ctrl+C on a foreground ./start.sh"; cleanup; exit 143' INT
trap 'STOPPING=1; _mark_stopped "SIGTERM to a foreground ./start.sh"; cleanup; exit 143' TERM

# ---- beast-island: the launch decision, then the watcher -------------------
# Before anything that could wait on the internet (compose, Open WebUI's
# first-boot downloads). ISLAND=force islands now; auto probes (re-trying for
# up to 20 s: a boot whose DHCP is still settling is not an outage) and boots
# islanded when there is no route right now — the "power came back on the
# UPS, router still dark" boot. Islanded at launch means, for this run only:
# compose never pulls (ob_offline) and Open WebUI starts in OFFLINE_MODE.
# After the traps, so cleanup() always reaps the watcher. Every failure
# here is a warning: island mode is resilience, and a stack that refuses
# to boot over it would defeat the point.
ISLAND_PID=""
ISLAND_AT_LAUNCH=0
# Pin explicit offline intent for descendant tools even if the watcher exits.
if [[ "${ISLAND:-auto}" == force ]]; then export OPENBEAST_ISLAND=force; fi
_island_py="$SCRIPT_DIR/agents/island.py"
_was_offline=0; ob_offline && _was_offline=1
# A watcher left by a supervisor that was SIGKILLed (its trap never ran) would
# keep heartbeating next to ours and the state would flap between the two.
# The recorded one is identity-checked; the sweep catches an unrecorded one.
if ob_recorded_pid_ours "$RUN_DIR/island.pid" 'island\.py'; then
  kill "$(cat "$RUN_DIR/island.pid")" 2>/dev/null || true
fi
pkill -f "$(_ob_ere "$_island_py") watch" 2>/dev/null || true
rm -f "$RUN_DIR/island.pid" "$RUN_DIR/island.start"
if [[ "${ISLAND:-auto}" != "off" ]]; then
  # --opt=value: a probe list starting with "-" must not read as a flag.
  _island_args=(--mode "$ISLAND" --grace "$ISLAND_GRACE")
  [[ -n "${ISLAND_PROBES:-}" ]] && _island_args+=("--probes=$ISLAND_PROBES")
  _irc=0
  OPENBEAST_RUN_DIR="$ISLAND_STATE_DIR" python3 "$_island_py" init "${_island_args[@]}" || _irc=$?
  # Forced is islanded whatever init managed: a failed init must not turn
  # --offline into an online launch (the watcher islands itself too).
  if [[ $_irc -eq 3 || "$ISLAND" == "force" ]]; then
    ISLAND_AT_LAUNCH=1
    OFFLINE=true
    echo "beast-island: $(OPENBEAST_RUN_DIR="$ISLAND_STATE_DIR" python3 "$_island_py" status 2>/dev/null || true)"
    echo "              (this run: no image pulls, Open WebUI in OFFLINE_MODE, web tools refuse)"
  fi
  if [[ $_irc -ne 0 && $_irc -ne 3 ]]; then
    echo "Warning: beast-island could not make its launch decision (exit $_irc)$( [[ $ISLAND_AT_LAUNCH -eq 1 ]] && echo ' — islanded anyway (forced)' || echo ' — starting as online')." >&2
  fi
  OPENBEAST_RUN_DIR="$ISLAND_STATE_DIR" python3 "$_island_py" watch "${_island_args[@]}" "--parent=$$" &
  ISLAND_PID=$!
  ob_pid_record "$RUN_DIR/island.pid" "$ISLAND_PID"
else
  rm -f "$ISLAND_STATE_DIR/island.json"
fi
# docker-compose.yml reads this for Open WebUI's OFFLINE_MODE. Always set it
# explicitly so an inherited export never decides it. A closed-network box
# (OFFLINE=true) needs it as much as an islanded one.
if [[ $ISLAND_AT_LAUNCH -eq 1 || $_was_offline -eq 1 ]]; then
  export OPENBEAST_WEBUI_OFFLINE=true
else
  export OPENBEAST_WEBUI_OFFLINE=false
fi

# Returns 2, launching nothing, when the port is already held: our server
# would die on the bind while the holder answered /health in its place — a
# campaign's llama-server under a GPU lease, or one the watchdog relaunched.
launch_llama() {
  if _port_busy "$HEALTH_HOST" "$LLAMA_PORT"; then
    _port_refuse "$LLAMA_PORT" "the model server"
    echo "  Not launching llama-server: it could not bind." >&2
    return 2
  fi
  echo "Starting ${_OB_ENGINE_LABEL:-llama.cpp server} ($SERVE_SCRIPT)..."   # engine-plane hook
  "$SCRIPT_DIR/scripts/$SERVE_SCRIPT" &
  LLAMA_PID=$!
  echo "$LLAMA_PID" > "$RUN_DIR/llama.pid"
}

# _llama_port_ours — the listener on LLAMA_PORT is the server WE launched:
# $LLAMA_PID (every shipped serve script execs llama-server), or a child of
# it for a hand-written one that does not.
_llama_port_ours() {
  local pids rc=0 p hops
  # engine-plane hook: a container engine's listener is no child of ours;
  # its adapter answers (2 = "use the pid-tree check below").
  if [[ -n "${_OB_OWNS_FN:-}" ]]; then
    "$_OB_OWNS_FN" "$LLAMA_PID" "$LLAMA_PORT" || rc=$?
    [[ $rc -ne 2 ]] && return $rc
    rc=0
  fi
  pids="$(ob_port_pids "$LLAMA_PORT")" || rc=$?
  if [[ $rc -eq 2 || -z "$pids" ]]; then
    # The holder cannot be named here (no ss / lsof / /proc). The rule
    # _spawn_ready uses: outlive the bind-failure window, then require that
    # our process is still there.
    sleep 1
    kill -0 "$LLAMA_PID" 2>/dev/null
    return
  fi
  for p in $pids; do
    hops=0
    while [[ "$p" =~ ^[0-9]+$ && "$p" -gt 1 && $hops -lt 8 ]]; do
      [[ "$p" == "$LLAMA_PID" ]] && return 0
      p="$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' ' || true)"
      hops=$((hops + 1))
    done
  done
  return 1
}

# Returns 0 once llama-server is READY, 1 if the process dies first or the
# load outlives LLAMA_LOAD_GRACE.
#
# READY means 200 {"status":"ok"} (ob_llama_ready). This used to be
# `until curl -s .../health`, and llama-server binds its port BEFORE loading
# the model, answering 503 "Loading model" throughout — which curl -s calls
# success. So the model counted as healthy the moment the port bound:
# launch_and_wait recorded a model that then OOMed mid-load as LAST-GOOD
# (overwriting the real one, so MODEL_ROLLBACK could never fire), and fast
# boot announced "Full model live" during the load.
#
# The deadline covers the other direction: a load wedged in CUDA or on a
# stalled read says "Loading model" forever and never dies, and this loop
# waited on it forever. Past the grace the load has FAILED: stop the process
# (it still holds the port and VRAM) so a rollback can have them.
#
# READY also means OURS. The loop used to ask /health first and "is our child
# alive" only when that failed, so any server already on the port — a
# campaign's, mid-measurement — made a start whose own llama-server had died
# on the bind print "ready", record the script as last-good and carry on; the
# supervisor then burned its three relaunches against it and tore the stack
# down. Our child must be alive AND hold the listener.
wait_llama_health() {
  local t0=$SECONDS _i
  while true; do
    if ! kill -0 "$LLAMA_PID" 2>/dev/null; then
      if ${_OB_READY_FN:-ob_llama_ready} "$LLAMA_BASE"; then   # engine-plane hook
        _i="$(_port_holder "$LLAMA_PORT")"
        echo "llama-server (pid $LLAMA_PID) exited, yet a server answers on port $LLAMA_PORT${_i:+: $_i}." >&2
        echo "  It is not the one this stack launched, so it is not reported as ready." >&2
      fi
      return 1
    fi
    if ${_OB_READY_FN:-ob_llama_ready} "$LLAMA_BASE" && _llama_port_ours; then   # engine-plane hook
      return 0
    fi
    if (( SECONDS - t0 >= LLAMA_LOAD_GRACE )); then
      echo "llama-server not healthy after ${LLAMA_LOAD_GRACE}s (LLAMA_LOAD_GRACE) — stopping it; the load has failed." >&2
      kill "$LLAMA_PID" 2>/dev/null || true
      for _i in $(seq 1 20); do kill -0 "$LLAMA_PID" 2>/dev/null || break; sleep 1; done
      kill -KILL "$LLAMA_PID" 2>/dev/null || true
      for _i in $(seq 1 5); do kill -0 "$LLAMA_PID" 2>/dev/null || break; sleep 1; done
      return 1
    fi
    sleep 0.2
  done
}

# Record the serve script that just proved healthy, so a future launch that
# fails can revert to it (model load-failure rollback, conf MODEL_ROLLBACK).
record_last_good() { printf '%s\n' "$1" > "$RUN_DIR/last-good-serve-script"; }

# Re-run WebUI model configuration after the SERVED MODEL CHANGES.
#
# configure-webui.sh is backgrounded early (below) and polls /v1/models for up
# to 30s. Under FAST_BOOT it therefore wins the race against the hot-swap and
# writes a permanent WebUI model row for the BOOTSTRAP BRIDGE — leaving the real
# model with no row, hence no meta.toolIds, hence no tools attached to any chat.
# Model-load rollback has the same shape: it switches serve scripts long after
# configure-webui.sh has exited. Both silently produce a toolless WebUI.
#
# Guarded on WebUI actually being reachable, which makes this a no-op during the
# initial launch (WebUI isn't up yet and the normal backgrounded run covers it)
# and safe to call from anywhere the model changes. Idempotent and backgrounded.
reconfigure_webui_for_model() {
  curl -s -m 3 "http://localhost:3000/api/version" >/dev/null 2>&1 || return 0
  "$SCRIPT_DIR/scripts/configure-webui.sh" >/dev/null 2>&1 &
}

# Launch the current $SERVE_SCRIPT and wait for health. On failure, if rollback
# is enabled and a different last-known-good exists, launch THAT instead and
# update $SERVE_SCRIPT + the restart record. Returns 0 if some model is serving
# (original or rollback), 1 if everything failed. Records last-good on success.
# LLAMA_FAIL says why, for the caller's message: "port" (held by someone
# else — nothing was launched, and a rollback could not bind either),
# "refused" (weight registry), "weight" (its file is not on disk), or empty
# (the server died or never got ready).
launch_and_wait() {
  LLAMA_FAIL=""
  launch_llama || { LLAMA_FAIL=port; return 1; }
  # engine-serve.sh is never a last-good: it launches the managed engine,
  # exits 2 under INFERENCE_BACKEND=llama, and recording it overwrote the
  # real llama.cpp serve script a later rollback needs.
  if wait_llama_health; then
    [[ "$SERVE_SCRIPT" == "engine-serve.sh" ]] || record_last_good "$SERVE_SCRIPT"
    return 0
  fi
  local failed="$SERVE_SCRIPT" lastgood
  # serve.sh exits 3 for a WEIGHT_ENFORCE=strict supply-chain refusal. Rolling
  # back there would silently serve a DIFFERENT model than the operator
  # configured — precisely what strict mode exists to prevent. Refuse loudly
  # instead; an unvetted weight is a decision for a human, not a fallback.
  if [[ -n "${LLAMA_PID:-}" ]] && ! kill -0 "$LLAMA_PID" 2>/dev/null; then
    wait "$LLAMA_PID" 2>/dev/null; local _rc=$?
    if [[ $_rc -eq 3 ]]; then
      echo "Refusing to roll back: '$failed' was refused by serve.sh (the reason is above:" >&2
      echo "  the weight registry under WEIGHT_ENFORCE=strict, or keyless inference on a" >&2
      echo "  network bind). Serving a different model would defeat the check." >&2
      LLAMA_FAIL=refused
      return 1
    fi
    # serve.sh exits 4 when the weight file is not there, having said which
    # file and how to fetch it. At a start the operator asked for THIS model:
    # spending a minute loading a different one would bury that message and
    # answer a question nobody asked. Only the supervisor's unattended
    # relaunch (LLAMA_RELAUNCH=1: a weight that vanished under a running
    # stack) still falls back to the last-known-good, and says why.
    if [[ $_rc -eq 4 ]]; then
      LLAMA_FAIL=weight
      if [[ ${LLAMA_RELAUNCH:-0} -ne 1 ]]; then
        echo "Not rolling back to another model: the weight for '$failed' is not downloaded." >&2
        echo "  The command to fetch it is in the message above." >&2
        return 1
      fi
    fi
  fi
  if [[ "${MODEL_ROLLBACK:-true}" == "true" && -f "$RUN_DIR/last-good-serve-script" ]]; then
    lastgood="$(head -n1 "$RUN_DIR/last-good-serve-script" 2>/dev/null || true)"
    if [[ -n "$lastgood" && "$lastgood" != "$failed" && "$lastgood" != "engine-serve.sh" \
          && -x "$SCRIPT_DIR/scripts/$lastgood" ]]; then
      echo "Rollback: '$failed' failed to load — reverting to last-known-good '$lastgood'." >&2
      SERVE_SCRIPT="$lastgood"
      echo "$SERVE_SCRIPT" > "$RUN_DIR/serve-script"
      launch_llama || { LLAMA_FAIL=port; SERVE_SCRIPT="$failed"; echo "$failed" > "$RUN_DIR/serve-script"; return 1; }
      if wait_llama_health; then
        record_last_good "$SERVE_SCRIPT"
        if [[ "$LLAMA_FAIL" == weight ]]; then
          echo "Rolled back to '$SERVE_SCRIPT': the weight for '$failed' is no longer on disk (see the message above for the file and the fetch command)." >&2
        else
          echo "Rolled back to '$SERVE_SCRIPT'. Your configured model needs attention (VRAM? corrupt weight? run ./scripts/verify-weights.sh --deep)." >&2
        fi
        reconfigure_webui_for_model
        return 0
      fi
      # The rollback did not serve either: the record goes back to the script
      # the operator configured, not the one that was only tried.
      SERVE_SCRIPT="$failed"
      echo "$SERVE_SCRIPT" > "$RUN_DIR/serve-script"
    fi
  fi
  return 1
}

# Unmanaged: wait for someone else's server, bounded like a load. It is not
# ours, so a server that never answers is reported, never killed or rolled
# back — and the message names INFERENCE_URL, because that is the only knob
# on this side.
# What "inference is ready" means to an unmanaged stack: the engine itself,
# or — under HYDRA=true, where every consumer goes through it — beast-hydra
# being able to route its default route (which also covers a fleet whose
# local engine is down but whose other nodes serve).
_infer_ready() {
  if [[ "${HYDRA:-false}" == "true" ]]; then
    ob_hydra_ready "$HYDRA_URL"
  else
    ob_backend_ready "$LLAMA_BASE"
  fi
}

# UNIFIED memory (GB10 head node): re-size the stack's cap to what is really
# left. The launcher capped the scope at MEM_LIMIT_PCT of MemTotal, but here
# the model (TensorFold rank 0, outside every cgroup of ours) holds most of
# MemTotal: on spark-1 the cap was 91 GiB with 6.4 GiB available, so it could
# never fire before the box itself ran out — and a GB10 out of memory freezes
# or OOM-kills rank 0 instead of the runaway. Called once the model is READY
# (at boot both start together, and a cap measured before the model loads
# would be the same useless number), and again whenever it comes back.
# Only for an unmanaged model (a managed llama-server runs INSIDE the scope)
# and only inside the scope this launcher made. Never fatal.
#
# beast-den (BEAST_DEN=true): DEN_MEM_MAX is the one memory budget the den's
# terminals may use (docs/BEAST_DEN.md, Memory budget). It comes off the
# stack's share here, so the stack cap and the den budget together still
# leave MEM_RESERVE_GB for the model. Whole GiB, rounded up. Unset, or the
# den off: no change at all.
_DEN_RESERVE_NOTE=""
if [[ "${BEAST_DEN:-false}" == "true" && "${DEN_MEM_MAX:-}" =~ ^[0-9]+(\.[0-9]+)?$ ]]; then
  _den_gb="${DEN_MEM_MAX%%.*}"
  [[ "$DEN_MEM_MAX" == *.* && "${DEN_MEM_MAX#*.}" =~ [1-9] ]] && _den_gb=$(( _den_gb + 1 ))
  if (( _den_gb > 0 )); then
    MEM_RESERVE_GB=$(( ${MEM_RESERVE_GB:-3} + _den_gb ))
    _DEN_RESERVE_NOTE=", of which DEN_MEM_MAX=${_den_gb}G is the den's"
  fi
  unset _den_gb
fi
fit_unified_mem_cap() {
  [[ $MANAGED -eq 0 ]] || return 0
  grep -qs 'openbeast-stack\.service' "${OB_PROC_CGROUP:-/proc/self/cgroup}" || return 0
  [[ -n "${OB_GPU_UNIFIED:-}" ]] || ob_detect_gpu 2>/dev/null || true
  [[ "${OB_GPU_UNIFIED:-0}" -eq 1 ]] || return 0
  local now_b now_mb ceil_mb out cap_mb pct avail_mb short
  now_b="$(systemctl --user show -p MemoryCurrent --value openbeast-stack.service 2>/dev/null || true)"
  [[ "$now_b" =~ ^[0-9]+$ ]] && now_mb=$(( now_b / 1048576 )) || now_mb=0
  ceil_mb=$(( $(ob_meminfo_total_mb) * ${MEM_LIMIT_PCT:-75} / 100 ))
  out="$(ob_unified_mem_budget "$now_mb" $(( ${MEM_RESERVE_GB:-3} * 1024 )) "$ceil_mb")" || return 0
  read -r cap_mb pct avail_mb short <<< "$out"
  if systemctl --user set-property --runtime openbeast-stack.service \
       "MemoryMax=${cap_mb}M" >/dev/null 2>&1; then
    echo "Unified memory: ${avail_mb} MiB available beside the model — stack cap now ${cap_mb} MiB" \
         "(MemAvailable − MEM_RESERVE_GB=${MEM_RESERVE_GB:-3}G kept for the model${_DEN_RESERVE_NOTE:-}; chat jobs ${pct}% of RAM)"
  else
    echo "Warning: could not lower the stack's memory cap to ${cap_mb} MiB (systemctl set-property failed)" >&2
  fi
  if [[ "$short" == "1" ]]; then
    echo "Warning: only ${avail_mb} MiB available beside the model — the stack has no headroom past what it" >&2
    echo "         holds (or its floor eats into the ${MEM_RESERVE_GB:-3} GiB reserve). Free memory on this box" >&2
    echo "         (or shrink the model's pool)." >&2
  fi
  # The chat jobs' slice leaves the stack's cgroup (agents/chat_server.py),
  # so it needs its own share. An operator's explicit value wins.
  [[ -n "${OPENBEAST_CHAT_JOB_MEM_PCT:-}" ]] || export OPENBEAST_CHAT_JOB_MEM_PCT="$pct"
  return 0
}

# beast-hydra (opt-in, HYDRA=true): the inference router every consumer now
# talks to (docs/BEAST_HYDRA_PLAN.md §6.7). Launched BEFORE the inference
# wait so it watches the engine load, and so the unmanaged wait can ask it.
# Fatal on failure: WebUI, the router, the gate and spawned agents all point
# at it, so a stack without it has no inference at all.
launch_hydra() {
  [[ "${HYDRA:-false}" == "true" ]] || return 0
  local _i
  if ob_port_listening "$HYDRA_PORT"; then
    echo "Error: HYDRA=true but port $HYDRA_PORT is already held — an orphan beast-hydra of a" >&2
    echo "       killed stack, or a sibling worktree's. Every consumer would talk to a process" >&2
    echo "       this stack did not start. ./stop.sh, then retry (or set HYDRA_PORT)." >&2
    exit 1
  fi
  # The caller token: 32 random bytes, 0600, minted fresh per start. hydra
  # trusts forwarded identity headers only next to it (docs §6.8), and the
  # router / gate read it from OPENBEAST_HYDRA_CALLER_TOKEN_FILE (conf.sh).
  ( umask 077
    python3 -c 'import secrets; print(secrets.token_hex(32))' > "$HYDRA_CALLER_TOKEN_FILE.tmp"
    chmod 600 "$HYDRA_CALLER_TOKEN_FILE.tmp"
    mv -f "$HYDRA_CALLER_TOKEN_FILE.tmp" "$HYDRA_CALLER_TOKEN_FILE" )
  ( umask 077; : >> "$RUN_DIR/hydra.log" )
  echo "Starting beast-hydra on $HYDRA_URL (${HYDRA_CHECK_SUMMARY:-config ok})..."
  # INFERENCE_* and the key reach it through the ENVIRONMENT (conf.sh exports
  # them; LLAMA_API_KEY only when set), never argv. OPENBEAST_INFERENCE_MODEL
  # is the route id under hydra, so the engine's served id rides its own var.
  OPENBEAST_HYDRA_UPSTREAM_MODEL="${INFERENCE_MODEL:-}" \
  INFERENCE_SLOTS="${INFERENCE_SLOTS:-}" \
  OPENBEAST_HYDRA_RUN_DIR="$RUN_DIR" \
    python3 "$SCRIPT_DIR/agents/hydra.py" >> "$RUN_DIR/hydra.log" 2>&1 &
  HYDRA_PID=$!
  ob_pid_record "$RUN_DIR/hydra.pid" "$HYDRA_PID"
  for _i in $(seq 1 20); do
    if ! kill -0 "$HYDRA_PID" 2>/dev/null; then
      echo "Error: beast-hydra exited during startup. Last log lines (.run/hydra.log):" >&2
      tail -n 15 "$RUN_DIR/hydra.log" >&2 2>/dev/null || true
      rm -f "$RUN_DIR/hydra.pid"; HYDRA_PID=""
      exit 1
    fi
    ob_hydra_answering "$HYDRA_URL" && { echo "beast-hydra answering on $HYDRA_URL (pid $HYDRA_PID)"; return 0; }
    sleep 0.5
  done
  echo "Error: beast-hydra did not answer /health within 10s (.run/hydra.log)" >&2
  exit 1
}

# After the managed engine is ready: give hydra up to HYDRA_READY_GRACE to
# see it and route. Not fatal — the same stance as the unmanaged inference
# wait: say so loudly, bring everything else up.
wait_hydra_routable() {
  [[ "${HYDRA:-false}" == "true" ]] || return 0
  local t0=$SECONDS
  until ob_hydra_ready "$HYDRA_URL"; do
    if (( SECONDS - t0 >= HYDRA_READY_GRACE )); then
      echo "WARNING: beast-hydra has NO routable default route after ${HYDRA_READY_GRACE}s (HYDRA_READY_GRACE)." >&2
      echo "         Chat through it fails until it does. Inspect: scripts/hydra.sh status" >&2
      return 1
    fi
    sleep 0.2
  done
  echo "beast-hydra routing on $HYDRA_URL"
}

wait_backend_ready() {
  local t0=$SECONDS
  until _infer_ready; do
    if (( SECONDS - t0 >= LLAMA_LOAD_GRACE )); then
      echo "WARNING: inference backend NOT ready at $LLAMA_BASE after ${LLAMA_LOAD_GRACE}s (LLAMA_LOAD_GRACE)." >&2
      echo "         It is not managed by this stack (INFERENCE_BACKEND=$INFERENCE_BACKEND, INFERENCE_MANAGED=false):" >&2
      echo "         start it where it runs (docs/SPARK_HYDRA.md for the Spark pair, docs/ENGINES.md otherwise), or fix INFERENCE_URL in openbeast.conf." >&2
      echo "         Bringing up tools, WebUI and search anyway; the supervisor logs when it becomes ready." >&2
      return 1
    fi
    sleep 2
  done
}

# Fast boot (opt-in, OPENBEAST_FAST_BOOT / conf FAST_BOOT — resolved by
# lib/conf.sh): serve the tiny Qwen3-0.6B bridge on :8080 first so chat is
# live in seconds, then hot-swap to the configured model once the stack is up
# and its weights are warmed. The tool server / WebUI point at :8080 and are
# model-agnostic, so only llama-server swaps. Default off = load the real
# model directly (behavior unchanged).
# Unmanaged: there is no local llama-server to bridge or swap.
if [[ $MANAGED -eq 0 && "${FAST_BOOT:-false}" == "true" ]]; then
  echo "Fast boot: $(ob_backend_na "FAST_BOOT")"
  FAST_BOOT=false
fi
BOOTSTRAP_SERVE="serve-bootstrap.sh"
REAL_SERVE_SCRIPT="$SERVE_SCRIPT"
FAST_BOOT_ACTIVE=0
if [[ "${FAST_BOOT:-false}" == "true" && "$SERVE_SCRIPT" != "$BOOTSTRAP_SERVE" \
      && -x "$SCRIPT_DIR/scripts/$BOOTSTRAP_SERVE" ]]; then
  # The bridge weight must actually BE there. Nothing installs it: bootstrap.sh
  # downloads only the default model, so on a fresh install the 0.6B bridge is
  # absent even though it is registry-pinned, conf-exposed and documented.
  # Before this check, FAST_BOOT=true on such a box took the WHOLE stack down
  # at the health wait below ("Error: bootstrap model failed to load"), which
  # pointed at llama-server instead of at a file that was never fetched.
  #
  # Fast boot is an OPTIMISATION. A missing optimisation must degrade to the
  # normal path, never fail the boot.
  _fb_w="$( (source "$SCRIPT_DIR/scripts/lib/weights.sh" >/dev/null 2>&1; printf '%s' "${WEIGHTS_DIR:-}") || true )"
  # `|| true`: under pipefail a grep that matches nothing fails the whole
  # substitution and set -e aborts start.sh — over an OPTIMISATION, which is
  # the exact outcome the paragraph above exists to prevent.
  _fb_g="$(grep -oE 'WEIGHTS_DIR/[A-Za-z0-9._-]+\.gguf' "$SCRIPT_DIR/scripts/$BOOTSTRAP_SERVE" \
           | head -1 | sed 's|WEIGHTS_DIR/||' || true)"
  if [[ -n "$_fb_w" && -n "$_fb_g" && ! -f "$_fb_w/$_fb_g" ]]; then
    echo "Fast boot is on but its bridge weight is missing: $_fb_w/$_fb_g" >&2
    echo "  Nothing downloads it — bootstrap.sh fetches only the default model." >&2
    echo "  Get it:  ./scripts/fetch-weight.sh $_fb_g" >&2
    echo "  Continuing WITHOUT fast boot; the configured model loads directly." >&2
  else
    FAST_BOOT_ACTIVE=1
    SERVE_SCRIPT="$BOOTSTRAP_SERVE"
    echo "Fast boot: bringing up the bootstrap model for instant chat; $REAL_SERVE_SCRIPT loads next."
  fi
fi

launch_hydra

if [[ $MANAGED -eq 0 ]]; then
  echo "Waiting for the $(ob_backend_label) server at $LLAMA_BASE (not managed here — nothing is launched)..."
  if [[ "${MODEL_ROLLBACK:-true}" == "true" ]]; then
    echo "  $(ob_backend_na "Model rollback")"
  fi
  # Not ready is NOT fatal: the remote server is someone else's to start,
  # and taking tools, WebUI and search down with it helps nobody.
  INFER_UP=0
  if wait_backend_ready; then
    INFER_UP=1
    echo "$(ob_backend_label) ready at $LLAMA_BASE"
    fit_unified_mem_cap
  fi
elif [[ $FAST_BOOT_ACTIVE -eq 1 ]]; then
  echo "Waiting for llama.cpp server to be ready..."
  # Phase 1 is the tiny bridge — it IS the fallback, so no rollback/record here.
  launch_llama || exit 1
  if ! wait_llama_health; then
    echo "Error: bootstrap model failed to load — see output above" >&2
    exit 1
  fi
else
  echo "Waiting for ${_OB_ENGINE_LABEL:-llama.cpp server} to be ready..."   # engine-plane hook
  # Real model, with load-failure rollback to the last-known-good.
  if ! launch_and_wait; then
    case "$LLAMA_FAIL" in
      port)    echo "Error: no model server was started — the port is held (see above)." >&2 ;;
      refused) echo "Error: the configured model was refused (see above); nothing is serving." >&2 ;;
      weight)  echo "Error: $SERVE_SCRIPT cannot start — its weight file is not downloaded." >&2
               echo "       Fetch it with the command above, then ./start.sh again. Nothing is serving." >&2 ;;
      *)       echo "Error: llama-server did not come up — see its output above. Usual causes:" >&2
               echo "       not enough free VRAM (nvidia-smi), or a damaged weight" >&2
               echo "       (./scripts/verify-weights.sh --deep). No healthy model to roll back to." >&2 ;;
    esac
    exit 1
  fi
fi
if [[ $MANAGED -eq 1 ]]; then
  echo "${_OB_ENGINE_LABEL:-llama.cpp server} ready on ${_OB_ENGINE_URL:-http://localhost:8080}"   # engine-plane hook
  wait_hydra_routable || true
fi

# Regenerate the skill menu (configure-webui.sh, backgrounded later, does it
# again before it stores the prompt). Non-fatal — a broken generator must not
# block startup.
python3 "$SCRIPT_DIR/scripts/generate-skill-index.py" >/dev/null 2>&1 || true

# No KV "warm-up" request here any more. It sent system prompt + "hi" with no
# tools and thinking off, to prime the prefix of the first real chat — but
# the chat template renders the reasoning line and the whole # Tools block
# BEFORE the system text, so a real WebUI request shares 3 tokens with it
# (measured 2026-10-09: 3,254 tokens warmed, 8,731 in the real first prompt,
# common prefix 3). It cost a second of GPU per boot, printed "KV cache
# warmed", and warmed nothing.

echo "Starting identity tool server (WebUI OpenAPI tools) on http://localhost:3001..."
python3 -c 'import fastapi, uvicorn' 2>/dev/null \
  || { echo "Error: the tool server's Python packages are missing (fastapi / uvicorn do not import)." >&2
       # Not `pip install --user -r …`: that fails with externally-managed-
       # environment on Arch, Debian 12+ and Ubuntu 24.04, and skips the
       # hash-pinned lock. pydeps.sh handles both.
       echo "  Install the pinned set: ./scripts/pydeps.sh install   — then ./start.sh again." >&2
       exit 1; }
# Private, persistent workspace for files the chat model writes via the direct
# tools (conf.sh exports OPENBEAST_FILES_DIR; the tool server shards it per
# user when identity headers are present). Created 0700 so generated
# reports/charts aren't world-readable the way the old /tmp default was —
# matters on a multi-user / tailnet-exposed box. An EXISTING dir's mode is
# the user's choice: leave it alone, just warn if it's open.
if [[ ! -d "$OPENBEAST_FILES_DIR" ]]; then
  mkdir -p "$OPENBEAST_FILES_DIR" && chmod 700 "$OPENBEAST_FILES_DIR"
else
  _files_mode="$(stat -c '%a' "$OPENBEAST_FILES_DIR" 2>/dev/null || echo '')"
  if [[ -n "$_files_mode" && "${_files_mode: -2}" != "00" ]]; then
    echo "Warning: $OPENBEAST_FILES_DIR is group/world-accessible (mode $_files_mode);" >&2
    echo "         chmod 700 it if the model's files should stay private." >&2
  fi
fi
# agents/openapi_tools.py replaced mcpo here (docs/archive/IDENTITY_TOOLS_PLAN.md):
# it reads the WebUI identity headers mcpo dropped (per-user workspace
# sharding + audit log), and enforces BOTH RBAC Phase 2 keys in one process
# — admin key = all tools, guest key = web_search / fetch / weather, no keys = open
# Phase-1 behavior. Keys come from conf.sh env (scripts/setup-mcpo-keys.sh).
if [[ -n "${OPENBEAST_MCPO_ADMIN_KEY:-}" && -n "${OPENBEAST_MCPO_GUEST_KEY:-}" ]]; then
  echo "  (RBAC Phase 2 keys active: admin + guest profiles on :3001)"
fi
# The preflight checked :3001 before the model load; anything can have taken
# it since.
if _port_busy "$HEALTH_HOST" 3001; then
  _port_refuse 3001 "the tool server"
  exit 1
fi
python3 "$SCRIPT_DIR/agents/openapi_tools.py" &
MCPO_PID=$!
echo "$MCPO_PID" > "$RUN_DIR/mcpo.pid"
# Verify it actually serves — a blind sleep once masked a dead tool server —
# and that the one serving is OURS (_ready_ours).
MCPO_UP=0
_t0=$SECONDS
while (( SECONDS - _t0 < 30 )); do
  if ! kill -0 "$MCPO_PID" 2>/dev/null; then
    _lost_bind "tool server" 3001
    exit 1
  fi
  _h="$(curl -fsS -m 2 "http://$HEALTH_HOST:3001/health" 2>/dev/null || true)"
  [[ "$_h" == *'"status"'* ]] && _ready_ours "$MCPO_PID" 3001 && { MCPO_UP=1; break; }
  sleep 0.2
done
[[ $MCPO_UP -eq 1 ]] || { echo "Error: tool server not serving after 30s" >&2; exit 1; }
echo "Tool server ready on http://localhost:3001"

# beast-instinct (opt-in; docs/BEAST_INSTINCT_PLAN.md §5.9) — the decision
# plane. Its CPU scorer first (INSTINCT_SCORER=true: Qwen3-0.6B on
# 127.0.0.1:8082, CPU only, no GPU lease), then the service
# (INSTINCT=true: 127.0.0.1:INSTINCT_PORT). Deliberately NON-FATAL: every
# consumer fails OPEN to today's behaviour when instinct is absent, so an
# instinct that will not start is a warning, never a reason to take the
# stack down. Started before the router, which may consult it.
INSTINCT_STARTED=0
if [[ "${INSTINCT_SCORER:-false}" == "true" ]]; then
  _isc_port="${INSTINCT_SCORER_PORT:-8082}"
  if _pid_alive "$RUN_DIR/instinct-scorer.pid" "$(_pid_pattern instinct-scorer)"; then
    echo "beast-instinct scorer already running (pid $(cat "$RUN_DIR/instinct-scorer.pid")) — leaving it alone."
  else
    echo "Starting beast-instinct CPU scorer on http://127.0.0.1:${_isc_port}..."
    ( umask 077; : >> "$RUN_DIR/instinct-scorer.log" )
    "$SCRIPT_DIR/scripts/serve-instinct-scorer.sh" >> "$RUN_DIR/instinct-scorer.log" 2>&1 &
    INSTINCT_SCORER_PID=$!
    ob_pid_record "$RUN_DIR/instinct-scorer.pid" "$INSTINCT_SCORER_PID"
    _isc_up=0
    _t0=$SECONDS
    while (( SECONDS - _t0 < 60 )); do
      kill -0 "$INSTINCT_SCORER_PID" 2>/dev/null || break
      ob_llama_ready "http://127.0.0.1:${_isc_port}" && { _isc_up=1; break; }
      sleep 0.2
    done
    if [[ $_isc_up -eq 1 ]]; then
      echo "beast-instinct scorer ready on http://127.0.0.1:${_isc_port} (pid $INSTINCT_SCORER_PID)"
    elif ! kill -0 "$INSTINCT_SCORER_PID" 2>/dev/null; then
      echo "WARNING: the beast-instinct scorer exited during startup (.run/instinct-scorer.log);" >&2
      echo "         instinct falls back to its rules/linear engines." >&2
      tail -n 5 "$RUN_DIR/instinct-scorer.log" >&2 2>/dev/null || true
      rm -f "$RUN_DIR/instinct-scorer.pid"; INSTINCT_SCORER_PID=""
    else
      echo "WARNING: the beast-instinct scorer is not ready after 60s — still loading? (.run/instinct-scorer.log)" >&2
    fi
  fi
fi
if [[ "${INSTINCT:-false}" == "true" ]]; then
  echo "Starting beast-instinct on http://127.0.0.1:${INSTINCT_PORT}..."
  # instinct.sh owns the pre-bind check, the 0600 key and the pidfile. The
  # config loader lints engine URLs against the primary, hydra, and the ports
  # this stack runs the router and beast-gate on (I7) — pass the live ones.
  if INSTINCT_CONFIG="$INSTINCT_CONFIG" INSTINCT_PORT="$INSTINCT_PORT" \
     INSTINCT_RUN_DIR="$RUN_DIR" HYDRA_URL="${HYDRA_URL:-}" \
     OPENBEAST_ROUTER_PORT="${ROUTER_PORT:-8088}" OPENBEAST_EDGE_PORT="${EDGE_PORT:-8090}" \
       "$SCRIPT_DIR/scripts/instinct.sh" up; then
    INSTINCT_STARTED=1
  else
    echo "WARNING: beast-instinct did not start (.run/instinct.log) — every consumer fails open" >&2
    echo "         to today's behaviour without it. Retry: scripts/instinct.sh up" >&2
  fi
fi

# Agent-spawn router (opt-in, AGENT_ROUTER=true). Sits on ROUTER_PORT in front
# of llama-server (8080); frontends point at it via OPENBEAST_MODEL_URL. Needs
# the tool server up (it spawns through it). llama-server stays direct on 8080 so evals and
# spawned agents are never routed. See docs/RESEARCH_FINDINGS §8-11.
if [[ "${AGENT_ROUTER:-false}" == "true" ]]; then
  echo "Starting agent-spawn router on http://localhost:${ROUTER_PORT}..."
  # Upstreams on the PROBE host, not a hardcoded 127.0.0.1: llama-server and
  # the tool server bind BIND_HOST, and a socket bound to a specific LAN or
  # tailnet address refuses 127.0.0.1 — every routed request was a 502 while
  # every health probe (which did follow BIND_HOST) reported green.
  # Opt-in extras go into the ROUTER's environment only (never exported
  # stack-wide), and only when on — a default stack launches it exactly as
  # before (`env` with no assignments just execs python3, same pid):
  #   ROUTER_INSTINCT       the router's ceiling for router.spawn_intent
  #                         (+ where the instinct service answers);
  #   ROUTER_CLASSIFY_MODEL "classify" under HYDRA=true when hydra.toml has
  #                         that route, so the generative classify can be
  #                         placed off the one-slot primary. Without the route
  #                         it names HYDRA_DEFAULT_MODEL, the route agents use.
  _router_env=()
  if [[ "${ROUTER_INSTINCT:-off}" != "off" ]]; then
    _router_env+=(ROUTER_INSTINCT="$ROUTER_INSTINCT" INSTINCT_URL="http://127.0.0.1:${INSTINCT_PORT}")
    # The key file the service mints (its config's [service].key_file) —
    # the PATH only; the client reads the 0600 file itself.
    _ikf="$(PYTHONPATH="$SCRIPT_DIR/agents" INSTINCT_CONFIG="$INSTINCT_CONFIG" \
            python3 -m instinct.cli cfg 2>/dev/null | sed -n 's/^INSTINCT_KEY_FILE=//p' || true)"
    [[ -n "$_ikf" ]] && _router_env+=(INSTINCT_KEY_FILE="$_ikf")
    if [[ "${INSTINCT:-false}" != "true" ]]; then
      echo "  Note: ROUTER_INSTINCT=$ROUTER_INSTINCT but INSTINCT=false — the router fails open to" >&2
      echo "        today's path until an instinct service answers (scripts/instinct.sh up)." >&2
    fi
  fi
  if [[ "${HYDRA:-false}" == "true" && "$HYDRA_CLASSIFY_ROUTE" == "true" ]]; then
    _router_env+=(ROUTER_CLASSIFY_MODEL=classify)
  elif [[ "${HYDRA:-false}" == "true" ]]; then
    # Name the default route: a model-less classify body only works through
    # hydra's unknown_model = "default" fallback, and "404" would quietly
    # turn every classification (and so every spawn) into an error.
    _router_env+=(ROUTER_CLASSIFY_MODEL="$HYDRA_DEFAULT_MODEL")
  fi
  if _port_busy 127.0.0.1 "$ROUTER_PORT"; then
    _port_refuse "$ROUTER_PORT" "the agent router, ROUTER_PORT"
    exit 1
  fi
  OPENBEAST_ROUTER_PORT="$ROUTER_PORT" \
  OPENBEAST_LLAMA_UPSTREAM="$CONSUMER_BASE" \
  OPENBEAST_MCPO_URL="http://$HEALTH_HOST:3001" \
    env ${_router_env[@]+"${_router_env[@]}"} python3 "$SCRIPT_DIR/agents/router.py" &
  ROUTER_PID=$!
  ob_pid_record "$RUN_DIR/router.pid" "$ROUTER_PID"   # with its start time (lib/proc.sh)
  ROUTER_UP=0
  _t0=$SECONDS
  # ANY HTTP answer is a live router (it forwards /health upstream) — but
  # only from the process we started (_ready_ours).
  while (( SECONDS - _t0 < 20 )); do
    if ! kill -0 "$ROUTER_PID" 2>/dev/null; then
      _lost_bind "agent router" "$ROUTER_PORT"; exit 1
    fi
    curl -s -m 2 "http://127.0.0.1:${ROUTER_PORT}/health" >/dev/null 2>&1 \
      && _ready_ours "$ROUTER_PID" "$ROUTER_PORT" && { ROUTER_UP=1; break; }
    sleep 0.2
  done
  [[ $ROUTER_UP -eq 1 ]] || { echo "Error: agent router not serving after 20s" >&2; exit 1; }
  echo "Agent router ready on http://localhost:${ROUTER_PORT} (Open WebUI routes through it)"
fi

# beast-gate (opt-in, EDGE_GATE=true) — the identity-aware inference edge for
# REMOTE clients (docs/BEAST_SLOT.md). Local frontends are unaffected: they
# keep talking to llama-server / the router on loopback. Publishing changes
# only on the tailnet side (setup-tailscale.sh points :8443 here).
if [[ "${EDGE_GATE:-false}" == "true" ]]; then
  echo "Starting beast-gate on http://localhost:${EDGE_PORT}..."
  # The serve's declaration for the gate's tool-schema pass (.run/gate-serve.json,
  # agents/gate_limits.py; the pass is off when nothing declares it). An engine
  # this stack launches is declared here, at every start. An unmanaged one (the
  # Spark pair) is declared by its switch (beast-spark), so it is left alone.
  # GATE_SCHEMA_INLINE=on|off in openbeast.conf forces either way.
  if [[ $MANAGED -eq 1 ]]; then
    case "${INFERENCE_BACKEND:-llama}" in
      # llama.cpp's json-schema-to-grammar rejects a pattern not anchored ^...$
      # (it resolves local $refs and puts required properties first itself)
      llama) _OB_GS=on ;;
      # never checked against the three cases: on, as before 2026-12-23
      basalt|vllm|tensorfold|maya) _OB_GS=on ;;
      *) _OB_GS=off ;;
    esac
    python3 "$SCRIPT_DIR/agents/gate_limits.py" serve-set "$RUN_DIR/gate-serve.json" "$_OB_GS" \
      "${INFERENCE_BACKEND:-llama}" "start.sh: the engine this stack launches" >/dev/null \
      || echo "Warning: beast-gate's serve declaration not written ($RUN_DIR/gate-serve.json)" >&2
    unset _OB_GS
  fi
  # Upstream on the probe host for the same reason as the router's above.
  # Under HYDRA=true the gate's upstream is hydra (CONSUMER_BASE) and it
  # vouches for the device it authenticated with X-Hydra-Caller.
  if _port_busy "$HEALTH_HOST" "$EDGE_PORT"; then
    _port_refuse "$EDGE_PORT" "beast-gate, EDGE_PORT"
    exit 1
  fi
  OPENBEAST_REPO_DIR="$SCRIPT_DIR" \
  OPENBEAST_LLAMA_UPSTREAM="$CONSUMER_BASE" \
    python3 "$SCRIPT_DIR/agents/edge.py" &
  EDGE_PID=$!
  ob_pid_record "$RUN_DIR/edge.pid" "$EDGE_PID"
  EDGE_UP=0
  _t0=$SECONDS
  while (( SECONDS - _t0 < 20 )); do
    if ! kill -0 "$EDGE_PID" 2>/dev/null; then
      _lost_bind "beast-gate" "$EDGE_PORT"; exit 1
    fi
    _h="$(curl -sS -m 2 "http://$HEALTH_HOST:${EDGE_PORT}/gate/health" 2>/dev/null || true)"
    [[ "$_h" == *beast-gate* ]] && _ready_ours "$EDGE_PID" "$EDGE_PORT" && { EDGE_UP=1; break; }
    sleep 0.2
  done
  [[ $EDGE_UP -eq 1 ]] || { echo "Error: beast-gate not serving after 20s" >&2; exit 1; }
  # `|| true`: under set -e a non-matching grep here would abort start.sh
  # AFTER the stack is already up, tearing down a healthy rig over a cosmetic
  # status line.
  # The gate's introspection detail needs proof-of-locality (the transport
  # peer is useless: tailscale serve proxies from 127.0.0.1). The token file
  # is 0600 and only readable on this box.
  _EDGE_TOK=$(cat "$RUN_DIR/edge-local.token" 2>/dev/null || true)
  # The header goes through ob_curl_hdr (curl --config on fd 3), never argv:
  # /proc/*/cmdline is world-readable, and this token unlocks /gate/*.
  _EDGE_AUTH=$(ob_curl_hdr "${_EDGE_TOK:+X-OpenBeast-Local: $_EDGE_TOK}" -s -m 2 "http://$HEALTH_HOST:${EDGE_PORT}/gate/health" 2>/dev/null | grep -o '"auth":"[a-z]*"' | cut -d'"' -f4 || true)
  echo "beast-gate ready on http://localhost:${EDGE_PORT} (auth=${_EDGE_AUTH:-?})"
  if [[ "$_EDGE_AUTH" == "closed" ]]; then
    echo "  No devices enrolled yet — remote clients will get 401 until:"
    echo "    ./scripts/clients.sh enroll <device-id>"
  fi
fi

# beast-chat (opt-in, BEAST_CHAT=true) — the operator console for this rig's
# own agent and job sessions (docs/BEAST_CHAT.md). Loopback like the tool
# server; setup-tailscale.sh --publish-chat is what makes it reachable from a
# phone. Deliberately NON-FATAL at every step below: the console is an
# observability surface, and a stack that refuses to boot because its window
# is cracked is worse than a stack with no window. Contrast the tool server,
# whose absence means the model has no tools at all.
if [[ "${BEAST_CHAT:-false}" == "true" ]]; then
  if [[ ! -f "$SCRIPT_DIR/agents/chat_server.py" ]]; then
    echo "Warning: BEAST_CHAT=true but agents/chat_server.py is missing — skipping." >&2
  else
    if _pid_alive "$RUN_DIR/chat.pid" "$(_pid_pattern chat)"; then
      # The same guard, for the same reason as beast-artifact below: this
      # branch overwrote chat.pid with an unbindable replacement in the
      # orphaned-stack state too. The review named the artifact branch; the
      # defect is the class, and fixing one of two identical holes is not
      # fixing it.
      echo "beast-chat already running (pid $(cat "$RUN_DIR/chat.pid")) — leaving it alone."
    else
      echo "Starting beast-chat console on http://localhost:${CHAT_PORT:-3003}..."
      # Not $HEALTH_HOST: chat_server binds OPENBEAST_CHAT_BIND (loopback)
      # whatever BIND_HOST says, so probing the LAN address reported a
      # healthy console as down.
      _chat_host="$(ob_probe_host "${OPENBEAST_CHAT_BIND:-127.0.0.1}")"    # set -u: normally unset
      _rc=0
      _spawn_ready beast-chat chat "${CHAT_PORT:-3003}" \
        "http://$_chat_host:${CHAT_PORT:-3003}/api/chat/health" \
        ob_exec_chat_server "$SCRIPT_DIR/agents/chat_server.py" || _rc=$?
      CHAT_PID="$SPAWN_PID"
      [[ -n "$CHAT_PID" ]] && CHAT_OWNED=1
      if [[ $_rc -eq 0 ]]; then
        echo "beast-chat ready on http://localhost:${CHAT_PORT:-3003}"
        # beast-den (BEAST_DEN=true): its routes are inside beast-chat. The
        # start does NOT launch tmux (docs/BEAST_DEN.md, boot gate): the den's
        # server starts with the first terminal someone asks for, and a
        # terminal lost at a reboot is reported, never respawned.
        if [[ "${BEAST_DEN:-false}" == "true" ]]; then
          echo "  beast-den is mounted in it; its tmux server starts with the first terminal, not here."
        fi
        if [[ -z "${CHAT_OPERATORS:-}" ]]; then
          echo "  CHAT_OPERATORS is empty — once published, EVERY tailnet login can"
          echo "  read every session. Set it in openbeast.conf to pin it to you."
        fi
      elif [[ $_rc -eq 1 ]]; then
        # A pid left on record after the process died is a number the kernel
        # will hand to something else — _spawn_ready removed it.
        echo "Warning: beast-chat not serving after 20s — the rest of the stack is fine." >&2
        echo "         Diagnose with: ./scripts/doctor.sh" >&2
      fi
    fi
  fi
fi

# beast-artifact (opt-in, BEAST_ARTIFACT=true) — the publish-and-view service
# for model- or script-authored HTML (docs/BEAST_ARTIFACT_PLAN.md). Binds
# BIND_HOST (loopback by default); setup-tailscale.sh --publish-artifact puts
# it on :8446 for phones. A login header counts only from a peer on this host
# (loopback, or the bind address itself — how tailscale serve reaches a LAN
# bind), so a LAN caller dialling the port directly is anonymous: 404.
# It SERVES the pages; it is not on the publish path for the tools —
# publish_artifact/list_artifacts call the store (agents/artifact.py) in
# process. scripts/artifact.sh is the one that speaks HTTP to it, with the
# proof-of-locality token. So a failure here costs viewing, not publishing.
if [[ "${BEAST_ARTIFACT:-false}" == "true" ]]; then
  # [17] GUARD THE SPAWN, not the delete. In the orphaned-stack state (the
  # supervisor was SIGKILLed, so its EXIT trap never reaped the children) a
  # fresh ./start.sh passed the supervisor guard and spawned a replacement
  # that CANNOT BIND the port — then wrote its pid over the pidfile and, when
  # the health probe failed, deleted the file, erasing the still-live server's
  # recorded pid. The cost is not cosmetic: scripts/healthcheck.sh --restart
  # (driven every 5 minutes by openbeast-watchdog.timer) then finds no pid,
  # never kills the wedged orphan, and loops on an unbindable replacement
  # forever. Refusing to spawn prevents the destroying write in the first
  # place, rather than trying to patch the erasure after it happened.
  if _pid_alive "$RUN_DIR/artifact.pid" "$(_pid_pattern artifact)"; then
    echo "beast-artifact already running (pid $(cat "$RUN_DIR/artifact.pid")) — leaving it alone."
  else
    echo "Starting beast-artifact on http://localhost:${ARTIFACT_PORT:-3004}..."
    _rc=0
    _spawn_ready beast-artifact artifact "${ARTIFACT_PORT:-3004}" \
      "http://$HEALTH_HOST:${ARTIFACT_PORT:-3004}/api/artifacts/health" \
      env OPENBEAST_REPO_DIR="$SCRIPT_DIR" OPENBEAST_ARTIFACT_PORT="${ARTIFACT_PORT:-3004}" \
        python3 "$SCRIPT_DIR/agents/artifact_server.py" || _rc=$?
    ARTIFACT_PID="$SPAWN_PID"
    [[ -n "$ARTIFACT_PID" ]] && ARTIFACT_OWNED=1
    if [[ $_rc -eq 0 ]]; then
      echo "beast-artifact ready on http://localhost:${ARTIFACT_PORT:-3004} (publish: ./scripts/artifact.sh publish <file.html>)"
    elif [[ $_rc -eq 1 ]]; then
      # WARNING, not fatal: this is an opt-in cosmetic service. Taking the whole
      # stack — the model included — down because a page viewer failed to bind
      # is a far worse outcome than not being able to open an artifact URL.
      echo "WARNING: beast-artifact did not come up (see its output above)." >&2
      echo "         The rest of the stack, llama-server included, is unaffected;" >&2
      echo "         artifact URLs will not serve until it starts. Publishing" >&2
      echo "         through the model's tools still works (in-process store)." >&2
      echo "         Retry it on its own:  ./scripts/healthcheck.sh --restart" >&2
      [[ -n "$ARTIFACT_PID" ]] && kill "$ARTIFACT_PID" 2>/dev/null || true
      rm -f "$RUN_DIR/artifact.pid"
      ARTIFACT_PID=""
    fi
  fi
fi

# beast-diffusion's page (BEAST_DIFFUSION_PAGE, default auto): make sure it is
# up. It needs no GPU and no engine, and it is NOT one of this stack's
# children: scripts/video.sh owns it (its own systemd user unit when autostart
# is on), so ./stop.sh, which frees the card for the video engine, leaves the
# page running. Never fatal: a page that will not start costs viewing only.
if [[ "${BEAST_DIFFUSION_PAGE:-auto}" == "true" ]] \
   || { [[ "${BEAST_DIFFUSION_PAGE:-auto}" == "auto" ]] && [[ -d "${BEAST_VIDEO_HOME:-$HOME/beast-video}" ]]; }; then
  if _bd_out="$("$SCRIPT_DIR/scripts/video.sh" page 2>&1)"; then
    echo "${_bd_out%%$'\n'*}"
  else
    echo "WARNING: the beast-diffusion page did not start (the rest of the stack is unaffected):" >&2
    echo "         ${_bd_out##*$'\n'}" >&2
  fi
fi

echo "Starting Open WebUI..."
# Boot race: as a user unit, openbeast.service can't order itself after the
# SYSTEM docker.service (user managers ignore system-unit deps), so at boot
# we may get here — with the model already loaded — before dockerd is up.
# Failing under set -e would tear the whole loaded stack down; wait instead.
if ! docker info >/dev/null 2>&1; then
  echo "  (docker daemon not ready — waiting up to 60s)"
  for _i in $(seq 1 30); do
    docker info >/dev/null 2>&1 && break
    sleep 2
  done
fi
# NOT fatal: by this point the model is loaded (multi-minute cost) and the
# tool server is serving. A frontend-only failure (docker wait above expired,
# registry hiccup on the pinned digest) must not tear the working stack down
# via set -e.
# Merge any enabled compose-kind extension fragments (scripts/lib/extensions.sh)
# alongside the core compose file so optional services come up with the stack.
COMPOSE_FILES=(-f "$SCRIPT_DIR/docker-compose.yml")
while IFS= read -r _cf; do [[ -n "$_cf" ]] && COMPOSE_FILES+=("$_cf"); done < <(ob_ext_compose_args)
# OFFLINE: compose's default pull policy reaches a registry whenever the local
# store lacks the pinned digest, which on a closed network is a stall followed
# by a confusing failure. `--pull never` turns that into an immediate, honest
# "the image is not here".
# Islanded at launch by a boot race? The launch probe ran seconds after boot;
# by now (after the model wait) the watcher may have seen the route come
# back. On spark-1 it had, 30 s later — and Open WebUI was still created in
# OFFLINE_MODE minutes after that, for the whole 43 h run (ops review). Auto
# mode only: forced (--offline) and OFFLINE=true stay offline.
if [[ $ISLAND_AT_LAUNCH -eq 1 && "${ISLAND:-auto}" == "auto" && $_was_offline -eq 0 ]] \
   && OPENBEAST_RUN_DIR="$ISLAND_STATE_DIR" python3 "$_island_py" status >/dev/null 2>&1; then
  echo "beast-island: the internet came back before the frontends started — Open WebUI starts online."
  ISLAND_AT_LAUNCH=0
  OFFLINE=false
  export OPENBEAST_WEBUI_OFFLINE=false
fi
COMPOSE_UP=(up -d)
if ob_offline; then
  COMPOSE_UP+=(--pull never)
fi
COMPOSE_FAILED=0
if ! docker compose "${COMPOSE_FILES[@]}" "${COMPOSE_UP[@]}"; then
  COMPOSE_FAILED=1
  # Not a bare `docker compose up -d`: compose needs the environment conf.sh
  # exports (the SearXNG secret is required), which healthcheck.sh sources.
  echo "Warning: frontend containers failed to start — model API (:8080) and tools (:3001) are still up. Retry with: ./scripts/healthcheck.sh --restart" >&2
  if [[ $ISLAND_AT_LAUNCH -eq 1 ]]; then
    echo "         beast-island: no internet at launch, so nothing was pulled — the" >&2
    echo "         images must already be on this box (docker images)." >&2
  elif ob_offline; then
    echo "         OFFLINE=true, so nothing was pulled. Images are the fourth of" >&2
    echo "         the four fetches a closed network cannot do. Move them with" >&2
    echo "         docker save/load from a connected box — and note the trap:" >&2
    echo "         docker-compose.yml pins by DIGEST, and a digest-pinned" >&2
    echo "         reference cannot be satisfied by a locally retagged image," >&2
    echo "         so the compose reference has to change too." >&2
  fi
fi

# Launch enabled process-kind extensions (each run.sh execs its server in the
# foreground; we background + pidfile it, and cleanup() reaps them on exit).
while IFS= read -r _ext; do
  [[ -z "$_ext" ]] && continue
  # A hand-edited EXTENSIONS="dashboard/" names a real directory, and the
  # pidfile write below then fails under set -e — tearing the stack down
  # after the model load. Skip the word, loudly (ext.sh validates the same).
  if [[ ! "$_ext" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]]; then
    echo "Warning: skipping invalid extension name '$_ext' in EXTENSIONS (fix it in openbeast.conf)." >&2
    continue
  fi
  # The [17] guard, for extensions: a live one (an orphan of a SIGKILLed
  # supervisor) keeps its port, so a replacement cannot bind — and writing
  # its pid over the record made the live one unreapable.
  if ob_recorded_pid_ours "$RUN_DIR/ext-$_ext.pid" "$(_ob_ere "$REPO_DIR/extensions/$_ext/")"; then
    echo "Extension $_ext already running (pid $(cat "$RUN_DIR/ext-$_ext.pid")) — leaving it alone."
    continue
  fi
  echo "Starting extension: $_ext"
  "$REPO_DIR/extensions/$_ext/run.sh" >>"$RUN_DIR/ext-$_ext.log" 2>&1 &
  ob_pid_record "$RUN_DIR/ext-$_ext.pid" "$!"
done < <(ob_ext_processes)

# Configure Open WebUI (tool server + native function calling) in background
"$SCRIPT_DIR/scripts/configure-webui.sh" &
CONFIG_PID=$!

# Every service of this start is up (or reported): from here a DOWN one is
# the watchdog's to repair.
rm -f "$RUN_DIR/starting"
echo ""
echo "Stack is running:"
if [[ $MANAGED -eq 1 ]]; then
  echo "  Model server:  ${_OB_ENGINE_URL:-http://localhost:$LLAMA_PORT}"
elif [[ ${INFER_UP:-0} -eq 1 ]]; then
  echo "  Model server:  $LLAMA_BASE ($(ob_backend_label), not managed here)"
else
  echo "  Model server:  NOT READY at $LLAMA_BASE ($(ob_backend_label), not managed here)"
fi
echo "  Tool server:   http://localhost:3001 (OpenAPI docs at /docs)"
_webui_line "$COMPOSE_FAILED"
# opencode.json is project-local (relative MCP path) and fixed at localhost:8080:
# it never goes through the router or hydra, and is wrong for any other URL.
if [[ "$LLAMA_BASE" =~ ^http://(localhost|127\.0\.0\.1):8080/?$ ]]; then
  echo "  OpenCode:      run 'opencode' from this checkout (direct to :8080, not via router/hydra)"
else
  echo "  OpenCode:      this checkout's opencode.json targets localhost:8080, not $LLAMA_BASE;"
  echo "                 use the ~/.config/opencode entry scripts/backends/use-model.sh prints"
fi
_island_line
if [[ "${HYDRA:-false}" == "true" ]]; then
  echo "  beast-hydra:   $HYDRA_URL (${HYDRA_CHECK_SUMMARY:-?}) — scripts/hydra.sh status"
fi
if [[ ${INSTINCT_STARTED:-0} -eq 1 ]]; then
  echo "  beast-instinct: http://127.0.0.1:${INSTINCT_PORT} (router ceiling: ${ROUTER_INSTINCT:-off}) — scripts/instinct.sh status"
fi
echo ""
if [[ $DAEMONIZED -eq 1 ]]; then
  echo "Running detached. Stop with ./stop.sh; status with ./start.sh --status."
else
  echo "Press Ctrl+C to stop the servers (containers keep running — cheap,"
  echo "and they auto-reconnect on the next start). Full stop: ./stop.sh."
fi

# ---- fast-boot swap: bridge -> real model -----------------------------------
# The stack is up on the bootstrap bridge and chat is live. Warm the real
# model's weights into the page cache (no VRAM cost) so its load is
# GPU-upload-bound (~30s) rather than disk+GPU (~1-2 min), shrinking the brief
# chat pause, then swap it in behind the same :8080. The record for
# healthcheck --restart is rewritten to the REAL script so a later auto-restart
# never resurrects the bridge.
if [[ $FAST_BOOT_ACTIVE -eq 1 ]]; then
  echo ""
  echo "Bootstrap model is live — chat now while $REAL_SERVE_SCRIPT loads in the background."
  ( _wd="$( (source "$SCRIPT_DIR/scripts/lib/weights.sh" >/dev/null 2>&1; printf '%s' "${WEIGHTS_DIR:-}") || true )"
    _gg="$(grep -oE 'WEIGHTS_DIR/[A-Za-z0-9._-]+\.gguf' "$SCRIPT_DIR/scripts/$REAL_SERVE_SCRIPT" | head -1 | sed 's|WEIGHTS_DIR/||')"
    [[ -n "$_wd" && -n "$_gg" && -f "$_wd/$_gg" ]] && cat "$_wd/$_gg" >/dev/null 2>&1 ) &
  _WARM_PID=$!
  for _i in $(seq 1 90); do kill -0 "$_WARM_PID" 2>/dev/null || break; sleep 1; done
  _finish_child() {
    local pid="$1" i
    kill "$pid" 2>/dev/null || true
    for ((i=0; i<15; i++)); do
      if ! kill -0 "$pid" 2>/dev/null; then wait "$pid" 2>/dev/null || true; return 0; fi
      sleep 1
    done
    echo "Child $pid has not exited. Refusing an overlapping launch." >&2
    return 1
  }
  _finish_child "$_WARM_PID" || exit 1
  echo "Swapping in $REAL_SERVE_SCRIPT (chat pauses ~30s during the model handoff)..."
  SERVE_SCRIPT="$REAL_SERVE_SCRIPT"
  echo "$SERVE_SCRIPT" > "$RUN_DIR/serve-script"
  _finish_child "$LLAMA_PID" || exit 1
  # Rollback applies here too: if the real model won't load, revert to
  # last-known-good rather than leaving the (now bridge-less) stack dead.
  if ! launch_and_wait; then
    echo "Error: $REAL_SERVE_SCRIPT failed to load during the fast-boot swap," >&2
    echo "       and no healthy model to roll back to. The bridge is already gone." >&2
    exit 1
  fi
  echo "Full model live: $SERVE_SCRIPT on http://localhost:$LLAMA_PORT."
  # The bridge, not this model, is what configure-webui.sh saw. Fix the rows.
  reconfigure_webui_for_model
  FAST_BOOT_ACTIVE=0
fi

# Unmanaged: no model to relaunch. Stay up (the trap still owns shutdown)
# and log only TRANSITIONS of the remote server's readiness, so a Spark
# rebooting shows up in stack.log without a line every 30 seconds.
# Every 5 minutes, run healthcheck.sh --restart for the stack's OWN services
# (tool server, beast-gate, beast-chat, beast-artifact, WebUI, SearXNG): this
# loop used to only log, so on spark-1 a crashed :3001 or :8090 stayed down
# (ops review). Run from here, a relaunched service stays inside this
# memory-capped scope; healthcheck never touches the unmanaged model, and a
# pass the watchdog timer is already running makes this one report-only. Its
# output reaches stack.log only when something was down.
if [[ $MANAGED -eq 0 ]]; then
  _up="${INFER_UP:-1}"
  _hc_tick=0
  while true; do
    sleep 30 & IDLE_PID=$!
    wait "$IDLE_PID" || true
    IDLE_PID=""
    _hc_tick=$(( _hc_tick + 1 ))
    if (( _hc_tick >= ${OPENBEAST_SUPERVISOR_HEAL_TICKS:-10} )) && [[ -x "$SCRIPT_DIR/scripts/healthcheck.sh" ]]; then
      _hc_tick=0
      "$SCRIPT_DIR/scripts/healthcheck.sh" --restart > "$RUN_DIR/supervisor-heal.log" 2>&1 & IDLE_PID=$!
      _hc_rc=0; wait "$IDLE_PID" || _hc_rc=$?
      IDLE_PID=""
      if [[ $_hc_rc -ne 0 && -s "$RUN_DIR/supervisor-heal.log" ]]; then
        echo "$(date '+%H:%M:%S') supervisor: healthcheck --restart found something down:"
        grep -E '^  (DOWN|FOREIGN|WARN)|→' "$RUN_DIR/supervisor-heal.log" | sed 's/^/  /' || true
      fi
    fi
    if _infer_ready; then
      if [[ $_up -eq 0 ]]; then
        echo "$(date '+%H:%M:%S') $(ob_backend_label) at $LLAMA_BASE is ready again."
        fit_unified_mem_cap   # a reloaded model re-sizes what is left beside it
      fi
      _up=1
    else
      [[ $_up -eq 1 ]] && echo "$(date '+%H:%M:%S') $(ob_backend_label) at $LLAMA_BASE is NOT ready — not managed here, so nothing is restarted."
      _up=0
    fi
  done
fi
# Supervise with bounded self-healing: an unexpected llama-server death
# (VRAM OOM, crash, a healthcheck --restart kill) gets up to 3 relaunches;
# staying healthy 5+ minutes refills the budget. ./stop.sh's TERM sets
# STOPPING via the trap, so a shutdown is never mistaken for a crash.
RESTARTS=0
while true; do
  # Stamped only once launch_and_wait has proved the model READY, so the
  # 5-minute refill below means "served for 5 minutes", never "spent 5
  # minutes loading and then died" (which relaunched a model that could
  # never finish loading, forever).
  LAUNCHED_AT=$SECONDS
  rc=0
  wait $LLAMA_PID || rc=$?
  [[ $STOPPING -eq 1 ]] && exit 0
  [[ $((SECONDS - LAUNCHED_AT)) -gt 300 ]] && RESTARTS=0
  if [[ $RESTARTS -ge 3 ]]; then
    echo "llama-server exited (status $rc) with the restart budget spent — stopping the stack."
    _mark_gave_up "llama-server exited $((RESTARTS + 1)) times (status $rc)"
    exit 1
  fi
  RESTARTS=$((RESTARTS + 1))
  echo "llama-server exited unexpectedly (status $rc) — relaunching ($RESTARTS/3) in 5s..."
  sleep 5
  # launch_and_wait rolls back to the last-known-good model if the current one
  # won't come back (e.g. a weight went missing under it) rather than dying.
  LLAMA_RELAUNCH=1
  if ! launch_and_wait; then
    echo "Relaunched llama-server died before becoming healthy — stopping the stack." >&2
    _mark_gave_up "relaunched llama-server never became healthy"
    exit 1
  fi
  echo "llama-server healthy again after restart $RESTARTS ($SERVE_SCRIPT)."
done
