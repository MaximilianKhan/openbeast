#!/bin/bash
# Health monitor for the OpenBeast stack.
#
# Checks all services and optionally restarts failed ones.
#
# Usage:
#   ./scripts/healthcheck.sh              # check and report
#   ./scripts/healthcheck.sh --restart    # check and restart failed services
#
# Exit codes:
#   0 — all healthy
#   1 — one or more services down

set -euo pipefail

# pkill -f takes an EXTENDED REGEX, not a literal. A repo path containing a
# regex metacharacter therefore breaks both directions: `+` makes the pattern
# fail to match its own process (the orphan reap silently does nothing), and
# `.` makes it match OTHER paths (the sibling-worktree reap this file's own
# comments call impossible). Measured both. Quote the path before using it as
# a pattern — all four call sites, not just the new one.
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Report-only runs change nothing — including openbeast.conf, which sourcing
# conf.sh would otherwise create (with a fresh SearXNG secret) on a checkout
# that has none. --restart is the one mode that may `docker compose up`, and
# compose needs that secret, so it keeps the normal behaviour.
[[ "${1:-}" == "--restart" ]] || export OB_CONF_READONLY=1
source "$SCRIPT_DIR/lib/conf.sh"
source "$SCRIPT_DIR/lib/proc.sh"      # ob_py_ere/ob_bin_ere, ob_pid_matches, ob_pid_age
source "$SCRIPT_DIR/lib/net.sh"       # ob_probe_host, ob_llama_ready
source "$SCRIPT_DIR/lib/backend.sh"   # ob_backend_ready, ob_inference_managed
source "$SCRIPT_DIR/lib/curl_auth.sh" # ob_curl_bearer: keys never on argv
source "$SCRIPT_DIR/lib/portown.sh"   # ob_pid_owns_port: "healthy" must mean OUR process
source "$SCRIPT_DIR/lib/hardware.sh"  # ob_meminfo_available_mb (unified-memory headroom)

# Where a helper server relaunched below writes its output. It used to be
# >/dev/null: a replacement that crashed on a bad conf, a taken port or an
# import error failed every 5 minutes and nothing recorded why
# (integration-ops-8). .run/stack.log is where start.sh's own instances
# write, and scripts/logrotate-openbeast.conf already rotates it. Prints the
# path after appending a dated marker line naming the service.
_restart_log() { # _restart_log <service>
  local f="$REPO_DIR/.run/stack.log"
  mkdir -p "$REPO_DIR/.run"
  (umask 077; : >> "$f")
  printf '%s healthcheck --restart: relaunching %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$1" >> "$f"
  printf '%s\n' "$f"
}
# The tail of that log, indented, after a failed relaunch — the watchdog's
# journal then carries the reason, not just the verdict.
_restart_tail() { # _restart_tail <log>
  echo "         its output (last lines of ${1#"$REPO_DIR"/}):"
  tail -n 5 "$1" 2>/dev/null | sed 's/^/           | /'
}

# Where the services actually answer (same mapping start.sh uses): loopback
# for loopback/wildcard binds, the address itself otherwise. llama-server,
# the tool server, Open WebUI and SearXNG all bind BIND_HOST, so the core
# probes below derive from it too — they were hard-wired to localhost, and on
# a rig with BIND_HOST set to its LAN address the watchdog saw four healthy
# services as DOWN and restarted them every five minutes. (lib/net.sh holds
# the mapping, shared with start.sh and doctor.sh.)
HEALTH_HOST="$(ob_probe_host "$BIND_HOST")"

# INFERENCE_URL (lib/conf.sh) defaults to exactly http://$HEALTH_HOST:8080.
LLAMA_URL="${LLAMA_URL:-$INFERENCE_URL}"
MCPO_URL="${MCPO_URL:-http://$HEALTH_HOST:3001}"
WEBUI_URL="${WEBUI_URL:-http://$HEALTH_HOST:3000}"
SEARXNG_URL="${SEARXNG_URL:-http://$HEALTH_HOST:8888}"

# beast-chat binds OPENBEAST_CHAT_BIND (loopback by default), NOT BIND_HOST.
# (`set -u`: the variable is normally UNSET, so every use carries a default —
# the first version named it bare in the fall-through arm and killed this
# whole script, for everyone, on the line below.)
CHAT_HEALTH_HOST="$(ob_probe_host "${OPENBEAST_CHAT_BIND:-127.0.0.1}")"

RESTART=false
[[ "${1:-}" == "--restart" ]] && RESTART=true
# A plain report ends on ONE next step (see the summary); a --restart run —
# the watchdog — has already acted, so it gets none.
REPORT_ONLY=true
$RESTART && REPORT_ONLY=false
# Set when the two core services this box runs do not answer (summary).
CORE_LLAMA_DOWN=0
CORE_TOOLS_DOWN=0

# STOPPED ON PURPOSE. ./stop.sh (also ExecStop of openbeast.service, the
# profile scripts and uninstall.sh) writes .run/stopped; ./start.sh clears
# it; the supervisor writes it when it gives up on a crash-looping model.
# Nothing used to record that, so within five minutes of ./stop.sh the
# watchdog timer relaunched the ~21 GB model onto a card freed for a game or
# a profiling sweep — outside the memory-capped scope, with no supervisor
# and no restart budget — and brought WebUI and SearXNG back up with it.
STOPPED_FILE="$REPO_DIR/.run/stopped"
if $RESTART && [[ -f "$STOPPED_FILE" ]]; then
  echo "Stack is stopped on purpose ($(head -n1 "$STOPPED_FILE" 2>/dev/null || true))"
  echo "  — reporting only, restarting nothing. ./start.sh clears this."
  echo ""
  RESTART=false
fi
# STARTING. A supervisor that has not printed its banner yet starts the tool
# server, router and gate itself, after the model load (start.sh writes
# .run/starting). These services are down for the whole load, sometimes
# minutes. A tick that relaunched them here raced the supervisor for their
# ports: the copies it started ran outside the memory-capped scope under a
# pid nothing recorded, and the supervisor's own spawn died on the bind
# (stack-lifecycle review). Report only. The marker counts only while the
# supervisor it names is alive, so a crashed start leaves nothing behind.
STARTING_FILE="$REPO_DIR/.run/starting"
_stack_starting() {
  local sp
  [[ -f "$STARTING_FILE" ]] || return 1
  sp="$(cat "$REPO_DIR/.run/supervisor.pid" 2>/dev/null || true)"
  [[ -n "$sp" && "$(head -n1 "$STARTING_FILE" 2>/dev/null || true)" == "$sp" ]] || return 1
  ob_recorded_pid_ours "$REPO_DIR/.run/supervisor.pid" 'start\.sh'
}
if $RESTART && _stack_starting; then
  echo "Stack is starting (supervisor pid $(cat "$REPO_DIR/.run/supervisor.pid" 2>/dev/null || true)) —"
  echo "  reporting only; the supervisor starts what is still down itself."
  echo ""
  RESTART=false
fi
# _may_restart — the gate of EVERY restart action, asked at the moment of
# acting. The checks above run once, when the tick starts, and a tick can run
# for minutes (the llama wait alone is 180 s). A ./stop.sh that landed in
# between used to be undone by the same tick: it relaunched the tool server
# and brought WebUI and SearXNG back up with no supervisor (stack-lifecycle
# review).
_may_restart() {
  $RESTART || return 1
  if [[ -f "$STOPPED_FILE" ]]; then
    echo "       → not restarting: the stack was stopped on purpose during this pass"
    RESTART=false
    return 1
  fi
  if _stack_starting; then
    echo "       → not restarting: a supervisor started the stack during this pass"
    RESTART=false
    return 1
  fi
  return 0
}
# _await_relaunch <pid> <port> <url> <match> — up to 15 s for a relaunched
# server. 0: <url>'s body matches AND <pid> holds <port>. 1: it died, or what
# answers is some other process (an orphan, or a squatter on the port while
# ours loses the bind). Answering is not enough (integration-ops-6).
_await_relaunch() {
  local pid="$1" port="$2" url="$3" match="$4" own _i
  for _i in $(seq 1 15); do
    if curl -s --max-time 2 "$url" 2>/dev/null | grep -qi -- "$match"; then
      own=0; ob_pid_owns_port "$pid" "$port" || own=$?
      if [[ $own -eq 2 ]]; then sleep 1; kill -0 "$pid" 2>/dev/null || own=1; fi
      [[ $own -ne 1 ]] && return 0
    fi
    kill -0 "$pid" 2>/dev/null || return 1
    sleep 1
  done
  return 1
}
# ONE restarter at a time. The watchdog timer and an unmanaged supervisor
# (start.sh) both run --restart every 5 minutes; two passes at once would
# each pkill the other's fresh tool server. A pidfile lock, not flock: every
# service relaunched below would inherit a lock fd and hold it for life.
HC_LOCK="$REPO_DIR/.run/healthcheck-restart.pid"
if $RESTART; then
  mkdir -p "$REPO_DIR/.run"
  if ! ( set -o noclobber; echo $$ > "$HC_LOCK" ) 2>/dev/null; then
    if ob_pid_matches "$(cat "$HC_LOCK" 2>/dev/null || true)" 'healthcheck\.sh'; then
      echo "Another healthcheck --restart is running (pid $(cat "$HC_LOCK" 2>/dev/null)) — reporting only."
      echo ""
      RESTART=false
    else
      echo $$ > "$HC_LOCK"   # a dead pass's leftover
    fi
  fi
  $RESTART && trap '[[ "$(cat "$HC_LOCK" 2>/dev/null)" == "$$" ]] && rm -f "$HC_LOCK"' EXIT
fi

# The no-supervisor llama relaunch below is the watchdog acting on its own,
# so it gets its own budget, persistent across ticks: at most
# WD_MAX_RELAUNCHES in any WD_WINDOW seconds. Past that the model is crash-
# looping (the supervisor's own 3-strike give-up leads here too) and the
# watchdog marks the stack stopped instead of reloading it every 5 minutes
# forever.
WD_BUDGET_FILE="$REPO_DIR/.run/watchdog-relaunches"
WD_MAX_RELAUNCHES=3
WD_WINDOW=3600
_wd_budget_take() { # 0 = a relaunch is allowed (and is now counted)
  local now t kept=()
  now="$(date +%s)"
  if [[ -f "$WD_BUDGET_FILE" ]]; then
    while read -r t; do
      [[ "$t" =~ ^[0-9]+$ ]] && (( now - t < WD_WINDOW )) && kept+=("$t")
    done < "$WD_BUDGET_FILE"
  fi
  (( ${#kept[@]} < WD_MAX_RELAUNCHES )) || return 1
  kept+=("$now")
  mkdir -p "$REPO_DIR/.run"
  printf '%s\n' "${kept[@]}" > "$WD_BUDGET_FILE"
}

HEALTHY=0
UNHEALTHY=0

# _listener_ours <name> <pidname> <port> — after a GREEN health check: is the
# process answering the one this stack started (.run/<pidname>.pid)? A
# sibling worktree's server or an orphan of a killed stack answers health just
# as well, but it has its own store and locality token, so every write
# through scripts/artifact.sh (or a phone's chat send) fails while this line
# said OK (integration-ops-6, steady-state half). Flagged as UNHEALTHY with the
# holder named; NEVER killed here — it may be a sibling worktree's live
# server. Silent when the holder cannot be named (no ss/lsof//proc, or another
# uid's socket): unknown is not foreign.
_listener_ours() {
  local name="$1" pidname="$2" port="$3" rec holders
  holders="$(ob_port_pids "$port" 2>/dev/null | tr '\n' ' ' || true)"; holders="${holders% }"
  [[ -n "$holders" ]] || return 0
  rec="$(cat "$REPO_DIR/.run/$pidname.pid" 2>/dev/null || true)"
  [[ "$rec" =~ ^[0-9]+$ ]] && [[ " $holders " == *" $rec "* ]] && return 0
  echo "  FOREIGN $name answers, but from pid $holders — a process this stack did not start"
  echo "       (recorded: ${rec:-none}). Its store and token are not ours, so writes fail."
  echo "       Not killed (it may be a sibling worktree's). Stop it, then: $0 --restart"
  HEALTHY=$((HEALTHY - 1))
  UNHEALTHY=$((UNHEALTHY + 1))
  return 1
}

check() {
  # check <name> <url> <match> [bearer-key] — key adds an Authorization
  # header (keyed MCPO instances answer 401 without it, RBAC Phase 2).
  local name="$1" url="$2" match="$3" key="${4:-}"
  # The key rides curl's --config on fd 3 (lib/curl_auth.sh), never argv:
  # the watchdog runs this every 5 minutes and /proc/*/cmdline is readable
  # by every local uid.
  if ob_curl_bearer "$key" -s --max-time 5 "$url" 2>/dev/null | grep -qi "$match"; then
    echo "  OK   $name"
    HEALTHY=$((HEALTHY + 1))
    return 0
  else
    echo "  DOWN $name ($url)"
    UNHEALTHY=$((UNHEALTHY + 1))
    return 1
  fi
}

echo "Stack health check — $(date '+%Y-%m-%d %H:%M:%S')"
echo ""

# llama.cpp — bearer passed for keyed installs (LLAMA_API_KEY set); /health
# itself is public in llama-server but /slots below is not, and sending the
# key to a keyless server is harmless.
# (Sent through ob_curl_bearer — off argv, see check() above.)
LLAMA_BIN_ERE="$(ob_bin_ere "$REPO_DIR/llama.cpp/build/bin/llama-server")"

# Is llama-server still LOADING? Then it is not down, and killing it is the
# outage. /health answers 503 {"error":{"message":"Loading model"...}} for the
# whole load — minutes for a big model — and this script used to read that as
# DOWN and, under --restart, kill the server. openbeast-watchdog.timer fires
# every 5 minutes, so any ./stop.sh && ./start.sh had roughly a
# load-time-in-300 chance of being shot mid-load: launch_and_wait then fails
# and start.sh tears the WHOLE stack down. The few seconds before the port is
# bound are covered by the recorded pid's age instead of the body.
_LLAMA_ARGV0='^([^ ]*/)?llama-server( |$)'   # argv[0] — `gdb …/llama-server` is not it
_llama_loading() {
  local body pid age=""
  pid="$(cat "$REPO_DIR/.run/llama.pid" 2>/dev/null || true)"
  ob_pid_matches "$pid" "$_LLAMA_ARGV0" && age="$(ob_pid_age "$pid")"
  body="$(ob_curl_bearer "${LLAMA_API_KEY:-}" -s --max-time 5 "$LLAMA_URL/health" 2>/dev/null || true)"
  if [[ "$body" == *"Loading model"* ]]; then
    # BOUNDED. A server wedged mid-load (a CUDA hang, a stalled weight read)
    # says "Loading model" forever, and nothing else in the stack bounds a
    # load either — so past the grace a recorded server that is STILL loading
    # is down. With no recorded pid there is no age to judge by: leave it.
    # (LLAMA_LOAD_GRACE: lib/conf.sh — the conf key, so this unit, which has
    # no environment of its own, uses the grace start.sh used.)
    [[ -z "$age" || "$age" -lt "${LLAMA_LOAD_GRACE:-900}" ]]
    return
  fi
  # Answering at all (healthy OR some other error) is not "loading": only a
  # server that has not bound its port yet gets the benefit of its age.
  [[ -n "$body" ]] && return 1
  [[ -n "$age" && "$age" -lt "${LLAMA_LOAD_GRACE:-900}" ]]
}

# Kill THIS stack's llama-server and nothing else: the recorded pid when it
# still is one, else the path-anchored pattern. Never the bare name — that
# reaps a campaign's server and any sibling worktree's (it destroyed a live
# measurement run on this box on 2026-09-14).
#
# TERM, then KILL. llama-server's first signal only ASKS for a graceful stop
# (the second one exits); a server wedged in a CUDA call or a deadlocked loop
# never acts on it. One TERM and a 180 s wait for health left chat down until
# the next tick, 5 minutes later (stack-lifecycle review). Escalate after
# OPENBEAST_LLAMA_TERM_GRACE seconds (20, like start.sh's wait_llama_health).
_llama_gone() { # _llama_gone <pid> — exited, or a zombie waiting for its parent
  ob_pid_matches "$1" "$_LLAMA_ARGV0" || return 0
  [[ "$(ps -o stat= -p "$1" 2>/dev/null || true)" == *Z* ]]
}
_kill_own_llama() {
  local pid i grace="${OPENBEAST_LLAMA_TERM_GRACE:-20}"
  [[ "$grace" =~ ^[0-9]+$ ]] || grace=20
  pid="$(cat "$REPO_DIR/.run/llama.pid" 2>/dev/null || true)"
  # The recorded pid is identified by NAME, not path: it is ours by virtue of
  # being recorded, and a serve script may exec a build outside the default
  # path. The pattern fallback has no such provenance, so it stays anchored.
  if ob_pid_matches "$pid" "$_LLAMA_ARGV0"; then
    kill "$pid" 2>/dev/null || true
    for ((i = 0; i < grace * 5; i++)); do
      _llama_gone "$pid" && return 0
      sleep 0.2
    done
    echo "       → llama-server ignored SIGTERM for ${grace}s — sending SIGKILL"
    kill -KILL "$pid" 2>/dev/null || true
  elif pgrep -f "$LLAMA_BIN_ERE" >/dev/null 2>&1; then
    pkill -f "$LLAMA_BIN_ERE" 2>/dev/null || true
    for ((i = 0; i < grace * 5; i++)); do
      pgrep -f "$LLAMA_BIN_ERE" >/dev/null 2>&1 || return 0
      sleep 0.2
    done
    echo "       → llama-server ignored SIGTERM for ${grace}s — sending SIGKILL"
    pkill -KILL -f "$LLAMA_BIN_ERE" 2>/dev/null || true
  fi
  return 0
}

# A live GPU lease means a campaign owns the card ON PURPOSE (the stack was
# stopped for it). Relaunching the stack's model into that is the watchdog
# contaminating — or OOMing — a measurement.
_gpu_leased() {
  local out
  [[ -x "$SCRIPT_DIR/gpu-lease.sh" ]] || return 1
  # Captured, not piped into `grep -q`: grep exits at the first match, the
  # writer takes SIGPIPE on its second line, and under pipefail a HELD lease
  # then reads as "not held" — the one answer this must never get wrong.
  out="$("$SCRIPT_DIR/gpu-lease.sh" status 2>/dev/null || true)"
  [[ "$out" == HELD* ]]
}

# TensorFold across Sparks: rank 0 answers /health {"ok": true} even while
# its peer rank is frozen or rebooting and every request hangs (ops review).
# Two cheap signals, in order:
#   1. /health iteration_s — how long rank 0's current iteration has run (0
#      between iterations). A healthy iteration is milliseconds; past
#      TF_STALL_S (120; the recipe's own stall dump is at 300) it is stuck.
#   2. Idle (requests_running 0, so nothing would show a stall): a 1-token
#      completion with a short timeout (~0.1 s on the live pair), at most
#      every OPENBEAST_TF_PROBE_INTERVAL seconds (240) — the watchdog and the
#      supervisor both run this every 5 minutes, and the cached answer
#      (.run/tf-liveness) serves the one that comes second.
# Sets TF_STALL to the reason and returns 0 when stalled; any other backend,
# or a /health it cannot read, is "not stalled" (readiness already decided).
TF_STALL=""
_tf_stalled() {
  [[ "$INFERENCE_BACKEND" == "tensorfold" ]] || return 1
  local body fields it running now stamp t verdict model code identity cached rc=0
  body="$(ob_curl_bearer "${LLAMA_API_KEY:-}" -s --max-time 5 "$LLAMA_URL/health" 2>/dev/null || true)"
  fields="$(python3 -c '
import json, sys
try:
    h = json.loads(sys.stdin.read())
except Exception:
    h = {}
num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else ""
print(num(h.get("iteration_s")), num(h.get("requests_running")), sep="|")' <<< "$body" 2>/dev/null || true)"
  IFS="|" read -r it running <<< "$fields"
  if [[ "$it" =~ ^[0-9]+(\.[0-9]+)?$ ]] && (( ${it%.*} > ${TF_STALL_S:-120} )); then
    TF_STALL="rank 0's current iteration has run ${it%.*} s (stalled; iteration_s)"
    return 0
  fi
  [[ "$running" == "0" ]] || return 1       # busy and progressing, or unknown
  now="$(date +%s)"; stamp="$REPO_DIR/.run/tf-liveness"
  model="${INFERENCE_MODEL:-$(ob_backend_models "$LLAMA_URL" 2>/dev/null | head -1 || true)}"
  identity="$(printf '%s\n' "$LLAMA_URL" "$model" | cksum | awk '{print $1}')"
  if read -r t verdict cached < "$stamp" 2>/dev/null && [[ "$t" =~ ^[0-9]+$ ]] \
     && [[ "$cached" == "$identity" ]] && (( now >= t && now - t < ${OPENBEAST_TF_PROBE_INTERVAL:-240} )); then
    [[ "$verdict" == "stalled" ]] || return 1
    TF_STALL="a 1-token completion did not finish in ${OPENBEAST_TF_PROBE_TIMEOUT:-20} s (probed $(( now - t )) s ago)"
    return 0
  fi
  code="$(ob_curl_bearer "${LLAMA_API_KEY:-}" -s -o /dev/null -w '%{http_code}' \
            --max-time "${OPENBEAST_TF_PROBE_TIMEOUT:-20}" -H 'Content-Type: application/json' \
            --data "$(python3 -c 'import json, sys; print(json.dumps({"model": sys.argv[1], "max_tokens": 1, "stream": False, "messages": [{"role": "user", "content": "1"}]}))' "${model:-local-model}")" \
            "$LLAMA_URL/v1/chat/completions" 2>/dev/null)" || rc=$?
  # Only a request that never came back is a stall; a 4xx (a model id the
  # engine rejects, an auth mismatch) is another row's problem.
  if [[ $rc -eq 28 ]]; then verdict="stalled"
  elif [[ $rc -eq 0 && "$code" == 2?? ]]; then verdict="alive"
  else return 1
  fi
  mkdir -p "$REPO_DIR/.run" 2>/dev/null && printf '%s %s %s\n' "$now" "$verdict" "$identity" > "$stamp.$$" && mv -f "$stamp.$$" "$stamp" 2>/dev/null || true
  [[ "$verdict" == "stalled" ]] || return 1
  TF_STALL="a 1-token completion did not finish in ${OPENBEAST_TF_PROBE_TIMEOUT:-20} s"
  return 0
}

if ! ob_inference_managed; then
  # NOT OURS (INFERENCE_MANAGED=false — always for vLLM / TensorFold): a
  # cluster on other boxes, in containers this stack did not start. Report
  # it; never kill, relaunch or roll it back. The llama path below would
  # pgrep/kill a local llama-server and exec a serve script into a port and
  # a GPU that have nothing to do with the real server.
  _be_label="$(ob_backend_label) ($INFERENCE_BACKEND @ $LLAMA_URL)"
  if ob_backend_ready "$LLAMA_URL" && ! _tf_stalled; then
    echo "  OK   $_be_label"
    HEALTHY=$((HEALTHY + 1))
  elif [[ -n "${TF_STALL:-}" ]]; then
    echo "  DOWN $_be_label — answers /health ok, but $TF_STALL"
    echo "       (a frozen or rebooting peer rank — is every Spark rank of this deployment up? docs/SPARK_HYDRA.md)"
    UNHEALTHY=$((UNHEALTHY + 1))
    if $RESTART; then
      echo "       → not restarting: INFERENCE_MANAGED=false — this stack does not own it."
    fi
  else
    echo "  DOWN $_be_label"
    UNHEALTHY=$((UNHEALTHY + 1))
    if $RESTART; then
      echo "       → not restarting: INFERENCE_MANAGED=false — this stack does not own it."
      echo "         Start it where it runs (docs/SPARK_HYDRA.md for the Spark pair, docs/ENGINES.md otherwise)."
    fi
  fi
# >>> engine-plane hook (docs/ENGINES.md) — a MANAGED vLLM / TensorFold: its
# own readiness question, and no pgrep/kill/serve-script relaunch below (that
# path is llama-server's). start.sh's supervisor relaunches one that exits.
elif [[ "$INFERENCE_BACKEND" != "llama" ]]; then
  _be_label="$(ob_backend_label) ($INFERENCE_BACKEND @ $LLAMA_URL, managed)"
  if ob_backend_ready "$LLAMA_URL"; then
    echo "  OK   $_be_label"
    HEALTHY=$((HEALTHY + 1))
  else
    echo "  DOWN $_be_label"
    UNHEALTHY=$((UNHEALTHY + 1))
    CORE_LLAMA_DOWN=1
    if $RESTART; then
      echo "       → not restarted here: the start.sh supervisor relaunches a managed $INFERENCE_BACKEND that exits;"
      echo "         one that is up but not ready: ./stop.sh && ./start.sh -d   (scripts/engine.sh status)"
    fi
  fi
# <<< engine-plane hook
elif _llama_loading; then
  echo "  LOAD llama.cpp server (model still loading — left alone)"
  LOADING=1
elif ! check "llama.cpp server" "$LLAMA_URL/health" "ok" "${LLAMA_API_KEY:-}"; then
  CORE_LLAMA_DOWN=1
  if $RESTART && _gpu_leased; then
    echo "       → the GPU lease is held ($("$SCRIPT_DIR/gpu-lease.sh" status 2>/dev/null | head -n1 || true))"
    echo "         not restarting llama.cpp into someone else's measurement."
  elif _may_restart; then
    # If a start.sh supervisor is alive, it owns llama-server: kill the
    # server and let the supervisor's self-healing loop relaunch it —
    # starting our own copy here would race it for the port and the VRAM.
    SUP_PID_FILE="$REPO_DIR/.run/supervisor.pid"
    # By recorded start time (lib/proc.sh): 'start\.sh' alone accepted any
    # process mentioning it, and then nobody relaunched the model.
    if ob_recorded_pid_ours "$SUP_PID_FILE" 'start\.sh'; then
      echo "       → supervisor alive: killing llama-server, letting it relaunch..."
      _kill_own_llama
      for i in $(seq 1 180); do
        if ob_llama_ready "$LLAMA_URL"; then
          echo "       → healthy after ${i}s (supervisor relaunched it)"
          break
        fi
        # ./stop.sh during this wait: the supervisor is gone, nothing will
        # come back, and nothing below may be restarted either.
        [[ -f "$STOPPED_FILE" ]] && break
        sleep 1
      done
    else
      echo "       → no supervisor: restarting llama.cpp directly..."
      SERVE_SCRIPT_NAME=""
      if ! _wd_budget_take; then
        echo "       → NOT relaunching: ${WD_MAX_RELAUNCHES} watchdog relaunches in the last $((WD_WINDOW / 60)) min —"
        echo "         the model is crash-looping. Marking the stack stopped; see .run/stack.log,"
        echo "         then ./start.sh to try again."
        mkdir -p "$REPO_DIR/.run"
        printf '%s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" \
          "watchdog: ${WD_MAX_RELAUNCHES} llama relaunches within $((WD_WINDOW / 60)) min" > "$STOPPED_FILE"
      else
        # Path-anchored and ERE-quoted: never an unrelated llama-server from
        # another project on the same box.
        if pgrep -f "$LLAMA_BIN_ERE" >/dev/null 2>&1; then
          _kill_own_llama
          sleep 2
        fi
        # Relaunch the serve script the stack was STARTED with (.run/serve-script,
        # recorded by start.sh); fall back to the configured default.
        SERVE_SCRIPT_NAME="$DEFAULT_SERVE_SCRIPT"
        if [[ -f "$REPO_DIR/.run/serve-script" ]]; then
          _recorded="$(head -n1 "$REPO_DIR/.run/serve-script" 2>/dev/null || true)"
          if [[ -n "$_recorded" && -x "$SCRIPT_DIR/$_recorded" ]]; then
            SERVE_SCRIPT_NAME="$_recorded"
          fi
        fi
        # The kill above slept: a ./stop.sh may have landed since.
        _may_restart || SERVE_SCRIPT_NAME=""
      fi
      if [[ -n "${SERVE_SCRIPT_NAME:-}" ]]; then
        echo "       → launching $SERVE_SCRIPT_NAME"
        "$SCRIPT_DIR/$SERVE_SCRIPT_NAME" &
        _NEW_LLAMA=$!
        # The watchdog unit runs this with KillMode=process: a relaunch stays
        # in ITS cgroup, outside the memory-capped stack scope, unless moved
        # (lib/proc.sh ob_attach_to_stack; the same after every relaunch below).
        ob_attach_to_stack "$_NEW_LLAMA" "llama-server"
        # Record the pid (serve.sh execs llama-server, so $! IS the server) —
        # without it, ./start.sh --status reports llama "not running" after a
        # watchdog restart. Mirrors the mcpo relaunch below.
        mkdir -p "$REPO_DIR/.run"
        echo "$_NEW_LLAMA" > "$REPO_DIR/.run/llama.pid"
        echo "       → started (waiting for health...)"
        for i in $(seq 1 180); do
          if ob_llama_ready "$LLAMA_URL"; then
            echo "       → healthy after ${i}s"
            break
          fi
          # A relaunch that already died will not become healthy in the
          # remaining minutes; say so now.
          if ! kill -0 "$_NEW_LLAMA" 2>/dev/null; then
            echo "       → relaunch FAILED: the serve script exited during startup"
            break
          fi
          sleep 1
        done
      fi
    fi
  fi
fi

# Identity tool server (agents/openapi_tools.py — replaced mcpo 2026-07-09).
# One process serves both RBAC profiles; /health is public, keys gate tools.
if ! check "Tool server" "$MCPO_URL/health" "ok"; then
  CORE_TOOLS_DOWN=1
  if _may_restart; then
    echo "       → restarting tool server..."
    # By RECORDED PID, identity-checked, like the router/chat/artifact paths;
    # the path-anchored pattern is the fallback for one whose record is gone.
    # (No `mcpo --port` sweep any more: nothing has launched mcpo since
    # 2026-07-09, so that unanchored pattern could only hit ANOTHER project's
    # mcpo proxy.)
    _mc_pid="$(cat "$REPO_DIR/.run/mcpo.pid" 2>/dev/null || true)"
    if ob_pid_matches "$_mc_pid" "$(_ob_ere "$REPO_DIR/agents/openapi_tools.py")"; then
      kill "$_mc_pid" 2>/dev/null || true
    else
      pkill -f "$(ob_py_ere "$REPO_DIR/agents/openapi_tools.py")" 2>/dev/null || true
    fi
    sleep 1
    # Mirror start.sh: the chat model's file workspace must exist and be
    # private before the tool server starts sharding into it.
    if [[ ! -d "$OPENBEAST_FILES_DIR" ]]; then
      mkdir -p "$OPENBEAST_FILES_DIR" && chmod 700 "$OPENBEAST_FILES_DIR"
    fi
    _mc_log="$(_restart_log "tool server")"
    python3 "$REPO_DIR/agents/openapi_tools.py" >>"$_mc_log" 2>&1 &
    MCPO_NEW_PID=$!
    ob_attach_to_stack "$MCPO_NEW_PID" "tool server"
    # Record the pid IMMEDIATELY — it's the live process either way, and a
    # slow-but-alive start must not leave the OLD pid on record (start.sh
    # --status would lie about what's running).
    mkdir -p "$REPO_DIR/.run"
    echo "$MCPO_NEW_PID" > "$REPO_DIR/.run/mcpo.pid"
    # Ours must hold :3001, not merely something answering there: a squatter
    # that binds it first would otherwise receive every admin-key call.
    if _await_relaunch "$MCPO_NEW_PID" 3001 "$MCPO_URL/health" '"status"'; then
      echo "       → restarted (pid $MCPO_NEW_PID)"
    else
      if kill -0 "$MCPO_NEW_PID" 2>/dev/null; then
        echo "       → restart FAILED: tool server not serving after 15s"
      else
        echo "       → restart FAILED: the relaunched tool server exited"
        rm -f "$REPO_DIR/.run/mcpo.pid"
      fi
      _restart_tail "$_mc_log"
    fi
  fi
else
  _listener_ours "Tool server" mcpo 3001 || true
fi

# Open WebUI
if ! check "Open WebUI" "$WEBUI_URL/api/version" "version"; then
  if _may_restart; then
    echo "       → restarting Open WebUI..."
    # `|| …`: under set -e a docker that is down killed the watchdog right
    # here — no SearXNG/gate/chat/artifact checks, no summary.
    if docker compose -f "$REPO_DIR/docker-compose.yml" up -d open-webui; then
      sleep 5
      echo "       → restarted"
    else
      echo "       → restart FAILED (docker compose up failed — daemon down?)"
    fi
  fi
elif $RESTART && [[ "${OPENBEAST_WEBUI_OFFLINE:-false}" == "false" ]] \
     && [[ $'\n'"$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' open-webui 2>/dev/null || true)"$'\n' \
           == *$'\n'"OFFLINE_MODE=true"$'\n'* ]] && _may_restart; then
  # Up, but still in the OFFLINE_MODE an islanded launch gave it, while the
  # rig is online now (conf.sh derives OPENBEAST_WEBUI_OFFLINE from the live
  # island state). It used to stay that way until a manual restart — 43 h on
  # spark-1 after a boot race (ops review). Recreate it once, online.
  echo "       → Open WebUI is still in OFFLINE_MODE from an islanded launch; recreating it online..."
  if docker compose -f "$REPO_DIR/docker-compose.yml" up -d open-webui; then
    echo "       → recreated"
  else
    echo "       → recreate FAILED (docker compose up failed)"
  fi
fi

# Open WebUI's model connection: "up" is not "usable". The WebUI stores the
# URL and key it sends upstream in its own DB, and a stale key (spark-1,
# 2026-11-17 to 11-25: the first-boot "not-needed" against the keyed
# DeepSeek engine) answers every login with an EMPTY model list while every
# check above stays green (docs/reports/REMOTE_ACCESS-2026-11-25.md). Read-only
# unless --restart, which rewrites just that connection (no container restart:
# 0.13.x reads it from the DB per request). Skipped when the container is not
# running or cannot be asked (exit 3): the check above already says so.
if [[ -n "${OPENBEAST_MODEL_URL:-}" ]] \
   && [[ "$(docker inspect -f '{{.State.Running}}' open-webui 2>/dev/null || true)" == "true" ]]; then
  _wc_rc=0
  "$SCRIPT_DIR/configure-webui.sh" --check-connection >/dev/null 2>&1 || _wc_rc=$?
  if [[ "$_wc_rc" == 0 ]]; then
    echo "  OK   Open WebUI model connection (URL + key)"
    HEALTHY=$((HEALTHY + 1))
  elif [[ "$_wc_rc" == 1 ]]; then
    echo "  DOWN Open WebUI model connection — its stored URL or key is not this host's: the WebUI lists no models"
    UNHEALTHY=$((UNHEALTHY + 1))
    if _may_restart; then
      if "$SCRIPT_DIR/configure-webui.sh" --sync-connection >/dev/null 2>&1; then
        echo "       → re-synced (configure-webui.sh --sync-connection)"
      else
        echo "       → re-sync FAILED: run ./scripts/configure-webui.sh"
      fi
    else
      echo "       → fix: ./scripts/configure-webui.sh --sync-connection"
    fi
  fi
fi

# SearXNG
if ! check "SearXNG" "$SEARXNG_URL" "searx"; then
  if _may_restart; then
    echo "       → restarting SearXNG..."
    if docker compose -f "$REPO_DIR/docker-compose.yml" up -d searxng; then
      sleep 3
      echo "       → restarted"
    else
      echo "       → restart FAILED (docker compose up failed — daemon down?)"
    fi
  fi
fi

# beast-hydra (opt-in) — the inference router every consumer talks to under
# HYDRA=true (docs/BEAST_HYDRA_PLAN.md §6.7). Three outcomes:
#   200  OK — its default route is routable;
#   503  up, but NO routable default (nodes down or loading): a WARN, never a
#        restart — a new process would see the same fleet;
#   none within 3 s: DOWN, and only then does --restart relaunch it.
if [[ "${HYDRA:-false}" == "true" ]]; then
  _hy_url="${HYDRA_URL:-http://127.0.0.1:${HYDRA_PORT:-8095}}"
  _hy_code="$(curl -s -o /dev/null -m 3 -w '%{http_code}' "$_hy_url/health" 2>/dev/null || true)"
  if ob_hydra_ready "$_hy_url"; then
    echo "  OK   beast-hydra ($_hy_url)"
    HEALTHY=$((HEALTHY + 1))
  elif [[ "$_hy_code" =~ ^[1-5][0-9][0-9]$ ]]; then
    if [[ ${LOADING:-0} -eq 1 ]]; then
      echo "  LOAD beast-hydra — up, waiting for the loading model (not counted)"
    else
      echo "  WARN beast-hydra — up (HTTP $_hy_code) but NO routable default route; not restarted"
      echo "       (a restart cannot fix it: scripts/hydra.sh status names the down nodes)"
      UNHEALTHY=$((UNHEALTHY + 1))
    fi
  else
    echo "  DOWN beast-hydra ($_hy_url) — every consumer's inference goes through it"
    UNHEALTHY=$((UNHEALTHY + 1))
    if _may_restart; then
      echo "       → restarting beast-hydra..."
      # By RECORDED PID, identity-checked; the path-anchored pattern is the
      # fallback for an instance started outside start.sh.
      _hy_pid="$(cat "$REPO_DIR/.run/hydra.pid" 2>/dev/null || true)"
      if ob_pid_matches "$_hy_pid" "$(_ob_ere "$REPO_DIR/agents/hydra.py")"; then
        kill "$_hy_pid" 2>/dev/null || true
      else
        pkill -f "$(ob_py_ere "$REPO_DIR/agents/hydra.py")" 2>/dev/null || true
      fi
      sleep 1
      mkdir -p "$REPO_DIR/.run"
      # Keep the caller token the running router / gate already hold; mint
      # one only when it is missing (start.sh mints it fresh per start).
      if [[ -n "${HYDRA_CALLER_TOKEN_FILE:-}" && ! -s "$HYDRA_CALLER_TOKEN_FILE" ]]; then
        ( umask 077; python3 -c 'import secrets; print(secrets.token_hex(32))' > "$HYDRA_CALLER_TOKEN_FILE" )
      fi
      _hy_log="$(_restart_log beast-hydra)"
      OPENBEAST_HYDRA_RUN_DIR="$REPO_DIR/.run" \
        INFERENCE_SLOTS="${INFERENCE_SLOTS:-}" \
        python3 "$REPO_DIR/agents/hydra.py" >>"$_hy_log" 2>&1 &
      _HY_NEW=$!
      ob_attach_to_stack "$_HY_NEW" "hydra"
      ob_pid_record "$REPO_DIR/.run/hydra.pid" "$_HY_NEW"
      _hy_ok=0
      for _i in $(seq 1 15); do
        ob_hydra_answering "$_hy_url" && { _hy_ok=1; break; }
        kill -0 "$_HY_NEW" 2>/dev/null || break
        sleep 1
      done
      if [[ $_hy_ok -eq 1 ]]; then
        echo "       → restarted (pid $_HY_NEW)"
      else
        echo "       → restart FAILED: beast-hydra not answering"
        _restart_tail "$_hy_log"
      fi
    fi
  fi
  # Per-deployment table from /hydra/status. Admin routes need the per-start
  # local token (0600, .run/hydra-local.token) — through ob_curl_hdr, never
  # argv. Informational: never changes the verdict above.
  _hy_tok="$(cat "$REPO_DIR/.run/hydra-local.token" 2>/dev/null || true)"
  if [[ -n "$_hy_tok" ]]; then
    read -r -d '' _HY_TABLE_FMT <<'PY' || true
import json, sys
try:
    s = json.load(sys.stdin)
except Exception:
    sys.exit()
nodes = s.get("nodes") or {}
for d, v in (s.get("deployments") or {}).items():
    drain = (nodes.get(v.get("node") or "") or {}).get("drained") or "-"
    print("       %-28s %-11s %s/%s  breaker:%-9s drain:%s"
          % (d, v.get("state", "?"), v.get("inflight", "?"), v.get("slots", "?"),
             v.get("breaker", "?"), drain))
PY
    ob_curl_hdr "X-OpenBeast-Local: $_hy_tok" -s -m 3 "$_hy_url/hydra/status" 2>/dev/null \
      | python3 -c "$_HY_TABLE_FMT" 2>/dev/null || true
  fi
fi

# beast-instinct (opt-in) — the decision plane. Every consumer fails OPEN
# without it, so DOWN is reported and (under --restart) restarted through
# scripts/instinct.sh, which owns the pre-bind check, key and pidfile.
if [[ "${INSTINCT:-false}" == "true" ]]; then
  if ! check "beast-instinct" "http://127.0.0.1:${INSTINCT_PORT:-8094}/health" "ok"; then
    if _may_restart; then
      echo "       → restarting beast-instinct..."
      _in_log="$(_restart_log beast-instinct)"
      if INSTINCT_CONFIG="${INSTINCT_CONFIG:-}" INSTINCT_PORT="${INSTINCT_PORT:-8094}" \
         INSTINCT_RUN_DIR="$REPO_DIR/.run" HYDRA_URL="${HYDRA_URL:-}" \
           "$SCRIPT_DIR/instinct.sh" up >>"$_in_log" 2>&1; then
        echo "       → restarted"
      else
        echo "       → restart FAILED"
        _restart_tail "$_in_log"
      fi
    fi
  fi
fi

# Agent-spawn router (opt-in, AGENT_ROUTER=true). With it on, Open WebUI's
# model endpoint IS the router (conf.sh MODEL_URL), so a dead router is dead
# chat — and nothing watched it: the supervisor waits on llama-server only,
# this script had no branch for it, the watchdog said "All N services healthy"
# every five minutes, and doctor.sh prescribed `healthcheck.sh --restart`,
# which did nothing (ops F5, 2026-10-09).
# It hard-binds 127.0.0.1 (agents/router.py) and forwards /health upstream, so
# ANY HTTP answer — 200, a 503 while the model loads, its own 502 with the
# model down — is a live router; only silence is DOWN. Restarting it is safe
# to automate: it holds no state, and a spawned agent belongs to the tool
# server, not to it.
if [[ "${AGENT_ROUTER:-false}" == "true" ]]; then
  _rt_url="http://127.0.0.1:${ROUTER_PORT:-8088}"
  _rt_code="$(curl -s -o /dev/null -m 3 -w '%{http_code}' "$_rt_url/health" 2>/dev/null || true)"
  if [[ "$_rt_code" =~ ^[1-5][0-9][0-9]$ ]]; then
    echo "  OK   Agent router ($_rt_url)"
    HEALTHY=$((HEALTHY + 1))
  else
    echo "  DOWN Agent router ($_rt_url) — Open WebUI's model endpoint goes through it"
    UNHEALTHY=$((UNHEALTHY + 1))
    if _may_restart; then
      echo "       → restarting the agent router..."
      # By RECORDED PID, identity-checked; the path-anchored pattern is the
      # fallback for one whose record is gone (never the bare name — that
      # reaps a sibling worktree's router).
      _rt_pid="$(cat "$REPO_DIR/.run/router.pid" 2>/dev/null || true)"
      if ob_pid_matches "$_rt_pid" "$(_ob_ere "$REPO_DIR/agents/router.py")"; then
        kill "$_rt_pid" 2>/dev/null || true
      else
        pkill -f "$(ob_py_ere "$REPO_DIR/agents/router.py")" 2>/dev/null || true
      fi
      sleep 1
      # The environment start.sh gives it, piece for piece (start.sh "Agent-
      # spawn router"): the opt-in extras go to the ROUTER alone, never
      # exported stack-wide.
      #   ROUTER_INSTINCT (+ where the instinct service answers and the PATH
      #     of its key file) only when the ceiling is not off;
      #   ROUTER_CLASSIFY_MODEL under HYDRA=true: `classify` when hydra's
      #     config has that route, else the default route — a model-less
      #     classify body would 404 through hydra and fail every spawn.
      _rt_env=()
      if [[ "${ROUTER_INSTINCT:-off}" != "off" ]]; then
        _rt_env+=(ROUTER_INSTINCT="$ROUTER_INSTINCT" INSTINCT_URL="http://127.0.0.1:${INSTINCT_PORT:-8094}")
        _rt_ikf="$(PYTHONPATH="$REPO_DIR/agents" INSTINCT_CONFIG="${INSTINCT_CONFIG:-}" \
                   python3 -m instinct.cli cfg 2>/dev/null | sed -n 's/^INSTINCT_KEY_FILE=//p' || true)"
        [[ -n "$_rt_ikf" ]] && _rt_env+=(INSTINCT_KEY_FILE="$_rt_ikf")
      fi
      if [[ "${HYDRA:-false}" == "true" ]]; then
        _rt_check=(--check)
        [[ -f "${HYDRA_CONFIG:-}" ]] && _rt_check+=("$HYDRA_CONFIG")
        _rt_classify="$(python3 "$REPO_DIR/agents/hydra.py" "${_rt_check[@]}" --json 2>/dev/null \
                        | python3 -c 'import json, sys
try: print("true" if json.load(sys.stdin).get("classify_route") else "false")
except Exception: print("false")' 2>/dev/null || true)"
        if [[ "$_rt_classify" == "true" ]]; then
          _rt_env+=(ROUTER_CLASSIFY_MODEL=classify)
        else
          _rt_env+=(ROUTER_CLASSIFY_MODEL="${HYDRA_DEFAULT_MODEL:-beast}")
        fi
      fi
      # Upstreams where the services answer (BIND_HOST), as start.sh does; the
      # model upstream is hydra under HYDRA=true (conf.sh's CONSUMER_BASE).
      _rt_log="$(_restart_log "agent router")"
      OPENBEAST_ROUTER_PORT="${ROUTER_PORT:-8088}" \
        OPENBEAST_LLAMA_UPSTREAM="${CONSUMER_BASE:-$INFERENCE_URL}" \
        OPENBEAST_MCPO_URL="http://$HEALTH_HOST:3001" \
        env ${_rt_env[@]+"${_rt_env[@]}"} python3 "$REPO_DIR/agents/router.py" >>"$_rt_log" 2>&1 &
      ROUTER_NEW_PID=$!
      ob_attach_to_stack "$ROUTER_NEW_PID" "router"
      # Recorded at once, like the tool server and the gate: ./start.sh
      # --status and stop.sh read this file.
      mkdir -p "$REPO_DIR/.run"
      # With its start time, as start.sh records it (stop.sh and --status
      # check the pair; a stale .start beside a new pid reads as a stranger).
      ob_pid_record "$REPO_DIR/.run/router.pid" "$ROUTER_NEW_PID"
      ROUTER_OK=0
      for _i in $(seq 1 15); do
        _rt_code="$(curl -s -o /dev/null -m 2 -w '%{http_code}' "$_rt_url/health" 2>/dev/null || true)"
        if [[ "$_rt_code" =~ ^[1-5][0-9][0-9]$ ]]; then
          # Answering is not enough: an orphan still holding the port answers
          # while our replacement dies on the bind.
          _own=0; ob_pid_owns_port "$ROUTER_NEW_PID" "${ROUTER_PORT:-8088}" || _own=$?
          if [[ $_own -eq 2 ]]; then sleep 1; kill -0 "$ROUTER_NEW_PID" 2>/dev/null || _own=1; fi
          if [[ $_own -ne 1 ]]; then ROUTER_OK=1; break; fi
        fi
        kill -0 "$ROUTER_NEW_PID" 2>/dev/null || break
        sleep 1
      done
      if [[ $ROUTER_OK -eq 1 ]]; then
        echo "       → restarted (pid $ROUTER_NEW_PID)"
      else
        if kill -0 "$ROUTER_NEW_PID" 2>/dev/null; then
          echo "       → restart FAILED: the agent router is not serving after 15s"
        else
          echo "       → restart FAILED: the relaunched agent router exited"
          rm -f "$REPO_DIR/.run/router.pid" "$REPO_DIR/.run/router.start"
        fi
        _restart_tail "$_rt_log"
      fi
    fi
  fi
fi

# beast-gate (opt-in) — the inference edge remote clients arrive through.
if [[ "${EDGE_GATE:-false}" == "true" ]]; then
  _gate_health="http://${HEALTH_HOST:-127.0.0.1}:${EDGE_PORT:-8090}/gate/health"
  if ! check "beast-gate" "$_gate_health" "beast-gate"; then
    if _may_restart; then
      echo "       → restarting beast-gate..."
      # By RECORDED PID first (identity-checked), the anchored pattern as the
      # fallback — the same rule as every other relaunch here.
      _edge_pid="$(cat "$REPO_DIR/.run/edge.pid" 2>/dev/null || true)"
      if ob_pid_matches "$_edge_pid" "$(_ob_ere "$REPO_DIR/agents/edge.py")"; then
        kill "$_edge_pid" 2>/dev/null || true
      else
        pkill -f "$(ob_py_ere "$REPO_DIR/agents/edge.py")" 2>/dev/null || true
      fi
      sleep 1
      # Record the pid like the llama/mcpo relaunch paths do — without it
      # ./start.sh --status reports the gate down after a watchdog restart,
      # and the supervisor is left holding a stale pid.
      # Upstream where llama-server answers (BIND_HOST), as start.sh does:
      # a specific-address bind refuses 127.0.0.1. Under HYDRA=true that is
      # hydra (conf.sh's CONSUMER_BASE, never an inherited export) — this line used to name
      # INFERENCE_URL, so a watchdog-relaunched gate quietly bypassed hydra.
      # The caller-token path rides OPENBEAST_HYDRA_CALLER_TOKEN_FILE, which
      # conf.sh exports under HYDRA=true.
      _edge_log="$(_restart_log beast-gate)"
      OPENBEAST_REPO_DIR="$REPO_DIR" \
        OPENBEAST_LLAMA_UPSTREAM="${CONSUMER_BASE:-$INFERENCE_URL}" \
        python3 "$REPO_DIR/agents/edge.py" >>"$_edge_log" 2>&1 &
      EDGE_NEW_PID=$!
      ob_attach_to_stack "$EDGE_NEW_PID" "beast-gate"
      mkdir -p "$REPO_DIR/.run"
      ob_pid_record "$REPO_DIR/.run/edge.pid" "$EDGE_NEW_PID"
      # It used to say "restarted" after a bare `sleep 3`: a gate that died
      # on its bind, or a squatter answering in its place (and receiving
      # every device key tailscale serve forwards), read as repaired.
      if _await_relaunch "$EDGE_NEW_PID" "${EDGE_PORT:-8090}" "$_gate_health" "beast-gate"; then
        echo "       → restarted (pid $EDGE_NEW_PID)"
      else
        if kill -0 "$EDGE_NEW_PID" 2>/dev/null; then
          echo "       → restart FAILED: beast-gate not serving after 15s"
        else
          echo "       → restart FAILED: the relaunched beast-gate exited"
          rm -f "$REPO_DIR/.run/edge.pid" "$REPO_DIR/.run/edge.start"
        fi
        _restart_tail "$_edge_log"
      fi
    fi
  else
    _listener_ours "beast-gate" edge "${EDGE_PORT:-8090}" || true
  fi
fi

# beast-chat console (opt-in) — the surface a phone reaches the rig's own
# sessions through. Restart is safe to automate: it holds no model state and
# no client connections worth preserving (an SSE tail reattaches by offset,
# which is the whole point of the offset cursor).
if [[ "${BEAST_CHAT:-false}" == "true" ]]; then
  if ! check "beast-chat console" \
       "http://$CHAT_HEALTH_HOST:${CHAT_PORT:-3003}/api/chat/health" '"status":"ok"'; then
    if _may_restart; then
      echo "       → restarting beast-chat console..."
      # Kill by RECORDED PID first, exactly as the artifact path does: a
      # pattern kill on this box has already reaped a live measurement run
      # (2026-09-14). The path-qualified pkill stays as the fallback for a
      # console started outside start.sh, which records no pid.
      _chat_pid="$(cat "$REPO_DIR/.run/chat.pid" 2>/dev/null || true)"
      # IDENTITY-checked: .run/ survives a reboot, and a recycled pid is a
      # stranger (lib/proc.sh). A number that is no longer ours falls
      # through to the path-anchored reap.
      if ob_pid_matches "$_chat_pid" "$(_ob_ere "$REPO_DIR/agents/chat_server.py")"; then
        kill "$_chat_pid" 2>/dev/null || true
      else
        pkill -f "$(ob_py_ere "$REPO_DIR/agents/chat_server.py")" 2>/dev/null || true
      fi
      sleep 1
      _chat_log="$(_restart_log beast-chat)"
      ob_exec_chat_server "$REPO_DIR/agents/chat_server.py" >>"$_chat_log" 2>&1 &
      CHAT_NEW_PID=$!
      ob_attach_to_stack "$CHAT_NEW_PID" "beast-chat"
      # Record the pid immediately, same reasoning as the llama/mcpo paths:
      # a slow-but-alive start must not leave a stale pid on record.
      mkdir -p "$REPO_DIR/.run"
      echo "$CHAT_NEW_PID" > "$REPO_DIR/.run/chat.pid"
      CHAT_OK=0
      for _i in $(seq 1 15); do
        if curl -s --max-time 2 "http://$CHAT_HEALTH_HOST:${CHAT_PORT:-3003}/api/chat/health" 2>/dev/null | grep -q '"status":"ok"'; then
          # Answering is not enough: an orphan still holding the port answers
          # while our replacement dies on the bind (integration-ops-6).
          _own=0; ob_pid_owns_port "$CHAT_NEW_PID" "${CHAT_PORT:-3003}" || _own=$?
          if [[ $_own -eq 2 ]]; then sleep 1; kill -0 "$CHAT_NEW_PID" 2>/dev/null || _own=1; fi
          if [[ $_own -ne 1 ]]; then CHAT_OK=1; break; fi
        fi
        kill -0 "$CHAT_NEW_PID" 2>/dev/null || break
        sleep 1
      done
      if [[ $CHAT_OK -eq 1 ]]; then
        echo "       → restarted (pid $CHAT_NEW_PID)"
      else
        if kill -0 "$CHAT_NEW_PID" 2>/dev/null; then
          echo "       → restart FAILED: beast-chat not serving after 15s"
        else
          echo "       → restart FAILED: the relaunched beast-chat exited"
          rm -f "$REPO_DIR/.run/chat.pid"
        fi
        _restart_tail "$_chat_log"
      fi
    fi
  else
    _listener_ours "beast-chat console" chat "${CHAT_PORT:-3003}" || true
  fi
fi

# beast-den (opt-in, BEAST_DEN=true) — REPORT ONLY, in every mode, --restart
# included. The den has no process of its own to probe (its routes ride
# beast-chat, checked above), and its tmux server is never restarted from
# here: a fresh server cannot bring a terminal's program back, so a
# "repaired" den would only hide what was lost. Not counted as a service,
# so it never changes this script's exit code. docs/BEAST_DEN.md.
if [[ "${BEAST_DEN:-false}" == "true" ]]; then
  source "$SCRIPT_DIR/lib/den_report.sh"
  _den_f="$(ob_den_facts)"
  if [[ "$(ob_den_fact "$_den_f" socket_present)" == "1" ]]; then _den_srv="socket present"; else _den_srv="no tmux server"; fi
  echo "  INFO beast-den: $(ob_den_fact "$_den_f" live) live terminal(s) registered, $_den_srv — report only, never restarted"
  _den_ds="$(ob_den_fact "$_den_f" dir_state)"
  if [[ -n "$_den_ds" && "$_den_ds" != ok && "$_den_ds" != absent ]]; then
    echo "  WARNING: beast-den directory: $_den_ds (./scripts/doctor.sh)"
  fi
  if [[ "$(ob_den_fact "$_den_f" in_stack)" == "1" ]]; then
    echo "  WARNING: the den's tmux server runs inside openbeast-stack — a stack restart ends every den terminal (./scripts/doctor.sh)"
  fi
fi

# beast-artifact (opt-in) — the page server for everything the model and the
# campaign scripts publish. doctor.sh sends the operator here ("run
# ./scripts/healthcheck.sh --restart") when artifact URLs stop answering, so
# without this branch that advice was a no-op: the doctor named a repair that
# did not exist.
if [[ "${BEAST_ARTIFACT:-false}" == "true" ]]; then
  ARTIFACT_HEALTH="http://${HEALTH_HOST:-127.0.0.1}:${ARTIFACT_PORT:-3004}/api/artifacts/health"
  if ! check "beast-artifact" "$ARTIFACT_HEALTH" "ok"; then
    if _may_restart; then
      echo "       → restarting beast-artifact..."
      # Kill by RECORDED PID, never by pattern. A `pkill -f artifact_server`
      # on this box would also reap a sibling worktree's server — and worse,
      # a mistyped pattern has already destroyed a live measurement run here
      # (2026-09-14). start.sh wrote the pid; if it is gone or stale we just
      # start a new one and let the old (dead) record be overwritten.
      _art_pid="$(cat "$REPO_DIR/.run/artifact.pid" 2>/dev/null || true)"
      if ob_pid_matches "$_art_pid" "$(_ob_ere "$REPO_DIR/agents/artifact_server.py")"; then
        kill "$_art_pid" 2>/dev/null || true
        sleep 1
      else
        # No recorded pid, but the health check failed — so if anything IS
        # holding :3004 it is an orphan we have no handle on, and every
        # subsequent cycle would spawn a replacement that cannot bind and
        # loop here forever. PATH-ANCHORED, which is what the rule above
        # actually forbids the bare form of: "$REPO_DIR/agents/..." cannot
        # match a sibling worktree's server, because its path differs. Same
        # form stop.sh uses for every service it reaps.
        pkill -f "$(ob_py_ere "$REPO_DIR/agents/artifact_server.py")" 2>/dev/null || true
        sleep 1
      fi
      _art_log="$(_restart_log beast-artifact)"
      OPENBEAST_REPO_DIR="$REPO_DIR" \
        OPENBEAST_ARTIFACT_PORT="${ARTIFACT_PORT:-3004}" \
        python3 "$REPO_DIR/agents/artifact_server.py" >>"$_art_log" 2>&1 &
      ART_NEW_PID=$!
      ob_attach_to_stack "$ART_NEW_PID" "beast-artifact"
      mkdir -p "$REPO_DIR/.run"
      echo "$ART_NEW_PID" > "$REPO_DIR/.run/artifact.pid"
      ARTIFACT_OK=0
      for _i in $(seq 1 15); do
        if curl -s --max-time 2 "$ARTIFACT_HEALTH" 2>/dev/null | grep -qi ok; then
          _own=0; ob_pid_owns_port "$ART_NEW_PID" "${ARTIFACT_PORT:-3004}" || _own=$?
          if [[ $_own -eq 2 ]]; then sleep 1; kill -0 "$ART_NEW_PID" 2>/dev/null || _own=1; fi
          if [[ $_own -ne 1 ]]; then ARTIFACT_OK=1; break; fi
        fi
        kill -0 "$ART_NEW_PID" 2>/dev/null || break
        sleep 1
      done
      if [[ $ARTIFACT_OK -eq 1 ]]; then
        echo "       → restarted (pid $ART_NEW_PID)"
      else
        if kill -0 "$ART_NEW_PID" 2>/dev/null; then
          echo "       → restart FAILED: beast-artifact not serving after 15s"
        else
          echo "       → restart FAILED: the relaunched beast-artifact exited"
          rm -f "$REPO_DIR/.run/artifact.pid"
        fi
        _restart_tail "$_art_log"
        echo "         (publishing still works — the tools use the store"
        echo "          in process; only viewing the URLs is down)"
      fi
    fi
  else
    _listener_ours "beast-artifact" artifact "${ARTIFACT_PORT:-3004}" || true
  fi
fi

# beast-slot status API (dashboard extension) — only when enabled in conf.
if [[ " ${EXTENSIONS:-} " == *" dashboard "* || "${EXTENSIONS:-}" == "dashboard" ]]; then
  DASH_URL="http://${HEALTH_HOST:-127.0.0.1}:${DASHBOARD_PORT:-3002}/api/slot"
  # _may_restart, not the raw $RESTART: a ./stop.sh that reaped the
  # dashboard after this pass checked the tool server, WebUI and SearXNG
  # (all still up, so nothing re-read .run/stopped) got an unsupervised
  # dashboard back, serving /api/slot after a deliberate stop (review
  # 2026-11-16). Every other relaunch here already asks _may_restart.
  if ! check "Dashboard (beast-slot)" "$DASH_URL" "beast_slot" \
     && [[ -x "$REPO_DIR/extensions/dashboard/run.sh" ]] && _may_restart; then
    # start.sh launches process extensions once and nothing supervises them,
    # so a dashboard that died (OOM in the capped scope, a bind error) left
    # every client's :8444/api/slot at 502 until a full stack restart. The
    # same launch start.sh does: identity-checked pidfile, then run.sh.
    echo "       → restarting the dashboard extension..."
    _dash_pidf="$REPO_DIR/.run/ext-dashboard.pid"
    if ob_recorded_pid_ours "$_dash_pidf" "$(_ob_ere "$REPO_DIR/extensions/dashboard/")"; then
      kill "$(cat "$_dash_pidf")" 2>/dev/null || true    # alive, not answering
      sleep 1
    fi
    _dash_log="$(_restart_log dashboard)"
    "$REPO_DIR/extensions/dashboard/run.sh" >>"$_dash_log" 2>&1 &
    DASH_NEW_PID=$!
    ob_attach_to_stack "$DASH_NEW_PID" "dashboard"
    ob_pid_record "$_dash_pidf" "$DASH_NEW_PID"
    DASH_OK=0
    for _i in $(seq 1 10); do
      if curl -s --max-time 2 "$DASH_URL" 2>/dev/null | grep -q beast_slot; then
        _own=0; ob_pid_owns_port "$DASH_NEW_PID" "${DASHBOARD_PORT:-3002}" || _own=$?
        if [[ $_own -eq 2 ]]; then sleep 1; kill -0 "$DASH_NEW_PID" 2>/dev/null || _own=1; fi
        if [[ $_own -ne 1 ]]; then DASH_OK=1; break; fi
      fi
      kill -0 "$DASH_NEW_PID" 2>/dev/null || break
      sleep 1
    done
    if [[ $DASH_OK -eq 1 ]]; then
      echo "       → restarted (pid $DASH_NEW_PID)"
    else
      if kill -0 "$DASH_NEW_PID" 2>/dev/null; then
        echo "       → restart FAILED: the dashboard is not serving after 10s"
      else
        echo "       → restart FAILED: the relaunched dashboard exited"
        rm -f "$_dash_pidf" "${_dash_pidf%.pid}.start"
      fi
      _restart_tail "$_dash_log"
    fi
  fi
fi

# beast-island (agents/island.py): one line, and the flag the Tailscale row
# below needs. Asked whatever ISLAND says in the conf: a one-off
# `./start.sh -d --offline` runs a watcher on a box whose conf says off.
# status exits 3 when islanded; `--net` is the last probe's answer.
ISLANDED=0; ISLAND_NET_DOWN=0
if [[ -f "$REPO_DIR/agents/island.py" ]]; then
  _isl_rc=0
  _isl="$(OPENBEAST_RUN_DIR="${ISLAND_STATE_DIR:-$REPO_DIR/.run}" python3 "$REPO_DIR/agents/island.py" status 2>/dev/null)" || _isl_rc=$?
  [[ $_isl_rc -eq 3 ]] && ISLANDED=1
  if [[ $ISLANDED -eq 1 ]]; then
    [[ "$(OPENBEAST_RUN_DIR="${ISLAND_STATE_DIR:-$REPO_DIR/.run}" python3 "$REPO_DIR/agents/island.py" status --net 2>/dev/null || true)" == "down" ]] \
      && ISLAND_NET_DOWN=1
    echo "  ISLE Network: $_isl"
    echo "       (everything local works; web_search/fetch/weather answer \"offline\")"
  elif [[ "${ISLAND:-auto}" != "off" ]]; then
    echo "  --   Network: ${_isl:-unknown}"
  fi
fi

# Tailscale (remote access) — only checked when installed; the stack is
# fully functional without it, just localhost-only.
if command -v tailscale &>/dev/null; then
  TS_ONLINE=$(tailscale status --json 2>/dev/null | python3 -c "
import sys, json
try: print('yes' if json.load(sys.stdin)['Self']['Online'] else 'no')
except Exception: print('no')
" 2>/dev/null || true)
  # `|| true`: with tailscaled DOWN — the one case this block exists for —
  # `tailscale status` exits non-zero, pipefail fails the substitution, and
  # set -e killed the script right here: no "DOWN Tailscale", no restart, no
  # summary. Found by running the script end to end (tests/test_scripts.sh).
  if [[ "$TS_ONLINE" == "yes" ]]; then
    echo "  OK   Tailscale (remote access)"
    HEALTHY=$((HEALTHY + 1))
  elif [[ $ISLAND_NET_DOWN -eq 1 ]]; then
    # beast-island, and the last probe found no internet: no coordination
    # server, so an offline tailnet is the expected state, not a fault. Not
    # counted as unhealthy and no tailscaled restart that cannot help. Islanded
    # with the internet UP (a forced launch) gets the normal row below.
    echo "  --   Tailscale (remote access) offline — expected in island mode"
  else
    echo "  DOWN Tailscale (remote access)"
    UNHEALTHY=$((UNHEALTHY + 1))
    if _may_restart; then
      # -n: never hang an unattended healthcheck on a sudo password prompt.
      # Guarded: under set -e a bare failing restart (unit masked, or no
      # systemctl at all on a Mac with passwordless sudo) ended the pass here,
      # before the GPU / disk / slot report and the summary.
      if ! command -v systemctl >/dev/null 2>&1; then
        echo "       → skipping tailscaled restart (no systemctl on this host);"
        echo "         restart Tailscale by hand"
      elif sudo -n true 2>/dev/null; then
        echo "       → restarting tailscaled..."
        sudo -n systemctl restart tailscaled \
          || echo "       → restart FAILED (systemctl restart tailscaled)"
        sleep 3
      else
        echo "       → skipping tailscaled restart (needs passwordless sudo);"
        echo "         run manually: sudo systemctl restart tailscaled"
      fi
    fi
  fi
fi

# GPU VRAM usage
echo ""
if command -v nvidia-smi &>/dev/null; then
  VRAM_USED=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -1 || true)
  VRAM_TOTAL=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 || true)
  if [[ "$VRAM_TOTAL" == "[N/A]" ]]; then
    # UNIFIED memory (GB10): no VRAM of its own. What is left is MemAvailable
    # — the model's allocations come out of the same RAM, and a GB10 that
    # runs out freezes rather than failing an allocation.
    _avail_mb="$(ob_meminfo_available_mb)"; _total_mb="$(ob_meminfo_total_mb)"
    VRAM_PCT=0
    if [[ "$_avail_mb" -gt 0 ]]; then
      echo "  Unified memory: ${_avail_mb} MiB available of ${_total_mb} MiB (the model's share is in the total)"
      if [[ "$_avail_mb" -lt $(( ${MEM_RESERVE_GB:-3} * 1024 )) ]]; then
        echo "  WARNING: under the ${MEM_RESERVE_GB:-3} GiB reserve (MEM_RESERVE_GB) — this box freezes when"
        echo "           it runs out. Stop heavy jobs, or shrink the model's pool."
      fi
    else
      echo "  Unified memory: unavailable (no MemAvailable in /proc/meminfo)"
    fi
  elif [[ -z "$VRAM_TOTAL" || ! "$VRAM_TOTAL" =~ ^[0-9]+$ || "$VRAM_TOTAL" -eq 0 \
        || -z "$VRAM_USED" || ! "$VRAM_USED" =~ ^[0-9]+$ ]]; then
    echo "  GPU VRAM: unavailable (nvidia-smi returned no data)"
    VRAM_PCT=0
  else
    VRAM_PCT=$((VRAM_USED * 100 / VRAM_TOTAL))
    echo "  GPU VRAM: ${VRAM_USED}/${VRAM_TOTAL} MiB (${VRAM_PCT}%)"
    # Absolute headroom is what actually matters (the 2 GB rule): serve
    # contexts are measured against a ~1.3 GB desktop baseline, and the
    # documented sustained-load crash zone starts around 2.1 GB free.
    # llama-server's allocation is static after startup — when headroom
    # shrinks, it's the DESKTOP (browser/terminal/compositor) that grew,
    # so name the graphics processes eating it.
    VRAM_FREE=$((VRAM_TOTAL - VRAM_USED))
    if [[ $VRAM_FREE -lt 2048 ]]; then
      echo "  WARNING: only ${VRAM_FREE} MiB VRAM headroom (<2048 MiB rule;"
      echo "           sustained-load crashes were measured near 2100 MiB free)."
      echo "           llama-server pre-allocates and does not grow — the usual"
      echo "           culprit is desktop growth. Current graphics processes:"
      nvidia-smi 2>/dev/null | awk '/Processes:/{p=1} p && / G /{print $5, $(NF-1)}' \
        | while read -r _gpid _gmem; do
            _gname=$(ps -o comm= -p "$_gpid" 2>/dev/null || echo "?")
            echo "             ${_gname} (pid ${_gpid}): ${_gmem}"
          done | head -6 || true
      echo "           Free it: close GPU-heavy apps, or restart heavy terminals/browsers."
    elif [[ $VRAM_PCT -gt 95 ]]; then
      echo "  WARNING: VRAM usage above 95% — risk of OOM"
    fi
  fi
fi

# Disk space — the two mounts that fill up in practice: the weights dir
# (model downloads) and the repo dir (logs, eval results, WebUI volume on
# the docker root). Warn below 10 GB free — one more quant download or a
# long sweep can eat that.
_weights_dir=$( (source "$SCRIPT_DIR/lib/weights.sh" >/dev/null 2>&1 && echo "$WEIGHTS_DIR") || echo "$REPO_DIR/weights" )
for _mount_label in "weights:$_weights_dir" "repo:$REPO_DIR"; do
  _label="${_mount_label%%:*}"; _dir="${_mount_label#*:}"
  [[ -d "$_dir" ]] || continue
  _free_gb=$(df -BG --output=avail "$_dir" 2>/dev/null | tail -1 | tr -dc '0-9' || echo "")
  if [[ -n "$_free_gb" && "$_free_gb" -lt 10 ]]; then
    echo "  WARNING: ${_free_gb}G free on the $_label mount ($_dir) — downloads/sweeps may fail"
  fi
done

# Slot utilization (/slots is key-protected when LLAMA_API_KEY is set).
# llama-server's /slots only — vLLM / TensorFold have none (their load, where
# they report it, is on /api/slot via the dashboard).
if [[ "$INFERENCE_BACKEND" == "llama" ]]; then
SLOTS_JSON=$(ob_curl_bearer "${LLAMA_API_KEY:-}" -s --max-time 3 "$LLAMA_URL/slots" 2>/dev/null || echo "[]")
ACTIVE_SLOTS=$(echo "$SLOTS_JSON" | python3 -c "
import sys, json
try:
    slots = json.load(sys.stdin)
    # Current llama-server reports is_processing (no state); older builds
    # state != 0. The dashboard's /api/slot rule, both shapes.
    active = sum(1 for s in slots if s.get('is_processing') or s.get('state', 0) != 0)
    print(f'{active}/{len(slots)}')
except: print('?/?')
" 2>/dev/null)
echo "  Slots: $ACTIVE_SLOTS active"
fi

# Summary
echo ""
TOTAL=$((HEALTHY + UNHEALTHY))
if [[ $UNHEALTHY -eq 0 && ${LOADING:-0} -eq 1 ]]; then
  echo "$TOTAL services healthy; llama.cpp is still LOADING its model (not counted)."
elif [[ $UNHEALTHY -eq 0 ]]; then
  echo "All $TOTAL services healthy."
else
  echo "$UNHEALTHY of $TOTAL services unhealthy."
  # ...and what to do about it, in one line — the count alone left a reader
  # with a list of DOWN rows and no next step. A stack that is simply not
  # running (no live supervisor, neither core service of this box answering;
  # an unmanaged backend is someone else's and does not count) wants
  # ./start.sh, not a per-service restart — and so does one marked stopped,
  # where --restart deliberately relaunches nothing.
  if $REPORT_ONLY; then
    _stopped="$(head -n1 "$STOPPED_FILE" 2>/dev/null || true)"
    case "$_stopped" in
      "")  _down_why="" ;;
      *"gave up"*|*"watchdog:"*)
           _down_why=" (it gave up ${_stopped%% *}: ${_stopped#* } — see .run/stack.log)" ;;
      *)   _down_why=" (stopped on purpose ${_stopped%% *})" ;;
    esac
    _stack_down=0
    if ! ob_recorded_pid_ours "$REPO_DIR/.run/supervisor.pid" 'start\.sh' && [[ $CORE_TOOLS_DOWN -eq 1 ]]; then
      if ! ob_inference_managed || [[ $CORE_LLAMA_DOWN -eq 1 ]]; then _stack_down=1; fi
    fi
    if [[ $_stack_down -eq 1 || -n "$_stopped" ]]; then
      echo "Stack is not running${_down_why} — start it: ./start.sh -d"
    else
      echo "Next: ./scripts/healthcheck.sh --restart   (restarts what is DOWN)"
    fi
  fi
fi

[[ $UNHEALTHY -eq 0 ]]
