#!/usr/bin/env bash
# Run as the serving account on rank zero. No sudo or automatic model downloads.
set -euo pipefail
umask 077
cd "$HOME/.config/mia4/profiles"
status() {
  curl -fsS -m5 http://127.0.0.1:3002/api/slot | python3 -c '
import json,sys
d=json.load(sys.stdin)
s=d["slots"]
q=d["capacity"]["queue_deferred"]
name={4:"interactive",8:"balanced",16:"swarm"}.get(s["total"],"unknown")
print(name, "healthy", d["healthy"], "slots", s, "waiting", q, "gate", d.get("admission",{}))
if d["healthy"] is not True or name=="unknown": sys.exit(1)
if any(type(x) is not int or x < 0 for x in (s["total"], s["busy"], q)): sys.exit(1)
if s["busy"] > s["total"]: sys.exit(1)
if sys.argv[1] and s["total"]!=int(sys.argv[1]): sys.exit(1)
if sys.argv[2]=="idle" and (s["busy"]!=0 or q!=0): sys.exit(1)
' "${1:-}" "${2:-}"
}
case "${1:-status}" in
 status) status;exit;;
 interactive) n=4;;
 balanced) n=8;;
 swarm) n=16;;
 *) exit 2;;
esac
[[ $# == 1 || ( $# == 2 && $2 == --apply ) ]] || exit 2
exec 9>switch.lock
flock -n 9
MIA4_DIR=$(<recipe)
export MIA4_DIR
helper=$PWD/mia4.sh
test -d "$MIA4_DIR"
test -x "$helper"
MIA4_SLOTS=$n DRY_RUN=1 "$helper" start >"dry-$n.log" 2>&1
grep -Eq -- "--slots $n --big-slots $n( |$)" "dry-$n.log"
echo "Validated $n slots"
[[ ${2:-} == --apply ]] || exit 0
quiet() {
  test -f pair-paused
  for unit in mia4-profile-bench mia4-native-validation openbeast openbeast-watchdog.timer; do
    state=$(systemctl --user show "$unit" -p ActiveState --value)
    [[ $state == inactive || $state == failed ]] || exit 1
  done
  for unit in gate serving slot; do systemctl --user is-active --quiet "mia4-$unit";done
  rc=0
  pgrep -f '[e]vals/(profile|run_eval|campaign|benchmark_all)\.py' >/dev/null || rc=$?
  if (( rc != 1 )); then echo "Evaluation active or process check unavailable" >&2; exit 1; fi
  status "" idle
  connections=$(ss -Htn state established '( sport = :18080 )')
  [[ -z $connections ]] || { echo "Open inference connections" >&2; exit 1; }
}
down() {
  systemctl --user stop mia4-gate mia4-slot
  "$helper" stop
  systemctl --user stop mia4-serving
}
up() {
  systemd-run --user --unit=mia4-serving --property=Type=oneshot --property=RemainAfterExit=yes \
    --property=TimeoutStartSec=600 --setenv=MIA4_DIR="$MIA4_DIR" --setenv=MIA4_SLOTS="$1" "$helper" start
  for _ in {1..120};do
    if curl -fsS -m3 http://127.0.0.1:18080/health >/dev/null 2>&1;then break;fi
    sleep 2
  done
  curl -fsS -m5 http://127.0.0.1:18080/health >/dev/null || return 1
  # Inspect the rank executable only, excluding launcher arguments.
  # shellcheck disable=SC2009
  ps -C dsgb10_rank -o args= | grep -E -- "--slots $1 --big-slots $1( |$)" >/dev/null || return 1
  for role in gate slot;do systemd-run --user --unit="mia4-$role" --setenv=MIA4_SLOTS="$1" "$helper" "$role";done
  for _ in {1..15};do
    sleep 2
    if systemctl --user is-active --quiet mia4-gate && status "$1" 2>/dev/null;then return 0;fi
  done
  return 1
}
recover() {
  trap - EXIT TERM INT
  set +e
  echo "Switch failed. Attempting Interactive recovery." >&2
  down
  systemctl --user reset-failed mia4-serving mia4-gate mia4-slot
  sleep 4
  set -e
  up 4
}
quiet
if status "$n" idle >/dev/null;then exit 0;fi
sleep 3
quiet
trap recover EXIT
trap 'exit 1' TERM INT
down
sleep 4
up "$n"
trap - EXIT
