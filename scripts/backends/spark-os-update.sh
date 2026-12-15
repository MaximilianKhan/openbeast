#!/bin/bash
# spark-os-update: DGX OS package updates on one DGX Spark, safely and from afar.
# One Spark per run; on the pair, the worker first, then the head.
# docs/SPARK_HYDRA.md "G10. OS updates: spark-os-update"
#
#        spark-os-update.sh plan                  # what would change, by class; reads only (the default)
#        spark-os-update.sh verify                # after an update or a reboot: driver, docker, tailscale, holds
#        spark-os-update.sh status                # is a run going, how the last one ended, the end of its log
#        spark-os-update.sh rollback-plan         # the downgrade command for the last run; prints only
#   sudo spark-os-update.sh refresh               # apt-get update, nothing else
#   sudo spark-os-update.sh apply --tier quiet    # the packages that are safe beside a running model
#   sudo spark-os-update.sh apply --tier full     # everything; refuses while anything computes on the GPU
#   sudo spark-os-update.sh reboot                # refuses while anything computes on the GPU
#   sudo spark-os-update.sh install-remote        # once: a root-owned copy + a sudoers rule for exactly
#   sudo spark-os-update.sh uninstall-remote      #   refresh / apply / reboot, so ssh needs no password
#
# WHY. `sudo apt upgrade` over ssh has four ways to go wrong on a Spark:
#   1. It replaces the NVIDIA userspace libraries under a loaded kernel module.
#      Until the reboot every NEW GPU process fails ("Driver/library version
#      mismatch"), so a rank that restarts cannot come back.
#   2. It upgrades tailscale, which restarts tailscaled and cuts the ssh
#      session that is running apt, leaving dpkg half configured.
#   3. needrestart restarts services after the upgrade, docker among them,
#      which stops every container.
#   4. Nobody wrote down what changed, so there is nothing to roll back to.
#
# WHAT. Every package apt would touch is put in a class:
#   driver     NVIDIA userspace, kernel modules, firmware blobs, NCCL, CUDA
#   kernel     kernel images, modules, headers, linux-firmware
#   container  docker, containerd, the NVIDIA container toolkit
#   boot       grub, shim, initramfs tooling, fwupd
#   platform   NVIDIA's DGX / Spark packages (dgx-*, nvidia-spark-*, nv-*)
#   system     tailscale, ssh, NetworkManager, systemd, udev, dbus, the RDMA stack, libc,
#              the system Python (the command center and a native engine run on it)
#   quiet      everything else: libraries and tools nothing here is built on
# `apply --tier quiet` upgrades only the last class, after a simulation proves
# apt will touch nothing outside it. `apply --tier full` is the maintenance
# window: it refuses while any process computes on the GPU. Both run detached
# from the ssh session (a systemd unit), never remove a package, keep every
# changed config file as it is, keep needrestart from restarting anything,
# leave held packages held, and record the package list before and after.
# Neither reboots: `reboot` is its own command, with the same GPU check.
#
# NOT DONE HERE. Firmware (UEFI, EC, ConnectX-7): `plan` reports what fwupd
# offers, a person applies it at the box. A release upgrade (do-release-upgrade).
# Offline: `plan`, `verify`, `status` and `rollback-plan` need no network;
# `refresh` and `apply` need the apt repositories (or the .debs in apt's cache).
set -euo pipefail
export LC_ALL=C

# Test seam: SPARK_OSU_TEST=1 with SPARK_OSU_ROOT prefixes every path, lifts
# the root check and takes the commands from PATH (fakes). Root never honours
# it, so the copy that sudo runs cannot be pointed anywhere by its caller.
TEST=0 R=""
if [[ "${SPARK_OSU_TEST:-0}" == 1 && $EUID -ne 0 ]]; then
  TEST=1; R="${SPARK_OSU_ROOT:?SPARK_OSU_TEST=1 needs SPARK_OSU_ROOT}"
else
  PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin; export PATH
fi
SELF="$(readlink -f "$0" 2>/dev/null || echo "$0")"
STATE="$R/var/lib/openbeast-os-update"
RUNS="$STATE/runs"
LOCK="$STATE/lock"
INSTALLED="$R/usr/local/sbin/openbeast-spark-os-update"
SUDOERS="$R/etc/sudoers.d/openbeast-os-update"
UNIT="openbeast-os-update"
MIN_FREE_KB=$((5 * 1024 * 1024))      # 5 GiB on / before an apply
STALE_MIN=2880                        # package lists older than two days: say so

usage() { sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; }
die() { echo "spark-os-update: $*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }
need_root() { (( TEST )) || [[ $EUID -eq 0 ]] || die "$1 needs root: sudo $0 $1"; }

# beast-den M4 (docs/BEAST_DEN.md §15): before a full-tier update or a reboot,
# end the calling operator's den terminals (pinned ones too: a reboot ends them
# anyway), so they end as `drained` with one push rather than `lost`. Runs the
# operator's ~/openbeast/scripts/den-spark.sh AS THE OPERATOR (runuser, a clean
# environment), never as root: that checkout is the operator's to write. A
# no-op without SUDO_USER (the detached unit), without the checkout, or with the
# den off there; never fails this command. In the test seam (TEST=1) the
# script is SPARK_OSU_DEN_SPARK, run as the caller.
den_drain() {  # reason
  local user="${SUDO_USER:-}" home d uid
  if (( TEST )); then
    d="${SPARK_OSU_DEN_SPARK:-}"
    [[ -n "$d" && -f "$d" ]] || return 0
    bash "$d" drain --hook --include-pinned --reason "spark-os-update $1" </dev/null || true
    return 0
  fi
  [[ "$user" =~ ^[a-z_][a-z0-9_-]{0,31}$ && "$user" != root ]] || return 0
  home="$(getent passwd "$user" 2>/dev/null | cut -d: -f6)"
  uid="$(id -u "$user" 2>/dev/null || true)"
  [[ -n "$home" && "$uid" =~ ^[0-9]+$ ]] || return 0
  d="$home/openbeast/scripts/den-spark.sh"
  [[ -f "$d" ]] && command -v runuser >/dev/null 2>&1 || return 0
  timeout 120 runuser -u "$user" -- env -i HOME="$home" USER="$user" LOGNAME="$user" \
    PATH=/usr/local/bin:/usr/bin:/bin XDG_RUNTIME_DIR="/run/user/$uid" \
    bash "$d" drain --hook --include-pinned --reason "spark-os-update $1" </dev/null || true
}

classify() {
  case "$1" in
    nvidia-container-*|libnvidia-container*|docker-*|docker.io|containerd*|runc|nv-docker-*) echo container ;;
    dgx-*|nvidia-spark-*|nvidia-dgx-*|nv-*|nvidia-lvfs-config|nvidia-desktop-*|nvidia-enable-*) echo platform ;;
    linux-modules-nvidia-*|nvidia-*|libnvidia-*|xserver-xorg-video-nvidia-*|libxnvctrl*|libnccl*|libcudnn*|libcublas*|libnvinfer*|cuda-*) echo driver ;;
    linux-image-*|linux-modules-*|linux-headers-*|linux-nvidia*|linux-firmware*|linux-generic*|linux-oem*) echo kernel ;;
    grub*|shim*|initramfs-tools*|dracut*|fwupd*|libfwupd*|mokutil|sbsigntool|efibootmgr|secureboot-db|kexec-tools|systemd-boot*) echo boot ;;
    tailscale*|openssh-*|network-manager*|libnm0|libnm-*|libnma*|gir1.2-nm*|netplan*|libnetplan*|python3|python3-minimal|python3.[0-9]*|libpython3*|systemd|systemd-*|libsystemd*|libpam-systemd|libnss-systemd|udev|libudev*|dbus|dbus-*|snapd|cloud-init*|libc6|libc6-*|libc-bin|mlnx-*|rdma-core|libibverbs*|ibverbs-*|librdmacm*|infiniband-*|mstflint*) echo system ;;
    *) echo quiet ;;
  esac
}

# apt's simulation as a table: action, package, old version ("-" when new), new version, class.
sim_table() {  # the apt-get arguments after -s
  local out; out="$(apt-get -s "$@" 2>&1)" || { printf '%s\n' "$out" | tail -5 >&2; return 1; }
  printf '%s\n' "$out" | awk '
    $1 == "Inst" { old = "-"; new = $3
                   if ($3 ~ /^\[/) { old = $3; gsub(/[\[\]]/, "", old); new = $4 }
                   sub(/^\(/, "", new); print "Inst\t" $2 "\t" old "\t" new }
    $1 == "Remv" { print "Remv\t" $2 "\t-\t-" }' \
  | while IFS=$'\t' read -r act pkg old new; do
      printf '%s\t%s\t%s\t%s\t%s\n' "$act" "$pkg" "$old" "$new" "$(classify "$pkg")"
    done
}

# Who computes on the GPU. Right after a driver upgrade nvidia-smi cannot answer
# (new userspace, old module still loaded: "Driver/library version mismatch",
# printed on stdout with a non-zero exit). That is the normal state before the
# reboot, so its failure is not read as "in use": the fallback is the processes
# that hold /dev/nvidia-uvm open, which every CUDA process does.
uvm_holders() {
  local p f
  for p in "$R"/proc/[0-9]*; do
    for f in "$p"/fd/*; do
      if [[ "$(readlink "$f" 2>/dev/null)" == /dev/nvidia-uvm ]]; then
        printf '%s, ?, %s\n' "${p##*/}" "$(cat "$p/comm" 2>/dev/null)"; break
      fi
    done
  done
}
gpu_apps() {
  local out
  if out="$(nvidia-smi --query-compute-apps=pid,used_memory,process_name --format=csv,noheader 2>/dev/null)"; then
    printf '%s' "$out"
  else
    uvm_holders
  fi
}
holds() { apt-mark showhold 2>/dev/null | sort; }
module_version() { grep -oE '[0-9]{3}\.[0-9]+\.[0-9]+' "$R/proc/driver/nvidia/version" 2>/dev/null | head -1; }
free_kb() { df -Pk "${R:-/}" | awk 'NR == 2 { print $4 }'; }
lists_stale() {
  local s="$R/var/lib/apt/periodic/update-success-stamp"
  [[ -e "$s" ]] || s="$R/var/cache/apt/pkgcache.bin"
  [[ -e "$s" ]] || return 0
  [[ -n "$(find "$s" -mmin +"$STALE_MIN" 2>/dev/null)" ]]
}
count() { awk -F'\t' -v a="$1" -v c="$2" '$1 == a && (c == "" || $5 == c)' "$3" | wc -l | tr -d ' '; }
changed() { awk -F'\t' -v p="$1" '$1 == p { f = 1 } END { exit !f }' "$2" 2>/dev/null; }
names() { awk -F'\t' -v c="$1" '$1 == "Inst" && $5 == c { print $2 }' "$2"; }

# Prove the quiet tier: apt, asked for only these packages, must touch only
# quiet packages and install nothing new. Prints the offenders, if any.
quiet_offenders() {  # list file
  local t2; t2="$(mktemp)"
  # shellcheck disable=SC2046
  sim_table --no-remove install --only-upgrade $(cat "$1") > "$t2" || { rm -f "$t2"; return 1; }
  awk -F'\t' '$1 != "Inst" || $5 != "quiet" || $3 == "-" { print $2 }' "$t2" | tr '\n' ' '
  rm -f "$t2"
}

cmd_plan() {
  local t; t="$(mktemp)"; trap 'rm -f "$t"' RETURN
  sim_table dist-upgrade > "$t" || die "apt could not simulate the upgrade (a broken package state? dpkg --audit)"
  local total removed c n
  total="$(count Inst "" "$t")"; removed="$(count Remv "" "$t")"
  say "spark-os-update plan: $(hostname), kernel $(uname -r), driver module $(module_version || true)"
  if lists_stale; then say "  !! the package lists are more than two days old: sudo $0 refresh"; fi
  say ""
  say "  $total packages would change:"
  for c in quiet driver kernel container boot platform system; do
    n="$(count Inst "$c" "$t")"; (( n )) || continue
    printf '    %-10s %3d' "$c" "$n"
    if [[ "$c" == quiet ]]; then printf '   (apply --tier quiet)\n'
    else printf '   %s\n' "$(names "$c" "$t" | head -6 | tr '\n' ' ')$( (( n > 6 )) && echo "… ")"; fi
  done
  n="$(awk -F'\t' '$1 == "Inst" && $3 == "-"' "$t" | wc -l | tr -d ' ')"
  (( n )) && say "  new packages: $(awk -F'\t' '$1 == "Inst" && $3 == "-" { print $2 }' "$t" | tr '\n' ' ')"
  (( removed )) && say "  !! apt wants to REMOVE: $(awk -F'\t' '$1 == "Remv" { print $2 }' "$t" | tr '\n' ' ') (apply will refuse)"
  if (( $(count Inst quiet "$t") )); then
    local ql qbad; ql="$(mktemp)"; names quiet "$t" | sort > "$ql"
    if qbad="$(quiet_offenders "$ql")" && [[ -z "$qbad" ]]; then say "  quiet tier check: apt would touch nothing outside it"
    else say "  !! quiet tier check: apt would also touch: ${qbad:-(simulation failed)} (apply --tier quiet will refuse)"; fi
    rm -f "$ql"
  fi
  local h; h="$(holds | tr '\n' ' ')"
  say "  held, never touched: ${h:-none}"
  say ""
  local apps; apps="$(gpu_apps)"
  if [[ -n "$apps" ]]; then
    say "  the GPU is in use (apply --tier full and reboot would refuse now):"
    printf '%s\n' "$apps" | sed 's/^/    /'
  else
    say "  nothing computes on the GPU"
  fi
  if command -v docker >/dev/null 2>&1; then
    local d; d="$(docker ps --format '{{.Names}}' 2>/dev/null | tr '\n' ' ' || true)"
    [[ -n "$d" ]] && say "  containers running: $d"
  fi
  say "  free on /: $(( $(free_kb) / 1024 / 1024 )) GiB"
  if command -v fwupdmgr >/dev/null 2>&1; then
    local fw; fw="$(fwupdmgr get-updates --no-authenticate 2>&1 || true)"
    if grep -q -i 'no updates available\|no upgrades' <<< "$fw"; then
      say "  firmware: fwupd offers nothing"
    else
      say "  firmware: fwupd may offer updates (fwupdmgr get-updates). Not applied here: at the box, by a person"
    fi
  fi
  say ""
  local window=0 reboot=0
  for c in driver kernel container boot platform system; do (( $(count Inst "$c" "$t") )) && window=1; done
  for c in driver kernel boot; do (( $(count Inst "$c" "$t") )) && reboot=1; done
  if (( total == 0 )); then say "VERDICT: up to date"
  elif (( window == 0 )); then say "VERDICT: $total updates, all in the quiet tier; no reboot needed"
  else
    say "VERDICT: $total updates. $(count Inst quiet "$t") can go in the quiet tier; the rest need a window with inference down$( (( reboot )) && echo " and a reboot")"
  fi
}

snapshot() { dpkg-query -W -f='${Package}\t${Version}\n' 2>/dev/null | sort; }

run_apply() {  # tier, package list file (quiet only)
  local tier="$1" list="${2:-}" stamp run rc=0
  stamp="$(date +%Y%m%d-%H%M%S)"; run="$RUNS/$stamp"; mkdir -p "$run"
  snapshot > "$run/before.tsv"
  holds > "$run/holds.before"
  apt-mark showauto 2>/dev/null | sort > "$run/auto.before" || true
  { echo "tier=$tier"; echo "started=$(date +%s)"; echo "kernel=$(uname -r)"; echo "module=$(module_version || true)"; } > "$run/meta"
  ln -sfn "$run" "$STATE/last"
  local -a apt=(env DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1 NEEDRESTART_MODE=l APT_LISTCHANGES_FRONTEND=none
    apt-get -y --no-remove -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold -o DPkg::Lock::Timeout=120)
  say "spark-os-update: applying tier $tier (log: $run/apt.log)"
  if [[ "$tier" == full ]]; then
    "${apt[@]}" dist-upgrade > "$run/apt.log" 2>&1 || rc=$?
  else
    # shellcheck disable=SC2046
    "${apt[@]}" install --only-upgrade $(cat "$list") > "$run/apt.log" 2>&1 || rc=$?
    # `install` can mark a dependency as chosen by hand; put that back.
    local back; back="$(comm -12 "$run/auto.before" <(sort "$list") | comm -23 - <(apt-mark showauto 2>/dev/null | sort) || true)"
    # shellcheck disable=SC2086
    [[ -n "$back" ]] && apt-mark auto $back >/dev/null 2>&1 || true
  fi
  snapshot > "$run/after.tsv"
  holds > "$run/holds.after"
  # package, old, new: changed and new packages ("-" for a package that was not there).
  join -t $'\t' -a 2 -e - -o 0,1.2,2.2 "$run/before.tsv" "$run/after.tsv" | awk -F'\t' '$2 != $3' > "$run/changes.tsv"
  local reboot=0 pkg
  [[ -e "$R/var/run/reboot-required" ]] && reboot=1
  while IFS=$'\t' read -r pkg _; do
    case "$(classify "$pkg")" in driver|kernel|boot) reboot=1 ;; esac
  done < "$run/changes.tsv"
  local holds_ok=1
  cmp -s "$run/holds.before" "$run/holds.after" || holds_ok=0
  while read -r pkg; do
    [[ -n "$pkg" ]] && changed "$pkg" "$run/changes.tsv" && holds_ok=0
  done < "$run/holds.before"
  { echo "rc=$rc"; echo "finished=$(date +%s)"; echo "changed=$(wc -l < "$run/changes.tsv" | tr -d ' ')"
    echo "reboot_needed=$reboot"; echo "holds_ok=$holds_ok"; } > "$run/result"
  say "spark-os-update: apt exit $rc, $(wc -l < "$run/changes.tsv" | tr -d ' ') packages changed, reboot needed: $( (( reboot )) && echo yes || echo no)"
  (( holds_ok )) || say "  !! a held package moved or a hold was lost: compare $run/holds.before and holds.after"
  (( rc == 0 )) || { say "  !! apt failed: tail $run/apt.log, then dpkg --audit"; return "$rc"; }
  (( holds_ok ))
}

cmd_apply() {
  local tier="" fg=0
  while (( $# )); do
    case "$1" in
      --tier) tier="${2:-}"; shift 2 ;;
      --foreground) fg=1; shift ;;
      *) die "apply: unknown argument $1" ;;
    esac
  done
  [[ "$tier" == quiet || "$tier" == full ]] || die "apply needs --tier quiet or --tier full"
  need_root apply
  mkdir -p "$RUNS"; chmod 755 "$STATE" "$RUNS" 2>/dev/null || true
  exec 9> "$LOCK"; flock -n 9 || die "another spark-os-update run holds the lock ($0 status)"
  [[ -z "$(dpkg --audit 2>/dev/null)" ]] || die "dpkg reports half-installed packages (dpkg --audit); fix that first"
  (( $(free_kb) >= MIN_FREE_KB )) || die "less than 5 GiB free on /"
  local t list; t="$(mktemp)"; list="$(mktemp)"
  sim_table dist-upgrade > "$t" || die "apt could not simulate the upgrade"
  (( $(count Remv "" "$t") == 0 )) || die "apt wants to remove packages: $(awk -F'\t' '$1 == "Remv" { print $2 }' "$t" | tr '\n' ' '). Not doing that unattended"
  if [[ "$tier" == full ]]; then
    (( $(count Inst "" "$t") )) || { say "spark-os-update: up to date"; rm -f "$t" "$list"; return 0; }
    local apps; apps="$(gpu_apps)"
    [[ -z "$apps" ]] || die "the GPU is in use, so the full tier would break it: stop inference first (beast-spark down on the head). $(printf '%s' "$apps" | head -3 | tr '\n' ';')"
  else
    names quiet "$t" | sort > "$list"
    [[ -s "$list" ]] || { say "spark-os-update: nothing in the quiet tier"; rm -f "$t" "$list"; return 0; }
    local bad; bad="$(quiet_offenders "$list")" || die "apt could not simulate the quiet tier"
    [[ -z "$bad" ]] || die "the quiet tier would also touch: $bad. Not safe beside a running model; use the full tier in a window"
  fi
  rm -f "$t"
  [[ "$tier" == full ]] && den_drain "apply --tier full"
  if (( fg == 0 && TEST == 0 )) && command -v systemd-run >/dev/null 2>&1; then
    # Detached: an upgrade of tailscale or ssh must not kill the run with the session.
    flock -u 9
    systemd-run --unit="$UNIT" --collect --quiet "$SELF" apply --tier "$tier" --foreground \
      || die "could not start the $UNIT unit (is a run already going? $0 status)"
    rm -f "$list"
    say "spark-os-update: started as the unit $UNIT; it keeps going if this session drops."
    say "  follow it: $0 status      (or: journalctl -u $UNIT -f)"
    return 0
  fi
  local rc=0; run_apply "$tier" "$list" || rc=$?
  rm -f "$list"
  return "$rc"
}

cmd_refresh() { need_root refresh; apt-get update; }

cmd_reboot() {
  need_root reboot
  mkdir -p "$STATE"
  exec 9> "$LOCK"; flock -n 9 || die "an update is running ($0 status); not rebooting into a half-configured dpkg"
  [[ -z "$(dpkg --audit 2>/dev/null)" ]] || die "dpkg reports half-installed packages (dpkg --audit); not rebooting on that"
  local apps; apps="$(gpu_apps)"
  [[ -z "$apps" ]] || die "the GPU is in use: stop inference first (beast-spark down on the head). $(printf '%s' "$apps" | head -3 | tr '\n' ';')"
  den_drain reboot
  date +%s > "$STATE/reboot.requested"
  say "spark-os-update: rebooting $(hostname) now"
  systemctl reboot
}

cmd_status() {
  if systemctl is-active --quiet "$UNIT" 2>/dev/null; then say "a run is going (unit $UNIT)"; else say "no run is going"; fi
  local last="$STATE/last"
  [[ -d "$last" ]] || { say "no run recorded on this Spark"; return 0; }
  say "last run: $(basename "$(readlink -f "$last" 2>/dev/null || echo "$last")")"
  sed 's/^/  /' "$last/meta" 2>/dev/null || true
  if [[ -f "$last/result" ]]; then sed 's/^/  /' "$last/result"; else say "  (not finished)"; fi
  [[ -f "$last/apt.log" ]] && { say "  log, last lines:"; tail -n 12 "$last/apt.log" | sed 's/^/    /'; }
  return 0
}

cmd_rollback_plan() {
  local last="$STATE/last"
  [[ -s "$last/changes.tsv" ]] || { say "no changes recorded by the last run"; return 0; }
  local have cmd="" gone="" added="" pkg old new
  # shellcheck disable=SC2046
  have="$(apt-cache madison $(awk -F'\t' '$2 != "-" { print $1 }' "$last/changes.tsv") 2>/dev/null | awk -F'|' '{ gsub(/ /, "", $1); gsub(/ /, "", $2); print $1 "=" $2 }' | sort -u)"
  while IFS=$'\t' read -r pkg old new; do
    if [[ "$old" == "-" ]]; then added+=" $pkg"
    elif grep -qxF "$pkg=$old" <<< "$have"; then cmd+=" $pkg=$old"
    else gone+=" $pkg=$old"; fi
  done < "$last/changes.tsv"
  say "To put back what the last run ($(basename "$(readlink -f "$last" 2>/dev/null || echo "$last")")) changed, with inference down:"
  [[ -n "$cmd" ]] && say "  sudo apt-get install --allow-downgrades$cmd"
  [[ -n "$added" ]] && say "  new in that run (remove by hand if needed):$added"
  [[ -n "$gone" ]] && say "  !! no repository offers these old versions any more:$gone"
  say "Then reboot if the driver or kernel is among them. Past that: the golden image (docs/SPARK_BACKUP_RESTORE.md)."
}

cmd_verify() {
  local fails=0 warns=0
  ok() { say "  OK    $*"; }
  bad() { say "  FAIL  $*"; fails=$((fails + 1)); }
  warn() { say "  WARN  $*"; warns=$((warns + 1)); }
  say "spark-os-update verify: $(hostname), kernel $(uname -r)"
  if [[ -z "$(dpkg --audit 2>/dev/null)" ]]; then ok "dpkg: every package fully installed"; else bad "dpkg --audit lists half-installed packages"; fi
  local user mod; mod="$(module_version || true)"
  if user="$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1)" && [[ -n "$user" ]]; then
    if [[ "$user" == "$mod" ]]; then ok "driver: userspace and kernel module both $user"
    else bad "driver: userspace $user, kernel module ${mod:-unknown}"; fi
  else
    bad "nvidia-smi fails (after a driver update this means: reboot). Kernel module: ${mod:-not loaded}"
  fi
  local last="$STATE/last" boot fin
  if [[ -f "$last/result" ]]; then
    fin="$(sed -n 's/^finished=//p' "$last/result")"
    boot="$(awk '/^btime/ { print $2 }' "$R/proc/stat" 2>/dev/null || true)"
    if grep -q '^reboot_needed=1' "$last/result" && [[ -n "$boot" && -n "$fin" ]] && (( boot < fin )); then
      bad "the last run needs a reboot and there has been none since"
    elif grep -q '^rc=0' "$last/result"; then ok "last run: apt finished cleanly"
    else bad "last run: apt failed ($0 status)"; fi
    local pkg lost=""
    while read -r pkg; do
      [[ -z "$pkg" ]] && continue
      holds | grep -qxF "$pkg" || lost+=" $pkg"
      changed "$pkg" "$last/changes.tsv" && lost+=" $pkg(moved)"
    done < "$last/holds.before"
    if [[ -z "$lost" ]]; then ok "holds: $(tr '\n' ' ' < "$last/holds.before")still held, unchanged"; else bad "holds lost or moved:$lost"; fi
  else
    ok "holds: $(holds | tr '\n' ' ')(no run recorded to compare with)"
  fi
  [[ -e "$R/var/run/reboot-required" ]] && warn "the system asks for a reboot (/var/run/reboot-required)"
  if command -v docker >/dev/null 2>&1; then
    # The GPU reaches a container as a CDI device (nvidia.com/gpu=…) or through the nvidia runtime.
    local di; di="$(docker info 2>/dev/null || true)"
    if grep -q nvidia <<< "$di"; then ok "docker: up, and it can hand out the GPU"
    elif [[ -n "$di" ]]; then bad "docker is up but lists no NVIDIA device or runtime (docker info)"
    else bad "docker does not answer"; fi
  fi
  if command -v tailscale >/dev/null 2>&1; then
    if tailscale status --json 2>/dev/null | grep -q '"BackendState": *"Running"'; then ok "tailscale: running"
    else bad "tailscale is not running"; fi
  fi
  local failed; failed="$(systemctl --failed --no-legend --plain 2>/dev/null | awk '{ print $1 }' | tr '\n' ' ' || true)"
  if [[ -z "$failed" ]]; then ok "systemd: no failed units"; else warn "failed units: $failed"; fi
  local taint; taint="$(cat "$R/proc/sys/kernel/tainted" 2>/dev/null || echo 0)"
  (( taint & 128 )) && warn "the kernel has oopsed since boot (taint bit 128): docs/SPARK_HYDRA.md G9"
  say ""
  if (( fails )); then say "VERIFY: $fails failed, $warns warnings"; return 1; fi
  say "VERIFY: passed$( (( warns )) && echo ", $warns warnings")"
}

cmd_install_remote() {
  need_root install-remote
  local user="${SUDO_USER:-}"
  [[ "$user" =~ ^[a-z_][a-z0-9_-]{0,31}$ && "$user" != root ]] || die "run it through sudo as the user who will ssh in (SUDO_USER is '${user}')"
  mkdir -p "$(dirname "$INSTALLED")" "$(dirname "$SUDOERS")"
  if (( TEST )); then install -m 0755 "$SELF" "$INSTALLED"; else install -o root -g root -m 0755 "$SELF" "$INSTALLED"; fi
  local bin="${INSTALLED#"$R"}" tmp; tmp="$(mktemp)"
  cat > "$tmp" <<EOF
# Written by spark-os-update.sh install-remote. Exact commands, no wildcards:
# $user may refresh the package lists, apply either tier and reboot, through
# the root-owned copy only. Each of those refuses when it is not safe.
$user ALL=(root) NOPASSWD: $bin refresh
$user ALL=(root) NOPASSWD: $bin apply --tier quiet
$user ALL=(root) NOPASSWD: $bin apply --tier full
$user ALL=(root) NOPASSWD: $bin reboot
EOF
  visudo -cf "$tmp" >/dev/null || { rm -f "$tmp"; die "visudo rejected the rule; nothing installed in sudoers"; }
  if (( TEST )); then install -m 0440 "$tmp" "$SUDOERS"; else install -o root -g root -m 0440 "$tmp" "$SUDOERS"; fi
  rm -f "$tmp"
  say "installed $bin and ${SUDOERS#"$R"}"
  say "  from now on, over ssh, with no password:  sudo -n $bin apply --tier quiet"
  say "  the copy does not follow the repository: run install-remote again after the script changes"
}

cmd_uninstall_remote() {
  need_root uninstall-remote
  rm -f "$SUDOERS" "$INSTALLED"
  say "removed the sudoers rule and the root-owned copy"
}

case "${1:-plan}" in
  plan) cmd_plan ;;
  verify) cmd_verify ;;
  status) cmd_status ;;
  rollback-plan) cmd_rollback_plan ;;
  refresh) cmd_refresh ;;
  apply) shift; cmd_apply "$@" ;;
  reboot) cmd_reboot ;;
  install-remote) cmd_install_remote ;;
  uninstall-remote) cmd_uninstall_remote ;;
  -h|--help|help) usage ;;
  *) usage >&2; exit 2 ;;
esac
