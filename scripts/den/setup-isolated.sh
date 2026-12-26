#!/bin/bash
# beast-den mode S (isolated): install, check or remove it on THIS host.
# OPTIONAL (owner decision D2: mode O, the operator account, is the choice
# on the Sparks; mode S is here for when the owner wants more than operator
# trust for model-driven terminals). docs/BEAST_DEN_MODE_S.md.
#
#   sudo ./scripts/den/setup-isolated.sh [options]          # DRY RUN: prints every step
#   sudo ./scripts/den/setup-isolated.sh --run [options]    # does it (root, Linux)
#   ./scripts/den/setup-isolated.sh --print sudoers|nft|unit|sshd|den-run|den-tmux|den-server-start
#   ./scripts/den/setup-isolated.sh --stage DIR [options]   # render the install tree, no root
#   sudo ./scripts/den/setup-isolated.sh --uninstall [--purge] [--run]
#
# What --run does, in order (each step idempotent; nothing at boot):
#   1. group beast-den; system accounts beast-den-svc and beast-den-run, each
#      with nologin as its shell, a home under /var/lib/beast-den, locked
#      (passwd -l), in group beast-den; the operator joins beast-den too, so
#      the den (as the operator) can use and read the work directory
#   2. /var/lib/beast-den/work (beast-den-run:beast-den 2770), the only place
#      a mode S terminal may start (DEN_WORK_ROOTS)
#   3. the root-owned, read-only install /opt/beast-den/<version>: den-run,
#      den-tmux, den-server-start, tmux (copied in), tmux.conf, the nftables
#      fence; then /opt/beast-den/current -> <version>
#   4. /etc/sudoers.d/beast-den, 0440, after `visudo -c -f` accepts it:
#      operator -> beast-den-svc: den-tmux; beast-den-svc -> beast-den-run:
#      den-run; operator -> root: `systemctl start beast-den-tmux.service`
#   5. the unit /etc/systemd/system/beast-den-tmux.service (NOT enabled):
#      ExecStartPre loads the nftables fence (meta skuid: beast-den-run may
#      reach only 127.0.0.1:<gate port>), DevicePolicy=closed (no GPU),
#      SocketBindDeny=any, IPAddressAllow=localhost, ProtectHome,
#      ProtectSystem=strict, ProtectProc=invisible, MemoryMax, TasksMax
#   6. /etc/ssh/sshd_config.d/beast-den.conf: DenyUsers for both accounts,
#      after `sshd -t` (reloading sshd is left to you: a live service)
# It then prints the openbeast.conf lines (DEN_MODE=S, DEN_WORK_ROOTS) and
# the manual steps it does not take: a disk quota, a beast-chat restart.
#
# Options:
#   --operator USER   the account beast-chat runs as (default: $SUDO_USER)
#   --version V       install version (default: this checkout's short commit)
#   --tmux PATH       tmux >= 3.2 to copy into the install (default: on PATH);
#                     never one that loads libraries from a home directory
#                     (the unit hides /home)
#   --opencode PATH   also copy this OpenCode binary into the install
#   --gate-port N     the loopback gate port beast-den-run may reach (8090)
#   --ntfy-port N     also allow 127.0.0.1:N (the ntfy extension), default none.
#                     A program in the den can then forge den pushes (see the
#                     warning it prints); only with ntfy access control
#   --mem-max GIB     the unit's MemoryMax (default: DEN_MEM_MAX, else none)
#   --bind-allow SPEC SocketBindAllow= for the unit (default: none, bind denied)
#   --run             do it (needs root and Linux). Without it: a dry run
#   --uninstall       remove the unit, sudoers, fence and sshd drop-in (with
#                     --purge also the accounts, /opt/beast-den and
#                     /var/lib/beast-den). Dry run unless --run
#   --print WHAT      print one rendered file and exit
#   --stage DIR       render the install tree under DIR and exit (tests,
#                     review). Stage-only overrides: --svc-user, --run-user,
#                     --socket, --run-home, --work, --prefix, --trust-uid
#
# Offline: nothing here downloads anything. tmux comes from the host (built
# from the ark, docs/BEAST_DEN.md §22, into a root-owned prefix, or the
# distro's package).
#
# Bash 3.2-compatible for --print/--stage (macOS tests); --run is Linux only.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
TPL="$SCRIPT_DIR/isolated"

SVC_USER=beast-den-svc
RUN_USER=beast-den-run
GROUP=beast-den
BASE=/opt/beast-den
STATE=/var/lib/beast-den
UNIT=beast-den-tmux.service
SOCKET=/run/beast-den/tmux.sock

RUN=0; UNINSTALL=0; PURGE=0; PRINT=""; STAGE=""
OPERATOR="${SUDO_USER:-}"
VERSION=""
TMUX_SRC=""
OPENCODE_SRC=""
GATE_PORT=8090
NTFY_PORT=""
MEM_MAX=""
BIND_ALLOW=""
PREFIX=""
RUN_HOME=""
WORK=""
TRUST_UIDS="0"
SVC_UID="@SVC_UID@"
RUN_UID="@RUN_UID@"

die() { echo "setup-isolated: $*" >&2; exit 2; }
need_arg() { [[ $# -ge 2 && -n "$2" ]] || die "$1 needs a value"; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --run) RUN=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --purge) PURGE=1 ;;
    --print) need_arg "$@"; PRINT="$2"; shift ;;
    --stage) need_arg "$@"; STAGE="$2"; shift ;;
    --operator) need_arg "$@"; OPERATOR="$2"; shift ;;
    --version) need_arg "$@"; VERSION="$2"; shift ;;
    --tmux) need_arg "$@"; TMUX_SRC="$2"; shift ;;
    --opencode) need_arg "$@"; OPENCODE_SRC="$2"; shift ;;
    --gate-port) need_arg "$@"; GATE_PORT="$2"; shift ;;
    --ntfy-port) need_arg "$@"; NTFY_PORT="$2"; shift ;;
    --mem-max) need_arg "$@"; MEM_MAX="$2"; shift ;;
    --bind-allow) need_arg "$@"; BIND_ALLOW="$2"; shift ;;
    --svc-user) need_arg "$@"; SVC_USER="$2"; shift ;;
    --run-user) need_arg "$@"; RUN_USER="$2"; shift ;;
    --socket) need_arg "$@"; SOCKET="$2"; shift ;;
    --run-home) need_arg "$@"; RUN_HOME="$2"; shift ;;
    --work) need_arg "$@"; WORK="$2"; shift ;;
    --prefix) need_arg "$@"; PREFIX="$2"; shift ;;
    --trust-uid) need_arg "$@"; TRUST_UIDS="0 $2"; shift ;;
    -h|--help) sed -n '2,/^[^#]/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option: $1 (--help)" ;;
  esac
  shift
done

# --- validation (every value lands in a root-owned file) --------------------
_name_ok() { [[ "$1" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]; }
_port_ok() { [[ "$1" =~ ^[0-9]{1,5}$ ]] && (( 10#$1 >= 1 && 10#$1 <= 65535 )); }
_path_ok() { [[ "$1" == /* && "$1" != *[[:space:]]* && "$1" != *[\|\&\;\'\"\`\$\\@]* ]]; }

if [[ -z "$STAGE" ]]; then
  for _o in "svc-user:$SVC_USER:beast-den-svc" "run-user:$RUN_USER:beast-den-run" \
            "socket:$SOCKET:/run/beast-den/tmux.sock"; do
    _k="${_o%%:*}"; _rest="${_o#*:}"; _v="${_rest%%:*}"; _def="${_rest#*:}"
    [[ "$_v" == "$_def" ]] || die "--$_k is a --stage-only override"
  done
  [[ "$TRUST_UIDS" == "0" ]] || die "--trust-uid is a --stage-only override"
  [[ -z "$PREFIX$RUN_HOME$WORK" ]] || die "--prefix, --run-home and --work are --stage-only overrides"
fi
_name_ok "$SVC_USER" || die "bad account name: $SVC_USER"
_name_ok "$RUN_USER" || die "bad account name: $RUN_USER"
[[ -n "$STAGE" || "$SVC_USER" != "$RUN_USER" ]] || die "the two accounts must differ"
_port_ok "$GATE_PORT" || die "--gate-port must be a port number"
[[ -z "$NTFY_PORT" ]] || _port_ok "$NTFY_PORT" || die "--ntfy-port must be a port number"
if [[ -n "$NTFY_PORT" ]]; then
  # A loopback ntfy has no auth: whatever the den runs can publish to any
  # topic, the den's own included, with a Click/Actions link it chooses.
  echo "WARNING: --ntfy-port $NTFY_PORT lets every program in the den publish to the loopback" >&2
  echo "         ntfy server: it can forge 'den ... blocked' pushes with its own links. Use it" >&2
  echo "         only with ntfy access control that gives $RUN_USER a separate, publish-only" >&2
  echo "         topic (never DEN_NOTIFY_TOPIC). docs/BEAST_DEN_MODE_S.md §3." >&2
fi
if [[ -z "$MEM_MAX" && -z "$STAGE" ]]; then
  MEM_MAX="$(sed -n 's/^[[:space:]]*DEN_MEM_MAX[[:space:]]*=[[:space:]]*\([0-9.]*\).*/\1/p' \
             "$REPO_DIR/openbeast.conf" 2>/dev/null | tail -n 1)"
fi
[[ -z "$MEM_MAX" || "$MEM_MAX" =~ ^[0-9]+([.][0-9]+)?$ ]] || die "--mem-max must be a number of GiB"
[[ -z "$BIND_ALLOW" || "$BIND_ALLOW" =~ ^(tcp|udp|ipv4|ipv6)(:[0-9]{1,5}(-[0-9]{1,5})?)?$ ]] \
  || die "--bind-allow must look like tcp:49152-65535"
_path_ok "$SOCKET" || die "bad --socket"
for _u in $TRUST_UIDS; do [[ "$_u" =~ ^[0-9]+$ ]] || die "bad --trust-uid"; done
if [[ -z "$VERSION" ]]; then
  VERSION="$(git -C "$REPO_DIR" rev-parse --short=12 HEAD 2>/dev/null || echo local)"
fi
[[ "$VERSION" =~ ^[A-Za-z0-9._-]{1,40}$ && "$VERSION" != "current" ]] || die "bad --version"

if [[ -n "$STAGE" ]]; then
  [[ "$STAGE" == /* ]] || STAGE="$(pwd)/$STAGE"
  _path_ok "$STAGE" || die "bad --stage directory"
  PREFIX="${PREFIX:-$STAGE/opt}"
  RUN_HOME="${RUN_HOME:-$STAGE/home-run}"
  WORK="${WORK:-$STAGE/work}"
else
  PREFIX="$BASE/current"
  RUN_HOME="$STATE/run"
  WORK="$STATE/work"
fi
for _p in "$PREFIX" "$RUN_HOME" "$WORK"; do _path_ok "$_p" || die "bad path: $_p"; done
[[ -z "$OPERATOR" ]] || _name_ok "$OPERATOR" || die "bad --operator: $OPERATOR"

# --- rendering ------------------------------------------------------------------
TMUX_DST="$PREFIX/bin/tmux"

render() {      # render <template> -> stdout
  local mem="# MemoryMax: none (--mem-max, or DEN_MEM_MAX in openbeast.conf)"
  local bind="# SocketBindAllow: none (--bind-allow)"
  local ntfy="# no ntfy port (--ntfy-port)"
  [[ -z "$MEM_MAX" ]] || mem="MemoryMax=$(awk -v g="$MEM_MAX" 'BEGIN { printf "%dM", g * 1024 }')"
  [[ -z "$BIND_ALLOW" ]] || bind="SocketBindAllow=$BIND_ALLOW"
  [[ -z "$NTFY_PORT" ]] || ntfy="oifname \"lo\" ip daddr 127.0.0.1 tcp dport $NTFY_PORT accept"
  sed -e "s|@PREFIX@|$PREFIX|g" \
      -e "s|@SVC_USER@|$SVC_USER|g" \
      -e "s|@RUN_USER@|$RUN_USER|g" \
      -e "s|@OPERATOR@|${OPERATOR:-@OPERATOR@}|g" \
      -e "s|@TMUX@|$TMUX_DST|g" \
      -e "s|@SOCKET@|$SOCKET|g" \
      -e "s|@TRUST_UIDS@|$TRUST_UIDS|g" \
      -e "s|@RUN_HOME@|$RUN_HOME|g" \
      -e "s|@WORK@|$WORK|g" \
      -e "s|@GATE_PORT@|$GATE_PORT|g" \
      -e "s|@NTFY_RULE@|$ntfy|g" \
      -e "s|@RUN_UID@|$RUN_UID|g" \
      -e "s|@SVC_UID@|$SVC_UID|g" \
      -e "s|@MEM_MAX@|$mem|g" \
      -e "s|@BIND_ALLOW@|$bind|g" \
      "$TPL/$1"
}

_tpl_for() {
  case "$1" in
    sudoers) echo sudoers.in ;;
    nft) echo beast-den.nft.in ;;
    unit) echo beast-den-tmux.service.in ;;
    sshd) echo sshd-beast-den.conf.in ;;
    den-run|den-tmux|den-server-start) echo "$1.in" ;;
    *) return 1 ;;
  esac
}

if [[ -n "$PRINT" ]]; then
  t="$(_tpl_for "$PRINT")" || die "--print takes sudoers, nft, unit, sshd, den-run, den-tmux or den-server-start"
  render "$t"
  exit 0
fi

# _tmux_check <path>: a usable tmux for mode S, or a reason on stderr.
_tmux_check() {
  local t="$1" v
  [[ -x "$t" ]] || { echo "tmux not found: $t" >&2; return 1; }
  v="$("$t" -V 2>/dev/null | sed -n 's/^tmux[^0-9]*\([0-9][0-9]*\)\.\([0-9][0-9]*\).*/\1 \2/p')"
  [[ -n "$v" ]] || { echo "cannot read the version of $t" >&2; return 1; }
  if (( ${v%% *} < 3 || ( ${v%% *} == 3 && ${v##* } < 2 ) )); then
    echo "$t is older than tmux 3.2" >&2; return 1
  fi
  if command -v ldd >/dev/null 2>&1 && ldd "$t" 2>/dev/null | grep -Eq '=> (/home|/root|/run/user)/'; then
    echo "$t loads libraries from a home directory, which the unit hides; build it into a root-owned prefix" >&2
    return 1
  fi
  return 0
}

stage_tree() {   # stage_tree <root of the prefix> : bin/ share/ etc/
  local p="$1"
  mkdir -p "$p/bin" "$p/share" "$p/etc" || return 1
  local f
  for f in den-run den-tmux den-server-start; do
    render "$f.in" > "$p/bin/$f" && chmod 0755 "$p/bin/$f" || return 1
  done
  cp "$REPO_DIR/scripts/den/tmux.conf" "$p/share/tmux.conf" && chmod 0644 "$p/share/tmux.conf" || return 1
  render beast-den.nft.in > "$p/etc/beast-den.nft" && chmod 0644 "$p/etc/beast-den.nft" || return 1
}

if [[ -n "$STAGE" ]]; then
  [[ -n "$TMUX_SRC" ]] || TMUX_SRC="$(command -v tmux || true)"
  _tmux_check "$TMUX_SRC" || exit 1
  mkdir -p "$STAGE" "$RUN_HOME" "$WORK" || die "cannot create $STAGE"
  stage_tree "$PREFIX" || die "staging failed"
  ln -sf "$TMUX_SRC" "$TMUX_DST"        # staged trees link; --run copies
  [[ -z "$OPENCODE_SRC" ]] || ln -sf "$OPENCODE_SRC" "$PREFIX/bin/opencode"
  mkdir -p "$STAGE/etc/sudoers.d" "$STAGE/etc/systemd/system" "$STAGE/etc/ssh/sshd_config.d"
  render sudoers.in > "$STAGE/etc/sudoers.d/beast-den" && chmod 0440 "$STAGE/etc/sudoers.d/beast-den"
  render beast-den-tmux.service.in > "$STAGE/etc/systemd/system/$UNIT"
  render sshd-beast-den.conf.in > "$STAGE/etc/ssh/sshd_config.d/beast-den.conf"
  echo "staged: $STAGE (prefix $PREFIX)"
  exit 0
fi

# --- the plan: dry run by default -------------------------------------------------
if [[ "$RUN" == "1" ]]; then
  [[ "$(uname -s)" == "Linux" ]] || die "--run is for Linux hosts (the rig, the Sparks)"
  [[ "$(id -u)" == "0" ]] || die "--run needs root: sudo $0 --run ..."
  [[ -n "$OPERATOR" ]] || die "--operator USER (or run it through sudo, which sets SUDO_USER)"
  [[ "$OPERATOR" != "root" ]] || die "the operator is the account beast-chat runs as, never root"
  id "$OPERATOR" >/dev/null 2>&1 || die "no such account: $OPERATOR"
  for c in useradd groupadd usermod passwd visudo nft systemctl install sudo; do
    command -v "$c" >/dev/null 2>&1 || die "$c is required"
  done
fi

step() {         # step <description> -- <command...>
  local desc="$1"; shift
  [[ "${1:-}" == "--" ]] && shift
  if [[ "$RUN" == "1" ]]; then
    echo "==> $desc"
    "$@" || die "step failed: $desc"
  else
    printf '+ %s\n    ' "$desc"
    if [[ $# -eq 3 && "$1" == "sh" && "$2" == "-c" ]]; then
      printf '%s\n' "$3"           # a compound command reads better as written
    else
      printf '%q ' "$@"
      printf '\n'
    fi
  fi
}

_has_user() { id "$1" >/dev/null 2>&1; }
_has_group() { getent group "$1" >/dev/null 2>&1; }

if [[ "$UNINSTALL" == "1" ]]; then
  [[ "$RUN" == "1" ]] || echo "DRY RUN (nothing changes; add --run under sudo). Uninstalling mode S:"
  step "stop the isolated den (ends every mode S terminal)" -- sh -c "systemctl stop $UNIT 2>/dev/null || true"
  step "remove the unit" -- rm -f "/etc/systemd/system/$UNIT"
  step "reload systemd" -- systemctl daemon-reload
  step "remove the sudoers rules" -- rm -f /etc/sudoers.d/beast-den
  step "remove the nftables fence" -- sh -c "nft delete table inet beast_den 2>/dev/null || true"
  step "remove the sshd drop-in (reload sshd yourself)" -- rm -f /etc/ssh/sshd_config.d/beast-den.conf
  if [[ "$PURGE" == "1" ]]; then
    step "remove the install" -- rm -rf "$BASE"
    step "remove the den's state (work directory included)" -- rm -rf "$STATE"
    step "remove $RUN_USER" -- sh -c "userdel $RUN_USER 2>/dev/null || true"
    step "remove $SVC_USER" -- sh -c "userdel $SVC_USER 2>/dev/null || true"
    step "remove group $GROUP" -- sh -c "groupdel $GROUP 2>/dev/null || true"
  fi
  echo "Then set DEN_MODE=O (or remove it) in openbeast.conf and restart beast-chat when convenient."
  exit 0
fi

[[ "$RUN" == "1" ]] || echo "DRY RUN (nothing changes; add --run under sudo). Installing beast-den mode S, version $VERSION:"
[[ -n "$TMUX_SRC" ]] || TMUX_SRC="$(command -v tmux || echo /usr/bin/tmux)"
if [[ "$RUN" == "1" ]]; then
  _tmux_check "$TMUX_SRC" || exit 1
  [[ -z "$OPENCODE_SRC" || -x "$OPENCODE_SRC" ]] || die "not executable: $OPENCODE_SRC"
fi
OP="${OPERATOR:-<operator>}"
VER_DIR="$BASE/$VERSION"
WORKTMP="<a private mktemp -d directory>"

# 1. accounts
if ! _has_group "$GROUP"; then step "group $GROUP" -- groupadd --system "$GROUP"; fi
for acct in "$SVC_USER" "$RUN_USER"; do
  if ! _has_user "$acct"; then
    step "system account $acct (nologin, home under $STATE)" -- useradd --system --user-group \
      --home-dir "$STATE/${acct#beast-den-}" --create-home --shell /usr/sbin/nologin \
      --groups "$GROUP" "$acct"
  fi
  step "lock $acct's password" -- passwd -l "$acct"
done
step "the operator ($OP) joins $GROUP (takes effect at its next login or beast-chat restart)" -- \
  usermod -aG "$GROUP" "$OP"

# 2. state directories
step "the den's state root" -- install -d -o root -g root -m 0755 "$STATE"
step "beast-den-run's home" -- install -d -o "$RUN_USER" -g "$RUN_USER" -m 0700 "$STATE/run"
step "the work directory (DEN_WORK_ROOTS in mode S)" -- install -d -o "$RUN_USER" -g "$GROUP" -m 2770 "$STATE/work"

# 3. the root-owned install. Rendered with the real uids now that the
# accounts exist; staged in a private temp dir, then installed root:root.
if [[ "$RUN" == "1" ]]; then
  SVC_UID="$(id -u "$SVC_USER")"; RUN_UID="$(id -u "$RUN_USER")"
fi
if [[ "$RUN" == "1" ]]; then
  echo "==> render the install into a private temp dir"
  WORKTMP="$(umask 077 && mktemp -d "${TMPDIR:-/tmp}/beast-den-setup.XXXXXXXX")" || die "mktemp failed"
  stage_tree "$WORKTMP/tree" || die "rendering failed"
  render sudoers.in > "$WORKTMP/sudoers" || die "rendering failed"
  render beast-den-tmux.service.in > "$WORKTMP/unit" || die "rendering failed"
  render sshd-beast-den.conf.in > "$WORKTMP/sshd" || die "rendering failed"
fi
step "install root" -- install -d -o root -g root -m 0755 "$BASE" "$VER_DIR" "$VER_DIR/bin" "$VER_DIR/share" "$VER_DIR/etc"
for f in den-run den-tmux den-server-start; do
  step "install $f" -- install -o root -g root -m 0755 "$WORKTMP/tree/bin/$f" "$VER_DIR/bin/$f"
done
step "install tmux ($TMUX_SRC, copied: the unit hides home directories)" -- \
  install -o root -g root -m 0755 "$TMUX_SRC" "$VER_DIR/bin/tmux"
if [[ -n "$OPENCODE_SRC" ]]; then
  step "install opencode ($OPENCODE_SRC)" -- install -o root -g root -m 0755 "$OPENCODE_SRC" "$VER_DIR/bin/opencode"
fi
step "install tmux.conf" -- install -o root -g root -m 0644 "$WORKTMP/tree/share/tmux.conf" "$VER_DIR/share/tmux.conf"
step "check the nftables fence" -- nft -c -f "$WORKTMP/tree/etc/beast-den.nft"
step "install the nftables fence" -- install -o root -g root -m 0644 "$WORKTMP/tree/etc/beast-den.nft" "$VER_DIR/etc/beast-den.nft"
step "point $BASE/current at $VERSION" -- ln -sfn "$VERSION" "$BASE/current"

# 4. sudoers
step "check the sudoers rules" -- visudo -c -f "$WORKTMP/sudoers"
step "install /etc/sudoers.d/beast-den" -- install -o root -g root -m 0440 "$WORKTMP/sudoers" /etc/sudoers.d/beast-den
# A clash with another drop-in fails only the whole-config check, after the
# file is live: take it out again so sudo is not left broken for everyone.
step "check the whole sudoers configuration" -- sh -c "visudo -c || { rm -f /etc/sudoers.d/beast-den; exit 1; }"

# 5. the unit (not enabled)
step "install $UNIT (not enabled: never at boot)" -- install -o root -g root -m 0644 "$WORKTMP/unit" "/etc/systemd/system/$UNIT"
step "reload systemd" -- systemctl daemon-reload

# 6. sshd
step "install the sshd drop-in" -- install -o root -g root -m 0644 "$WORKTMP/sshd" /etc/ssh/sshd_config.d/beast-den.conf
step "check sshd's configuration" -- sh -c "sshd -t || { rm -f /etc/ssh/sshd_config.d/beast-den.conf; exit 1; }"
step "clean up" -- rm -rf "$WORKTMP"

cat <<EOF

Next (by hand):
  * openbeast.conf:   DEN_MODE=S
                      DEN_WORK_ROOTS=$STATE/work
  * restart beast-chat when convenient (owner decision D3); the operator's
    new group takes effect then
  * reload sshd when convenient: sudo systemctl reload ssh
  * optional: a disk quota for $RUN_USER (setquota -u $RUN_USER ... on the
    filesystem holding $STATE, if quotas are on there)
  * check: ./scripts/doctor.sh (beast-den section), then the drills in
    docs/BEAST_DEN_MODE_S.md
EOF
[[ "$RUN" == "1" ]] || echo "(dry run: nothing was changed)"
exit 0
