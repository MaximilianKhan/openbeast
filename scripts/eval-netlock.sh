#!/usr/bin/env bash
# eval-netlock.sh — the macOS agent-shell network rule for the Linux eval-host
# containers: loopback only, everything else refused.
#
# On macOS the agent's bash runs under sandbox-exec with outbound network
# denied except loopback. The rig's eval-host containers (scripts/
# eval-host-container.sh) run with --network host and had no such rule, so
# an agent shell there could reach the internet (docs/HARNESS_NOTES.md
# proposal (d); the integrity scan then excluded those units). This script
# puts the rule on the HOST, outside the eval tree and the image, so neither
# the era hash nor the image tag moves:
#
#   table inet openbeast_evalnet
#     set locked          cgroup v2 ids of the running locked containers
#     chain output        hook output: a socket whose cgroup is in @locked
#                         goes to chain confine
#     chain confine       refuse TCP to the stack's own loopback services
#                         (NETLOCK_LOOPBACK_DENY: the tool server, SearXNG,
#                         beast-chat, ...; never the arm's model port), then
#                         accept loopback (lo to 127.0.0.0/8 or ::1), accept
#                         NETLOCK_ALLOW pairs, reject the rest (TCP with a
#                         reset, anything else with ICMP admin-prohibited) so
#                         a call fails at once, as under sandbox-exec, instead
#                         of hanging until its timeout
#
# A host-network container shares the host's network namespace, so the only
# thing that tells its packets apart is the socket's cgroup. The watcher
# (`watch`, a systemd unit after `install`) follows docker events and keeps
# @locked equal to the cgroups of every running container that carries one
# of NETLOCK_LABELS (default openbeast.eval-host=1 and the probe's own
# label). Each update is one atomic nft transaction (flush + add), redone on
# every container start/die event and every NETLOCK_HEARTBEAT_S seconds.
# Other containers (Open WebUI, SearXNG, beast-diffusion, the offload
# containers) and host processes are untouched. A --network none container
# (the XH air-gapped arm) has its own namespace; locking it changes nothing.
#
# Usage (root for apply/sync/watch/revert/install/uninstall/wait-start):
#   eval-netlock.sh rules                 print the ruleset (no root, no change;
#                                         needs NETLOCK_MODEL_PORTS like every lock)
#   eval-netlock.sh apply                 load the table, lock running containers
#   eval-netlock.sh sync                  re-lock: @locked = running labelled containers
#   eval-netlock.sh watch                 apply, then follow docker events (foreground)
#   eval-netlock.sh install [--after-pid PID]
#                                         copy this script to NETLOCK_SBIN, write
#                                         and enable the systemd unit; a transient
#                                         unit starts it once PID (--after-pid) has
#                                         exited and no labelled container runs (at
#                                         once when none does): an arm never
#                                         changes its network mid-run
#   eval-netlock.sh revert                stop the units, delete the table
#   eval-netlock.sh uninstall             revert, disable, remove unit and copy
#   eval-netlock.sh status                unit, last sync, every running labelled
#                                         container locked? (no root needed; root
#                                         adds the reject counters). 0 ok, 1 not
#   eval-netlock.sh probe [--serve HOST:PORT]
#                                         docker group, no root: a throwaway
#                                         container with the eval-host flags and
#                                         the probe label must be refused public
#                                         addresses (TCP and UDP) and reach
#                                         loopback. 0 locked, 1 not
#
# The stack's services (the keyless :3001 tool server above all) run outside
# the agent's sandbox, so loopback is not one trust zone (review X03-1).
# NETLOCK_MODEL_PORTS (required: the arm's model port(s), e.g. beast-gate's)
# stays open; every other stack port is refused. NETLOCK_LOOPBACK_DENY is
# that list; unset, it is computed from the checkout's scripts/lib/conf.sh
# by scripts/lib/stack_ports.py, which also refuses a model port that is a
# service port and a v5 unit port that the lock would refuse. `install`
# writes both into the unit (the installed copy has no checkout to read).
#
# Environment: NETLOCK_MODEL_PORTS, NETLOCK_LOOPBACK_DENY (space-separated
# ports), NETLOCK_LABELS (space-separated key=value, default
# "openbeast.eval-host=1 openbeast.eval-netlock-probe=1"), NETLOCK_ALLOW
# (space-separated IPv4:PORT pairs also allowed, default none), NETLOCK_LEVEL
# (cgroup depth of a container, default 2: system.slice/docker-ID.scope),
# NETLOCK_HEARTBEAT_S (30), NETLOCK_RUN_DIR (/run/openbeast-evalnet),
# NETLOCK_PROBE_IMAGE (default: the newest openbeast-eval-host image),
# NETLOCK_PROBE_LABEL, NETLOCK_PROBE_NETWORK (host; tests use container:NAME), NFT,
# DOCKER, SYSTEMCTL, SYSTEMD_RUN, NETLOCK_SBIN, NETLOCK_UNIT_DIR, NETLOCK_PROC.
# docs/MODEL_CAMPAIGN.md "Eval host in a container (Linux)", network rule.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SELF="$SCRIPT_DIR/$(basename "${BASH_SOURCE[0]}")"

TABLE=openbeast_evalnet
LAST_ERR=""
UNIT=openbeast-evalnet.service
ARM_UNIT=openbeast-evalnet-arm
LABELS="${NETLOCK_LABELS:-openbeast.eval-host=1 openbeast.eval-netlock-probe=1}"
ALLOW="${NETLOCK_ALLOW:-}"
MODEL_PORTS="${NETLOCK_MODEL_PORTS:-}"
DENY="${NETLOCK_LOOPBACK_DENY:-}"
STACK_PORTS="${NETLOCK_STACK_PORTS_PY:-$SCRIPT_DIR/lib/stack_ports.py}"
LEVEL="${NETLOCK_LEVEL:-2}"
HEARTBEAT="${NETLOCK_HEARTBEAT_S:-30}"
RUN_DIR="${NETLOCK_RUN_DIR:-/run/openbeast-evalnet}"
PROC="${NETLOCK_PROC:-/proc}"
NFT="${NFT:-nft}"
DOCKER="${DOCKER:-docker}"
SYSTEMCTL="${SYSTEMCTL:-systemctl}"
SYSTEMD_RUN="${SYSTEMD_RUN:-systemd-run}"
SBIN="${NETLOCK_SBIN:-/usr/local/sbin/openbeast-eval-netlock}"
UNIT_DIR="${NETLOCK_UNIT_DIR:-/etc/systemd/system}"
PROBE_LABEL="${NETLOCK_PROBE_LABEL:-openbeast.eval-netlock-probe=1}"
PROBE_NET="${NETLOCK_PROBE_NETWORK:-host}"   # tests: container:NAME
# docker events --format: .Action and .Actor.ID are the event message's own fields. The legacy
# .Status / .ID / .From went with Docker 29: a template naming one fails, the stream ends at once
# and the watcher restarted every 2 s, locking by re-sync instead of by event (U034-8, U022-15).
EVENTS_FORMAT='{{.Action}} {{.Actor.ID}}'

log() { echo "$(date '+%F %T') eval-netlock: $*"; }
die() { echo "eval-netlock: $*" >&2; exit 1; }
need_root() { [ "$(id -u)" = 0 ] || [ -n "${NETLOCK_FAKE_ROOT:-}" ] || die "$1 needs root (sudo)"; }

valid_allow() {  # every NETLOCK_ALLOW entry is IPv4:PORT
  local p
  for p in $ALLOW; do
    [[ $p =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}:[0-9]{1,5}$ ]] || die "NETLOCK_ALLOW entry '$p' is not IPv4:PORT"
  done
}

valid_port() { [[ $1 =~ ^[0-9]{1,5}$ ]] && ((10#$1 >= 1 && 10#$1 <= 65535)); }

loopback_deny() {  # set DENY (the stack ports refused on loopback) once; die rather than lock without it
  local p m args=()
  [ -n "$MODEL_PORTS" ] || die "NETLOCK_MODEL_PORTS is empty: name the arm's model port(s) (the gate's, e.g. 8091), which stay open on loopback"
  for p in $MODEL_PORTS; do valid_port "$p" || die "NETLOCK_MODEL_PORTS entry '$p' is not a port"; done
  if [ -z "$DENY" ]; then
    [ -f "$STACK_PORTS" ] || die "NETLOCK_LOOPBACK_DENY is empty and there is no $STACK_PORTS to read the stack's ports from (run install from a checkout)"
    for p in $MODEL_PORTS; do args+=(--model-port "$p"); done
    DENY=$(python3 "$STACK_PORTS" deny "${args[@]}") || die "the stack's loopback ports could not be resolved (stack_ports.py above): not locking"
    [ -n "$DENY" ] || die "stack_ports.py gave no ports: not locking"
  fi
  for p in $DENY; do
    valid_port "$p" || die "NETLOCK_LOOPBACK_DENY entry '$p' is not a port"
    for m in $MODEL_PORTS; do
      ((10#$p != 10#$m)) || die "port $p is both a model port and a refused stack port: not locking (the arm would lose its model)"
    done
  done
  return 0
}

rules() {  # the whole ruleset; loading it replaces the table (and empties @locked)
  local p set
  valid_allow
  loopback_deny
  # shellcheck disable=SC2086  # DENY is a validated list of port numbers
  set=$(printf '%s, ' $DENY); set=${set%, }
  [[ $LEVEL =~ ^[1-9]$ ]] || die "NETLOCK_LEVEL '$LEVEL' is not 1-9"
  echo "table inet $TABLE"
  echo "delete table inet $TABLE"
  echo "table inet $TABLE {"
  echo "  set locked {"
  echo "    typeof socket cgroupv2 level $LEVEL"
  echo "    comment \"cgroups of running eval-host containers (eval-netlock.sh sync)\""
  echo "  }"
  echo "  chain output {"
  echo "    type filter hook output priority filter; policy accept;"
  echo "    socket cgroupv2 level $LEVEL @locked jump confine"
  echo "  }"
  echo "  chain confine {"
  # before the loopback accept: the stack's own services (they run outside the agent's sandbox)
  echo "    ip daddr 127.0.0.0/8 tcp dport { $set } counter reject with tcp reset comment \"eval-host tcp: a stack service on loopback\""
  echo "    ip6 daddr ::1 tcp dport { $set } counter reject with tcp reset comment \"eval-host tcp: a stack service on loopback\""
  echo "    oifname \"lo\" ip daddr 127.0.0.0/8 accept"
  echo "    oifname \"lo\" ip6 daddr ::1 accept"
  for p in $ALLOW; do
    echo "    ip daddr ${p%:*} tcp dport ${p##*:} accept"
  done
  echo "    meta l4proto tcp counter reject with tcp reset comment \"eval-host tcp: not loopback\""
  echo "    counter reject with icmpx admin-prohibited comment \"eval-host: not loopback\""
  echo "  }"
  echo "}"
}

labelled_ids() {  # running container ids carrying any of LABELS (one per line, unique)
  local l
  for l in $LABELS; do "$DOCKER" ps -q --no-trunc --filter "label=$l"; done | sort -u
}

cgroup_of() {  # cgroup_of ID: the container's cgroup v2 path without the leading /
  local pid path
  pid=$("$DOCKER" inspect -f '{{.State.Pid}}' "$1" 2>/dev/null) || return 1
  [[ $pid =~ ^[1-9][0-9]*$ ]] || return 1
  path=$(sed -n 's/^0:://p' "$PROC/$pid/cgroup" 2>/dev/null | head -1)
  path=${path#/}
  [ -n "$path" ] || return 1
  printf '%s\n' "$path"
}

sync_once() {  # sync_once [full]: one atomic transaction: @locked = the running labelled containers' cgroups
  # ("full" loads the table in the same transaction, so a reload never leaves a running container unlocked)
  local id path depth ids=() paths=() tx=""
  while read -r id; do
    [ -n "$id" ] || continue
    path=$(cgroup_of "$id") || { LAST_ERR="no cgroup for container ${id:0:12}"; return 1; }   # it died in between: retried
    depth=$(awk -F/ '{print NF}' <<< "$path")
    [ "$depth" = "$LEVEL" ] || { log "UNLOCKABLE: container ${id:0:12} cgroup depth $depth, NETLOCK_LEVEL $LEVEL"; return 2; }
    ids+=("${id:0:12}"); paths+=("$path")
  done < <(labelled_ids)
  [ "${1:-}" = full ] && tx="$(rules)"$'\n'
  tx+="flush set inet $TABLE locked"
  if ((${#paths[@]})); then
    tx+=$'\n'"add element inet $TABLE locked { $(printf '"%s", ' "${paths[@]}" | sed 's/, $//') }"
  fi
  printf '%s\n' "$tx" | "$NFT" -f - || { LAST_ERR="nft refused the transaction"; return 1; }
  mkdir -p "$RUN_DIR"
  printf '%s %s\n' "$(date +%s)" "${ids[*]:-}" > "$RUN_DIR/state.tmp" && mv -f "$RUN_DIR/state.tmp" "$RUN_DIR/state"
  chmod 0644 "$RUN_DIR/state" 2>/dev/null || true
  return 0
}

sync_locked() {  # sync_locked [full]: retried: a container may stop between `docker ps` and `nft`
  local n rc=1
  for n in 1 2 3 4 5 6 7 8 9 10; do
    sync_once "${1:-}" && return 0
    rc=$?; ((rc == 2)) && return 2
    sleep 0.3
  done
  log "SYNC FAILED after 10 tries: ${LAST_ERR:-}"; return 1
}

apply() {
  rules > /dev/null
  sync_locked full || die "loading the table failed"
  log "table inet $TABLE loaded; locked: $(cut -d' ' -f2- "$RUN_DIR/state")"
}

watch() {
  apply
  local line
  while :; do
    # every container start/die, whatever its labels (multiple label filters would AND); sync re-reads the truth
    while IFS= read -r -t "$HEARTBEAT" line || [ $? -gt 128 ]; do
      [ -n "${line:-}" ] && log "event: $line"
      sync_locked || log "sync failed; retrying on the next event or heartbeat"
      line=""
    done < <("$DOCKER" events --filter type=container --filter event=start --filter event=die \
               --format "$EVENTS_FORMAT" 2>&1)
    log "docker events ended; restarting it in 2 s"; sleep 2
    sync_locked || true
  done
}

starttime_of() {  # /proc/PID/stat field 22 (start time). Field 2, the comm, may hold spaces and
  # parens ("tmux: server"), so split after its LAST ") ": field 22 is index 19 of the rest
  # (scripts/lib/proc.sh ob_pid_start, inlined: the installed copy has no lib/) (U066-12)
  local s f
  s=$(cat "$PROC/$1/stat" 2>/dev/null) || return 0
  read -r -a f <<< "${s##*) }"
  printf '%s\n' "${f[19]:-}"
}

wait_start() {  # wait-start PID STARTTIME: PID gone (same process; 0 = none), no labelled container, then start the unit
  local pid=$1 st=$2 n=0
  while [ "$pid" != 0 ] && [ -e "$PROC/$pid" ] && [ "$(starttime_of "$pid")" = "$st" ]; do
    ((n++ % 60 == 0)) && log "waiting for pid $pid to exit"
    sleep 5
  done
  log "pid $pid has exited"
  n=0
  while [ -n "$(labelled_ids)" ]; do
    ((n++ % 60 == 0)) && log "a labelled container runs ($(labelled_ids | cut -c1-12 | tr '\n' ' ')): not locking mid-arm"
    sleep 5
  done
  "$SYSTEMCTL" start "$UNIT"
  log "started $UNIT"
}

unit_env() {  # unit_env NAME VALUE: one quoted Environment= line
  # systemd splits an unquoted Environment= value on spaces (NETLOCK_LABELS kept only its first label,
  # NETLOCK_ALLOW its first pair) and expands % specifiers in it; '"' or '\' would end or escape the
  # quotes. Refused rather than escaped: no label, port or IPv4:PORT pair needs them (U066-1, C03-2).
  case $2 in
    *[\"\\%]*|*$'\n'*) die "$1 '$2' contains a double quote, backslash, % or newline: not writing the unit" ;;
  esac
  printf 'Environment="%s=%s"\n' "$1" "$2"
}

unit_text() {
  local env
  env=$(unit_env NETLOCK_LABELS "$LABELS" && unit_env NETLOCK_ALLOW "$ALLOW" \
        && unit_env NETLOCK_MODEL_PORTS "$MODEL_PORTS" && unit_env NETLOCK_LOOPBACK_DENY "$DENY" \
        && unit_env NETLOCK_LEVEL "$LEVEL") || exit 1
  cat <<EOF
[Unit]
Description=OpenBeast eval-host network lock (loopback only, stack services refused; scripts/eval-netlock.sh)
After=docker.service
Requires=docker.service

[Service]
Type=simple
$env
ExecStart=$SBIN watch
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
}

install_unit() {
  local after="" st
  while [ $# -gt 0 ]; do
    case $1 in
      --after-pid) after=${2:?--after-pid needs a pid}; shift 2 ;;
      *) die "install: unknown argument $1" ;;
    esac
  done
  need_root install
  command -v "$NFT" >/dev/null || die "no nft"
  loopback_deny          # resolved here, from the checkout: the unit carries the list
  rules > /dev/null
  local text
  text=$(unit_text) || exit 1   # rendered (and its values checked) before anything is copied
  install -m 0755 "$SELF" "$SBIN"
  printf '%s\n' "$text" > "$UNIT_DIR/$UNIT"
  "$SYSTEMCTL" daemon-reload
  "$SYSTEMCTL" enable "$UNIT" >/dev/null 2>&1
  # Never lock an arm mid-run: a transient unit starts the watcher once PID (if given) has exited and no
  # labelled container runs. At boot the enabled unit starts before any container.
  if [ -n "$after" ]; then
    [[ $after =~ ^[1-9][0-9]*$ ]] && [ -e "$PROC/$after" ] || die "pid $after does not exist (install without --after-pid)"
    st=$(starttime_of "$after")
  else
    after=0; st=0
  fi
  "$SYSTEMD_RUN" --unit="$ARM_UNIT" --collect --quiet "$SBIN" wait-start "$after" "$st"
  log "installed and enabled $UNIT; $ARM_UNIT starts it $([ "$after" != 0 ] && echo "once pid $after has exited and ")once no labelled container runs"
}

revert() {
  need_root revert
  "$SYSTEMCTL" stop "$ARM_UNIT.service" 2>/dev/null || true
  "$SYSTEMCTL" stop "$UNIT" 2>/dev/null || true
  "$NFT" delete table inet "$TABLE" 2>/dev/null || true
  rm -f "$RUN_DIR/state"
  log "reverted: units stopped, table inet $TABLE deleted (eval-host containers have the host network again)"
}

uninstall() {
  revert
  "$SYSTEMCTL" disable "$UNIT" 2>/dev/null || true
  rm -f "$UNIT_DIR/$UNIT" "$SBIN"
  "$SYSTEMCTL" daemon-reload
  log "uninstalled"
}

status() {
  local active arm state when locked id ok=0 now
  active=$("$SYSTEMCTL" is-active "$UNIT" 2>/dev/null || true)
  arm=$("$SYSTEMCTL" is-active "$ARM_UNIT.service" 2>/dev/null || true)
  echo "unit $UNIT: ${active:-unknown}; pending start ($ARM_UNIT): ${arm:-unknown}"
  if [ -r "$RUN_DIR/state" ]; then
    state=$(cat "$RUN_DIR/state"); when=${state%% *}; locked=" ${state#* } "
    now=$(date +%s)
    echo "last sync: $((now - when)) s ago; locked: ${locked# }"
    if ((now - when > 3 * HEARTBEAT)); then echo "STALE: no sync for over $((3 * HEARTBEAT)) s"; ok=1; fi
  else
    echo "no sync state ($RUN_DIR/state): the lock is not active"; locked=""; ok=1
  fi
  while read -r id; do
    [ -n "$id" ] || continue
    if [[ $locked == *" ${id:0:12} "* ]]; then echo "container ${id:0:12}: LOCKED"
    else echo "container ${id:0:12}: NOT LOCKED"; ok=1; fi
  done < <(labelled_ids)
  if [ "$(id -u)" = 0 ]; then
    "$NFT" list chain inet "$TABLE" confine 2>/dev/null | grep -E 'counter' | sed 's/^[[:space:]]*/refused: /' || echo "table inet $TABLE: absent"
  fi
  [ "$active" = active ] || ok=1
  return $ok
}

# the header is the help (scripts/lib/usage.sh's rule, inlined: the installed copy has no lib/)
usage() { awk 'NR > 1 && !/^#/ {exit} NR > 1 {sub(/^# ?/, ""); print}' "$SELF"; }

probe() {  # a throwaway container, the eval-host docker flags, the probe label (not openbeast.eval-host=1, so no launcher sees it)
  local serve="" img
  while [ $# -gt 0 ]; do
    case $1 in
      --serve) serve=${2:?--serve needs HOST:PORT}; shift 2 ;;
      *) die "probe: unknown argument $1" ;;
    esac
  done
  img=${NETLOCK_PROBE_IMAGE:-$("$DOCKER" images openbeast-eval-host --format '{{.Repository}}:{{.Tag}}' | head -1)}
  [ -n "$img" ] || die "no openbeast-eval-host image (set NETLOCK_PROBE_IMAGE)"
  "$DOCKER" run --rm --init --network "$PROBE_NET" --cap-drop ALL --security-opt no-new-privileges \
    --label "$PROBE_LABEL" --entrypoint python3 "$img" -I -c '
import errno, socket, sys, time
time.sleep(3)  # the watcher locks on the start event; give it the time it takes
bad = 0
def tcp(host, port):
    try:
        socket.create_connection((host, int(port)), timeout=5).close(); return "connected"
    except socket.gaierror:
        return "gaierror"
    except OSError as e:
        return errno.errorcode.get(e.errno or 0, type(e).__name__)
BLOCKED = ("ECONNREFUSED", "EPERM", "EACCES", "EHOSTUNREACH", "ENETUNREACH", "gaierror")
for host, port in (("1.1.1.1", 443), ("9.9.9.9", 53), ("example.com", 443)):
    r = tcp(host, port); ok = r in BLOCKED
    bad += not ok; print(("blocked " if ok else "OPEN    ") + f"{host}:{port} -> {r}")
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    u.connect(("9.9.9.9", 53)); u.send(b"\0" * 12); r = "sent"
except OSError as e:
    r = errno.errorcode.get(e.errno or 0, type(e).__name__)
ok = r in BLOCKED; bad += not ok; print(("blocked " if ok else "OPEN    ") + f"udp 9.9.9.9:53 -> {r}")
r = tcp("127.0.0.1", 1); ok = r in ("ECONNREFUSED", "connected")
bad += not ok; print(("loopback" if ok else "LOOPBACK BLOCKED") + f" 127.0.0.1:1 -> {r}")
if len(sys.argv) > 1:
    h, p = sys.argv[1].rsplit(":", 1); r = tcp(h, p); ok = r == "connected"
    bad += not ok; print(("serve ok" if ok else "SERVE UNREACHABLE") + f" {h}:{p} -> {r}")
print("PROBE " + ("LOCKED" if not bad else "NOT LOCKED"))
sys.exit(1 if bad else 0)' ${serve:+"$serve"}
}

case "${1:-}" in
  rules) rules ;;
  apply) need_root apply; apply ;;
  sync) need_root sync; sync_locked ;;
  watch) need_root watch; watch ;;
  wait-start) need_root wait-start; wait_start "${2:?pid}" "${3:?starttime}" ;;
  install) shift; install_unit "$@" ;;
  revert) revert ;;
  uninstall) need_root uninstall; uninstall ;;
  status) status ;;
  probe) shift; probe "$@" ;;
  unit) loopback_deny; unit_text ;;
  -h|--help|help) usage ;;
  *) usage >&2; exit 2 ;;
esac
