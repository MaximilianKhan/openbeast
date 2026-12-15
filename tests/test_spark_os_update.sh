#!/bin/bash
# spark-os-update.sh: DGX OS package updates on a Spark, by tier. Hermetic:
# apt-get, apt-mark, apt-cache, dpkg, dpkg-query, nvidia-smi, docker,
# tailscale, systemctl, visudo, flock and fwupdmgr are recording fakes on
# PATH, and every file lives under a scratch SPARK_OSU_ROOT. The fake apt-get
# answers a simulation from a fixture shaped like the pair's real output
# (2026-12-02) and, on a real run, moves versions in a fake package database.
set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OSU="$REPO_DIR/scripts/backends/spark-os-update.sh"
PASS=0 FAIL=0
pass() { echo "  PASS: $*"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $*"; FAIL=$((FAIL + 1)); }
echo "=== spark-os-update tests ==="

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin"
export OSU_T="$T"

cat > "$T/bin/apt-get" <<'S'
#!/bin/bash
echo "apt-get $* | suspend=${NEEDRESTART_SUSPEND:-} frontend=${DEBIAN_FRONTEND:-}" >> "$OSU_T/calls"
sim=0; [[ "$1" == "-s" ]] && { sim=1; shift; }
args=" $* "
if [[ "$args" == *" update "* ]]; then exit 0; fi
if [[ "$args" == *" dist-upgrade "* ]]; then
  (( sim )) && { cat "$OSU_T/sim"; exit 0; }
  pkgs="$(awk '$1 == "Inst" { print $2 }' "$OSU_T/sim")"
else
  pkgs="${args##* --only-upgrade }"
  if (( sim )); then
    for p in $pkgs; do grep "^Inst $p " "$OSU_T/sim"; done
    [[ -n "${OSU_DRAG:-}" ]] && grep "^Inst $OSU_DRAG " "$OSU_T/sim"
    exit 0
  fi
  # like the real one: a package named to `install` stops being "automatic"
  for p in $pkgs; do grep -vx "$p" "$OSU_T/auto" > "$OSU_T/auto.new"; mv "$OSU_T/auto.new" "$OSU_T/auto"; done
fi
[[ -n "${OSU_BREAK_HOLD:-}" ]] && pkgs="$pkgs libnccl2"
for p in $pkgs; do
  new="$(awk -v p="$p" '$1 == "Inst" && $2 == p { v = ($3 ~ /^\[/) ? $4 : $3; sub(/^\(/, "", v); print v }' "$OSU_T/sim")"
  [[ "$p" == libnccl2 ]] && new=2.32.7-1+cuda13.5
  grep -v "^$p	" "$OSU_T/db" > "$OSU_T/db.new"; printf '%s\t%s\n' "$p" "$new" >> "$OSU_T/db.new"; mv "$OSU_T/db.new" "$OSU_T/db"
done
echo "fake apt ran"
exit "${OSU_APT_RC:-0}"
S
cat > "$T/bin/apt-mark" <<'S'
#!/bin/bash
case "$1" in showhold) cat "$OSU_T/holds" ;; showauto) cat "$OSU_T/auto" 2>/dev/null ;; *) echo "apt-mark $*" >> "$OSU_T/calls" ;; esac
S
cat > "$T/bin/apt-cache" <<'S'
#!/bin/bash
cat "$OSU_T/madison"
S
cat > "$T/bin/dpkg" <<'S'
#!/bin/bash
[[ "$1" == "--audit" ]] && cat "$OSU_T/audit" 2>/dev/null; exit 0
S
cat > "$T/bin/dpkg-query" <<'S'
#!/bin/bash
cat "$OSU_T/db"
S
cat > "$T/bin/nvidia-smi" <<'S'
#!/bin/bash
[[ -n "${OSU_SMI_FAIL:-}" ]] && { echo "Failed to initialize NVML: Driver/library version mismatch"; exit 18; }
case "$*" in
  *compute-apps*) cat "$OSU_T/gpu" 2>/dev/null ;;
  *driver_version*) echo "${OSU_USERVER:-580.178.04}" ;;
esac
S
cat > "$T/bin/docker" <<'S'
#!/bin/bash
case "$1" in ps) echo dsv41-1017-exl3-tf ;; info) echo '{"nvidia":{"path":"nvidia-container-runtime"},"runc":{}}' ;; esac
S
cat > "$T/bin/tailscale" <<'S'
#!/bin/bash
echo '{ "BackendState": "Running" }'
S
cat > "$T/bin/systemctl" <<'S'
#!/bin/bash
echo "systemctl $*" >> "$OSU_T/calls"
[[ "$1" == "is-active" ]] && exit 3; exit 0
S
cat > "$T/bin/visudo" <<'S'
#!/bin/bash
exit "${OSU_VISUDO_RC:-0}"
S
cat > "$T/bin/flock" <<'S'
#!/bin/bash
[[ "$1" == "-n" ]] && exit "${OSU_LOCKED:-0}"; exit 0
S
cat > "$T/bin/fwupdmgr" <<'S'
#!/bin/bash
echo "No updates available"; exit 2
S
chmod +x "$T/bin/"*

reset() {
  rm -rf "$T/root"; mkdir -p "$T/root/proc/driver/nvidia" "$T/root/proc/sys/kernel" "$T/root/var/run"
  echo "NVRM version: NVIDIA UNIX Open Kernel Module for aarch64  580.178.04  Release Build" > "$T/root/proc/driver/nvidia/version"
  echo 4096 > "$T/root/proc/sys/kernel/tainted"
  echo "btime 1000" > "$T/root/proc/stat"
  : > "$T/calls"; : > "$T/audit"; echo libnccl2 > "$T/holds"; printf 'bsdutils\nlibssl3t64\n' > "$T/auto"
  echo "2840267, 106730 MiB, tf-dsv41-lanes" > "$T/gpu"
  cat > "$T/sim" <<'E'
Reading package lists...
The following packages have been kept back:
  libnccl2
Inst bsdutils [1:2.39.3-9ubuntu6.6] (1:2.39.3-9ubuntu6.7 Ubuntu:24.04/noble-updates, Ubuntu:24.04/noble-security [arm64])
Inst libssl3t64 [3.0.13-0ubuntu3.16] (3.0.13-0ubuntu3.18 Ubuntu:24.04/noble-security [arm64])
Inst linux-libc-dev [6.8.0-149.149] (6.8.0-151.151 Ubuntu:24.04/noble-updates [arm64])
Inst nvidia-driver-580-open [580.178.04-0ubuntu0.24.04.1] (580.196.07-0ubuntu0.24.04.1 Ubuntu:24.04/noble-updates [arm64]) []
Inst nvidia-firmware-580-580.196.07 (580.196.07-0ubuntu0.24.04.1 Ubuntu:24.04/noble-updates [arm64]) []
Inst linux-modules-nvidia-580-open-7.0.0-1025-nvidia [7.0.0-1025.26~24.04.1] (7.0.0-1025.26~24.04.1+1 Ubuntu:24.04/noble-updates [arm64])
Inst nvidia-container-toolkit [1.20.1-1] (1.20.2-1 NVIDIA:nvidia.github.io [arm64])
Inst tailscale [1.104.7] (1.106.3 Tailscale:pkgs.tailscale.com [arm64])
Inst systemd [255.4-1ubuntu8.18] (255.4-1ubuntu8.19 Ubuntu:24.04/noble-updates [arm64])
Inst python3.12 [3.12.3-1ubuntu0.12] (3.12.3-1ubuntu0.13 Ubuntu:24.04/noble-updates [arm64])
Inst libnm0 [1.46.0-1ubuntu2.6] (1.46.0-1ubuntu2.7 Ubuntu:24.04/noble-updates [arm64])
Conf bsdutils (1:2.39.3-9ubuntu6.7 Ubuntu:24.04/noble-updates [arm64])
E
  printf '%s\t%s\n' bsdutils 1:2.39.3-9ubuntu6.6 libnccl2 2.28.9-1+cuda13.0 libssl3t64 3.0.13-0ubuntu3.16 \
    linux-libc-dev 6.8.0-149.149 linux-modules-nvidia-580-open-7.0.0-1025-nvidia 7.0.0-1025.26~24.04.1 \
    nvidia-container-toolkit 1.20.1-1 nvidia-driver-580-open 580.178.04-0ubuntu0.24.04.1 \
    systemd 255.4-1ubuntu8.18 tailscale 1.104.7 | sort > "$T/db"
  cat > "$T/madison" <<'E'
nvidia-driver-580-open | 580.196.07-0ubuntu0.24.04.1 | http://ports.ubuntu.com/ubuntu-ports noble-updates/restricted arm64 Packages
nvidia-driver-580-open | 580.178.04-0ubuntu0.24.04.1 | http://ports.ubuntu.com/ubuntu-ports noble-security/restricted arm64 Packages
 tailscale | 1.106.3 | https://pkgs.tailscale.com/stable/ubuntu noble/main arm64 Packages
   systemd | 255.4-1ubuntu8.18 | http://ports.ubuntu.com/ubuntu-ports noble-updates/main arm64 Packages
E
  unset OSU_DRAG OSU_BREAK_HOLD OSU_APT_RC OSU_SMI_FAIL OSU_USERVER OSU_LOCKED OSU_VISUDO_RC
}
run() { OUT="$(PATH="$T/bin:$PATH" SPARK_OSU_TEST=1 SPARK_OSU_ROOT="$T/root" bash "$OSU" "$@" 2>&1)"; RC=$?; }
real_apt() { grep -c '^apt-get -y ' "$T/calls" || true; }
ver() { awk -F'\t' -v p="$1" '$1 == p { print $2 }' "$T/db"; }
S="$T/root/var/lib/openbeast-os-update"

# --- plan --------------------------------------------------------------------
reset; run plan
[[ $RC -eq 0 ]] && grep -q '11 packages would change' <<< "$OUT" && pass "plan counts the packages apt would change" || fail "plan count (rc=$RC): $OUT"
grep -Eq 'quiet +3 ' <<< "$OUT" && grep -Eq 'driver +3 ' <<< "$OUT" && grep -Eq 'container +1 ' <<< "$OUT" && grep -Eq 'system +4 ' <<< "$OUT" \
  && pass "plan sorts them: 3 quiet, 3 driver, 1 container, 4 system (tailscale, systemd, the system Python, NetworkManager's library)" || fail "plan classes: $OUT"
grep -q 'new packages: nvidia-firmware-580-580.196.07' <<< "$OUT" && pass "plan names a package that would be newly installed" || fail "plan new: $OUT"
grep -q 'held, never touched: libnccl2' <<< "$OUT" && pass "plan shows the hold" || fail "plan hold: $OUT"
grep -q 'the GPU is in use' <<< "$OUT" && grep -q 'tf-dsv41-lanes' <<< "$OUT" && pass "plan says the GPU is in use and by what" || fail "plan gpu: $OUT"
grep -q 'VERDICT: 11 updates. 3 can go in the quiet tier; the rest need a window with inference down and a reboot' <<< "$OUT" \
  && pass "plan's verdict: quiet now, the rest in a window, with a reboot" || fail "plan verdict: $OUT"
grep -q 'firmware: fwupd offers nothing' <<< "$OUT" && pass "plan reads fwupd's answer although fwupdmgr exits 2" || fail "plan fwupd: $OUT"
grep -q 'quiet tier check: apt would touch nothing outside it' <<< "$OUT" && pass "plan proves the quiet tier ahead of time" || fail "plan quiet check: $OUT"
OSU_DRAG=systemd run plan
grep -q 'quiet tier check: apt would also touch: systemd' <<< "$OUT" && pass "plan says so when the quiet tier would drag something in" || fail "plan drag: $OUT"
run plan
[[ "$(real_apt)" -eq 0 ]] && [[ ! -d "$S" ]] && pass "plan runs no real apt and writes nothing" || fail "plan touched something: $(cat "$T/calls")"
echo "Remv libfoo1 [1.0]" >> "$T/sim"; run plan
grep -q 'apt wants to REMOVE: libfoo1' <<< "$OUT" && pass "plan flags a removal" || fail "plan removal: $OUT"
reset; grep -v '^Inst' "$T/sim" > "$T/sim.n"; mv "$T/sim.n" "$T/sim"; run plan
grep -q 'VERDICT: up to date' <<< "$OUT" && pass "plan: up to date" || fail "plan up to date: $OUT"
reset; grep -v -E '^Inst (nvidia|linux-modules|tailscale|systemd|python3|libnm0)' "$T/sim" > "$T/sim.n"; mv "$T/sim.n" "$T/sim"; run plan
grep -q 'all in the quiet tier; no reboot needed' <<< "$OUT" && pass "plan: only quiet packages need no window" || fail "plan quiet only: $OUT"

# --- apply --tier quiet --------------------------------------------------------
reset; run apply
[[ $RC -ne 0 ]] && grep -q 'needs --tier' <<< "$OUT" && pass "apply without a tier refuses" || fail "apply no tier (rc=$RC): $OUT"
run apply --tier everything
[[ $RC -ne 0 ]] && pass "apply with an unknown tier refuses" || fail "apply bad tier (rc=$RC): $OUT"
reset; run apply --tier quiet --foreground
[[ $RC -eq 0 ]] && pass "quiet tier applies while the GPU is in use" || fail "quiet apply (rc=$RC): $OUT"
L="$(grep '^apt-get -y ' "$T/calls")"
grep -q -- 'install --only-upgrade bsdutils libssl3t64 linux-libc-dev |' <<< "$L" && pass "quiet tier asks apt for exactly the quiet packages" || fail "quiet args: $L"
grep -q -- '--no-remove' <<< "$L" && grep -q -- '--force-confold' <<< "$L" && grep -q 'suspend=1 frontend=noninteractive' <<< "$L" \
  && pass "apt runs with --no-remove, kept config files, needrestart suspended, no prompts" || fail "apt flags: $L"
[[ "$(ver libssl3t64)" == 3.0.13-0ubuntu3.18 && "$(ver nvidia-driver-580-open)" == 580.178.04-0ubuntu0.24.04.1 && "$(ver tailscale)" == 1.104.7 ]] \
  && pass "quiet tier moved the library and left the driver and tailscale" || fail "quiet versions: $(cat "$T/db")"
[[ "$(wc -l < "$S/last/changes.tsv" | tr -d ' ')" -eq 3 ]] && grep -q '^reboot_needed=0' "$S/last/result" && grep -q '^rc=0' "$S/last/result" && grep -q '^holds_ok=1' "$S/last/result" \
  && pass "the run records 3 changes, no reboot needed, holds intact" || fail "quiet record: $(cat "$S/last/result" "$S/last/changes.tsv")"
grep -q 'apt-mark auto bsdutils libssl3t64' "$T/calls" && pass "packages that were automatic are marked automatic again" || fail "auto marks: $(cat "$T/calls")"
reset; export OSU_DRAG=tailscale; run apply --tier quiet --foreground
[[ $RC -ne 0 ]] && grep -q 'would also touch: tailscale' <<< "$OUT" && [[ "$(real_apt)" -eq 0 ]] \
  && pass "quiet tier refuses when apt would drag in a package outside it" || fail "quiet drag (rc=$RC): $OUT"
reset; export OSU_DRAG=nvidia-firmware-580-580.196.07; run apply --tier quiet --foreground
[[ $RC -ne 0 ]] && [[ "$(real_apt)" -eq 0 ]] && pass "quiet tier refuses a newly installed package" || fail "quiet new pkg (rc=$RC): $OUT"

# --- apply --tier full -----------------------------------------------------------
reset; run apply --tier full --foreground
[[ $RC -ne 0 ]] && grep -q 'the GPU is in use' <<< "$OUT" && [[ "$(real_apt)" -eq 0 ]] && pass "full tier refuses while the GPU is in use" || fail "full busy (rc=$RC): $OUT"
reset; : > "$T/gpu"; run apply --tier full --foreground
[[ $RC -eq 0 ]] && grep -q -- ' dist-upgrade |' <<< "$(grep '^apt-get -y ' "$T/calls")" && pass "full tier runs dist-upgrade on an idle GPU" || fail "full apply (rc=$RC): $OUT"
grep -q '^reboot_needed=1' "$S/last/result" && pass "a driver change marks the run as needing a reboot" || fail "full reboot flag: $(cat "$S/last/result")"
grep -q "^nvidia-firmware-580-580.196.07	-	580.196.07" "$S/last/changes.tsv" && pass "a newly installed package is recorded with no old version" || fail "full new pkg: $(cat "$S/last/changes.tsv")"
[[ "$(ver libnccl2)" == 2.28.9-1+cuda13.0 ]] && pass "the held package did not move" || fail "hold moved: $(ver libnccl2)"
reset; : > "$T/gpu"; echo "Remv libfoo1 [1.0]" >> "$T/sim"; run apply --tier full --foreground
[[ $RC -ne 0 ]] && grep -q 'wants to remove' <<< "$OUT" && [[ "$(real_apt)" -eq 0 ]] && pass "apply refuses when apt wants to remove a package" || fail "full removal (rc=$RC): $OUT"
reset; : > "$T/gpu"; echo "half-installed thing" > "$T/audit"; run apply --tier full --foreground
[[ $RC -ne 0 ]] && grep -q 'dpkg --audit' <<< "$OUT" && [[ "$(real_apt)" -eq 0 ]] && pass "apply refuses on a half-installed package state" || fail "audit (rc=$RC): $OUT"
reset; export OSU_LOCKED=1; run apply --tier quiet --foreground
[[ $RC -ne 0 ]] && grep -q 'holds the lock' <<< "$OUT" && [[ "$(real_apt)" -eq 0 ]] && pass "a second run refuses while one holds the lock" || fail "lock (rc=$RC): $OUT"
reset; : > "$T/gpu"; export OSU_BREAK_HOLD=1; run apply --tier full --foreground
[[ $RC -ne 0 ]] && grep -q '^holds_ok=0' "$S/last/result" && grep -q 'held package moved' <<< "$OUT" && pass "a held package that moved fails the run and is reported" || fail "hold break (rc=$RC): $OUT"
reset; : > "$T/gpu"; export OSU_APT_RC=100; run apply --tier full --foreground
[[ $RC -eq 100 ]] && grep -q '^rc=100' "$S/last/result" && grep -q 'apt failed' <<< "$OUT" && pass "apt's failure is the run's exit code and is recorded" || fail "apt rc (rc=$RC): $OUT"

# --- status, rollback-plan ---------------------------------------------------------
reset; run status
grep -q 'no run recorded' <<< "$OUT" && pass "status with no run says so" || fail "status empty: $OUT"
: > "$T/gpu"; run apply --tier full --foreground; run status
grep -q 'tier=full' <<< "$OUT" && grep -q 'rc=0' <<< "$OUT" && grep -q 'fake apt ran' <<< "$OUT" && pass "status shows the last run, its result and the end of its log" || fail "status: $OUT"
run rollback-plan
grep -q 'apt-get install --allow-downgrades.* nvidia-driver-580-open=580.178.04-0ubuntu0.24.04.1' <<< "$OUT" && grep -q 'systemd=255.4-1ubuntu8.18' <<< "$OUT" \
  && pass "rollback-plan prints the downgrade for versions a repository still offers" || fail "rollback cmd: $OUT"
grep -q 'no repository offers these old versions any more:.* tailscale=1.104.7' <<< "$OUT" && pass "rollback-plan names the old versions that are gone" || fail "rollback gone: $OUT"
grep -q 'new in that run.* nvidia-firmware-580-580.196.07' <<< "$OUT" && pass "rollback-plan lists what the run newly installed" || fail "rollback new: $OUT"
[[ "$(real_apt)" -eq 1 ]] && pass "rollback-plan only prints" || fail "rollback ran apt: $(cat "$T/calls")"

# --- verify ----------------------------------------------------------------------
# still on the full run above: the driver changed, no reboot since (btime 1000)
run verify
[[ $RC -ne 0 ]] && grep -q 'needs a reboot and there has been none' <<< "$OUT" && pass "verify fails while the reboot after a driver update is pending" || fail "verify pending (rc=$RC): $OUT"
echo "btime 99999999999" > "$T/root/proc/stat"
echo "NVRM version: NVIDIA UNIX Open Kernel Module for aarch64  580.196.07  Release Build" > "$T/root/proc/driver/nvidia/version"
export OSU_USERVER=580.196.07; run verify
[[ $RC -eq 0 ]] && grep -q 'userspace and kernel module both 580.196.07' <<< "$OUT" && grep -q 'libnccl2 still held' <<< "$OUT" && grep -q 'VERIFY: passed' <<< "$OUT" && grep -q 'docker: up, and it can hand out the GPU' <<< "$OUT" \
  && pass "verify passes after the reboot: versions match, the hold is intact" || fail "verify ok (rc=$RC): $OUT"
export OSU_USERVER=580.178.04; run verify
[[ $RC -ne 0 ]] && grep -q 'userspace 580.178.04, kernel module 580.196.07' <<< "$OUT" && pass "verify fails on a userspace / module mismatch" || fail "verify mismatch (rc=$RC): $OUT"
export OSU_SMI_FAIL=1; run verify
[[ $RC -ne 0 ]] && grep -q 'nvidia-smi fails' <<< "$OUT" && pass "verify fails when nvidia-smi cannot start" || fail "verify smi (rc=$RC): $OUT"
unset OSU_SMI_FAIL; export OSU_USERVER=580.196.07; : > "$T/holds"; run verify
[[ $RC -ne 0 ]] && grep -q 'holds lost or moved: libnccl2' <<< "$OUT" && pass "verify fails when a hold was lost" || fail "verify hold (rc=$RC): $OUT"
echo libnccl2 > "$T/holds"; echo 4224 > "$T/root/proc/sys/kernel/tainted"; : > "$T/root/var/run/reboot-required"; run verify
[[ $RC -eq 0 ]] && grep -q 'taint bit 128' <<< "$OUT" && grep -q 'asks for a reboot' <<< "$OUT" && grep -q '2 warnings' <<< "$OUT" && pass "verify warns on a kernel oops and a requested reboot" || fail "verify warn (rc=$RC): $OUT"

# --- reboot ------------------------------------------------------------------------
reset; run reboot
[[ $RC -ne 0 ]] && grep -q 'the GPU is in use' <<< "$OUT" && ! grep -q 'systemctl reboot' "$T/calls" && pass "reboot refuses while the GPU is in use" || fail "reboot busy (rc=$RC): $OUT"
reset; : > "$T/gpu"; export OSU_LOCKED=1; run reboot
[[ $RC -ne 0 ]] && ! grep -q 'systemctl reboot' "$T/calls" && pass "reboot refuses while an update runs" || fail "reboot locked (rc=$RC): $OUT"
reset; : > "$T/gpu"; run reboot
[[ $RC -eq 0 ]] && grep -q 'systemctl reboot' "$T/calls" && pass "reboot goes ahead on an idle GPU" || fail "reboot (rc=$RC): $OUT"
# after a driver upgrade nvidia-smi fails until the reboot: that must not block the reboot
reset; export OSU_SMI_FAIL=1; run reboot
[[ $RC -eq 0 ]] && grep -q 'systemctl reboot' "$T/calls" && pass "reboot goes ahead when nvidia-smi fails on a driver mismatch and nothing holds the GPU" || fail "reboot mismatch (rc=$RC): $OUT"
reset; export OSU_SMI_FAIL=1; mkdir -p "$T/root/proc/4242/fd"; ln -s /dev/nvidia-uvm "$T/root/proc/4242/fd/7"; echo tensorfold > "$T/root/proc/4242/comm"; run reboot
[[ $RC -ne 0 ]] && grep -q '4242, ?, tensorfold' <<< "$OUT" && ! grep -q 'systemctl reboot' "$T/calls" && pass "reboot still refuses on a mismatch when a process holds /dev/nvidia-uvm" || fail "reboot mismatch busy (rc=$RC): $OUT"
rm -rf "$T/root/proc/4242"

# --- beast-den M4: the den drain before a full tier and a reboot ---------------------
cat > "$T/den-spark.sh" <<'S'
#!/bin/bash
echo "den $*" >> "$OSU_T/calls"
exit 9
S
reset; : > "$T/gpu"; SPARK_OSU_DEN_SPARK="$T/den-spark.sh" run apply --tier full --foreground
[[ $RC -eq 0 ]] && grep -q '^den drain --hook --include-pinned --reason spark-os-update apply --tier full$' "$T/calls" \
  && [[ "$(grep -n '^den drain' "$T/calls" | cut -d: -f1)" -lt "$(grep -n '^apt-get -y ' "$T/calls" | head -1 | cut -d: -f1)" ]] \
  && pass "full tier: the den drain runs (pinned included) before apt, and its failure is ignored" || fail "full + den drain (rc=$RC): $(cat "$T/calls")"
reset; SPARK_OSU_DEN_SPARK="$T/den-spark.sh" run apply --tier full --foreground
[[ $RC -ne 0 ]] && ! grep -q '^den drain' "$T/calls" && pass "a refused full tier (GPU busy) drains nothing" || fail "busy + den drain: $(cat "$T/calls")"
reset; SPARK_OSU_DEN_SPARK="$T/den-spark.sh" run apply --tier quiet --foreground
! grep -q '^den drain' "$T/calls" && pass "the quiet tier never drains the den" || fail "quiet + den drain: $(cat "$T/calls")"
reset; : > "$T/gpu"; SPARK_OSU_DEN_SPARK="$T/den-spark.sh" run reboot
[[ $RC -eq 0 ]] && grep -q '^den drain --hook --include-pinned --reason spark-os-update reboot$' "$T/calls" && grep -q 'systemctl reboot' "$T/calls" \
  && pass "reboot: the den drain runs first, then the reboot" || fail "reboot + den drain (rc=$RC): $(cat "$T/calls")"
reset; : > "$T/gpu"; SPARK_OSU_DEN_SPARK="$T/no-such.sh" run reboot
[[ $RC -eq 0 ]] && ! grep -q '^den ' "$T/calls" && pass "no den script: reboot is exactly as before" || fail "reboot no den: $(cat "$T/calls")"

# --- install-remote ------------------------------------------------------------------
reset; SUDO_USER="" run install-remote
[[ $RC -ne 0 ]] && [[ ! -e "$T/root/etc/sudoers.d/openbeast-os-update" ]] && pass "install-remote refuses without the calling user" || fail "install no user (rc=$RC): $OUT"
export SUDO_USER='max ALL=(ALL) ALL'; run install-remote
[[ $RC -ne 0 ]] && [[ ! -e "$T/root/etc/sudoers.d/openbeast-os-update" ]] && pass "install-remote refuses a user name that is not a plain name" || fail "install bad user (rc=$RC): $OUT"
export SUDO_USER=max OSU_VISUDO_RC=1; run install-remote
[[ $RC -ne 0 ]] && [[ ! -e "$T/root/etc/sudoers.d/openbeast-os-update" ]] && pass "install-remote writes no rule that visudo rejects" || fail "install visudo (rc=$RC): $OUT"
unset OSU_VISUDO_RC; run install-remote
F="$T/root/etc/sudoers.d/openbeast-os-update"; B=/usr/local/sbin/openbeast-spark-os-update
[[ $RC -eq 0 ]] && cmp -s "$OSU" "$T/root$B" && pass "install-remote puts a copy of the script in /usr/local/sbin" || fail "install copy (rc=$RC): $OUT"
[[ "$(grep -c NOPASSWD "$F")" -eq 4 ]] && grep -qx "max ALL=(root) NOPASSWD: $B apply --tier quiet" "$F" && grep -qx "max ALL=(root) NOPASSWD: $B apply --tier full" "$F" \
  && grep -qx "max ALL=(root) NOPASSWD: $B refresh" "$F" && grep -qx "max ALL=(root) NOPASSWD: $B reboot" "$F" \
  && pass "the rule allows exactly refresh, the two applies and reboot" || fail "sudoers: $(cat "$F")"
! grep -v '^#' "$F" | grep -q '[*]' && ! grep -q 'install-remote\|--foreground\|ALL$' <(grep -v '^#' "$F") && pass "the rule has no wildcard and no way to reinstall itself" || fail "sudoers loose: $(cat "$F")"
run uninstall-remote
[[ $RC -eq 0 ]] && [[ ! -e "$F" && ! -e "$T/root$B" ]] && pass "uninstall-remote removes both" || fail "uninstall (rc=$RC): $OUT"
unset SUDO_USER

# --- misc --------------------------------------------------------------------------
run frobnicate
[[ $RC -eq 2 ]] && pass "an unknown command exits 2 with the usage" || fail "unknown (rc=$RC): $OUT"
run --help
[[ $RC -eq 0 ]] && grep -q 'apply --tier quiet' <<< "$OUT" && pass "--help prints the commands" || fail "help: $OUT"
grep -q 'EUID -ne 0' "$OSU" && pass "the test seam is refused to root (the sudo copy cannot be redirected)" || fail "seam guard missing"

echo ""
echo "spark-os-update: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
