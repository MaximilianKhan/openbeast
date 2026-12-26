#!/bin/bash
# OpenBeast — general config resolver (openbeast.conf).
#
# Sourced by serve.sh / start.sh / configure-webui.sh for stack-wide settings
# that aren't the weights path (that one has its own resolver, lib/weights.sh,
# kept separate because launch scripts need it even without a conf file).
#
# Each value resolves as: env var (highest priority) → openbeast.conf → default.
#
#   BIND_HOST        (env OPENBEAST_BIND)        default 127.0.0.1
#       Address the stack's services listen on. 127.0.0.1 keeps everything
#       loopback-only — remote devices come in through Tailscale Serve
#       (scripts/setup-tailscale.sh). Set 0.0.0.0 to restore the legacy
#       LAN-open behavior. Any non-loopback value warns at every source;
#       see ALLOW_OPEN_TOOLS for the keyless tool server.
#   LLAMA_API_KEY    (env OPENBEAST_API_KEY)     default empty (off)
#       When set, llama-server requires "Authorization: Bearer <key>", and
#       the WHOLE stack now presents it: serve.sh (via llama-server's env,
#       never argv — lib/curl_auth.sh is the curl side), WebUI via
#       compose, healthcheck, the router's classify probe, the dashboard's
#       probes, agents/runner.py + agent.sh (OPENBEAST_API_KEY/OPENAI_API_KEY
#       env), and the eval harness. Safe to leave on during evals.
#       For PER-DEVICE keys with revocation and an audit trail, use
#       beast-gate instead (EDGE_GATE — see docs/BEAST_SLOT.md).
#   WEBUI_ADMIN_EMAIL / WEBUI_ADMIN_PASSWORD     default empty
#       Lets configure-webui.sh authenticate after WEBUI_AUTH is enabled.
#   BEAST_CHAT       (env OPENBEAST_BEAST_CHAT)  default false
#   CHAT_PORT        (env OPENBEAST_CHAT_PORT)   default 3003
#   CHAT_OPERATORS   (env OPENBEAST_CHAT_OPERATORS) default empty
#   CHAT_LOGIN_FROM  (env OPENBEAST_CHAT_LOGIN_FROM) default loopback | unix
#   CHAT_SOCKET      (env OPENBEAST_CHAT_SOCKET)  default .run/chat.sock (unix only;
#       made absolute, ~ expanded)
#       beast-chat: the tailnet operator console for the rig's agent and job
#       sessions (docs/BEAST_CHAT.md). Off by default.
#   CHAT_NOTIFY_URL / CHAT_NOTIFY_ON / CHAT_NOTIFY_TOKEN_FILE
#       (env OPENBEAST_CHAT_NOTIFY_*)  default empty / failed,lost,done / empty
#   CHAT_PUBLIC_URL  (env OPENBEAST_CHAT_PUBLIC_URL) default empty = detect
#       beast-chat push notifications; NTFY_PORT (default 3005) for the
#       opt-in ntfy extension, NTFY_TS_PORT (default 8447) its tailnet port.
#   BEAST_DEN        (env OPENBEAST_BEAST_DEN)    default false
#   DEN_WORK_ROOTS / DEN_MAX_TERMINALS / DEN_MEM_MAX / DEN_SPAWN_FLOOR_GIB /
#   DEN_HOST_ROLE / DEN_NOTIFY_TOPIC  (env OPENBEAST_DEN_*)
#   DEN_BACKEND / DEN_HERDR_BIN / DEN_HERDR_STATE_DIR  (env OPENBEAST_DEN_*)
#       beast-den: persistent live terminals inside beast-chat
#       (docs/BEAST_DEN.md). Off by default; with it off nothing is exported.
#   OFFLINE          (env OPENBEAST_OFFLINE)     default false
#       "This box has no route to the internet and never will." An installed
#       rig SERVES fine offline already; what OFFLINE changes is that steps
#       which cannot possibly succeed are not attempted, so a closed network
#       reports a clear refusal instead of a multi-minute stall followed by a
#       misdiagnosis. Affects bootstrap.sh, scripts/update.sh, the compose
#       pull policy and doctor's reporting. Use `ob_offline` as the predicate.
#   ISLAND           (env OPENBEAST_ISLAND)      default auto
#   ISLAND_GRACE     (env OPENBEAST_ISLAND_GRACE) default 90 (seconds)
#   ISLAND_PROBES    (env OPENBEAST_ISLAND_PROBES) default 1.1.1.1:443 9.9.9.9:443 8.8.8.8:443 [2606:4700:4700::1111]:443 [2620:fe::fe]:443
#       beast-island: the RUNTIME offline mode (power outage, router dark).
#       auto = islands after ISLAND_GRACE seconds without a route and rejoins
#       by itself; force = islanded from launch (./start.sh -d --offline);
#       off = no watcher. docs/BEAST_ISLAND.md.
#   GPU_BACKEND      (env OPENBEAST_GPU_BACKEND) default auto
#       llama.cpp build backend: auto | cuda | hip | sycl | cpu. "auto" maps
#       the detected GPU vendor (lib/hardware.sh): nvidia→cuda, amd→hip,
#       intel→sycl, none→cpu. bootstrap.sh persists the resolved value into
#       openbeast.conf so scripts/update.sh rebuilds with the same backend.
#   OB_CONF_READONLY=1   (env only, set by the CALLER — never a conf key)
#       "I only want to read the config." Sourcing this file normally mints
#       SEARXNG_SECRET on first use and writes it to openbeast.conf; a command
#       that promises to change nothing (bootstrap.sh --preflight, doctor.sh,
#       a report-only healthcheck.sh) exports this first, and the file is
#       then never created or appended to. SEARXNG_SECRET stays empty there,
#       so a `docker compose up` from such a shell stops on compose's own
#       "must be set" message instead of running with a throwaway key.
#   OB_CONF_LINTED       (env, set by this file) the unknown-key / bad-value
#       warnings (ob_conf_lint, at the end) were already printed once by a
#       parent process; children that re-source this file stay quiet.
#
# Requires REPO_DIR to be set before sourcing.

: "${REPO_DIR:?REPO_DIR must be set before sourcing lib/conf.sh}"

# An openbeast.conf this account cannot read (a `sudo ./scripts/update.sh` or
# `sudo ./stop.sh` on a checkout with no conf minted it root-owned, mode 600)
# used to abort the sourcing script with ~70 lines of "grep: Permission
# denied" and then "conf.sh: line N: …: Permission denied" from the
# SEARXNG_SECRET append — ./start.sh died without a diagnosis and ./stop.sh
# could not stop the stack. Say what is wrong and how to fix it, once, and
# return non-zero; a caller that must carry on without the config (stop.sh)
# says so at its `source` line.
if [[ -e "$REPO_DIR/openbeast.conf" && ! -r "$REPO_DIR/openbeast.conf" ]]; then
  _ob_owner="$(stat -c %U "$REPO_DIR/openbeast.conf" 2>/dev/null || stat -f %Su "$REPO_DIR/openbeast.conf" 2>/dev/null || echo '?')"
  echo "Error: $REPO_DIR/openbeast.conf is not readable by $(id -un) (owned by $_ob_owner)." >&2
  echo "  Usually a script was run with sudo. Fix: sudo chown $(id -un) '$REPO_DIR/openbeast.conf'" >&2
  unset _ob_owner
  return 1 2>/dev/null || exit 1
fi

# Read one KEY= value from openbeast.conf. Ignores comments and surrounding
# whitespace/quotes; last assignment wins. Prints nothing when absent.
#
# A QUOTED value may carry a trailing comment: `BIND_HOST="127.0.0.1"  # lo`
# is 127.0.0.1. The plain quote strip below only removes a quote at BOTH
# ends of what is left, so that line came back as `127.0.0.1"  # lo`; the
# BIND_HOST comment-strip then left `127.0.0.1"`, which still read as
# loopback and went into llama-server --host and every probe URL (review
# 2026-11-16). The quoted form is taken whole only when nothing but a `#`
# comment follows its closing quote, so a quote INSIDE a value (`"a"b"`) and
# an unquoted value containing " #" (a password) read exactly as before.
#
# While this file is being sourced, lookups come from ONE pass over the conf
# (_ob_conf_snapshot, below) instead of a `grep | tail` pair per key: ~85-100
# lookups per source were ~170-200 forks, about half of every source (142 of
# 320 ms on a Spark, 2.3 s on macOS bash 3.2; 2026-11-16 review) — and
# start, doctor, healthcheck (every 5 min under the watchdog) and 40+
# scripts source it. The snapshot has to be taken at top level: callers use
# $(...), so a cache filled inside the function would die with the
# subshell. It is marked with the conf path, so a REPO_DIR change never
# reads stale lines, re-read wherever this file writes the conf, and
# dropped at the end of this file, so a caller that writes openbeast.conf
# later (setup-tailscale.sh, configure-webui.sh...) reads it fresh. Pure
# bash (no associative array): bash 3.2 safe.
_ob_conf_value() {
  local key="$1" conf="$REPO_DIR/openbeast.conf" line="" q rest after
  [[ -f "$conf" ]] || return 1
  if [[ -n "${_OB_CONF_SNAP+x}" && "${_OB_CONF_SNAP_PATH:-}" == "$conf" ]]; then
    [[ "$_OB_CONF_SNAP" == *$'\n'"$key="* ]] || return 1
    line="${_OB_CONF_SNAP##*$'\n'"$key="}"   # the LAST assignment
    line="${line%%$'\n'*}"
    line="$key=$line"
  else
    line="$(grep -E "^[[:space:]]*${key}[[:space:]]*=" "$conf" | tail -n1)" || return 1
  fi
  [[ -n "$line" ]] || return 1
  line="${line#*=}"
  line="${line#"${line%%[![:space:]]*}"}"   # ltrim
  line="${line%"${line##*[![:space:]]}"}"   # rtrim
  q="${line:0:1}"
  if [[ "$q" == '"' || "$q" == "'" ]]; then
    rest="${line:1}"
    if [[ "$rest" == *"$q"* ]]; then
      after="${rest#*"$q"}"
      after="${after#"${after%%[![:space:]]*}"}"
      if [[ -z "$after" || "$after" == \#* ]]; then
        line="${rest%%"$q"*}"
        [[ -n "$line" ]] || return 1
        printf '%s\n' "$line"
        return 0
      fi
    fi
  fi
  line="${line#\"}"; line="${line%\"}"
  line="${line#\'}"; line="${line%\'}"
  [[ -n "$line" ]] || return 1
  printf '%s\n' "$line"
}
# One read of openbeast.conf into _OB_CONF_SNAP: "\nKEY=<raw rest of line>"
# per assignment, in file order, so `##` finds the last one as `tail -n1`
# did. The key test is grep's: optional leading whitespace, the key,
# optional whitespace, "=". The value is kept raw; _ob_conf_value trims it.
_ob_conf_snapshot() {
  local conf="$REPO_DIR/openbeast.conf" l re='^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=(.*)$'
  _OB_CONF_SNAP=$'\n'
  _OB_CONF_SNAP_PATH="$conf"
  [[ -f "$conf" && -r "$conf" ]] || return 0
  while IFS= read -r l || [[ -n "$l" ]]; do
    [[ "$l" == *=* && "$l" =~ $re ]] || continue
    _OB_CONF_SNAP+="${BASH_REMATCH[1]}=${BASH_REMATCH[2]}"$'\n'
  done < "$conf"
}
_ob_conf_snapshot_drop() { unset _OB_CONF_SNAP _OB_CONF_SNAP_PATH; }
_ob_conf_snapshot


# A few OPENBEAST_<KEY> names are BOTH the env override for KEY and this
# file's own derived export (the dashboard, children and `start.sh -d` read
# them). Re-sourced in a shell that once had HYDRA=true, the old export read
# back as an operator override and pinned the value: flipping HYDRA=false in
# openbeast.conf did nothing. Such exports now go through _ob_derive, which
# records the value in OPENBEAST_DERIVED_<KEY> (forwarded by -d with the
# rest); _ob_override ignores an env value that is only that record, so the
# conf file decides again. An env value that differs from the record is a
# real override and wins as always.
_ob_override() { # _ob_override KEY — print the real env override, or fail
  local ev="OPENBEAST_$1" mv="OPENBEAST_DERIVED_$1"
  [[ -n "${!ev:-}" ]] || return 1
  [[ -n "${!mv+x}" && "${!ev}" == "${!mv}" ]] && return 1
  printf '%s\n' "${!ev}"
}
_ob_derive() { # _ob_derive KEY VALUE [FROM_ENV] — export OPENBEAST_KEY=VALUE as derived
  # ...unless the operator's own env set KEY: that stays an override on
  # every re-source, so no record is kept for it. FROM_ENV (1/0) says so
  # when the caller knows better than the env does now.
  local from_env="${3:-}"
  if [[ -z "$from_env" ]]; then
    from_env=0
    _ob_override "$1" >/dev/null && from_env=1
  fi
  if [[ "$from_env" == 1 ]]; then
    unset "OPENBEAST_DERIVED_$1"
    export "OPENBEAST_$1=$2"
  else
    export "OPENBEAST_$1=$2" "OPENBEAST_DERIVED_$1=$2"
  fi
}
_ob_underive() { # _ob_underive KEY — drop OPENBEAST_KEY if it is only our record
  local ev="OPENBEAST_$1" mv="OPENBEAST_DERIVED_$1"
  [[ -n "${!mv+x}" ]] || return 0
  [[ "${!ev:-}" == "${!mv}" ]] && unset "$ev"
  unset "$mv"
}
# _ob_src <KEY> [<CONF_KEY>] — the real env override OPENBEAST_<KEY>, else
# CONF_KEY's (default KEY's) openbeast.conf value; fails when neither is set.
# The reader for every key this file also re-exports under OPENBEAST_KEY:
# `${OPENBEAST_KEY:-conf}` read this file's own earlier export back as an
# operator override, so a re-source in the same shell (an interactive shell
# that sourced conf.sh, then ./start.sh -d; a spawn from inside the stack
# that does not scrub OPENBEAST_*) ignored an edit of openbeast.conf. Pair it
# with _ob_derive for the export and _ob_underive when nothing is exported
# (review X11-2: EDGE_ALLOW_ANON, WEBUI_AUTH, BIND, ALLOW_OPEN_* and the rest).
# Secrets (API_KEY, MCPO_*_KEY, IDENTITY_JWT_SECRET, SEARXNG_SECRET) keep
# their plain reads: a derive record would be a second copy of the secret in
# every child's environment.
_ob_src() { _ob_override "$1" || _ob_conf_value "${2:-$1}"; }

# _ob_bool <raw value> <default> [KEY] — the ONE parser for every true/false
# key. Prints exactly "true" or "false", which is all any consumer compares
# against (start.sh `== "true"`, Open WebUI's `.lower() == "true"`, edge.py,
# router.py).
#
# Why one helper: `_ob_conf_value` returns the rest of the line verbatim, so
# `WEBUI_AUTH=true   # remote access on` arrived as "true   # remote access
# on" — which Open WebUI reads as FALSE, silently dropping the login wall on
# a tailnet-published rig. The same line broke EDGE_GATE (:8443 published
# raw), and `1`/`yes`/`on` failed the same way. That class was fixed for
# OFFLINE alone (2026-09-17); every boolean key now goes through here.
#   - FIRST TOKEN ONLY, then any attached `#comment` and quotes dropped —
#     `"true" # x`, `true# x` and `true  # x` all mean true.
#   - true|yes|1|on / false|no|0|off, case-insensitively.
#   - empty → <default>. Anything else → false, with a warning naming KEY,
#     so a typo is visible instead of silently flipping a mode.
# Not applied in _ob_conf_value itself: a blanket comment-strip would corrupt
# the keys whose values may legitimately contain " #" (WEBUI_ADMIN_PASSWORD,
# SEARXNG_SECRET). `read`, NOT `set --` — see the OFFLINE note below.
_ob_bool() {
  local raw="$1" def="$2" key="${3:-value}" tok rest
  read -r tok rest <<< "$raw" || true
  tok="${tok%%#*}"
  tok="${tok//[\"\']/}"
  if [[ -z "$tok" ]]; then printf '%s\n' "$def"; return 0; fi
  case "$(printf '%s' "$tok" | tr 'A-Z' 'a-z')" in
    true|yes|1|on)  printf 'true\n' ;;
    false|no|0|off) printf 'false\n' ;;
    *)
      echo "WARNING: $key='$raw' is not a boolean (true/false, yes/no, 1/0, on/off) — treating it as false." >&2
      printf 'false\n' ;;
  esac
}

# _ob_word <VAR> <raw value> <default> <KEY> — the parser for single-word
# keys (SERVE_SCRIPT, REASONING, WEIGHT_ENFORCE, FILES_SHARDING): sets VAR to
# the FIRST word, with any attached `#comment` and quotes dropped, exactly as
# _ob_bool reads its token. `_ob_conf_value` returns the rest of an unquoted
# line verbatim, so `WEIGHT_ENFORCE=strict  # supply chain` arrived as
# "strict  # supply chain", the mode check fell through to warn, and an
# unpinned weight was served with the refusal the operator turned on silently
# off; `REASONING=off  # fast` went to llama-server as `--reasoning "off  #
# fast"` and killed it at launch. Words after the first that are NOT a comment
# are reported (ob_conf_lint) and dropped. Not for values that may hold spaces
# or a literal "#" (passwords, secrets, EXTENSIONS lists). Sets VAR instead of
# printing, so a finding reaches _OB_CONF_PROBLEMS (no subshell); call it only
# after that array is declared (below BIND_HOST).
_ob_word() {
  local _w_var="$1" raw="$2" def="$3" key="${4:-value}" tok rest
  read -r tok rest <<< "$raw" || true
  if [[ -n "$rest" && "$tok" != *\#* && "$rest" != \#* ]]; then
    _OB_CONF_PROBLEMS+=("$key='$raw' is more than one word — using '${tok//[\"\']/}' (a value here is one word; comments start with #)")
  fi
  tok="${tok%%#*}"
  tok="${tok//[\"\']/}"
  [[ -n "$tok" ]] || tok="$def"
  printf -v "$_w_var" '%s' "$tok"
}

# _ob_num <raw> <int|dec|port> — print the number in raw's first word (an
# attached or trailing `#comment` and quotes dropped), or fail. int: a whole
# number >= 1; dec: a positive decimal (seconds); port: 1-65535. Leading
# zeros are read as base 10. For the beast-gate numeric keys below: the gate
# used to int()/float() them at import, so `EDGE_READ_TIMEOUT=10m` (a
# natural edit after the gate's own 504 hint) or `600  # bump` kept the only
# identity edge on the inference path from starting (review X11-3).
_ob_num() {
  local v="${1%%[[:space:]#]*}"
  v="${v//[\"\']/}"
  case "$2" in
    port) [[ "$v" =~ ^[0-9]{1,5}$ ]] && (( 10#$v >= 1 && 10#$v <= 65535 )) || return 1
          v="$((10#$v))" ;;
    int)  [[ "$v" =~ ^[0-9]{1,15}$ ]] && (( 10#$v >= 1 )) || return 1
          v="$((10#$v))" ;;
    dec)  [[ "$v" =~ ^[0-9]{1,9}([.][0-9]+)?$ && ! "$v" =~ ^0+([.]0*)?$ ]] || return 1 ;;
    *)    return 1 ;;
  esac
  printf '%s\n' "$v"
}
# _ob_edge_num KEY KIND WHAT DEFAULT — export OPENBEAST_KEY (env first, then
# openbeast.conf) as a clean number; a value that is not one is reported
# (ob_conf_lint, doctor.sh) and the export dropped, so beast-gate uses its
# own default. Unset or comment-only: nothing exported, as before.
_ob_edge_num() {
  local ev="OPENBEAST_$1" raw v
  raw="$(_ob_src "$1" || true)"
  v="${raw%%[[:space:]#]*}"
  if [[ -z "${v//[\"\']/}" ]]; then unset "$ev" "OPENBEAST_DERIVED_$1"; return 0; fi
  if v="$(_ob_num "$raw" "$2")"; then
    _ob_derive "$1" "$v"
  else
    unset "$ev" "OPENBEAST_DERIVED_$1"
    _OB_CONF_PROBLEMS+=("$1='$raw' is not $3 — ignoring it (beast-gate uses its default, $4)")
  fi
}

# _ob_repo_path <raw> <default> — a trailing ` # comment` dropped, `~`
# expanded, a relative path anchored to the checkout (FILES_DIR's rules).
# Defined up here because the CHAT_SOCKET / ARTIFACT_SOCKET blocks use it too.
_ob_repo_path() {
  local p="${1%%[[:space:]]#*}"
  p="${p%"${p##*[![:space:]]}"}"
  [[ -n "$p" ]] || p="$2"
  # shellcheck disable=SC2088  # matching a literal ~, not expanding one
  case "$p" in
    "~")   p="$HOME" ;;
    "~/"*) p="$HOME/${p#\~/}" ;;
  esac
  case "$p" in
    /*) ;;
    *)  p="$REPO_DIR/$p" ;;
  esac
  printf '%s\n' "$p"
}
# _ob_sock_len_warn <KEY> <path> — AF_UNIX paths are capped (104 bytes on
# macOS, 108 on Linux); a longer one fails to bind at start, far from here.
_ob_sock_len_warn() {
  if (( ${#2} > 100 )); then
    echo "WARNING: $1='$2' is ${#2} bytes — a Unix socket path over ~100 bytes cannot be bound (macOS caps it at 104, Linux at 108). Pick a shorter path." >&2
  fi
}

# ob_bind_is_loopback [host] — true when the address only listens on this
# machine. Anything else (0.0.0.0, ::, a LAN or tailnet IP, a hostname) puts
# the services on a network.
ob_bind_is_loopback() {
  case "${1:-$BIND_HOST}" in
    127.*|::1|localhost|"[::1]") return 0 ;;
    *) return 1 ;;
  esac
}

BIND_HOST="$(_ob_src BIND BIND_HOST || echo 127.0.0.1)"
# An address has no spaces and no '#': `BIND_HOST=127.0.0.1   # loopback only`
# went verbatim into llama-server --host and every probe URL, and still read
# as loopback (127.*), so nothing warned (stack-lifecycle review).
BIND_HOST="${BIND_HOST%%[[:space:]#]*}"
[[ -n "$BIND_HOST" ]] || BIND_HOST=127.0.0.1
# Values this file had to drop while resolving, one message each. ob_conf_lint
# (end of file) reports them with its other findings, so they are said once
# per command and doctor.sh can show them as rows.
_OB_CONF_PROBLEMS=()
# What is left must look like an address or a hostname. Anything else (a
# stray quote, a typo'd separator) cannot bind and used to reach --host and
# every probe URL as written, and `127.0.0.1"` even passed
# ob_bind_is_loopback. Loopback is the safe fallback, and lint says so.
_ob_host_re='^[A-Za-z0-9._:%-]+$'; _ob_host6_re='^\[[A-Fa-f0-9:.%]+\]$'
if [[ ! "$BIND_HOST" =~ $_ob_host_re && ! "$BIND_HOST" =~ $_ob_host6_re ]]; then
  _OB_CONF_PROBLEMS+=("BIND_HOST='$BIND_HOST' is not an address or hostname — using 127.0.0.1 (loopback)")
  BIND_HOST=127.0.0.1
fi
unset _ob_host_re _ob_host6_re
# The warning for a non-loopback BIND_HOST sits further down, after the tool
# server keys are resolved — whether it is merely loud or names an open
# remote shell depends on them.
LLAMA_API_KEY="${OPENBEAST_API_KEY:-$(_ob_conf_value LLAMA_API_KEY || true)}"
WEBUI_ADMIN_EMAIL="${WEBUI_ADMIN_EMAIL:-$(_ob_conf_value WEBUI_ADMIN_EMAIL || true)}"
WEBUI_ADMIN_PASSWORD="${WEBUI_ADMIN_PASSWORD:-$(_ob_conf_value WEBUI_ADMIN_PASSWORD || true)}"
GPU_BACKEND="${OPENBEAST_GPU_BACKEND:-$(_ob_conf_value GPU_BACKEND || echo auto)}"
# OFFLINE: this box has no route to the internet and never will.
#
# The closed-network review's finding was not that the stack cannot run
# offline — an installed rig SERVES fine with no internet at all. It was that
# nothing could be TOLD there is no internet, so every install/update path
# stalled on a connect timeout and then misdiagnosed the stall as something
# local. This key is how you tell it. It never changes what the stack serves;
# it changes whether a step that CANNOT succeed is attempted.
#
# Presence, not truthiness, per the LANG_PACKS precedent: only the explicit
# strings _ob_bool accepts mean "on", so a typo does not silently enable an
# install-blocking mode.
#
# History, kept because it is the origin of _ob_bool: `OFFLINE=true  # air-
# gapped rig` arrived as "true  # air-gapped rig", matched nothing, and
# silently resolved to FALSE. The first fix used `set --` to split the token —
# which REPLACES THE POSITIONAL PARAMETERS OF THE SOURCING SHELL (start.sh,
# doctor.sh, update.sh, bundle.sh all parse "$@" after sourcing this), so
# `bundle.sh sign` became `bundle.sh false`. Never `set --` in this file.
OFFLINE="$(_ob_bool "${OPENBEAST_OFFLINE:-$(_ob_conf_value OFFLINE || true)}" false OFFLINE)"
# ob_offline is the predicate every script should use rather than re-deriving
# the string comparison — one answer to "are we offline", in one place.
ob_offline() { [[ "${OFFLINE:-false}" == "true" ]]; }
# Serve script launched when start.sh gets no positional arg — also what
# healthcheck.sh --restart falls back to when no supervisor (and no
# .run/serve-script record) exists. Conf key SERVE_SCRIPT.
DEFAULT_SERVE_SCRIPT="${OPENBEAST_SERVE_SCRIPT:-$(_ob_conf_value SERVE_SCRIPT || echo serve-qwen38-27b-uncensored-mtp-q5.sh)}"
_ob_word DEFAULT_SERVE_SCRIPT "$DEFAULT_SERVE_SCRIPT" serve-qwen38-27b-uncensored-mtp-q5.sh SERVE_SCRIPT
# Fast boot (ODS-absorbed, docs/TODO.md): when true, start.sh serves the tiny
# Qwen3-0.6B bridge on :8080 for instant chat, brings up the full stack, then
# hot-swaps to DEFAULT_SERVE_SCRIPT once its weights are warmed. Off by default
# (a normal launch loads the configured model directly). Conf key FAST_BOOT.
FAST_BOOT="$(_ob_bool "${OPENBEAST_FAST_BOOT:-$(_ob_conf_value FAST_BOOT || true)}" false FAST_BOOT)"
# Model load-failure rollback (ODS-absorbed): if the configured model fails to
# load (OOM, missing/corrupt weight), start.sh reverts to the last model that
# loaded healthy (recorded in .run/last-good-serve-script) rather than leaving
# the stack down. On by default — a working stack beats a dead one; a loud
# warning names what failed. Conf key MODEL_ROLLBACK; set false to hard-fail.
MODEL_ROLLBACK="$(_ob_bool "${OPENBEAST_MODEL_ROLLBACK:-$(_ob_conf_value MODEL_ROLLBACK || true)}" true MODEL_ROLLBACK)"
# Enabled extensions (ODS-absorbed extension system, scripts/lib/extensions.sh)
# — space-separated names under extensions/. start.sh merges their compose
# fragments / launches their processes. Manage with scripts/ext.sh; empty by
# default (opinionated core only). Conf key EXTENSIONS.
EXTENSIONS="${OPENBEAST_EXTENSIONS:-$(_ob_conf_value EXTENSIONS || true)}"
# The dashboard extension's port. Conf key DASHBOARD_PORT; env
# OPENBEAST_DASHBOARD_PORT (forwarded by `start.sh -d`), or the bare
# DASHBOARD_PORT extensions/dashboard/run.sh has always read. Resolved here
# so healthcheck and setup-tailscale.sh --publish-slot dial the same port
# the dashboard binds (they hard-coded :3002).
# The bare DASHBOARD_PORT is this file's own export too: equal to the derive
# record it is not an override either.
if ! _ob_dp="$(_ob_override DASHBOARD_PORT)"; then
  _ob_dp="${DASHBOARD_PORT:-}"
  [[ -n "${OPENBEAST_DERIVED_DASHBOARD_PORT+x}" && "$_ob_dp" == "$OPENBEAST_DERIVED_DASHBOARD_PORT" ]] && _ob_dp=""
  [[ -n "$_ob_dp" ]] || _ob_dp="$(_ob_conf_value DASHBOARD_PORT || echo 3002)"
fi
DASHBOARD_PORT="$_ob_dp"
unset _ob_dp
export DASHBOARD_PORT
_ob_derive DASHBOARD_PORT "$DASHBOARD_PORT"
# Reasoning/thinking control (serve.sh applies these to llama-server). OpenBeast
# keeps reasoning ON by default (per-request toggle preserved); these are the
# GLOBAL escape hatches, and they OVERRIDE any per-serve-script default:
#   REASONING          on | off | auto   — force thinking on/off for every model
#   REASONING_BUDGET   <int>              — cap thinking tokens (0 = none/immediate
#                                           answer, -1 = unlimited) before the
#                                           model is forced to answer. Tames the
#                                           over-reasoning "MAX" tunes.
# Both empty by default (each model's own default stands). Env overrides:
# $OPENBEAST_REASONING / $OPENBEAST_REASONING_BUDGET.
_ob_word REASONING "${OPENBEAST_REASONING:-$(_ob_conf_value REASONING || true)}" "" REASONING
# on | off | auto, or nothing. Anything else reached llama-server as
# --reasoning <it> and killed it at launch, and the rollback relaunch under the
# same global flag died too ("No healthy model to roll back to").
REASONING="$(printf '%s' "$REASONING" | tr 'A-Z' 'a-z')"
if [[ -n "$REASONING" && ! "$REASONING" =~ ^(on|off|auto)$ ]]; then
  _OB_CONF_PROBLEMS+=("REASONING='$REASONING' is not on, off or auto — ignoring it, each model's own default stands")
  REASONING=""
fi
REASONING_BUDGET="${OPENBEAST_REASONING_BUDGET:-$(_ob_conf_value REASONING_BUDGET || true)}"
# (_OB_CONF_PROBLEMS starts at BIND_HOST, above.)
# ISLAND: beast-island, the RUNTIME counterpart of OFFLINE (agents/island.py,
# docs/BEAST_ISLAND.md). OFFLINE says the box never has a route; ISLAND says
# what to do when the route DISAPPEARS while the stack runs — the power-outage
# case, router dark, rig on its UPS.
#   auto  (default) a watcher probes the internet; after ISLAND_GRACE seconds
#         with no route the web tools answer "offline" at once instead of
#         stalling, and a launch with no route boots islanded
#   force islanded from launch until the stack stops (start.sh --offline)
#   off   no watcher at all
# true/on/yes mean force and false/no/0 mean off, so the boolean spellings
# people reach for do what they say. Anything else warns and means auto.
_ob_is="${OPENBEAST_ISLAND:-$(_ob_conf_value ISLAND || true)}"
_ob_is="${_ob_is%%[[:space:]#]*}"; _ob_is="${_ob_is//[\"\']/}"
case "$(printf '%s' "$_ob_is" | tr 'A-Z' 'a-z')" in
  ""|auto)          ISLAND=auto ;;
  force|true|on|yes|1) ISLAND=force ;;
  off|false|no|0)   ISLAND=off ;;
  *) _OB_CONF_PROBLEMS+=("ISLAND='$_ob_is' is not auto, force or off — using auto")
     ISLAND=auto ;;
esac
unset _ob_is
ISLAND_GRACE="${OPENBEAST_ISLAND_GRACE:-$(_ob_conf_value ISLAND_GRACE || true)}"
ISLAND_GRACE="${ISLAND_GRACE%%[[:space:]#]*}"
[[ "$ISLAND_GRACE" =~ ^[0-9]+$ ]] || ISLAND_GRACE=90
# Space-separated host:port TCP targets, IP literals (a probe that needs DNS
# stalls exactly when it matters). Empty = agents/island.py's defaults. Quotes
# and a trailing `# comment` are dropped (the value itself contains spaces, so
# only a `#` starts a comment here).
ISLAND_PROBES="${OPENBEAST_ISLAND_PROBES:-$(_ob_conf_value ISLAND_PROBES || true)}"
ISLAND_PROBES="${ISLAND_PROBES%%#*}"; ISLAND_PROBES="${ISLAND_PROBES//[\"\']/}"
ISLAND_PROBES="$(printf '%s' "$ISLAND_PROBES" | xargs 2>/dev/null || printf '%s' "$ISLAND_PROBES")"
# Where the island state file lives — ONE answer for the writer (start.sh)
# and every reader (stop/healthcheck/doctor/status here, mcp_server.py via
# the same OPENBEAST_RUN_DIR rule in agents/island.py).
ISLAND_STATE_DIR="${OPENBEAST_RUN_DIR:-$REPO_DIR/.run}"
# Open WebUI's OFFLINE_MODE (docker-compose.yml). ALWAYS derived, never taken
# from the environment: a shell that sourced this file once would otherwise
# pin a stale answer for every later compose call. True when:
#   - OFFLINE=true (a closed-network box), or ISLAND=force (a --offline launch)
#   - a LIVE island watcher says the rig is islanded now or launched islanded
#     (healthcheck.sh --restart re-runs compose mid-outage: a WebUI recreated
#     without OFFLINE_MODE then stalls its boot on Hugging Face downloads)
# start.sh re-decides it after its launch probe and exports the result.
OPENBEAST_WEBUI_OFFLINE=false
if [[ "$OFFLINE" == "true" || "$ISLAND" == "force" ]]; then
  OPENBEAST_WEBUI_OFFLINE=true
# Asked whatever ISLAND says in the conf (as healthcheck/doctor do): a one-off
# `--offline` launch runs a watcher on a box whose conf says ISLAND=off, and
# the watchdog's healthcheck does not inherit that launch's OPENBEAST_ISLAND.
# A file with no live watcher behind it reads as not islanded anyway.
elif [[ -f "$ISLAND_STATE_DIR/island.json" ]] \
     && [[ "$(OPENBEAST_RUN_DIR="$ISLAND_STATE_DIR" python3 "$REPO_DIR/agents/island.py" status --webui-offline 2>/dev/null || true)" == "true" ]]; then
  OPENBEAST_WEBUI_OFFLINE=true
fi
export OPENBEAST_WEBUI_OFFLINE
# An integer or nothing. `REASONING_BUDGET=lots` (or `4096  # cap`, which
# arrived whole) went to llama-server as --reasoning-budget and killed it at
# launch, reported only as the generic "llama-server exited".
REASONING_BUDGET="${REASONING_BUDGET%%[[:space:]#]*}"
if [[ -n "$REASONING_BUDGET" && ! "$REASONING_BUDGET" =~ ^-?[0-9]+$ ]]; then
  _OB_CONF_PROBLEMS+=("REASONING_BUDGET='$REASONING_BUDGET' is not an integer (thinking tokens; 0 = none, -1 = unlimited) — ignoring it, each model's own default stands")
  REASONING_BUDGET=""
fi
# How long a model may take to LOAD (seconds) before the load counts as
# failed: start.sh's launch deadline AND the watchdog's bound on "Loading
# model" (healthcheck.sh). It was env-only (OPENBEAST_LLAMA_LOAD_GRACE), and
# openbeast-watchdog.service has no environment, so a raised grace reached
# the supervisor (start.sh -d forwards OPENBEAST_*) but not the watchdog,
# which then shot a slow load at 900 s. As a conf key both read the same
# value; the env var still wins. A whole number of seconds, default 900.
LLAMA_LOAD_GRACE="${OPENBEAST_LLAMA_LOAD_GRACE:-$(_ob_conf_value LLAMA_LOAD_GRACE || true)}"
LLAMA_LOAD_GRACE="${LLAMA_LOAD_GRACE%%[[:space:]#]*}"
if [[ -n "$LLAMA_LOAD_GRACE" && ! "$LLAMA_LOAD_GRACE" =~ ^[0-9]+$ ]]; then
  _OB_CONF_PROBLEMS+=("LLAMA_LOAD_GRACE='$LLAMA_LOAD_GRACE' is not a whole number of seconds — using 900")
  LLAMA_LOAD_GRACE=""
fi
LLAMA_LOAD_GRACE="${LLAMA_LOAD_GRACE:-900}"
# Host-RAM prompt cache (serve.sh hands it to llama-server), integer MiB:
#   empty / auto = automatic (serve.sh sizes it to this machine's RAM),
#   0     = the server's own default, N = exactly N MiB, -1 = no limit.
# The same values serve.sh takes and openbeast.conf.example documents: `auto`
# and `-1` used to be reported here as "not a whole number — ignoring it"
# while serve.sh went on to apply them.
# Env override: $OPENBEAST_PROMPT_CACHE_RAM_MB — not a plain inherited
# PROMPT_CACHE_RAM_MB, which is dropped like any other stale export.
# Exported only when set, so "unset" still means "automatic" to whatever
# serve.sh runs under.
PROMPT_CACHE_RAM_MB="${OPENBEAST_PROMPT_CACHE_RAM_MB:-$(_ob_conf_value PROMPT_CACHE_RAM_MB || true)}"
PROMPT_CACHE_RAM_MB="${PROMPT_CACHE_RAM_MB%%[[:space:]#]*}"
if [[ -n "$PROMPT_CACHE_RAM_MB" && ! "$PROMPT_CACHE_RAM_MB" =~ ^(auto|-1|[0-9]+)$ ]]; then
  _OB_CONF_PROBLEMS+=("PROMPT_CACHE_RAM_MB='$PROMPT_CACHE_RAM_MB' is not a whole number of MiB (or auto, 0, -1) — ignoring it, the prompt cache is sized automatically")
  PROMPT_CACHE_RAM_MB=""
fi
if [[ -n "$PROMPT_CACHE_RAM_MB" ]]; then
  export PROMPT_CACHE_RAM_MB
else
  export -n PROMPT_CACHE_RAM_MB 2>/dev/null || true
fi
# Agent-spawn router (docs/RESEARCH_FINDINGS §8-11): opt-in proxy that reliably
# turns "spawn a background agent" requests into real agents. Off by default.
# When on, start.sh runs agents/router.py on ROUTER_PORT in front of
# llama-server (8080), and the human frontends (WebUI/OpenCode) point at it;
# evals and spawned agents keep hitting 8080 directly (never routed).
AGENT_ROUTER="$(_ob_bool "${OPENBEAST_AGENT_ROUTER:-$(_ob_conf_value AGENT_ROUTER || true)}" false AGENT_ROUTER)"
ROUTER_PORT="${OPENBEAST_ROUTER_PORT:-$(_ob_conf_value ROUTER_PORT || echo 8088)}"
# Router spawn-gate identity policy (docs/RBAC_PLAN.md): the router only runs
# its spawn path for admin turns — the role comes from the plain
# X-OpenWebUI-User-Role header, or, in signed-identity mode
# (IDENTITY_JWT_SECRET set), ONLY from the verified X-OpenWebUI-User-Jwt. A
# turn with NO identity fails CLOSED on its own whenever WEBUI_AUTH=true or
# IDENTITY_JWT_SECRET is set (agents/router.py REQUIRE_IDENTITY); `true`
# here forces fail-closed on every other rig too. The `false` default only
# matters on a single-user, auth-off rig, which sends no identity at all.
# Exported so start.sh's router process inherits it.
ROUTER_REQUIRE_IDENTITY="$(_ob_bool "$(_ob_src ROUTER_REQUIRE_IDENTITY || true)" false ROUTER_REQUIRE_IDENTITY)"
_ob_derive ROUTER_REQUIRE_IDENTITY "$ROUTER_REQUIRE_IDENTITY"
# Kernel-level sandbox wrapper for the model's bash tool (docs/SANDBOXING.md).
# agents/tools.py reads OPENBEAST_BASH_WRAPPER per-call; forward the conf key
# only when non-empty (an exported empty string would still count as "set").
_BASH_WRAPPER="$(_ob_src BASH_WRAPPER || true)"
if [[ -n "$_BASH_WRAPPER" ]]; then
  _ob_derive BASH_WRAPPER "$_BASH_WRAPPER"
else
  _ob_underive BASH_WRAPPER
fi
# ── AGENT_PROFILE: a named set of daily-agent switches ─────────────────────
#   AGENT_PROFILE  (env OPENBEAST_AGENT_PROFILE)  default empty (none)
#       Each name is an alias for one internal switch table (_ob_profile_set);
#       today all four names map to the same table, "t2", the switches of
#       v5-thinking-first arm T2:
#         INFERENCE_THINKING=on   AGENT_MAX_TOKENS=8192   AGENT_ACT_NUDGE=1
#         BEAST_ASSIST=1          DIAG_EDIT_HINT=1        AGENT_VERIFY_DONE=1
#         AGENT_ENV_BLOCK=1       AGENT_WALL_WARN=1       LANG_PACK_VARIANT=v3
#       deepseek-best = T2 on the Spark pair. First measured on
#         DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw), now the
#         pair's rollback: board row DS-T2, 65/71, SCORE 94.9, 2026-11-19,
#         single seed. Since 2026-12-20 it is the setup of the pair's default,
#         DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw); that
#         reading is the spark-pair entry of evals/boards/v5/board.json
#         "defaults" (not copied here: it moves with each recipe revision).
#         docs/SPARK_HYDRA.md "DeepSeek best configuration".
#       qwen38-best   = T2 on Qwen3.8 27B Uncensored MTP Q5_K_M (llama.cpp),
#         an earlier RTX 5090 default, one stream (arm Q_T2): 51/71 scored,
#         SCORE 75.0 (52/71, 75.6 before the 2026-11-25 integrity rescan),
#         board row Q38U-T2, 2026-11-23, single seed, against
#         39/71 (SCORE 63.3) for its bare L0 baseline (row Q38U-L0; that pair
#         also crosses harness10 -> harness9). The rig's default setup
#         2026-11-23 to 2026-11-24 (docs/MODELS.md; report
#         docs/reports/V5_QWEN38_RTX5090-2026-11-22.md §6). The fallback
#         and rollback path since 2026-11-24.
#       inkling-best  = T2 on Inkling 2 Mini (Basalt NVFP4-MX8), the setup of
#         the RTX 5090 default from 2026-11-24 to 2026-12-14 and of its
#         rollback and speed profile since: from 2026-11-25 on SC117's abliterated pack
#         (profile inkling2-mini-sc117, row INK-T2-SC117, 51/71; Max,
#         DECISIONS-2026-11-25 §7), before it on the stock pack (2026-11-24,
#         DECISIONS-2026-11-24 §10),
#         one stream (campaign arm I_T2_stock): 53/71 scored, SCORE 78.2,
#         board row INK-T2-STOCK, 2026-11-24, single seed; level with
#         qwen38-best's Q38U-T2 on the 65 units both measured cleanly (−2,
#         p 0.69). Served by scripts/engines/basalt.sh, profile
#         inkling2-mini-stock (docs/MODELS.md; report
#         docs/reports/V5_INKLING2_MINI_RTX5090-2026-11-24.md §10).
#       qwen4-best    = T2 on Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G
#         GGUF) on llama.cpp, the RTX 5090 default since 2026-12-14 (Max,
#         docs/reports/DECISIONS-2026-12-14.md), one stream (campaign arm
#         Q4_T2): board row Q4-T2, 54/71 raw, 53 scored, SCORE 75.8,
#         2026-12-06, harness9; the same arm on harness11 is row Q4-T2-H11,
#         54/71, SCORE 78.0, 2026-12-08, the row the board default names.
#         Single seeds; the seed replicate Q4-T2-S1 read 57/71. Served by
#         scripts/serve-qwen4-35b-a3b-abl-mix33g.sh (docs/MODELS.md; report
#         docs/reports/V5_QWEN4_RTX5090-2026-12-06.md). inkling-best is now
#         the setup of the rollback and speed profile (inkling2-mini-sc117).
#       A profile supplies a DEFAULT for each key; the key set explicitly
#       (env OPENBEAST_<KEY>, then its own openbeast.conf line) always wins.
#       none / empty = no profile. Anything else is reported (ob_conf_lint)
#       and ignored. Which of these act on a DAILY agent, and which only do
#       anything inside an eval: openbeast.conf.example, AGENT_PROFILE.
#       A new model whose best row is T2 gets an alias here; a model whose
#       best setup differs gets its own table in _ob_profile_value.
# Read before the keys it feeds (BEAST_ASSIST just below, INFERENCE_THINKING
# further down). Never exported: only the keys it resolves are.
_OB_AGENT_PROFILES="deepseek-best qwen38-best inkling-best qwen4-best"   # the names; keep in step with _ob_profile_set
# _ob_profile_set NAME — the internal switch table NAME aliases, or fail.
_ob_profile_set() {
  case "$1" in
    deepseek-best|qwen38-best|inkling-best|qwen4-best) printf 't2\n' ;;
    *) return 1 ;;
  esac
}
AGENT_PROFILE="${OPENBEAST_AGENT_PROFILE:-$(_ob_conf_value AGENT_PROFILE || true)}"
AGENT_PROFILE="${AGENT_PROFILE%%[[:space:]#]*}"; AGENT_PROFILE="${AGENT_PROFILE//[\"\']/}"
AGENT_PROFILE="$(printf '%s' "$AGENT_PROFILE" | tr 'A-Z' 'a-z')"
if [[ "$AGENT_PROFILE" == none ]]; then
  AGENT_PROFILE=""
elif [[ -n "$AGENT_PROFILE" ]] && ! _ob_profile_set "$AGENT_PROFILE" >/dev/null; then
  _OB_CONF_PROBLEMS+=("AGENT_PROFILE='$AGENT_PROFILE' is not one of: $_OB_AGENT_PROFILES, none — ignoring it (no profile)")
  AGENT_PROFILE=""
fi
# _ob_profile_value KEY — the profile's value for an openbeast.conf KEY, or fail.
_ob_profile_value() {
  local _ob_set
  _ob_set="$(_ob_profile_set "$AGENT_PROFILE")" || return 1
  # Serving defaults that belong to one profile NAME, not its switch table:
  # GATE_DEFAULT_MAX_TOKENS is beast-gate's reply cap for requests that set
  # none, needed on the Spark pair (TensorFold reserves a request's reply
  # budget in the shared KV pool; 32,768 when the request names none) and
  # nowhere else, so the RTX 5090 profiles (qwen38-best, inkling-best, qwen4-best) leave
  # the gate's default off. 8192 = T2's AGENT_MAX_TOKENS (docs/SPARK_HYDRA.md
  # "beast-gate's default max_tokens").
  case "$AGENT_PROFILE:$1" in
    deepseek-best:GATE_DEFAULT_MAX_TOKENS) printf '8192\n'; return 0 ;;
    *:GATE_DEFAULT_MAX_TOKENS) return 1 ;;
  esac
  case "$_ob_set:$1" in
    t2:INFERENCE_THINKING) printf 'on\n' ;;
    t2:AGENT_MAX_TOKENS)   printf '8192\n' ;;
    t2:LANG_PACK_VARIANT)  printf 'v3\n' ;;
    t2:BEAST_ASSIST|t2:DIAG_EDIT_HINT|t2:AGENT_VERIFY_DONE \
      |t2:AGENT_ACT_NUDGE|t2:AGENT_ENV_BLOCK|t2:AGENT_WALL_WARN)
      printf '1\n' ;;
    *) return 1 ;;
  esac
}
# beast-assist (compiler feedback in the agent loop, docs/FEATURES.md).
# agents/tools.py reads BEAST_ASSIST per-call; forward the conf key only
# when non-empty, same pattern as BASH_WRAPPER above. Eval arms override
# this explicitly per-cell (run_eval pins both spellings), so a rig-wide
# enable never leaks into diag-OFF baselines. AGENT_PROFILE supplies it when
# neither the env nor the conf does.
_BEAST_ASSIST="${BEAST_ASSIST:-$(_ob_conf_value BEAST_ASSIST || _ob_profile_value BEAST_ASSIST || true)}"
if [[ -n "$_BEAST_ASSIST" ]]; then
  export BEAST_ASSIST="$_BEAST_ASSIST"
fi
# beast-lang escalation (docs/BEAST_LANG_PLAN.md §7 P4): attach the
# toolchain-confirmed fix to a failing check. agents/tools.py reads
# BEAST_ESCALATE per-call and compares against exactly "1", so the conf value
# goes through _ob_bool and is exported canonically as 1/0 — `true`, `yes` or
# `1   # on` would otherwise be silently OFF. Forwarded only when set, like
# BEAST_ASSIST; eval arms pin both spellings per cell. It rides inside the
# beast-assist block, so on without BEAST_ASSIST=1 does nothing: say so.
_BEAST_ESCALATE="${BEAST_ESCALATE:-$(_ob_conf_value BEAST_ESCALATE || true)}"
if [[ -n "$_BEAST_ESCALATE" ]]; then
  if [[ "$(_ob_bool "$_BEAST_ESCALATE" false BEAST_ESCALATE)" == "true" ]]; then
    export BEAST_ESCALATE=1
    # Test what agents/tools.diagnostics_enabled() reads — the forwarded
    # BEAST_ASSIST (or OPENBEAST_DIAGNOSTICS), whitespace-stripped, equal to
    # exactly "1" — NOT _ob_bool: BEAST_ASSIST is forwarded verbatim, so
    # `BEAST_ASSIST=true` passed _ob_bool while the checker stayed off, and
    # this warning went quiet for exactly the case it exists to catch.
    _ob_assist="${BEAST_ASSIST:-}"; _ob_diag="${OPENBEAST_DIAGNOSTICS:-}"
    _ob_assist="${_ob_assist#"${_ob_assist%%[![:space:]]*}"}"; _ob_assist="${_ob_assist%"${_ob_assist##*[![:space:]]}"}"
    _ob_diag="${_ob_diag#"${_ob_diag%%[![:space:]]*}"}"; _ob_diag="${_ob_diag%"${_ob_diag##*[![:space:]]}"}"
    if [[ "$_ob_assist" != "1" && "$_ob_diag" != "1" ]]; then
      echo "WARNING: BEAST_ESCALATE=1 has no effect without BEAST_ASSIST=1 (the card rides inside the checker's verdict; BEAST_ASSIST is '${BEAST_ASSIST:-}', and only exactly 1 turns the checker on)." >&2
    fi
    unset _ob_assist _ob_diag
  else
    export BEAST_ESCALATE=0
  fi
fi
# ── Daily-agent switches (agents/runner.py, agents/tools.py) ────────────────
# Each is read per run (runner) or per call (tools) from the PROCESS env, and
# compares against exactly "1"; nothing used to forward them from
# openbeast.conf, so they existed only for evals. Each conf key below goes
# through _ob_bool and is exported canonically as 1/0 under its OPENBEAST_
# name, to the tool server, beast-chat and every agent they start (env
# OPENBEAST_<KEY> > openbeast.conf > AGENT_PROFILE; nothing set = nothing
# exported, so the runner's own defaults stand). _ob_derive records what
# came from here, so a re-source (start.sh -d's daemon) re-reads the conf.
#   AGENT_ACT_NUDGE    -> OPENBEAST_AGENT_ACT_NUDGE    act after idle turns (T2)
#   AGENT_VERIFY_DONE  -> OPENBEAST_AGENT_VERIFY_DONE  G9 test-before-done
#   AGENT_ENV_BLOCK    -> OPENBEAST_AGENT_ENV_BLOCK    G22 first-turn env block
#   AGENT_WALL_WARN    -> OPENBEAST_AGENT_WALL_WARN    G23 wall-clock notices
#   DIAG_EDIT_HINT     -> OPENBEAST_DIAG_EDIT_HINT     G13 edit, don't rewrite
#   AGENT_FORCE_ACT    -> OPENBEAST_AGENT_FORCE_ACT    harness10: thinking-off act
#                         turn after 2 capped thinking turns (env
#                         OPENBEAST_AGENT_FORCE_ACT_AFTER sets the 2)
#   AGENT_DONE_VERIFIED -> OPENBEAST_AGENT_DONE_VERIFIED harness10: "done when
#                         verified" system-prompt line
#   AGENT_ALGO_LINES   -> OPENBEAST_AGENT_ALGO_LINES   harness10: planning lines
# Eval runs set every one of these per arm (evals/campaigns/*.json), and a
# plain run_eval.py records the ambient ones in its cache key (agent_switches),
# so an export here never silently changes a measured row.
for _ob_k in AGENT_ACT_NUDGE AGENT_VERIFY_DONE AGENT_ENV_BLOCK AGENT_WALL_WARN DIAG_EDIT_HINT \
    AGENT_FORCE_ACT AGENT_DONE_VERIFIED AGENT_ALGO_LINES; do
  _ob_from_env=0
  if _ob_raw="$(_ob_override "$_ob_k")"; then
    _ob_from_env=1
  else
    _ob_raw="$(_ob_conf_value "$_ob_k" || _ob_profile_value "$_ob_k" || true)"
  fi
  if [[ -n "$_ob_raw" ]]; then
    if [[ "$(_ob_bool "$_ob_raw" false "$_ob_k")" == "true" ]]; then
      _ob_derive "$_ob_k" 1 "$_ob_from_env"
    else
      _ob_derive "$_ob_k" 0 "$_ob_from_env"
    fi
  else
    _ob_underive "$_ob_k"
  fi
done
unset _ob_k _ob_raw _ob_from_env
# AGENT_MAX_TOKENS: agents/runner.py reads the conf key itself (env
# OPENBEAST_AGENT_MAX_TOKENS first), so only a PROFILE value is exported here,
# and only when neither the env nor the conf names one. beast-chat passes it
# through its secret scrub by name (the name holds "TOKEN"; it is a count).
if ! _ob_override AGENT_MAX_TOKENS >/dev/null; then
  if [[ -z "$(_ob_conf_value AGENT_MAX_TOKENS || true)" ]] \
     && _ob_v="$(_ob_profile_value AGENT_MAX_TOKENS)"; then
    _ob_derive AGENT_MAX_TOKENS "$_ob_v" 0
  else
    _ob_underive AGENT_MAX_TOKENS
  fi
fi
unset _ob_v
# LANG_PACK_VARIANT: which zig awareness pack production agents get
# (agents/lang/pack_context.py; LANG_PACK_CONTEXT and LANG_PACKS still decide
# WHETHER one is served). v1 = the default measured pack, v3 = the pack arm T2
# measured. pack_context reads the env, else the conf; the profile's value
# reaches it through this export. Keep _OB_PACK_VARIANTS equal to
# pack_context.PRODUCTION_VARIANTS (a test pins the two).
_OB_PACK_VARIANTS="v1 v3"
_ob_from_env=0
if _ob_pv="$(_ob_override LANG_PACK_VARIANT)"; then
  _ob_from_env=1
else
  _ob_pv="$(_ob_conf_value LANG_PACK_VARIANT || _ob_profile_value LANG_PACK_VARIANT || true)"
fi
_ob_pv="${_ob_pv%%[[:space:]#]*}"; _ob_pv="${_ob_pv//[\"\']/}"
_ob_pv="$(printf '%s' "$_ob_pv" | tr 'A-Z' 'a-z')"
if [[ -n "$_ob_pv" && " $_OB_PACK_VARIANTS " != *" $_ob_pv "* ]]; then
  _OB_CONF_PROBLEMS+=("LANG_PACK_VARIANT='$_ob_pv' is not one of: $_OB_PACK_VARIANTS — agents get no awareness pack until it is")
fi
if [[ -n "$_ob_pv" ]]; then
  _ob_derive LANG_PACK_VARIANT "$_ob_pv" "$_ob_from_env"
else
  _ob_underive LANG_PACK_VARIANT
fi
unset _ob_pv _ob_from_env
# Model supply chain: check the weight about to be served against
# scripts/weights.registry. warn (default) | strict (refuse) | off.
_ob_word WEIGHT_ENFORCE "${OPENBEAST_WEIGHT_ENFORCE:-$(_ob_conf_value WEIGHT_ENFORCE || true)}" warn WEIGHT_ENFORCE
WEIGHT_ENFORCE="$(printf '%s' "$WEIGHT_ENFORCE" | tr 'A-Z' 'a-z')"
case "$WEIGHT_ENFORCE" in
  warn|strict|off) ;;
  # Fail CLOSED on anything that still says strict (`strict,` `strictly`):
  # the operator asked for the refusal, so a misspelling must not drop it.
  strict*)
    _OB_CONF_PROBLEMS+=("WEIGHT_ENFORCE='$WEIGHT_ENFORCE' is not warn, strict or off — reading it as strict")
    WEIGHT_ENFORCE=strict ;;
  *)
    _OB_CONF_PROBLEMS+=("WEIGHT_ENFORCE='$WEIGHT_ENFORCE' is not warn, strict or off — serve.sh will use warn") ;;
esac
export WEIGHT_ENFORCE
# fetch() blocks Tailscale CGNAT (100.64.0.0/10) targets by default — pinned
# explicitly in agents/tools.py because CPython's is_private classification of
# that range changed across versions. Opt in (true) when the model should fetch
# from tailnet hosts. Forwarded only when non-empty, same as BASH_WRAPPER.
_FETCH_ALLOW_TAILNET="$(_ob_src FETCH_ALLOW_TAILNET || true)"
if [[ -n "$_FETCH_ALLOW_TAILNET" ]]; then
  _ob_derive FETCH_ALLOW_TAILNET "$(_ob_bool "$_FETCH_ALLOW_TAILNET" false FETCH_ALLOW_TAILNET)"
else
  _ob_underive FETCH_ALLOW_TAILNET
fi
unset _FETCH_ALLOW_TAILNET
# beast-gate: the identity-aware inference edge (agents/edge.py, docs/BEAST_SLOT.md).
# Opt-in. When true, start.sh runs it on EDGE_PORT and setup-tailscale.sh
# publishes :8443 at IT instead of raw llama-server — remote clients then get
# per-device keys, a path allowlist, rate limits, and an inference audit. The
# local command center is untouched either way.
EDGE_GATE="$(_ob_bool "${OPENBEAST_EDGE_GATE:-$(_ob_conf_value EDGE_GATE || true)}" false EDGE_GATE)"
_ob_ep="$(_ob_src EDGE_PORT || true)"
if [[ -z "${_ob_ep%%[[:space:]#]*}" ]]; then
  EDGE_PORT=8090
elif ! EDGE_PORT="$(_ob_num "$_ob_ep" port)"; then
  _OB_CONF_PROBLEMS+=("EDGE_PORT='$_ob_ep' is not a port (1-65535) — using 8090")
  EDGE_PORT=8090
fi
unset _ob_ep
export EDGE_GATE EDGE_PORT
_ob_derive EDGE_PORT "$EDGE_PORT"
# beast-diffusion's page (docs/BEAST_DIFFUSION.md): start.sh makes sure it is
# running, engine or no engine, so what was made stays viewable while the card
# serves an LLM. auto (default) = on a host where beast-diffusion was set up
# ($BEAST_VIDEO_HOME, ~/beast-video, exists); true = everywhere; false = never.
# The page is not a child of the stack: ./stop.sh leaves it up.
BEAST_DIFFUSION_PAGE="${OPENBEAST_BEAST_DIFFUSION_PAGE:-$(_ob_conf_value BEAST_DIFFUSION_PAGE || echo auto)}"
BEAST_DIFFUSION_PAGE="${BEAST_DIFFUSION_PAGE%%[[:space:]#]*}"
case "$(printf '%s' "$BEAST_DIFFUSION_PAGE" | tr 'A-Z' 'a-z')" in
  true|yes|1|on) BEAST_DIFFUSION_PAGE=true ;;
  false|no|0|off) BEAST_DIFFUSION_PAGE=false ;;
  *) BEAST_DIFFUSION_PAGE=auto ;;
esac
export BEAST_DIFFUSION_PAGE

# beast-artifact: a durable URL for anything the model renders (docs/BEAST_ARTIFACT_PLAN.md).
# Opt-in. When true, start.sh runs agents/artifact_server.py on ARTIFACT_PORT
# (loopback) and setup-tailscale.sh --publish-artifact mounts it at :8446 so
# pages open on a phone. The server SERVES the pages; it is not the publish
# path for the MCP/WebUI tools — publish_artifact/list_artifacts call the
# store (agents/artifact.py) in process. scripts/artifact.sh is what talks to
# it over loopback, with a proof-of-locality token on write verbs (the same
# idiom beast-gate uses).
BEAST_ARTIFACT="$(_ob_bool "${OPENBEAST_BEAST_ARTIFACT:-$(_ob_conf_value BEAST_ARTIFACT || true)}" false BEAST_ARTIFACT)"
ARTIFACT_PORT="$(_ob_src ARTIFACT_PORT || echo 3004)"
export BEAST_ARTIFACT ARTIFACT_PORT
_ob_derive ARTIFACT_PORT "$ARTIFACT_PORT"
# The public base of every artifact URL. Normally UNSET: agents/artifact.py
# then asks `tailscale serve` for the name it publishes :8446 under, and falls
# back to http://localhost:<ARTIFACT_PORT>. Set it only behind a proxy of your
# own. Exported only when non-empty, so "unset" still means "detect".
_ARTIFACT_BASE_URL="$(_ob_src ARTIFACT_BASE_URL || true)"
if [[ -n "$_ARTIFACT_BASE_URL" ]]; then
  _ob_derive ARTIFACT_BASE_URL "$_ARTIFACT_BASE_URL"
else
  _ob_underive ARTIFACT_BASE_URL
fi
unset _ARTIFACT_BASE_URL
# Tailnet logins allowed to READ the gallery. Empty = fall back to
# CHAT_OPERATORS (beast-chat's list). Only exported when non-empty, same
# discipline as the keys above: an exported empty string reads as "configured
# but nobody allowed" to the server instead of "not configured".
_ARTIFACT_OPERATORS="$(_ob_src ARTIFACT_OPERATORS || true)"
if [[ -n "$_ARTIFACT_OPERATORS" ]]; then
  _ob_derive ARTIFACT_OPERATORS "$_ARTIFACT_OPERATORS"
else
  _ob_underive ARTIFACT_OPERATORS
fi
# Where beast-artifact honours the Tailscale-User-Login header — the same
# switch as CHAT_LOGIN_FROM below, for the gallery (docs/BEAST_ARTIFACT.md).
# `loopback` (default) trusts any peer on this host, host-network containers
# included. `unix` trusts it only on ARTIFACT_SOCKET, a 0600 socket
# `tailscale serve` proxies :8446 to (setup-tailscale.sh --publish-artifact
# follows this key). Exported only when `unix`.
#
# _ob_login_from KEY — set KEY (CHAT_LOGIN_FROM or ARTIFACT_LOGIN_FROM) to
# loopback or unix. One word (_ob_word), lowercased: `CHAT_LOGIN_FROM=unix
# # harden` used to arrive as "unix   # harden", match nothing and fall back
# to loopback, the WEAKER trust mode, so the operator's hardening was undone
# with only a stderr line (review U072-1). Fails CLOSED like WEIGHT_ENFORCE
# strict*: anything that still says unix (`unix,`, `unix-socket`) is read as
# unix; any other value is reported (ob_conf_lint, doctor rows) and read as
# loopback, the default.
_ob_login_from() {
  local _lf
  _ob_word _lf "$(_ob_src "$1" || true)" loopback "$1"
  _lf="$(printf '%s' "$_lf" | tr '[:upper:]' '[:lower:]')"
  case "$_lf" in
    loopback|unix) ;;
    unix*)
      _OB_CONF_PROBLEMS+=("$1='$_lf' is not loopback or unix — reading it as unix")
      _lf=unix ;;
    *)
      _OB_CONF_PROBLEMS+=("$1='$_lf' is not loopback or unix — using loopback")
      _lf=loopback ;;
  esac
  printf -v "$1" '%s' "$_lf"
}
_ob_login_from ARTIFACT_LOGIN_FROM
ARTIFACT_SOCKET="$(_ob_src ARTIFACT_SOCKET || true)"
if [[ "$ARTIFACT_LOGIN_FROM" == unix ]]; then
  ARTIFACT_SOCKET="$(_ob_repo_path "$ARTIFACT_SOCKET" .run/artifact.sock)"
  _ob_sock_len_warn ARTIFACT_SOCKET "$ARTIFACT_SOCKET"
  _ob_derive ARTIFACT_LOGIN_FROM unix
  _ob_derive ARTIFACT_SOCKET "$ARTIFACT_SOCKET"
else
  _ob_underive ARTIFACT_LOGIN_FROM
  _ob_underive ARTIFACT_SOCKET
fi
# Per-device admission control (llama-server's own queue is unbounded).
# Numbers only (_ob_edge_num): a typo is reported and the gate's default used.
_ob_edge_num EDGE_RATE_LIMIT int "a whole number of requests per minute (>= 1)" 120
_ob_edge_num EDGE_MAX_INFLIGHT int "a whole number of streams (>= 1)" "INFERENCE_SLOTS, else 2"
# Fail-closed by default: with no device to match, remote callers are refused
# rather than served anonymously (the 2026-07-17 RBAC lesson). The opt-out
# covers ONLY a rig that has never had a registry: once .run/clients.json
# exists — emptied by `clients.sh remove`, or unreadable — the gate ignores
# it and answers 401.
_EDGE_ANON="$(_ob_src EDGE_ALLOW_ANON || true)"
if [[ -n "$_EDGE_ANON" ]]; then
  _ob_derive EDGE_ALLOW_ANON "$(_ob_bool "$_EDGE_ANON" false EDGE_ALLOW_ANON)"
else
  _ob_underive EDGE_ALLOW_ANON
fi
unset _EDGE_ANON
# Largest request body the gate accepts, in bytes (the gate's own default is
# 8 MiB). Exported only when set, like the limits above.
_ob_edge_num EDGE_MAX_BODY int "a whole number of bytes (>= 1)" "8 MiB"
# Gate -> upstream deadlines, in seconds (gate defaults: read 600, connect
# 10). The gate's 504 tells operators to raise EDGE_READ_TIMEOUT, so it has
# to be settable here, not only by exporting the variable by hand.
# Plain seconds: `10m` is not one (write 600).
_ob_edge_num EDGE_READ_TIMEOUT dec "a number of seconds (> 0, e.g. 600)" "600 s"
_ob_edge_num EDGE_CONNECT_TIMEOUT dec "a number of seconds (> 0, e.g. 10)" "10 s"
# Inline media only by default: the gate answers 400 for an image/audio/video
# part that names a URL, because llama-server would fetch it from inside the
# rig (SSRF for a remote device). true forwards such parts again.
_EDGE_MEDIA="$(_ob_src EDGE_ALLOW_MEDIA_URLS || true)"
if [[ -n "$_EDGE_MEDIA" ]]; then
  _ob_derive EDGE_ALLOW_MEDIA_URLS "$(_ob_bool "$_EDGE_MEDIA" false EDGE_ALLOW_MEDIA_URLS)"
else
  _ob_underive EDGE_ALLOW_MEDIA_URLS
fi
unset _EDGE_MEDIA
# beast-chat — the operator console for this rig's own sessions
# (agents/chat_server.py, docs/BEAST_CHAT.md). Opt-in. When true, start.sh
# runs it on CHAT_PORT bound to loopback, and setup-tailscale.sh --publish-chat
# maps :8445 at it so a phone on the tailnet can watch and steer agents and
# jobs. CHAT_OPERATORS is the READ allowlist: a comma-separated list of
# tailnet logins (the Tailscale-User-Login that `tailscale serve` injects);
# anything not listed gets 404, never 403 — the beast-gate convention. Left
# EMPTY the allowlist is not enforced at all: every login on your tailnet can
# READ every session. That is the single-operator default and it is fine on a
# tailnet you own outright — set it the moment a device you don't own joins.
# WRITING (send a message, stop a session, start an agent) additionally needs
# a chat-scoped device key: ./scripts/clients.sh enroll phone --scope chat.
BEAST_CHAT="$(_ob_bool "$(_ob_src BEAST_CHAT || true)" false BEAST_CHAT)"
CHAT_PORT="$(_ob_src CHAT_PORT || echo 3003)"
CHAT_OPERATORS="$(_ob_src CHAT_OPERATORS || true)"
_ob_derive BEAST_CHAT "$BEAST_CHAT"
_ob_derive CHAT_PORT "$CHAT_PORT"
# Same export discipline as the keys above: only when non-empty, so the chat
# server can tell "no allowlist configured" from "an allowlist of nobody".
if [[ -n "$CHAT_OPERATORS" ]]; then
  _ob_derive CHAT_OPERATORS "$CHAT_OPERATORS"
else
  _ob_underive CHAT_OPERATORS
fi
# Where beast-chat honours the Tailscale-User-Login header (docs/BEAST_CHAT.md).
# `loopback` (default) trusts any 127.0.0.1 peer — including code inside a
# host-network container. `unix` trusts it only on CHAT_SOCKET, a 0600 socket
# `tailscale serve` proxies to (setup-tailscale.sh --chat follows this key).
# Exported only when `unix`, so the default leaves the environment unchanged.
# One word, fails closed on unix*: _ob_login_from, above.
_ob_login_from CHAT_LOGIN_FROM
CHAT_SOCKET="$(_ob_src CHAT_SOCKET || true)"
if [[ "$CHAT_LOGIN_FROM" == unix ]]; then
  # ABSOLUTE, ~ expanded: the same string goes to chat_server (which binds
  # it from its own cwd) and to tailscaled (`unix:<path>`, resolved from
  # ITS cwd — or not at all for a literal ~). A relative or ~ value meant
  # two different files and a 502 console.
  CHAT_SOCKET="$(_ob_repo_path "$CHAT_SOCKET" .run/chat.sock)"
  _ob_sock_len_warn CHAT_SOCKET "$CHAT_SOCKET"
  _ob_derive CHAT_LOGIN_FROM unix
  _ob_derive CHAT_SOCKET "$CHAT_SOCKET"
else
  _ob_underive CHAT_LOGIN_FROM
  _ob_underive CHAT_SOCKET
fi
# beast-chat push notifications (openbeast.conf.example § beast-chat). The
# chat server reads OPENBEAST_CHAT_NOTIFY_URL / _ON / _TOKEN_FILE. ON always
# carries a value; the token file is a PATH (a leading ~/ expanded), never the
# token, and is exported only when set.
#
# The URL is NOT exported. With ntfy's default read-write access the topic in
# it IS the credential, and the name matches none of the secret filters
# (*KEY*/*SECRET*/*PASSWORD*/*TOKEN*): exported here it rode `./start.sh -d`'s
# `systemd-run --setenv=` onto argv and into the unit environment, and reached
# every model-authored bash command through tools._scrubbed_env (review
# 2026-09-30). It stays a plain shell variable; ob_exec_chat_server hands it to
# the chat server's process ALONE. An env override is honoured once, then
# removed from the environment so nothing this shell starts inherits it.
if [[ -n "${OPENBEAST_CHAT_NOTIFY_URL:-}" ]]; then
  _OB_NOTIFY_URL_ENV="$OPENBEAST_CHAT_NOTIFY_URL"
fi
unset OPENBEAST_CHAT_NOTIFY_URL
export -n CHAT_NOTIFY_URL 2>/dev/null || true
CHAT_NOTIFY_URL="${_OB_NOTIFY_URL_ENV:-$(_ob_conf_value CHAT_NOTIFY_URL || true)}"
CHAT_NOTIFY_ON="$(_ob_src CHAT_NOTIFY_ON || echo failed,lost,done)"
CHAT_NOTIFY_TOKEN_FILE="$(_ob_src CHAT_NOTIFY_TOKEN_FILE || true)"
[[ "$CHAT_NOTIFY_TOKEN_FILE" == "~/"* ]] && CHAT_NOTIFY_TOKEN_FILE="$HOME/${CHAT_NOTIFY_TOKEN_FILE#\~/}"
_ob_derive CHAT_NOTIFY_ON "$CHAT_NOTIFY_ON"
if [[ -n "$CHAT_NOTIFY_TOKEN_FILE" ]]; then
  _ob_derive CHAT_NOTIFY_TOKEN_FILE "$CHAT_NOTIFY_TOKEN_FILE"
else
  _ob_underive CHAT_NOTIFY_TOKEN_FILE
fi

# The console URL a notification's deep link opens (chat_server reads
# OPENBEAST_CHAT_PUBLIC_URL). Unset = detect the :8445 name from `tailscale
# serve status`. Not a secret; exported only when set, so unset stays "detect".
CHAT_PUBLIC_URL="$(_ob_src CHAT_PUBLIC_URL || true)"
if [[ -n "$CHAT_PUBLIC_URL" ]]; then
  _ob_derive CHAT_PUBLIC_URL "$CHAT_PUBLIC_URL"
else
  _ob_underive CHAT_PUBLIC_URL
fi

# beast-den — persistent live terminals (agents/den.py held by tmux, reached
# through beast-chat's /api/den/* routes: agents/den_api.py, docs/BEAST_DEN.md).
# Opt-in, and only meaningful with BEAST_CHAT=true: the den adds no listener of
# its own. Off (the default), NOTHING below is exported, so the environment of
# every process is what it was before the den existed.
#   DEN_WORK_ROOTS       colon-separated directories a shell or OpenCode
#                        terminal may start in (default: $HOME). Never the
#                        live checkout: den.py refuses a cwd inside it.
#   DEN_MAX_TERMINALS    live terminals at once, 1-64 (default 8)
#   DEN_MEM_MAX          GiB the den may use in all (M4: start.sh subtracts it
#                        from the stack reserve; per-terminal scopes)
#   DEN_SPAWN_FLOOR_GIB  refuse a new terminal below this MemAvailable (GiB,
#                        default 4.5 = memguard's 2.5 floor + 2). Linux only.
#   DEN_HOST_ROLE        a label for this host in den pushes (default local)
#   DEN_OPENCODE         M5: OpenCode's own service on loopback behind the den
#                        gate (default false); DEN_OPENCODE_PORT (49380),
#                        DEN_OPENCODE_MODE terminal|service (docs/BEAST_DEN_OPENCODE.md)
#   DEN_PUSH_IOS         D7: open (default, iOS sees den pushes on app open)
#                        or instant (a poll request to DEN_PUSH_UPSTREAM,
#                        default https://ntfy.sh: a metadata leak, none offline)
#   DEN_NOTIFY_TOPIC     the den's own ntfy topic on CHAT_NOTIFY_URL's server.
#                        A topic is a credential under ntfy's default access,
#                        so it is handled like CHAT_NOTIFY_URL: never exported,
#                        handed to the chat server's process alone.
#   DEN_BACKEND          the terminal holder: tmux (default) or herdr, the
#                        optional pinned herdr-core (docs/HERDR_BACKEND.md)
#   DEN_HERDR_BIN        herdr only: the pinned binary (default
#                        ~/.local/opt/herdr-core-<version>/herdr-core)
#   DEN_HERDR_STATE_DIR  herdr only: where its state goes (default tmpfs)
#   DEN_SPARK / DEN_SHED / DEN_SCOPES / DEN_SERVER_UNIT / DEN_BOOT_GATE /
#   DEN_BOOT_GRACE_S / DEN_BOOT_READY_URL / DEN_DRAIN / DEN_MAX_AGENT_TERMINALS
#                        M4 on a Spark (agents/den_spark.py); read by den.py
#                        from the env or openbeast.conf itself, not exported
#   DEN_CONTINUE_TARGET / _GATE_URL / _GATE_KEY_FILE / _MODEL / _PROFILE
#                        where Continue follow-ups run (D9; chat_continue.py)
# den.py reads the plain names (DEN_WORK_ROOTS, …) and conf.sh exports those.
BEAST_DEN="$(_ob_bool "$(_ob_src BEAST_DEN || true)" false BEAST_DEN)"
if [[ -n "${OPENBEAST_DEN_NOTIFY_TOPIC:-}" ]]; then
  _OB_DEN_TOPIC_ENV="$OPENBEAST_DEN_NOTIFY_TOPIC"
fi
unset OPENBEAST_DEN_NOTIFY_TOPIC
export -n DEN_NOTIFY_TOPIC 2>/dev/null || true
DEN_NOTIFY_TOPIC=""
if [[ "$BEAST_DEN" == "true" ]]; then
  _ob_derive BEAST_DEN true
  export BEAST_DEN=true
  for _ob_dk in DEN_WORK_ROOTS DEN_MAX_TERMINALS DEN_MEM_MAX DEN_SPAWN_FLOOR_GIB DEN_HOST_ROLE \
                DEN_BACKEND DEN_HERDR_BIN DEN_HERDR_STATE_DIR \
                DEN_OPENCODE DEN_OPENCODE_PORT DEN_OPENCODE_MODE DEN_PUSH_IOS DEN_PUSH_UPSTREAM; do
    _ob_dv="$(printenv "OPENBEAST_$_ob_dk" 2>/dev/null || true)"
    [[ -n "$_ob_dv" ]] || _ob_dv="$(_ob_conf_value "$_ob_dk" || true)"
    # One word (a path list has no spaces); an inline comment is dropped.
    _ob_dv="${_ob_dv%%[[:space:]]#*}"; _ob_dv="${_ob_dv//[\"\']/}"
    if [[ -n "$_ob_dv" ]]; then
      printf -v "$_ob_dk" '%s' "$_ob_dv"
      export "${_ob_dk?}"
    fi
  done
  unset _ob_dk _ob_dv
  DEN_NOTIFY_TOPIC="${_OB_DEN_TOPIC_ENV:-$(_ob_conf_value DEN_NOTIFY_TOPIC || true)}"
  DEN_NOTIFY_TOPIC="${DEN_NOTIFY_TOPIC%%[[:space:]#]*}"; DEN_NOTIFY_TOPIC="${DEN_NOTIFY_TOPIC//[\"\']/}"
else
  _ob_underive BEAST_DEN
fi
unset _OB_DEN_TOPIC_ENV

# ob_exec_chat_server <chat_server.py> — exec the chat server with the notify
# URL (and the den's notify topic) in ITS environment only. Run it as a
# background job (`… &`): the export lands in that subshell and exec replaces
# it, so neither appears on an argv or enters the caller's environment.
# start.sh and healthcheck.sh both launch the console through here.
ob_exec_chat_server() {
  if [[ -n "${CHAT_NOTIFY_URL:-}" ]]; then
    export OPENBEAST_CHAT_NOTIFY_URL="$CHAT_NOTIFY_URL"
  fi
  if [[ "${BEAST_DEN:-false}" == "true" && -n "${DEN_NOTIFY_TOPIC:-}" ]]; then
    export OPENBEAST_DEN_NOTIFY_TOPIC="$DEN_NOTIFY_TOPIC"
  fi
  exec python3 "$1"
}

# The opt-in ntfy extension (extensions/ntfy): its loopback port, and the two
# settings only iOS instant delivery needs. Exported for compose
# interpolation; the fragment defaults every one of them, so an unset value
# never fails `docker compose` (stop.sh passes every fragment on disk).
NTFY_PORT="$(_ob_src NTFY_PORT || echo 3005)"
_ob_derive NTFY_PORT "$NTFY_PORT"
# The TAILNET port setup-tailscale.sh --publish-ntfy mounts it on (default
# 8447; spark-1 and the rig keep the status dashboard there, so ntfy needs
# another one on those hosts). Read by setup-tailscale.sh and doctor.sh.
NTFY_TS_PORT="$(_ob_src NTFY_TS_PORT || echo 8447)"
_ob_derive NTFY_TS_PORT "$NTFY_TS_PORT"
# Exported only when set (an unset key keeps the fragment's default).
_ob_derive_set() { # _ob_derive_set KEY VALUE — _ob_derive when VALUE is set, else _ob_underive
  if [[ -n "$2" ]]; then _ob_derive "$1" "$2"; else _ob_underive "$1"; fi
}
_ob_derive_set NTFY_BASE_URL "$(_ob_src NTFY_BASE_URL || true)"
_ob_derive_set NTFY_UPSTREAM_BASE_URL "$(_ob_src NTFY_UPSTREAM_BASE_URL || true)"
_ob_derive_set NTFY_DEFAULT_ACCESS "$(_ob_src NTFY_DEFAULT_ACCESS || true)"
# Where a process ON THIS BOX dials the stack's BIND_HOST services
# (lib/net.sh: wildcard/empty -> 127.0.0.1, :: -> [::1], a specific LAN or
# tailnet address -> itself, since a socket bound there refuses loopback).
# Exported for configure-webui.sh and anyone else building local URLs.
# (net.sh always ships next to this file; a stripped copy without it — a
# test sandbox, a hand-copied conf.sh — keeps the old loopback behaviour.)
if [[ -f "$(dirname "${BASH_SOURCE[0]}")/net.sh" ]]; then
  # shellcheck source=net.sh
  source "$(dirname "${BASH_SOURCE[0]}")/net.sh"
  OPENBEAST_PROBE_HOST="$(ob_probe_host "$BIND_HOST")"
else
  OPENBEAST_PROBE_HOST=127.0.0.1
fi
export OPENBEAST_PROBE_HOST
# ── Inference backend (docs/DGX_SPARK_PLAN.md) ─────────────────────────────
# Which OpenAI-compatible server the stack talks to, where it is, and whether
# this stack owns it. The default is today's stack, byte for byte: a
# llama-server that start.sh launches on :8080 of this box.
#   INFERENCE_BACKEND  llama | vllm | tensorfold          default llama
#       Readiness and capacity differ per server (lib/backend.sh). A value
#       that is none of the three warns and falls back to llama.
#   INFERENCE_URL      base URL, no /v1                   default http://<probe-host>:8080
#       MODEL_URL (WebUI), the router's and beast-gate's upstream, and the
#       spawned agents' AGENT_INFERENCE_URL all derive from it.
#   INFERENCE_MANAGED  true | false                       default true for llama, false otherwise
#       false: start.sh launches, rolls back, supervises and kills NOTHING —
#       it waits for the server to answer, brings up everything else, and
#       healthcheck --restart / stop.sh leave the server alone. vLLM and
#       TensorFold default to unmanaged (they run on other boxes, in
#       containers this stack did not start); `true` is honoured only for
#       ONE host — INFERENCE_URL on this box and an engine adapter with a
#       launcher (scripts/engine.sh use, docs/ENGINES.md) — else it warns
#       and is ignored.
#   INFERENCE_SLOTS    integer                            default empty
#       Concurrency /api/slot advertises when the server does not expose one
#       (vLLM --max-num-seqs, TensorFold --parallel).
#   INFERENCE_MODEL    served model id                    default empty
#       vllm/tensorfold only: exported as OPENBEAST_INFERENCE_MODEL, the id
#       agents/runner.py sends (scripts/backends/use-model.sh records it).
#   INFERENCE_THINKING on | off                           default empty
#       The serving host's thinking default for a chat request that names
#       none: beast-gate injects chat_template_kwargs.enable_thinking, the
#       WebUI thinking filter does the same for WebUI chats, and this host's
#       own agents send it. Empty = nothing injected anywhere. Eval runs
#       never follow it. spark-1: on (docs/SPARK_HYDRA.md).
#   GATE_SCHEMA_INLINE on|off                             default empty
#       Forces beast-gate's tool-schema pass (inline $refs, drop unanchored
#       patterns, required first) on or off. Empty = the serve decides
#       (.run/gate-serve.json, written by the model switch; no declaration =
#       off). Eval runs never follow it.
#   GATE_DSML_HEAL on|off                                 default on
#       beast-gate turns DeepSeek DSML tool calls that leaked into reply text
#       into tool_calls (agents/dsml_heal.py). Eval runs never follow it.
#   GATE_DEFAULT_MAX_TOKENS N                             default empty (off)
#       beast-gate's max_tokens for a chat/completions request that names no
#       cap; 0 = off. AGENT_PROFILE=deepseek-best gives 8192 (resolved below
#       INFERENCE_THINKING).
# The llama defaults are resolved even when nothing is set, so every consumer
# below reads the same values it always did.
#
# The env side of all five is read through _ob_override and exported through
# _ob_derive (OPENBEAST_DERIVED_INFERENCE_*). They were plain exports, so a
# process that sourced this file and THEN rewrote openbeast.conf handed the
# OLD values to everything it started as if the operator had exported them:
# `scripts/engine.sh use default` on the rig (2026-11-25) wrote
# INFERENCE_BACKEND=basalt, restarted the stack, and start.sh -- reading the
# inherited OPENBEAST_INFERENCE_BACKEND=llama as an override -- launched the
# old llama SERVE_SCRIPT on :8080 under the Inkling profile. engine-gate.sh's
# candidate start had the same hole. An env value that differs from the
# record is still a real override and wins (tests/test_engine_switch_env.sh).
_ob_ib_env=0; _ob_iu_env=0; _ob_imn_env=0; _ob_is_env=0
_ob_override INFERENCE_BACKEND >/dev/null && _ob_ib_env=1
_ob_override INFERENCE_URL >/dev/null && _ob_iu_env=1
_ob_override INFERENCE_MANAGED >/dev/null && _ob_imn_env=1
_ob_override INFERENCE_SLOTS >/dev/null && _ob_is_env=1
if [[ -f "$(dirname "${BASH_SOURCE[0]}")/backend.sh" ]]; then
  # shellcheck source=backend.sh
  source "$(dirname "${BASH_SOURCE[0]}")/backend.sh"
  INFERENCE_BACKEND="$(ob_backend_normalize "$(_ob_override INFERENCE_BACKEND || _ob_conf_value INFERENCE_BACKEND || true)")"
else
  INFERENCE_BACKEND=llama
fi
_ob_infer_url="$(_ob_override INFERENCE_URL || _ob_conf_value INFERENCE_URL || true)"
_ob_infer_url="${_ob_infer_url%%[[:space:]]*}"   # a trailing `# comment` is not part of a URL
_ob_infer_url="${_ob_infer_url%/}"
_ob_infer_url="${_ob_infer_url%/v1}"             # a pasted .../v1 means the same server
if [[ -n "$_ob_infer_url" && ! "$_ob_infer_url" =~ ^https?://[^/[:space:]]+ ]]; then
  echo "WARNING: INFERENCE_URL='$_ob_infer_url' is not an http(s):// URL — using the local default." >&2
  _ob_infer_url=""
fi
if [[ -z "$_ob_infer_url" && "$INFERENCE_BACKEND" != "llama" ]]; then
  echo "WARNING: INFERENCE_BACKEND=$INFERENCE_BACKEND but INFERENCE_URL is not set — pointing at the local default; set it to the server's base URL (docs/ENGINES.md; the Spark pair: docs/SPARK_HYDRA.md)." >&2
fi
# Explicitly configured? Consumers that must stay byte-identical on a default
# rig (MODEL_URL's historical `localhost` spelling, the dashboard's probes)
# change only when an operator set it.
if [[ -n "$_ob_infer_url" ]]; then
  INFERENCE_URL_SET=true
  INFERENCE_URL="$_ob_infer_url"
else
  INFERENCE_URL_SET=false
  INFERENCE_URL="http://${OPENBEAST_PROBE_HOST}:8080"
fi
unset _ob_infer_url
_ob_managed_raw="$(_ob_override INFERENCE_MANAGED || _ob_conf_value INFERENCE_MANAGED || true)"
if [[ "$INFERENCE_BACKEND" == "llama" ]]; then
  # A llama INFERENCE_URL on ANOTHER box is not ours to launch: defaulting to
  # managed there started a LOCAL llama-server while start.sh waited on the
  # remote one, and healthcheck --restart then killed and relaunched the
  # local one whenever the remote was down.
  _ob_remote=false
  if [[ "$INFERENCE_URL_SET" == "true" ]] && declare -F ob_url_is_local >/dev/null 2>&1 \
     && ! ob_url_is_local "$INFERENCE_URL" "$OPENBEAST_PROBE_HOST" "$BIND_HOST"; then
    _ob_remote=true
  fi
  if [[ -z "$_ob_managed_raw" && "$_ob_remote" == "true" ]]; then
    INFERENCE_MANAGED=false
    echo "Note: INFERENCE_URL=$INFERENCE_URL is another machine — treating its llama-server as not managed here (set INFERENCE_MANAGED explicitly to silence this)." >&2
  else
    INFERENCE_MANAGED="$(_ob_bool "$_ob_managed_raw" true INFERENCE_MANAGED)"
    if [[ "$INFERENCE_MANAGED" == "true" && "$_ob_remote" == "true" ]]; then
      echo "WARNING: CONFLICTING CONFIG — INFERENCE_MANAGED=true, but INFERENCE_URL=$INFERENCE_URL is another machine." >&2
      echo "         start.sh would launch a LOCAL llama-server while waiting on the remote one, and the watchdog" >&2
      echo "         would kill/relaunch the local one whenever the remote is down. Set INFERENCE_MANAGED=false." >&2
    fi
  fi
  unset _ob_remote
else
  INFERENCE_MANAGED="$(_ob_bool "$_ob_managed_raw" false INFERENCE_MANAGED)"
  # >>> engine-plane hook (docs/ENGINES.md): managed = ONE host. start.sh
  # launches vLLM / TensorFold itself (scripts/engine-serve.sh) only when the
  # engine has an adapter with a launcher and INFERENCE_URL names THIS box;
  # a server on other boxes (the Sparks) stays someone else's, as before.
  if [[ "$INFERENCE_MANAGED" == "true" ]]; then
    _ob_eng_ad="$(dirname "${BASH_SOURCE[0]}")/../engines/$INFERENCE_BACKEND.sh"
    if [[ "$INFERENCE_URL_SET" == "true" ]] && declare -F ob_url_is_local >/dev/null 2>&1 \
       && ! ob_url_is_local "$INFERENCE_URL" "$OPENBEAST_PROBE_HOST" "$BIND_HOST"; then
      echo "WARNING: INFERENCE_MANAGED=true is not supported for INFERENCE_BACKEND=$INFERENCE_BACKEND at INFERENCE_URL=$INFERENCE_URL (another machine) — start.sh launches engines only on this box; treating it as false." >&2
      INFERENCE_MANAGED=false
    elif [[ ! -f "$_ob_eng_ad" ]] || ! grep -q "^eng_${INFERENCE_BACKEND//-/_}_launch()" "$_ob_eng_ad"; then
      echo "WARNING: INFERENCE_MANAGED=true is not supported for INFERENCE_BACKEND=$INFERENCE_BACKEND — no single-host launcher (scripts/engines/$INFERENCE_BACKEND.sh); treating it as false." >&2
      INFERENCE_MANAGED=false
    fi
    unset _ob_eng_ad
  fi
  # <<< engine-plane hook
fi
unset _ob_managed_raw
INFERENCE_SLOTS="$(_ob_override INFERENCE_SLOTS || _ob_conf_value INFERENCE_SLOTS || true)"
INFERENCE_SLOTS="${INFERENCE_SLOTS%%[[:space:]#]*}"
if [[ -n "$INFERENCE_SLOTS" && ! "$INFERENCE_SLOTS" =~ ^[1-9][0-9]*$ ]]; then
  echo "WARNING: INFERENCE_SLOTS='$INFERENCE_SLOTS' is not a positive integer — ignoring it." >&2
  INFERENCE_SLOTS=""
fi
# INFERENCE_MODEL: the served model id (scripts/backends/use-model.sh writes
# it). llama-server ignores the request's model id; vLLM with strict names
# 404s any other id, so for vllm/tensorfold the agent runner sends this one
# (OPENBEAST_INFERENCE_MODEL). A served name may contain spaces but never
# " #", so a trailing comment is cut there; one layer of quotes is dropped.
# (_ob_im_env: whether the operator's env gave it — the export below would
# otherwise look like one to the hydra block.)
_ob_im_env=0
if INFERENCE_MODEL="$(_ob_override INFERENCE_MODEL)"; then
  _ob_im_env=1
else
  INFERENCE_MODEL="$(_ob_conf_value INFERENCE_MODEL || true)"
fi
INFERENCE_MODEL="${INFERENCE_MODEL%%[[:space:]]#*}"
INFERENCE_MODEL="${INFERENCE_MODEL%"${INFERENCE_MODEL##*[![:space:]]}"}"   # rtrim
INFERENCE_MODEL="${INFERENCE_MODEL%\"}"; INFERENCE_MODEL="${INFERENCE_MODEL#\"}"
INFERENCE_MODEL="${INFERENCE_MODEL%\'}"; INFERENCE_MODEL="${INFERENCE_MODEL#\'}"
if [[ -n "$INFERENCE_MODEL" && "$INFERENCE_BACKEND" != "llama" ]]; then
  _ob_derive INFERENCE_MODEL "$INFERENCE_MODEL" "$_ob_im_env"
else
  _ob_underive INFERENCE_MODEL   # a stale id of ours (basalt -> llama) must not reach the runner
fi
export INFERENCE_BACKEND INFERENCE_URL INFERENCE_MANAGED
_ob_derive INFERENCE_BACKEND "$INFERENCE_BACKEND" "$_ob_ib_env"
_ob_derive INFERENCE_MANAGED "$INFERENCE_MANAGED" "$_ob_imn_env"
# Same export discipline as AGENT_INFERENCE_URL: only when configured, so a
# reader can tell "the operator pointed us somewhere" from "the default".
if [[ "$INFERENCE_URL_SET" == "true" ]]; then
  _ob_derive INFERENCE_URL "$INFERENCE_URL" "$_ob_iu_env"
else
  _ob_underive INFERENCE_URL
fi
if [[ -n "$INFERENCE_SLOTS" ]]; then
  _ob_derive INFERENCE_SLOTS "$INFERENCE_SLOTS" "$_ob_is_env"
else
  _ob_underive INFERENCE_SLOTS
fi
unset _ob_ib_env _ob_iu_env _ob_imn_env _ob_is_env
# INFERENCE_THINKING: the serving host's thinking default for requests that
# name none — beast-gate injects it, the WebUI thinking filter applies it
# (configure-webui.sh) and this host's own (non-eval) agents send it. Exported only when set, so
# an unset key changes nothing anywhere. Eval runs never follow it.
# AGENT_PROFILE supplies it when neither the env nor the conf does. The
# export goes through _ob_derive, so a re-source (start.sh -d's daemon gets
# the OPENBEAST_* env forwarded) reads the conf again instead of pinning a
# value the conf or the profile no longer gives.
_ob_it_env=0
if INFERENCE_THINKING="$(_ob_override INFERENCE_THINKING)"; then
  _ob_it_env=1
else
  INFERENCE_THINKING="$(_ob_conf_value INFERENCE_THINKING || _ob_profile_value INFERENCE_THINKING || true)"
fi
INFERENCE_THINKING="$(printf '%s' "$INFERENCE_THINKING" | tr 'A-Z' 'a-z')"
INFERENCE_THINKING="${INFERENCE_THINKING%%[[:space:]#]*}"
if [[ -n "$INFERENCE_THINKING" && "$INFERENCE_THINKING" != "on" && "$INFERENCE_THINKING" != "off" ]]; then
  _OB_CONF_PROBLEMS+=("INFERENCE_THINKING='$INFERENCE_THINKING' is not on or off — ignoring it (requests keep the server's own thinking default)")
  INFERENCE_THINKING=""
fi
if [[ -n "$INFERENCE_THINKING" ]]; then
  _ob_derive INFERENCE_THINKING "$INFERENCE_THINKING" "$_ob_it_env"
else
  _ob_underive INFERENCE_THINKING
fi
unset _ob_it_env
# GATE_DEFAULT_MAX_TOKENS: beast-gate's max_tokens for a chat/completions
# request that sets neither max_tokens nor max_completion_tokens (agents/
# edge.py max_tokens_default). env > openbeast.conf > AGENT_PROFILE
# (deepseek-best: 8192; the other profiles: none). 0 or unset = the gate
# injects nothing. A device's own `max_tokens_default` (clients.sh
# max-tokens) overrides it per device.
_ob_gm_env=0
if _ob_gm="$(_ob_override GATE_DEFAULT_MAX_TOKENS)"; then
  _ob_gm_env=1
else
  _ob_gm="$(_ob_conf_value GATE_DEFAULT_MAX_TOKENS || _ob_profile_value GATE_DEFAULT_MAX_TOKENS || true)"
fi
_ob_gm="${_ob_gm%%[[:space:]#]*}"
if [[ -n "$_ob_gm" && ! "$_ob_gm" =~ ^[0-9]+$ ]]; then
  _OB_CONF_PROBLEMS+=("GATE_DEFAULT_MAX_TOKENS='$_ob_gm' is not a whole number — ignoring it (beast-gate adds no default max_tokens)")
  _ob_gm=""
fi
if [[ -n "$_ob_gm" ]]; then
  _ob_derive GATE_DEFAULT_MAX_TOKENS "$_ob_gm" "$_ob_gm_env"
else
  _ob_underive GATE_DEFAULT_MAX_TOKENS
fi
unset _ob_gm _ob_gm_env
# GATE_DSML_HEAL: beast-gate repairs DeepSeek DSML tool calls that leaked into
# reply text (agents/dsml_heal.py). The gate's default is on; this exports
# only an explicit on/off (env > openbeast.conf). Eval requests are never
# repaired (X-OpenBeast-Gate-Defaults: off).
_ob_dh_env=0
if _ob_dh="$(_ob_override GATE_DSML_HEAL)"; then
  _ob_dh_env=1
else
  _ob_dh="$(_ob_conf_value GATE_DSML_HEAL || true)"
fi
_ob_dh="$(printf '%s' "${_ob_dh%%[[:space:]#]*}" | tr 'A-Z' 'a-z')"
case "$_ob_dh" in
  on|off) _ob_derive GATE_DSML_HEAL "$_ob_dh" "$_ob_dh_env" ;;
  "") _ob_underive GATE_DSML_HEAL ;;
  *) _OB_CONF_PROBLEMS+=("GATE_DSML_HEAL='$_ob_dh' is not on or off — ignoring it (the gate's default, on)")
     _ob_underive GATE_DSML_HEAL ;;
esac
unset _ob_dh _ob_dh_env
# GATE_SCHEMA_INLINE: the operator forcing beast-gate's tool-schema pass
# (agents/schema_inline.py) on or off; exported only when set on/off. Unset:
# the serve's declaration (.run/gate-serve.json) decides, else off.
_ob_si_env=0
if _ob_si="$(_ob_override GATE_SCHEMA_INLINE)"; then
  _ob_si_env=1
else
  _ob_si="$(_ob_conf_value GATE_SCHEMA_INLINE || true)"
fi
_ob_si="$(printf '%s' "${_ob_si%%[[:space:]#]*}" | tr 'A-Z' 'a-z')"
case "$_ob_si" in
  on|off) _ob_derive GATE_SCHEMA_INLINE "$_ob_si" "$_ob_si_env" ;;
  "") _ob_underive GATE_SCHEMA_INLINE ;;
  *) _OB_CONF_PROBLEMS+=("GATE_SCHEMA_INLINE='$_ob_si' is not on or off — ignoring it (the serve's declaration decides)")
     _ob_underive GATE_SCHEMA_INLINE ;;
esac
unset _ob_si _ob_si_env
# ── beast-hydra + beast-instinct (docs/BEAST_HYDRA_PLAN.md §6.7,
#    docs/BEAST_INSTINCT_PLAN.md §5.2/§5.9) ─────────────────────────────────
# Both are OPT-IN. With HYDRA and INSTINCT off (the default) this block
# changes nothing below it and exports nothing: every derived value and the
# exported environment are byte-identical to a stack without it
# (tests/test_hydra_instinct_wiring.sh sources both versions and diffs them).
#   HYDRA               (env OPENBEAST_HYDRA)               default false
#       start.sh runs agents/hydra.py on 127.0.0.1:HYDRA_PORT in front of the
#       inference fleet, and every consumer (WebUI, router, beast-gate,
#       spawned agents) talks to it instead of INFERENCE_URL.
#   HYDRA_PORT          (env OPENBEAST_HYDRA_PORT)          default 8095
#   HYDRA_CONFIG        (env OPENBEAST_HYDRA_CONFIG)        default $REPO_DIR/hydra.toml
#       Relative paths resolve against the repo. Absent = the implicit
#       single-node config (this rig's engine behind route `beast`).
#   HYDRA_DEFAULT_MODEL (env OPENBEAST_HYDRA_DEFAULT_MODEL) default beast
#       The id agents send (exported as OPENBEAST_INFERENCE_MODEL under hydra).
#   HYDRA_READY_GRACE   (env OPENBEAST_HYDRA_READY_GRACE)   default 60
#   INSTINCT            (env OPENBEAST_INSTINCT)            default false
#   INSTINCT_PORT       (env OPENBEAST_INSTINCT_PORT)       default 8094
#   INSTINCT_SCORER     (env OPENBEAST_INSTINCT_SCORER)     default false
#       The CPU Qwen3-0.6B FALLBACK scorer (:8082). Decisions run on the
#       rig's primary (the rig-qwen4 or rig-27b binding, whichever matches
#       the served model; it presents LLAMA_API_KEY via the service's
#       environment); the 0.6B answers only when it is busy or skipped.
#   INSTINCT_CONFIG     (env OPENBEAST_INSTINCT_CONFIG)     default agents/instinct/instinct.toml
#   ROUTER_INSTINCT     (env OPENBEAST_ROUTER_INSTINCT)     default off
#       off|shadow|enforce: the agent router's CEILING for router.spawn_intent
#       (the service still decides the effective mode). Never exported:
#       start.sh hands it to the router process alone.
# _ob_port <raw> <default> <KEY> — a 1..65535 integer, else the default (warned).
_ob_port() {
  local v="${1%%[[:space:]#]*}"
  if [[ -z "$v" ]]; then printf '%s\n' "$2"; return 0; fi
  if [[ "$v" =~ ^[0-9]{1,5}$ ]] && (( 10#$v >= 1 && 10#$v <= 65535 )); then
    printf '%s\n' "$((10#$v))"
  else
    echo "WARNING: $3='$1' is not a port (1-65535) — using $2." >&2
    printf '%s\n' "$2"
  fi
}
HYDRA="$(_ob_bool "$(_ob_override HYDRA || _ob_conf_value HYDRA || true)" false HYDRA)"
HYDRA_PORT="$(_ob_port "$(_ob_override HYDRA_PORT || _ob_conf_value HYDRA_PORT || true)" 8095 HYDRA_PORT)"
HYDRA_CONFIG="$(_ob_repo_path "$(_ob_override HYDRA_CONFIG || _ob_conf_value HYDRA_CONFIG || true)" hydra.toml)"
HYDRA_DEFAULT_MODEL="$(_ob_override HYDRA_DEFAULT_MODEL || _ob_conf_value HYDRA_DEFAULT_MODEL || true)"
HYDRA_DEFAULT_MODEL="${HYDRA_DEFAULT_MODEL%%[[:space:]#]*}"
if [[ -z "$HYDRA_DEFAULT_MODEL" ]]; then
  HYDRA_DEFAULT_MODEL=beast
elif [[ ! "$HYDRA_DEFAULT_MODEL" =~ ^[a-z0-9][a-z0-9._:-]{0,63}$ ]]; then
  # The rule agents/hydra_core.py ROUTE_ID_RE applies to a route id.
  echo "WARNING: HYDRA_DEFAULT_MODEL='$HYDRA_DEFAULT_MODEL' is not a route id ([a-z0-9][a-z0-9._:-]*) — using beast." >&2
  HYDRA_DEFAULT_MODEL=beast
fi
HYDRA_READY_GRACE="${OPENBEAST_HYDRA_READY_GRACE:-$(_ob_conf_value HYDRA_READY_GRACE || true)}"
HYDRA_READY_GRACE="${HYDRA_READY_GRACE%%[[:space:]#]*}"
# Base 10 explicitly: `08` would otherwise be an invalid octal in every
# (( )) that reads it, and wait_hydra_routable would never time out.
if [[ "$HYDRA_READY_GRACE" =~ ^[0-9]{1,6}$ ]]; then
  HYDRA_READY_GRACE="$((10#$HYDRA_READY_GRACE))"
else
  HYDRA_READY_GRACE=60
fi
# CONSUMER_BASE: where the stack's own consumers (router, beast-gate) send
# inference. INFERENCE_URL keeps meaning "the local engine" either way.
CONSUMER_BASE="$INFERENCE_URL"
HYDRA_URL=""
HYDRA_CALLER_TOKEN_FILE=""
if [[ "$HYDRA" == "true" ]]; then
  HYDRA_URL="http://127.0.0.1:${HYDRA_PORT}"          # hydra binds loopback, always
  CONSUMER_BASE="$HYDRA_URL"
  HYDRA_CALLER_TOKEN_FILE="$REPO_DIR/.run/hydra-caller.token"
  # The id agents send becomes the ROUTE (`beast`), for every backend, so
  # agents/runner.py sends a routable name with no edit. The engine's own
  # served id travels separately as OPENBEAST_HYDRA_UPSTREAM_MODEL. A child
  # that re-sources this file inherits OPENBEAST_INFERENCE_MODEL=beast
  # (start.sh -d forwards every OPENBEAST_* into the daemon), so recover the
  # real id from there instead of taking the route for the served model. An
  # id that came from the env only is gone once that export is recognised as
  # derived (_ob_override): it is empty then, and recovered the same way.
  # An operator's own OPENBEAST_INFERENCE_MODEL is overwritten with the
  # route below and no record is kept for it, so stash his value: with hydra
  # flipped off in the same shell, the else branch hands it back.
  if [[ "$_ob_im_env" == 1 && -n "$INFERENCE_MODEL" && "$INFERENCE_MODEL" != "$HYDRA_DEFAULT_MODEL" ]]; then
    export OPENBEAST_HYDRA_OPERATOR_MODEL="$INFERENCE_MODEL"
  elif [[ "$_ob_im_env" != 1 ]]; then
    unset OPENBEAST_HYDRA_OPERATOR_MODEL
  fi
  if [[ -z "$INFERENCE_MODEL" || "$INFERENCE_MODEL" == "$HYDRA_DEFAULT_MODEL" ]]; then
    INFERENCE_MODEL="${OPENBEAST_HYDRA_UPSTREAM_MODEL:-}"
  fi
  if [[ -n "$INFERENCE_MODEL" ]]; then
    export OPENBEAST_HYDRA_UPSTREAM_MODEL="$INFERENCE_MODEL"
  else
    unset OPENBEAST_HYDRA_UPSTREAM_MODEL
  fi
  _ob_derive INFERENCE_MODEL "$HYDRA_DEFAULT_MODEL" "$_ob_im_env"
  # hydra itself reads this (hydra_core.implicit_raw's default_route, and
  # `hydra.py --check` holds an explicit hydra.toml to it) — without the
  # export a conf-file HYDRA_DEFAULT_MODEL reached the agents but not hydra.
  _ob_derive HYDRA_DEFAULT_MODEL "$HYDRA_DEFAULT_MODEL"
  _ob_derive HYDRA true
  _ob_derive HYDRA_PORT "$HYDRA_PORT"
  export OPENBEAST_HYDRA_URL="$HYDRA_URL"
  _ob_derive HYDRA_CONFIG "$HYDRA_CONFIG"
  export OPENBEAST_CONSUMER_BASE="$CONSUMER_BASE"
  # The PATH of the 0600 token start.sh mints (never the token): hydra trusts
  # X-OpenBeast-Device / X-OpenWebUI-User-* only next to X-Hydra-Caller, and
  # the router and beast-gate (including a healthcheck --restart relaunch)
  # read the token from here to vouch for what they forward.
  export OPENBEAST_HYDRA_CALLER_TOKEN_FILE="$HYDRA_CALLER_TOKEN_FILE"
else
  # Derived exports only (never an input knob): a shell that once sourced
  # this with HYDRA=true must not keep pointing consumers at a dead hydra.
  unset OPENBEAST_CONSUMER_BASE OPENBEAST_HYDRA_URL OPENBEAST_HYDRA_CALLER_TOKEN_FILE
  # ...nor keep its own earlier HYDRA=true (an input knob too) switching
  # hydra back on, or agents sending the route id to the bare engine. Only
  # values this file exported are dropped; an operator's env is kept.
  if [[ -n "${OPENBEAST_DERIVED_HYDRA+x}" ]]; then
    # The operator's own served id, overwritten with the route while hydra
    # was on: give it back, unless he has exported a new one since.
    if [[ -n "${OPENBEAST_HYDRA_OPERATOR_MODEL:-}" \
          && "${OPENBEAST_INFERENCE_MODEL:-}" == "${OPENBEAST_HYDRA_DEFAULT_MODEL:-}" ]]; then
      INFERENCE_MODEL="$OPENBEAST_HYDRA_OPERATOR_MODEL"
      export OPENBEAST_INFERENCE_MODEL="$INFERENCE_MODEL"
    fi
    _ob_underive HYDRA; _ob_underive HYDRA_PORT; _ob_underive HYDRA_CONFIG
    # INFERENCE_MODEL is not underived here: the block above already
    # re-resolved it from the conf and recorded that (a hydra-era `beast`
    # record no longer matches), and dropping it now would take the real id
    # from the agents.
    _ob_underive HYDRA_DEFAULT_MODEL
    unset OPENBEAST_HYDRA_UPSTREAM_MODEL OPENBEAST_HYDRA_OPERATOR_MODEL
  fi
fi
INSTINCT="$(_ob_bool "$(_ob_override INSTINCT || _ob_conf_value INSTINCT || true)" false INSTINCT)"
INSTINCT_PORT="$(_ob_port "$(_ob_override INSTINCT_PORT || _ob_conf_value INSTINCT_PORT || true)" 8094 INSTINCT_PORT)"
INSTINCT_SCORER="$(_ob_bool "${OPENBEAST_INSTINCT_SCORER:-$(_ob_conf_value INSTINCT_SCORER || true)}" false INSTINCT_SCORER)"
INSTINCT_CONFIG="$(_ob_repo_path "${OPENBEAST_INSTINCT_CONFIG:-$(_ob_conf_value INSTINCT_CONFIG || true)}" agents/instinct/instinct.toml)"
_ob_ri="${OPENBEAST_ROUTER_INSTINCT:-$(_ob_conf_value ROUTER_INSTINCT || true)}"
_ob_ri="${_ob_ri%%[[:space:]#]*}"
_ob_ri="${_ob_ri//[\"\']/}"
ROUTER_INSTINCT="$(printf '%s' "$_ob_ri" | tr 'A-Z' 'a-z')"
case "$ROUTER_INSTINCT" in
  "")                 ROUTER_INSTINCT=off ;;
  off|shadow|enforce) ;;
  *)
    echo "WARNING: ROUTER_INSTINCT='$_ob_ri' is not off|shadow|enforce — using off." >&2
    ROUTER_INSTINCT=off ;;
esac
unset _ob_ri _ob_im_env
if [[ "$INSTINCT" == "true" ]]; then
  # For the dashboard's services.instinct probe (extensions inherit this
  # environment). Only when on: a default rig exports nothing new.
  _ob_derive INSTINCT true
  _ob_derive INSTINCT_PORT "$INSTINCT_PORT"
else
  _ob_underive INSTINCT; _ob_underive INSTINCT_PORT
fi
# The tool server's web_search (agents/tools.py) defaults SEARXNG_URL to
# localhost:8888, but SearXNG binds BIND_HOST — and a socket bound to a
# specific LAN/tailnet address refuses loopback, so the MODEL's search tool
# was refused on exactly the rigs whose WebUI search now worked. Point it at
# the probe host there. Loopback/wildcard binds leave it unset (the
# historical default already works), and an operator's own SEARXNG_URL wins.
if [[ -z "${SEARXNG_URL:-}" && "$OPENBEAST_PROBE_HOST" != "127.0.0.1" ]]; then
  export SEARXNG_URL="http://${OPENBEAST_PROBE_HOST}:8888"
fi
# The router hard-binds 127.0.0.1 (agents/router.py) whatever BIND_HOST is,
# so it is always dialled there; llama-server binds BIND_HOST, so it is
# dialled on the probe host. It was `localhost` for both, and on a rig with a
# specific BIND_HOST (the documented LAN/tailnet case) Open WebUI had no model
# while every health probe, which follows BIND_HOST, read green. Open WebUI
# runs with network_mode: host (docker-compose.yml), so the address that
# works from the host shell is the one that works from inside the container.
# The loopback/wildcard case keeps the historical `localhost` spelling on
# purpose: configure-webui.sh rewrites WebUI's stored connection (and
# restarts the container) whenever this string changes.
_ob_model_host="$OPENBEAST_PROBE_HOST"
[[ "$_ob_model_host" == "127.0.0.1" ]] && _ob_model_host=localhost
if [[ "$AGENT_ROUTER" == "true" ]]; then
  MODEL_URL="http://localhost:${ROUTER_PORT}/v1"
elif [[ "$HYDRA" == "true" ]]; then
  # hydra binds 127.0.0.1 whatever BIND_HOST is (like the router), so it is
  # dialled there, in the router line's `localhost` spelling.
  MODEL_URL="http://localhost:${HYDRA_PORT}/v1"
elif [[ "$INFERENCE_URL_SET" == "true" ]]; then
  MODEL_URL="${INFERENCE_URL}/v1"
else
  MODEL_URL="http://${_ob_model_host}:8080/v1"
fi
unset _ob_model_host
export AGENT_ROUTER ROUTER_PORT
# Frontends read this for the model endpoint (docker-compose interpolates it).
export OPENBEAST_MODEL_URL="$MODEL_URL"
# Daemon-mode memory cap as a PERCENT of this machine's physical RAM
# (start.sh computes the byte value from /proc/meminfo at every launch, so
# the cap scales with whatever box OpenBeast lands on — 128 GB or 32 GB).
MEM_LIMIT_PCT="${OPENBEAST_MEM_LIMIT_PCT:-$(_ob_conf_value MEM_LIMIT_PCT || echo 75)}"
# Validated HERE, not only in start.sh's -d launcher: the detached supervisor
# re-sources this file and uses the value in arithmetic (fit_unified_mem_cap),
# where `80  # of RAM` was a syntax error that took the stack down under
# set -e. A trailing comment is dropped; anything not 1-100 falls back to 75.
_ob_mlp="${MEM_LIMIT_PCT%%[[:space:]#]*}"
if [[ "$_ob_mlp" =~ ^[0-9]+$ ]] && (( 10#$_ob_mlp >= 1 && 10#$_ob_mlp <= 100 )); then
  MEM_LIMIT_PCT="$((10#$_ob_mlp))"
else
  _OB_CONF_PROBLEMS+=("MEM_LIMIT_PCT='$MEM_LIMIT_PCT' is not a whole number from 1 to 100 — using 75")
  MEM_LIMIT_PCT=75
fi
unset _ob_mlp
# UNIFIED memory (GB10 head node, unmanaged model on this box): GiB kept
# free beside the model. The supervisor sizes the stack's cap — and the chat
# jobs' — from MemAvailable minus this once the model is resident, instead of
# MEM_LIMIT_PCT of a MemTotal the model already holds most of. Ignored on a
# discrete GPU. Doctor and healthcheck warn when MemAvailable is below it.
MEM_RESERVE_GB="${OPENBEAST_MEM_RESERVE_GB:-$(_ob_conf_value MEM_RESERVE_GB || echo 3)}"
[[ "$MEM_RESERVE_GB" =~ ^[0-9]+$ ]] || MEM_RESERVE_GB=3
# start.sh installs + enables the daily openbeast-logrotate.timer (systemd
# --user) when it is missing. false = leave rotation to the operator.
LOGROTATE_AUTOINSTALL="$(_ob_bool "${OPENBEAST_LOGROTATE_AUTOINSTALL:-$(_ob_conf_value LOGROTATE_AUTOINSTALL || true)}" true LOGROTATE_AUTOINSTALL)"
# `./start.sh -d` installs + enables openbeast-watchdog.timer (systemd --user,
# healthcheck.sh --restart every 5 min) when it is missing. false = leave
# supervision of the stack's services to the operator.
WATCHDOG_AUTOINSTALL="$(_ob_bool "${OPENBEAST_WATCHDOG_AUTOINSTALL:-$(_ob_conf_value WATCHDOG_AUTOINSTALL || true)}" true WATCHDOG_AUTOINSTALL)"
# Where files the CHAT model writes/reads via the direct tools land. A direct
# tool call carries no conversation or user id (the OpenAPI tool server is
# stateless), so without this the model picks its own path and defaults to a
# world-readable, reboot-wiped /tmp. Anchor those ops to a persistent, private
# (0700) workspace instead. Spawned agents keep using their own AGENT_WORKDIR.
# start.sh creates the dir with the right mode; mcp_server inherits this env.
_ob_fd="$(_ob_src FILES_DIR || echo "$HOME/openbeast-files")"
# Expand a leading ~ and anchor a relative path to the checkout — the same
# resolution uninstall.sh applies. The example conf's own form is
# `FILES_DIR=~/openbeast-files`, and _ob_conf_value returns it verbatim, so
# start.sh ran `mkdir -p "~/openbeast-files"` — a literal `~` directory under
# its cwd — while the Python side expanduser()'d the same string to $HOME.
# shellcheck disable=SC2088  # matching a literal ~, not expanding one
case "$_ob_fd" in
  "~")   _ob_fd="$HOME" ;;
  "~/"*) _ob_fd="$HOME/${_ob_fd#\~/}" ;;
esac
case "$_ob_fd" in
  /*) ;;
  *)  _ob_fd="$REPO_DIR/$_ob_fd" ;;
esac
_ob_derive FILES_DIR "$_ob_fd"
unset _ob_fd
# WEBUI_AUTH default is FALSE (local-only single user — no login wall, and
# configure-webui.sh can auto-configure via the default admin account). It
# is flipped to true by scripts/setup-tailscale.sh when the WebUI becomes
# reachable from the whole tailnet (that's when a login boundary matters).
# docker-compose reads this via OPENBEAST_WEBUI_AUTH.
WEBUI_AUTH="$(_ob_bool "$(_ob_src WEBUI_AUTH || true)" false WEBUI_AUTH)"
# Open WebUI's per-chat background generations. After every answer WebUI asks
# the model for a title, a set of tags and follow-up suggestions; on a
# single-slot rig the last two cost more GPU than the chats they decorate and
# hold the slot for seconds after each answer (perf review 2026-10-09).
#   false (default)  configure-webui.sh turns tag and follow-up generation OFF
#                    at every start; titles stay on.
#   true             it touches none of them — whatever Admin Settings →
#                    Interface says stands.
# Env override: $OPENBEAST_WEBUI_BACKGROUND_TASKS. Not exported: the only
# consumer, configure-webui.sh, sources this file itself.
WEBUI_BACKGROUND_TASKS="$(_ob_bool "${OPENBEAST_WEBUI_BACKGROUND_TASKS:-$(_ob_conf_value WEBUI_BACKGROUND_TASKS || true)}" false WEBUI_BACKGROUND_TASKS)"
# Open WebUI's random seed filter (agents/webui_functions/random_seed.py).
# TensorFold uses a FIXED seed when a request names none, so Regenerate in
# WebUI returned the same answer; the filter gives each unseeded chat request
# a random seed (an explicit one still wins).
#   true (default)   configure-webui.sh installs it active and global.
#   false            configure-webui.sh switches an installed copy off.
# Env override: $OPENBEAST_WEBUI_RANDOM_SEED. Not exported (only
# configure-webui.sh reads it, and it sources this file itself).
WEBUI_RANDOM_SEED="$(_ob_bool "${OPENBEAST_WEBUI_RANDOM_SEED:-$(_ob_conf_value WEBUI_RANDOM_SEED || true)}" true WEBUI_RANDOM_SEED)"
# WEBUI_ADMIN_PASSWORD is deliberately NOT exported: the only consumer,
# configure-webui.sh, sources this file itself and reads the variable in
# its own shell. Exporting it would put the admin password in the
# environment of every child start.sh launches — including the tool
# server that runs model-authored shell commands.
export BIND_HOST WEBUI_ADMIN_EMAIL
_ob_derive WEBUI_AUTH "$WEBUI_AUTH"
# docker-compose interpolates OPENBEAST_BIND / OPENBEAST_API_KEY directly.
# Export them HERE so every caller that later runs `docker compose up`
# (start.sh, healthcheck.sh --restart, update.sh --images) recreates
# containers with the user's real settings — an update must never silently
# revert WEBUI auth or the bind address to defaults.
_ob_derive BIND "$BIND_HOST"
# Export the key only when real: llama-server reads the LLAMA_API_KEY env
# var natively, and an exported empty string still counts as "set" to it.
# Same logic for OPENBEAST_API_KEY: exporting the WebUI's "not-needed"
# placeholder would leak into serve.sh's conf resolution and silently
# key-protect the llama API.
if [[ -n "$LLAMA_API_KEY" ]]; then
  export LLAMA_API_KEY
  export OPENBEAST_API_KEY="$LLAMA_API_KEY"
fi
# Distributed agents Phase 1 (docs/DISTRIBUTED_AGENTS_PLAN.md): route spawned
# agents' INFERENCE to a worker box while they keep executing (files, shell)
# on THIS machine. Empty (the default) = local model server, single-box
# behavior unchanged. Same export discipline as LLAMA_API_KEY above: only
# export when non-empty — an exported empty string still counts as "set" to
# downstream resolvers (mcp_server.py, agent.sh) and would look like a
# configured-but-blank endpoint instead of "use the local default".
AGENT_INFERENCE_URL="$(_ob_src AGENT_INFERENCE_URL || true)"
# A configured INFERENCE_URL is where the model lives: spawned agents must go
# there too, or every start_agent dials a local :8080 nothing serves. An
# explicit AGENT_INFERENCE_URL (a separate worker box) still wins. Setting it
# is also what lets agents present LLAMA_API_KEY to that host
# (agents/runner.py _key_endpoint_trusted).
# Under HYDRA=true spawned agents go through hydra too (an explicit value
# still wins), so an agent's calls are routed and audited like every other.
if [[ -z "$AGENT_INFERENCE_URL" && "$HYDRA" == "true" ]]; then
  AGENT_INFERENCE_URL="${HYDRA_URL}/v1"
elif [[ -z "$AGENT_INFERENCE_URL" && "$INFERENCE_URL_SET" == "true" ]]; then
  AGENT_INFERENCE_URL="${INFERENCE_URL}/v1"
fi
if [[ -n "$AGENT_INFERENCE_URL" ]]; then
  _ob_derive AGENT_INFERENCE_URL "$AGENT_INFERENCE_URL"
else
  _ob_underive AGENT_INFERENCE_URL
fi
# The only endpoints an explicit start_agent(base_url=...) may name besides the
# configured ones above (agents/mcp_server.py _agent_base_url_refusal): a
# comma-separated list of worker origins. base_url is model-controlled, so an
# unlisted URL is refused. Exported only when set, like the URL above.
AGENT_BASE_URLS="$(_ob_src AGENT_BASE_URLS || true)"
if [[ -n "$AGENT_BASE_URLS" ]]; then
  _ob_derive AGENT_BASE_URLS "$AGENT_BASE_URLS"
else
  _ob_underive AGENT_BASE_URLS
fi
# RBAC Phase 2 — per-profile tool-server API keys (docs/RBAC_PLAN.md).
# EITHER key set = keyed enforcement on the identity tool server (:3001):
# admin key = all tools, guest key = web_search+fetch only; a missing key
# disables that profile (fail closed). BOTH keys empty = Phase 1 behavior
# (open server on loopback; WebUI grants are the only enforcement).
# Generate keys with scripts/setup-mcpo-keys.sh.
# Same export discipline as LLAMA_API_KEY: only export when non-empty.
MCPO_ADMIN_KEY="${OPENBEAST_MCPO_ADMIN_KEY:-$(_ob_conf_value MCPO_ADMIN_KEY || true)}"
MCPO_GUEST_KEY="${OPENBEAST_MCPO_GUEST_KEY:-$(_ob_conf_value MCPO_GUEST_KEY || true)}"
# Workspace sharding mode for the identity tool server (off|user|chat).
_ob_word FILES_SHARDING "$(_ob_src FILES_SHARDING || true)" user FILES_SHARDING
_ob_derive FILES_SHARDING "$FILES_SHARDING"
# Signed identity (enterprise): one shared secret. Open WebUI mints an HS256
# JWT per tool call (FORWARD_USER_INFO_HEADER_JWT_SECRET, wired in
# docker-compose.yml) and the identity tool server verifies it — header
# forgery dies. Generate with scripts/setup-mcpo-keys.sh --with-jwt.
# Same export discipline: only when non-empty (empty = plain-header mode).
IDENTITY_JWT_SECRET="${OPENBEAST_IDENTITY_JWT_SECRET:-$(_ob_conf_value IDENTITY_JWT_SECRET || true)}"
if [[ -n "$IDENTITY_JWT_SECRET" ]]; then
  export OPENBEAST_IDENTITY_JWT_SECRET="$IDENTITY_JWT_SECRET"
fi
if [[ -n "$MCPO_ADMIN_KEY" ]]; then
  export OPENBEAST_MCPO_ADMIN_KEY="$MCPO_ADMIN_KEY"
fi
if [[ -n "$MCPO_GUEST_KEY" ]]; then
  export OPENBEAST_MCPO_GUEST_KEY="$MCPO_GUEST_KEY"
fi
# A non-loopback BIND_HOST puts every service on that network — and the
# identity tool server (:3001) binds it too (OPENBEAST_BIND). With neither
# MCPO key set it is OPEN: anyone who can reach the address can POST /bash
# and run commands as this user. The warning used to fire only for the
# literal 0.0.0.0 / ::, so a specific LAN or tailnet IP (192.168.1.20,
# 100.x) — exactly what an operator types to reach the WebUI from a laptop —
# got no word at all. It now fires for ANY non-loopback bind, and names the
# remote shell when the tool server is keyless.
#
# ALLOW_OPEN_TOOLS (env OPENBEAST_ALLOW_OPEN_TOOLS) default false: the
# explicit, auditable "yes, serve the keyless tool server on this network"
# acknowledgement. Exported canonical: agents/openapi_tools.py main() refuses
# to start keyless on a non-loopback bind without it (so start.sh stops there).
ALLOW_OPEN_TOOLS="$(_ob_bool "$(_ob_src ALLOW_OPEN_TOOLS || true)" false ALLOW_OPEN_TOOLS)"
_ob_derive ALLOW_OPEN_TOOLS "$ALLOW_OPEN_TOOLS"
# ALLOW_OPEN_WEBUI (env OPENBEAST_ALLOW_OPEN_WEBUI) default false: the
# persisted form of setup-tailscale.sh --i-accept-open-webui — "yes, publish
# the WebUI on :443 with WEBUI_AUTH off". setup-tailscale writes it when that
# flag publishes; doctor.sh then WARNs about the open :443 instead of FAILing.
ALLOW_OPEN_WEBUI="$(_ob_bool "$(_ob_src ALLOW_OPEN_WEBUI || true)" false ALLOW_OPEN_WEBUI)"
_ob_derive ALLOW_OPEN_WEBUI "$ALLOW_OPEN_WEBUI"
# `tailscale …` with a bound, or nothing at all when it is not installed.
_ob_ts() {
  command -v tailscale >/dev/null 2>&1 || return 1
  if command -v timeout >/dev/null 2>&1; then timeout 3 tailscale "$@"; else tailscale "$@"; fi
}
# True when `tailscale serve` maps :443 onto the WebUI (:3000).
# Mounts made with `serve --bg` persist across reboots and stack restarts —
# and tailscaled re-applies them when it comes up, so "tailscale gave no
# answer" (a start racing tailscaled at boot, a >3 s stall) is NOT "no
# mount": then the last real answer stands (.run/webui-on-443).
# Nor is ONE "no mount" right after the last real answer said "mounted": a
# tailscaled still coming up at boot can answer before it re-applies the
# persisted serve config, and caching that "no" let a start recreate an
# auth-off WebUI behind the mount it then restored. That answer is cached
# (and believed) only once a second probe, OB_WEBUI_443_RECHECK_S (2) later,
# agrees; any other second answer keeps login on.
# A read-only source (doctor, engine.sh, start.sh --status, a report-only
# healthcheck) UPDATES an existing cache too: it is run-dir state, not
# openbeast.conf, and only a writable source could clear a stale "0" before —
# so after an unmount every read-only command paid the 2 s recheck, on every
# source, until a start happened to run (2026-11-16 review). It still never
# creates the file. (No per-process "already rechecked" shortcut: a marker
# inherited across a tailscaled restart would believe the boot-race "no"
# this recheck exists for.)
_ob_webui_on_443() {
  local rc cache="$ISLAND_STATE_DIR/webui-on-443"
  _ob_webui_443_probe && rc=0 || rc=$?
  if (( rc == 1 )) && [[ "$(head -n1 "$cache" 2>/dev/null)" == "0" ]]; then
    sleep "${OB_WEBUI_443_RECHECK_S:-2}"
    _ob_webui_443_probe && rc=0 || rc=$?
  fi
  if (( rc == 0 || rc == 1 )); then
    if [[ "${OB_CONF_READONLY:-}" != "1" ]]; then
      { mkdir -p "$ISLAND_STATE_DIR" && echo "$rc" > "$cache"; } 2>/dev/null || true
    elif [[ -f "$cache" ]]; then
      { echo "$rc" > "$cache"; } 2>/dev/null || true
    fi
    return "$rc"
  fi
  [[ "$(head -n1 "$cache" 2>/dev/null)" == "0" ]]
}
# 0 = :443 maps onto :3000, 1 = tailscale answered and it does not, 2 = no
# answer (not installed, not running, >3 s, unparseable).
_ob_webui_443_probe() {
  _ob_ts serve status --json 2>/dev/null | python3 -c '
import json, re, sys
try:
    web = json.load(sys.stdin).get("Web") or {}
except Exception:
    sys.exit(2)
for hp, cfg in web.items():
    if hp.endswith(":443") and any(re.search(r":3000/?$", str((h or {}).get("Proxy", "")))
                                   for h in ((cfg or {}).get("Handlers") or {}).values()):
        sys.exit(0)
sys.exit(1)' 2>/dev/null
}
# WEBUI_AUTH=false is honoured only while the WebUI is reachable from this
# machine alone. Auth off means "no login, everyone is admin@localhost", and
# that admin holds the privileged tool connection — bash. Two states put that
# on a network with no acknowledgement (review, webui-searxng):
#   - a non-loopback BIND_HOST: the WebUI binds it (compose HOST=), and the
#     only guard was the tool server's keyless check, which setup-mcpo-keys.sh
#     clears while the no-login admin UI (and its bash) stays on the LAN;
#   - a :443 mount left by setup-tailscale.sh (they persist), after the conf
#     or OPENBEAST_WEBUI_AUTH turned auth back off: start.sh recreated the
#     container auth-off behind the live mount.
# Either way login stays ON unless ALLOW_OPEN_WEBUI=true acknowledges it — the
# same acknowledgement setup-tailscale.sh --i-accept-open-webui records.
if [[ "$WEBUI_AUTH" != "true" && "$ALLOW_OPEN_WEBUI" != "true" ]]; then
  _ob_open_why=""
  if ! ob_bind_is_loopback "$BIND_HOST"; then
    _ob_open_why="BIND_HOST=$BIND_HOST puts the WebUI on that network"
  elif _ob_webui_on_443; then
    _ob_open_why="tailscale serve still publishes the WebUI on :443 (every tailnet device)"
  fi
  if [[ -n "$_ob_open_why" ]]; then
    WEBUI_AUTH=true
    # Derived (recorded): the conf, not this shell, decides on a re-source.
    _ob_derive WEBUI_AUTH true 0
    if [[ "${OB_CONF_WEBUI_AUTH_WARNED:-}" != "1" ]]; then
      echo "WARNING: WEBUI_AUTH=false ignored — $_ob_open_why, and with login" >&2
      echo "         off every visitor is the WebUI admin (with bash). Login stays ON;" >&2
      echo "         the built-in admin's password is in openbeast.conf after the first" >&2
      echo "         start. Set ALLOW_OPEN_WEBUI=true to really run it open." >&2
      export OB_CONF_WEBUI_AUTH_WARNED=1
    fi
  fi
  unset _ob_open_why
fi
# Open WebUI's CORS allowlist (docker-compose CORS_ALLOW_ORIGIN). Upstream's
# default is '*' WITH credentials, so Starlette echoed any Origin back: on an
# auth-off WebUI any web page the operator opened could POST the sign-in,
# read the admin token and run code (Functions) or read the tool-server key;
# with auth on, any page on any other tailnet host (ts.net is a public suffix,
# so they are all same-site with the WebUI's cookie) could read the admin's
# API. Socket.IO uses the same list, so it must name EVERY origin the WebUI is
# really opened from: loopback, the bind address, the tailnet name Tailscale
# Serve publishes it under — plus WEBUI_ORIGINS for anything else (your own
# reverse proxy). WEBUI_ORIGINS='*' restores upstream's wildcard.
# The tailnet name the WebUI is published under, from the most stable source
# that answers. `tailscale status` alone is transient: a start at boot races
# tailscaled (a user unit has no ordering against it), a logged-out or slow
# (>3 s) daemon gives nothing — and an origin list computed then left the
# tailnet UI failing Socket.IO's origin check until the next lucky restart.
# So: Self.DNSName, else the host of a `serve status` Web key ("<fqdn>:443",
# the mount itself), else the last name either gave (cached in the run dir).
_ob_webui_tailnet_name() {
  local name cache="$ISLAND_STATE_DIR/webui-tailnet-name"
  name=$(_ob_ts status --json 2>/dev/null | python3 -c '
import json, sys
try:
    print(((json.load(sys.stdin).get("Self") or {}).get("DNSName") or "").rstrip(".").lower())
except Exception:
    pass' 2>/dev/null) || name=""
  if [[ -z "$name" ]]; then
    name=$(_ob_ts serve status --json 2>/dev/null | python3 -c '
import json, sys
try:
    keys = list((json.load(sys.stdin).get("Web") or {}))
except Exception:
    sys.exit(0)
keys.sort(key=lambda k: not k.endswith(":443"))
for k in keys:
    h = k.rsplit(":", 1)[0].rstrip(".").lower()
    if h and "." in h:
        print(h)
        break' 2>/dev/null) || name=""
  fi
  # A DNS name only; anything else in the cache is ignored, never echoed.
  if [[ -n "$name" && "$name" =~ ^[a-z0-9.-]+$ ]]; then
    if [[ "${OB_CONF_READONLY:-}" != "1" ]]; then
      { mkdir -p "$ISLAND_STATE_DIR" && printf '%s\n' "$name" > "$cache.tmp" \
          && mv -f "$cache.tmp" "$cache"; } 2>/dev/null || rm -f "$cache.tmp" 2>/dev/null
    fi
  else
    name=$(head -n1 "$cache" 2>/dev/null || true)
    [[ "$name" =~ ^[a-z0-9.-]+$ ]] || name=""
  fi
  printf '%s' "$name"
}
_ob_webui_cors() {
  local extra list=() h fq
  extra="${OPENBEAST_WEBUI_ORIGINS:-$(_ob_conf_value WEBUI_ORIGINS || true)}"
  if [[ "${extra// /}" == "*" ]]; then echo '*'; return 0; fi
  list=("http://localhost:3000" "http://127.0.0.1:3000")
  if ! ob_bind_is_loopback "$BIND_HOST"; then
    case "$BIND_HOST" in
      0.0.0.0|::|"[::]")
        # Wildcard: every address of this box, as typed in a browser.
        for h in $(hostname -I 2>/dev/null); do
          [[ "$h" == *:* ]] && h="[$h]"
          list+=("http://$h:3000")
        done ;;
      *) h="$BIND_HOST"
         [[ "$h" == *:* && "$h" != \[* ]] && h="[$h]"
         list+=("http://$h:3000") ;;
    esac
    h="$(hostname 2>/dev/null | tr '[:upper:]' '[:lower:]')"
    [[ -n "$h" ]] && list+=("http://$h:3000")
  else
    # A loopback bind other than 127.0.0.1 (127.0.0.2, ::1): the WebUI binds
    # ONLY that address (compose HOST=), so it is opened as http://<it>:3000
    # and nothing else listed reaches it. Missing here, Socket.IO refused the
    # browser's own origin and chat streaming broke, while the Host list
    # below already allowed the address (2026-11-16 review).
    case "$BIND_HOST" in
      127.0.0.1|localhost|"") ;;
      *) h="$BIND_HOST"
         [[ "$h" == *:* && "$h" != \[* ]] && h="[$h]"
         list+=("http://$h:3000") ;;
    esac
  fi
  fq="${_OB_WEBUI_TS_FQDN-$(_ob_webui_tailnet_name)}"
  if [[ -n "$fq" ]]; then
    list+=("https://$fq")
    ob_bind_is_loopback "$BIND_HOST" || list+=("http://$fq:3000")
  fi
  for h in ${extra//[,;]/ }; do list+=("$h"); done
  local IFS=';'
  echo "${list[*]}"
}
# The tailnet name, looked up ONCE per source of this file (two `timeout 3`
# tailscale calls plus python when tailscaled is slow) and kept in
# _OB_WEBUI_TS_FQDN, so serve.sh's llama-server CORS origin reuses it
# instead of asking again. WEBUI_ORIGINS='*' needs no name: left unset.
unset _OB_WEBUI_TS_FQDN
_ob_wo="${OPENBEAST_WEBUI_ORIGINS:-$(_ob_conf_value WEBUI_ORIGINS || true)}"
[[ "${_ob_wo// /}" == "*" ]] || _OB_WEBUI_TS_FQDN="$(_ob_webui_tailnet_name)"
unset _ob_wo
OPENBEAST_WEBUI_CORS="$(_ob_webui_cors)"
export OPENBEAST_WEBUI_CORS
# The Host names the WebUI answers (docker-compose OB_WEBUI_HOSTS, enforced
# by scripts/webui/sitecustomize.py inside the container, with the shared
# agents/hostpolicy.py allowlist on top: loopback, this machine's name,
# *.ts.net). CORS does not stop
# DNS rebinding: a page that re-resolves its own name to 127.0.0.1 is "same
# origin" with the WebUI, and with login off it signs in as admin (bash).
# Its requests carry its own name in Host, so while login is off — which the
# guard above allows only on loopback — the WebUI answers loopback names
# alone (plus the hosts of WEBUI_ORIGINS). ALLOW_OPEN_WEBUI=true (login off
# on a network) is NOT a reason to drop the check: it says "let the network
# in", not "let any page the operator opens in", and a rebound page is still
# admin there. Its names come from the CORS list, which already holds the
# bind address(es), this machine's name and the tailnet name. With login on
# a rebound page has no session, and WEBUI_ORIGINS='*' is the operator's
# explicit "any site": both are '*', no check.
_ob_webui_hosts() {
  if [[ "$WEBUI_AUTH" == "true" || "$OPENBEAST_WEBUI_CORS" == "*" ]]; then
    echo '*'; return 0
  fi
  local list=(localhost 127.0.0.1 ::1) o h
  ob_bind_is_loopback "$BIND_HOST" && [[ "$BIND_HOST" != *:* ]] && list+=("$BIND_HOST")
  for o in ${OPENBEAST_WEBUI_CORS//;/ }; do
    h="${o#*://}"; h="${h%%/*}"
    # hostpolicy's form: an IPv6 literal keeps its brackets, a port goes.
    if [[ "$h" == \[* ]]; then h="${h%%\]*}]"; else h="${h%%:*}"; fi
    [[ -n "$h" ]] && list+=("$h")
  done
  local IFS=','
  echo "${list[*]}"
}
OPENBEAST_WEBUI_HOSTS="$(_ob_webui_hosts)"
export OPENBEAST_WEBUI_HOSTS
# ALLOW_OPEN_INFERENCE (env OPENBEAST_ALLOW_OPEN_INFERENCE) default false: the
# persisted form of setup-tailscale.sh --i-accept-open-inference — "yes,
# publish llama-server on :8443 with no beast-gate and no LLAMA_API_KEY".
# setup-tailscale writes it when that flag publishes; doctor.sh then WARNs
# about the keyless :8443 instead of FAILing. serve.sh takes it as the same
# "yes" for a keyless llama-server on a non-loopback BIND_HOST, which it
# otherwise refuses. Not exported: only those three read it, and all of them
# source this file.
ALLOW_OPEN_INFERENCE="$(_ob_bool "${OPENBEAST_ALLOW_OPEN_INFERENCE:-$(_ob_conf_value ALLOW_OPEN_INFERENCE || true)}" false ALLOW_OPEN_INFERENCE)"
# ob_tools_exposed_open — true when the tool server would listen off-loopback
# with no key: the state start.sh / doctor.sh / the tool server must refuse
# (or, with ALLOW_OPEN_TOOLS=true, shout about).
ob_tools_exposed_open() {
  ! ob_bind_is_loopback "$BIND_HOST" && [[ -z "$MCPO_ADMIN_KEY" && -z "$MCPO_GUEST_KEY" ]]
}
if ! ob_bind_is_loopback "$BIND_HOST"; then
  echo "WARNING: BIND_HOST=$BIND_HOST is not loopback — the stack's services are" >&2
  echo "         reachable from that network. Prefer Tailscale (scripts/setup-tailscale.sh)." >&2
  if ob_tools_exposed_open; then
    echo "WARNING: the tool server (:3001) has NO keys (MCPO_ADMIN_KEY/MCPO_GUEST_KEY):" >&2
    echo "         anyone who can reach $BIND_HOST:3001 can run shell commands as this user." >&2
    if [[ "$ALLOW_OPEN_TOOLS" == "true" ]]; then
      echo "         ALLOW_OPEN_TOOLS=true — acknowledged; the risk above still stands." >&2
    else
      echo "         The tool server will REFUSE to start like this. Run" >&2
      echo "         scripts/setup-mcpo-keys.sh, or set ALLOW_OPEN_TOOLS=true to acknowledge." >&2
    fi
  fi
fi
# SearXNG session-signing secret — per-install, never shipped in the repo
# (a committed key would be shared by every install on GitHub, and remote
# access exposes SearXNG beyond loopback). Generated ONCE here and persisted
# in openbeast.conf (mode 600) so daemon mode — which re-sources this file
# from a clean systemd environment — and every later restart reuse the same
# key. docker-compose.yml hard-requires the export (`:?`), so any compose
# caller must source this file first, which they all already do.
#
# NOT under OB_CONF_READONLY=1 (see the header): `bootstrap.sh --preflight`
# promises to write NOTHING and `doctor.sh` only diagnoses, yet both created
# openbeast.conf here on a fresh checkout. The secret stays empty for them.
SEARXNG_SECRET="${OPENBEAST_SEARXNG_SECRET:-$(_ob_conf_value SEARXNG_SECRET || true)}"
if [[ -z "$SEARXNG_SECRET" && "${OB_CONF_READONLY:-}" != "1" ]]; then
  SEARXNG_SECRET="$(openssl rand -hex 32 2>/dev/null)" \
    || SEARXNG_SECRET="$(od -An -tx1 -N32 /dev/urandom | tr -d ' \n')"
  _ob_conf="$REPO_DIR/openbeast.conf"
  if [[ ! -f "$_ob_conf" ]]; then
    ( umask 077; echo "# OpenBeast local config — all keys: openbeast.conf.example" > "$_ob_conf" )
  fi
  # A conf whose last line has no newline: appending straight onto it glued
  # the secret to that key's value (WEBUI_AUTH=trueSEARXNG_SECRET=…, read as
  # false from the next source on). Terminate the line first.
  if [[ -s "$_ob_conf" && -n "$(tail -c1 "$_ob_conf")" ]]; then
    printf '\n' >> "$_ob_conf"
  fi
  printf 'SEARXNG_SECRET=%s\n' "$SEARXNG_SECRET" >> "$_ob_conf"
  chmod 600 "$_ob_conf" 2>/dev/null || true
  _ob_conf_snapshot          # the file just changed (or was just created): re-read it
fi
export OPENBEAST_SEARXNG_SECRET="$SEARXNG_SECRET"

# ── Config lint: unknown keys and values that cannot work ───────────────────
# Nothing above ever looked at a key it did not ask for, so a typo was
# accepted in silence: `EDGE_GTAE=true` left the gate off while its operator
# believed remote clients were keyed. ob_conf_lint prints one finding per
# line (nothing when the file is clean):
#   - keys that no part of OpenBeast reads, with the nearest real key when
#     the spelling is close ("did you mean");
#   - integer keys holding something else;
#   - a SERVE_SCRIPT that is not in scripts/;
#   - whatever this file dropped while resolving (_OB_CONF_PROBLEMS).
# Always a WARNING, never a failure: the stack starts exactly as it would
# have. "Known" = every KEY= that openbeast.conf.example mentions (commented
# or not) plus _OB_CONF_EXTRA_KEYS, the keys something reads or writes that
# the example does not list. tests/test_scripts.sh pins that every key read
# anywhere in the repo is in one of the two — add a new key there, or here.
# Without openbeast.conf.example next to the conf (a stripped copy) the
# unknown-key half is skipped: there is nothing to compare against.
# (HY4_MEMGUARD_GIB: the dashboard reads it from the conf as the default alert
# floor. The dashboard's DASHBOARD_ALERT_<NAME> family is known by its prefix,
# in the awk below.)
_OB_CONF_EXTRA_KEYS="BEAST_ASSIST BEAST_ESCALATE CHAT_BASE_URL CHAT_PUBLIC_URL WEBUI_DEFAULT_ADMIN_PASSWORD HY4_MEMGUARD_GIB"
# Whole numbers that are used exactly as written (the port keys and the gate's
# limits take no inline comment — openbeast.conf.example says so)...
# (MEM_LIMIT_PCT is validated where it is resolved, above, and reported through
# _OB_CONF_PROBLEMS.)
_OB_CONF_INT_KEYS="ROUTER_PORT EDGE_PORT CHAT_PORT ARTIFACT_PORT NTFY_PORT NTFY_TS_PORT DASHBOARD_PORT MEM_RESERVE_GB EDGE_RATE_LIMIT EDGE_MAX_INFLIGHT EDGE_MAX_BODY EDGE_READ_TIMEOUT EDGE_CONNECT_TIMEOUT ARTIFACT_RETAIN_DAYS"
# ...and those whose reader strips a trailing `# comment` first.
_OB_CONF_INT_KEYS_COMMENT_OK="HYDRA_READY_GRACE AGENT_LOG_RETENTION_DAYS ISLAND_GRACE LLAMA_LOAD_GRACE"
# One-word keys read by their first word (_ob_word; BIND_HOST strips its own
# comment). An inline comment on them does not change the value, but the
# example's "inline comments are fine" note is only true for true/false keys,
# and every other reader of these lines (doctor rows, an operator's grep) sees
# the whole line — so it is said, not silent.
_OB_CONF_WORD_KEYS="BIND_HOST SERVE_SCRIPT REASONING WEIGHT_ENFORCE FILES_SHARDING CHAT_LOGIN_FROM ARTIFACT_LOGIN_FROM"
ob_conf_lint() {
  local conf="$REPO_DIR/openbeast.conf" example="$REPO_DIR/openbeast.conf.example" k v p
  for p in ${_OB_CONF_PROBLEMS[@]+"${_OB_CONF_PROBLEMS[@]}"}; do
    printf '%s\n' "$p"
  done
  [[ -f "$conf" ]] || return 0
  for k in $_OB_CONF_INT_KEYS; do
    v="$(_ob_conf_value "$k" || true)"
    [[ -z "$v" || "$v" =~ ^[0-9]+$ ]] \
      || printf "openbeast.conf: %s='%s' is not a whole number — it is used exactly as written (no inline comment, no units)\n" "$k" "$v"
  done
  for k in $_OB_CONF_INT_KEYS_COMMENT_OK; do
    v="$(_ob_conf_value "$k" || true)"; v="${v%%[[:space:]#]*}"
    [[ -z "$v" || "$v" =~ ^[0-9]+$ ]] || printf "openbeast.conf: %s='%s' is not a whole number\n" "$k" "$v"
  done
  for k in $_OB_CONF_WORD_KEYS; do
    v="$(_ob_conf_value "$k" || true)"
    [[ "$v" == *\#* ]] || continue
    p=""; _ob_word p "$v" "" "$k"
    printf "openbeast.conf: %s='%s' carries an inline comment — read as '%s' (put comments on their own line)\n" "$k" "$v" "$p"
  done
  # beast-den: values that cannot work (docs/BEAST_DEN.md). Checked whether
  # or not BEAST_DEN is on, so a conf is right before the switch is flipped.
  v="$(_ob_conf_value DEN_MAX_TERMINALS || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" ]] && { [[ ! "$v" =~ ^[0-9]+$ ]] || (( 10#$v < 1 || 10#$v > 64 )); }; then
    printf "openbeast.conf: DEN_MAX_TERMINALS='%s' is not a whole number from 1 to 64 — den.py clamps or ignores it\n" "$v"
  fi
  v="$(_ob_conf_value DEN_SPAWN_FLOOR_GIB || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" ]]; then
    if [[ ! "$v" =~ ^[0-9]+([.][0-9]+)?$ ]]; then
      printf "openbeast.conf: DEN_SPAWN_FLOOR_GIB='%s' is not a number of GiB — the den uses its default (4.5)\n" "$v"
    elif awk -v x="$v" 'BEGIN { exit !(x <= 2.5) }'; then
      printf "openbeast.conf: DEN_SPAWN_FLOOR_GIB='%s' is at or below memguard's 2.5 GiB floor — a new terminal could start the box toward a freeze; the den uses its default (4.5)\n" "$v"
    elif awk -v x="$v" 'BEGIN { exit !(x < 4.5) }'; then
      printf "openbeast.conf: DEN_SPAWN_FLOOR_GIB='%s' is below 4.5 (memguard's floor + 2) — inside the shedder's stop and kill zone, a new terminal would be shed at once; the den uses 4.5\n" "$v"
    fi
  fi
  v="$(_ob_conf_value DEN_MEM_MAX || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" ]] && { [[ ! "$v" =~ ^[0-9]+([.][0-9]+)?$ ]] || awk -v x="$v" 'BEGIN { exit !(x <= 0) }'; }; then
    printf "openbeast.conf: DEN_MEM_MAX='%s' is not a positive number of GiB\n" "$v"
  fi
  v="$(_ob_conf_value DEN_NOTIFY_TOPIC || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" && ! "$v" =~ ^[A-Za-z0-9_-]{1,64}$ ]]; then
    printf "openbeast.conf: DEN_NOTIFY_TOPIC='%s' is not an ntfy topic name ([A-Za-z0-9_-], at most 64) — den push stays off\n" "$v"
  elif [[ -n "$v" && -z "$(_ob_conf_value CHAT_NOTIFY_URL || true)" && -z "${CHAT_NOTIFY_URL:-}" ]]; then
    printf "openbeast.conf: DEN_NOTIFY_TOPIC is set but CHAT_NOTIFY_URL is not — the den posts to the chat notify server, so den push stays off\n"
  fi
  v="$(_ob_conf_value DEN_OPENCODE_PORT || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" ]] && { [[ ! "$v" =~ ^[0-9]+$ ]] || (( 10#$v < 1024 || 10#$v > 65535 )); }; then
    printf "openbeast.conf: DEN_OPENCODE_PORT='%s' is not a port from 1024 to 65535 — the den uses 49380\n" "$v"
  fi
  v="$(_ob_conf_value DEN_OPENCODE_MODE || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" && "$v" != "terminal" && "$v" != "service" ]]; then
    printf "openbeast.conf: DEN_OPENCODE_MODE='%s' is not terminal or service — the den uses terminal\n" "$v"
  fi
  v="$(_ob_conf_value DEN_PUSH_IOS || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" && "$v" != "open" && "$v" != "instant" ]]; then
    printf "openbeast.conf: DEN_PUSH_IOS='%s' is not open or instant — the den uses open (iOS on app open)\n" "$v"
  elif [[ "$v" == "instant" ]]; then
    if [[ "${OFFLINE:-false}" == "true" ]]; then
      printf "openbeast.conf: DEN_PUSH_IOS=instant with OFFLINE=true — no poll request leaves this box offline, so iOS stays on app open\n"
    fi
    if [[ -z "$(_ob_conf_value NTFY_BASE_URL || true)" && -z "${OPENBEAST_NTFY_BASE_URL:-}" ]]; then
      printf "openbeast.conf: DEN_PUSH_IOS=instant needs NTFY_BASE_URL (the URL the phone subscribed with) — no poll request is sent without it\n"
    fi
  fi
  v="$(_ob_conf_value DEN_PUSH_UPSTREAM || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" && ! "$v" =~ ^https://[A-Za-z0-9.-]+(:[0-9]+)?/?$ ]]; then
    printf "openbeast.conf: DEN_PUSH_UPSTREAM='%s' is not an https origin (https://host[:port]) — the iOS relay stays off\n" "$v"
  fi
  v="$(_ob_conf_value DEN_WORK_ROOTS || true)"; v="${v%%[[:space:]]#*}"
  if [[ -n "$v" ]]; then
    local _r _rr _old_ifs="$IFS"
    IFS=':'
    for _r in $v; do
      [[ -n "$_r" ]] || continue
      # shellcheck disable=SC2088  # matching a literal ~, not expanding one
      case "$_r" in "~"|"~/"*) _rr="$HOME${_r#\~}" ;; *) _rr="$_r" ;; esac
      if [[ "$_rr" != /* ]]; then
        printf "openbeast.conf: DEN_WORK_ROOTS entry '%s' is not an absolute path — den.py resolves it against beast-chat's working directory\n" "$_r"
      elif [[ "${_rr%/}" == "${REPO_DIR%/}" || "${_rr%/}/" == "${REPO_DIR%/}/"* ]]; then
        printf "openbeast.conf: DEN_WORK_ROOTS entry '%s' is the live checkout (or inside it) — den.py refuses every cwd there; work in a clone\n" "$_r"
      fi
    done
    IFS="$_old_ifs"
  fi
  v="$(_ob_conf_value DEN_BACKEND || true)"; v="${v%%[[:space:]#]*}"; v="${v//[\"\']/}"
  if [[ -n "$v" && "$v" != "tmux" && "$v" != "herdr" ]]; then
    printf "openbeast.conf: DEN_BACKEND='%s' is not tmux or herdr — the den refuses to start a terminal\n" "$v"
  fi
  local _k
  for _k in DEN_HERDR_BIN DEN_HERDR_STATE_DIR; do
    v="$(_ob_conf_value "$_k" || true)"; v="${v%%[[:space:]#]*}"; v="${v//[\"\']/}"
    # shellcheck disable=SC2088  # matching a literal ~, not expanding one
    if [[ -n "$v" && "$v" != /* && "$v" != "~/"* ]]; then
      printf "openbeast.conf: %s='%s' is not an absolute path\n" "$_k" "$v"
    fi
  done
  # beast-den M4 and D9 (agents/den_spark.py, agents/chat_continue.py)
  v="$(_ob_conf_value DEN_DRAIN || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" && ! "$v" =~ ^(all|agents|off)$ ]]; then
    printf "openbeast.conf: DEN_DRAIN='%s' is not all, agents or off — the den uses its default\n" "$v"
  fi
  v="$(_ob_conf_value DEN_MAX_AGENT_TERMINALS || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" ]] && { [[ ! "$v" =~ ^[0-9]+$ ]] || (( 10#$v > 64 )); }; then
    printf "openbeast.conf: DEN_MAX_AGENT_TERMINALS='%s' is not a whole number from 0 to 64 — no agent cap applies\n" "$v"
  fi
  v="$(_ob_conf_value DEN_BOOT_GRACE_S || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" && ! "$v" =~ ^[0-9]+$ ]]; then
    printf "openbeast.conf: DEN_BOOT_GRACE_S='%s' is not a whole number of seconds — the den uses 300\n" "$v"
  fi
  v="$(_ob_conf_value DEN_CONTINUE_TARGET || true)"; v="${v%%[[:space:]#]*}"
  if [[ -n "$v" && ! "$v" =~ ^(host|gate)$ ]]; then
    printf "openbeast.conf: DEN_CONTINUE_TARGET='%s' is not host or gate — Continue refuses until it is\n" "$v"
  elif [[ "$v" == gate && -z "$(_ob_conf_value DEN_CONTINUE_GATE_URL || true)" ]]; then
    printf "openbeast.conf: DEN_CONTINUE_TARGET=gate needs DEN_CONTINUE_GATE_URL — Continue refuses until it is set\n"
  fi
  v="$(_ob_conf_value DEN_MODE || true)"; v="${v%%[[:space:]#]*}"; v="${v//[\"\']/}"
  if [[ -n "$v" ]]; then
    case "$v" in
      O|o|S|s|isolated|ISOLATED) ;;
      *) printf "openbeast.conf: DEN_MODE='%s' is not O or S — the den runs in mode O (the operator account)\n" "$v" ;;
    esac
    if [[ "$v" == [Ss] || "$v" == [Ii][Ss][Oo]* ]] && [[ ! -x "$(_ob_conf_value DEN_S_PREFIX || echo /opt/beast-den/current)/bin/den-tmux" ]]; then
      printf "openbeast.conf: DEN_MODE=S but the isolated install is missing — run sudo ./scripts/den/setup-isolated.sh (docs/BEAST_DEN_MODE_S.md); until then every terminal start fails\n"
    fi
    if [[ "$v" == [Ss] || "$v" == [Ii][Ss][Oo]* ]]; then
      _ob_be="$(_ob_conf_value DEN_BACKEND || true)"; _ob_be="${_ob_be%%[[:space:]#]*}"; _ob_be="${_ob_be//[\"\']/}"
      if [[ "$_ob_be" == herdr ]]; then
        printf "openbeast.conf: DEN_MODE=S with DEN_BACKEND=herdr — mode S runs on tmux only, so the den refuses to start a terminal\n"
      fi
    fi
  fi
  if [[ "${BEAST_DEN:-false}" == "true" && "${BEAST_CHAT:-false}" != "true" ]]; then
    printf "openbeast.conf: BEAST_DEN=true but BEAST_CHAT is not — the den's web routes live inside beast-chat, so only scripts/den.sh works\n"
  fi
  # Only where this stack launches the model itself; start.sh says the same
  # thing, but only once the operator has asked for a start.
  v="$(_ob_conf_value SERVE_SCRIPT || true)"; [[ -z "$v" ]] || _ob_word v "$v" "" SERVE_SCRIPT
  if [[ -n "$v" && "${INFERENCE_MANAGED:-true}" == "true" && ! -f "$REPO_DIR/scripts/$v" ]]; then
    printf "openbeast.conf: SERVE_SCRIPT='%s' names no file in scripts/ — start.sh will refuse to launch it (list them: ls scripts/serve-*.sh)\n" "$v"
  fi
  [[ -f "$example" ]] || return 0
  # One awk for the whole comparison: a bash loop over ~90 known keys per
  # unknown one is slow, and this runs once per command. Distance is
  # optimal-string-alignment (a swapped pair counts 1: GTAE -> GATE).
  { grep -oE '^[[:space:]]*[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=' "$conf" 2>/dev/null || true; } \
    | tr -d ' \t=' | awk -v extra="$_OB_CONF_EXTRA_KEYS" '
      function min3(a, b, c) { return a < b ? (a < c ? a : c) : (b < c ? b : c) }
      function osa(s, t,    i, j, m, n, c, d) {
        m = length(s); n = length(t)
        for (i = 0; i <= m; i++) d[i, 0] = i
        for (j = 0; j <= n; j++) d[0, j] = j
        for (i = 1; i <= m; i++) for (j = 1; j <= n; j++) {
          c = (substr(s, i, 1) == substr(t, j, 1)) ? 0 : 1
          d[i, j] = min3(d[i-1, j] + 1, d[i, j-1] + 1, d[i-1, j-1] + c)
          if (i > 1 && j > 1 && substr(s, i, 1) == substr(t, j-1, 1) \
              && substr(s, i-1, 1) == substr(t, j, 1) && d[i-2, j-2] + 1 < d[i, j])
            d[i, j] = d[i-2, j-2] + 1
        }
        return d[m, n]
      }
      BEGIN { n = split(extra, e, " "); for (i = 1; i <= n; i++) known[e[i]] = 1 }
      NR == FNR {
        # openbeast.conf.example: `KEY=`, `#KEY=` and `#   KEY=<n>` all name a key.
        # An OPENBEAST_<NAME>= line there documents an ENV-ONLY name
        # (OPENBEAST_CONTEXT): written into the conf, nothing reads it.
        if (match($0, /^[#[:space:]]*[A-Z][A-Z0-9_]*=/)) {
          k = substr($0, RSTART, RLENGTH); gsub(/[#[:space:]=]/, "", k)
          if (k ~ /^OPENBEAST_/) envonly[k] = 1; else known[k] = 1
        }
        next
      }
      ($0 in known) || seen[$0]++ { next }
      # The alert thresholds of the dashboard: one conf key per rule setting.
      /^DASHBOARD_ALERT_[A-Z0-9_]+$/ { next }
      ($0 in envonly) {
        printf "openbeast.conf: '\''%s'\'' is an environment variable, not a conf key — export it in the shell instead. As written it is ignored\n", $0
        next
      }
      {
        u = toupper($0); hint = ""
        if (u in known) hint = u
        else if (u ~ /^OPENBEAST_/ && (substr(u, 11) in known)) hint = substr(u, 11)
        else {
          best = 99
          for (k in known) { d = osa(u, k); if (d < best || (d == best && k < hint)) { best = d; hint = k } }
          if (best > 2 || best * 3 > length(u)) hint = ""
        }
        if (hint != "") printf "openbeast.conf: unknown key '\''%s'\'' — did you mean %s? As written it is ignored\n", $0, hint
        else printf "openbeast.conf: unknown key '\''%s'\'' — nothing reads it (every key: openbeast.conf.example)\n", $0
      }' "$example" -
}
# Said once per command: the first process to source this file prints the
# findings and marks the environment, so serve.sh / configure-webui.sh /
# healthcheck.sh started underneath it do not repeat them. doctor.sh sets the
# mark itself and shows the same findings as rows instead.
if [[ -z "${OB_CONF_LINTED:-}" ]]; then
  # (`if`, not `[[ … ]] && echo`: callers source this under `set -e`.)
  while IFS= read -r _ob_lint; do
    if [[ -n "$_ob_lint" ]]; then echo "WARNING: $_ob_lint" >&2; fi
  done < <(ob_conf_lint 2>/dev/null || true)
  unset _ob_lint
  export OB_CONF_LINTED=1
fi
# Sourcing is over: drop the snapshot (see _ob_conf_value). From here on
# every lookup reads openbeast.conf fresh, so a caller that edits it sees
# its own write.
_ob_conf_snapshot_drop
