#!/bin/bash
# OpenBeast remote access — one-shot Tailscale setup. Idempotent.
#
#   ./scripts/setup-tailscale.sh [--publish-searxng] [--publish-slot]
#                                [--publish-chat] [--publish-artifact]
#                                [--publish-ntfy] [--i-accept-open-webui]
#                                [--i-accept-open-inference]
#   ./scripts/setup-tailscale.sh  --unpublish-searxng | --unpublish-slot
#                               | --unpublish-chat | --unpublish-artifact
#                               | --unpublish-ntfy
#   ./scripts/setup-tailscale.sh  --status    # read-only: print the mount table
#
# What it does:
#   1. Installs tailscale (pacman; on apt/dnf systems it prints the steps
#      for Tailscale's signed repo and stops) and enables tailscaled
#   2. Joins your tailnet (prints a login URL on first run)
#   3. Publishes, tailnet-only, with automatic HTTPS:
#        https://<host>.<tailnet>.ts.net       → Open WebUI (:3000)
#        https://<host>.<tailnet>.ts.net:8443  → beast-gate, or the engine at INFERENCE_URL
#   4. Prints the URLs to use from your phone/laptop
#
# The identity tool server (:3001) and SearXNG (:8888) are NOT published by
# default — internal plumbing for the model, not human-facing services.
#
# --publish-searxng (client mode, docs/BEAST_SLOT.md) additionally
# publishes SearXNG at :8889 so a thin-client laptop's local web_search tool
# can use the rig's private metasearch. SECURITY: SearXNG has no auth and
# its rate limiter is off, so ANY tailnet device can search through it —
# same trust boundary as the llama endpoint, acceptable on a personal
# tailnet, never public (this script never funnels). Undo with
# --unpublish-searxng (standalone; doesn't rerun setup).
#
# --publish-slot publishes the beast-slot status/discovery API at :8444
# (→ the dashboard extension on :3002): read-only JSON — loaded model,
# slots busy/total, context, service health. Lets clients answer "what am
# I talking to" (llama-server ignores the requested model name). Requires
# the dashboard extension (./scripts/ext.sh enable dashboard). Undo with
# --unpublish-slot.
#
# --publish-chat publishes beast-chat at :8445 (→ agents/chat_server.py on
# CHAT_PORT): the operator console for the rig's own agent and job sessions —
# watch a campaign from a phone, steer an agent, stop one. Requires
# BEAST_CHAT=true in openbeast.conf. Two-tier auth (docs/BEAST_CHAT.md):
# READING is your tailnet login against CHAT_OPERATORS; WRITING (send, stop,
# start an agent) also needs a chat-scoped device key, because starting an
# agent is remote code execution on the rig. Undo with --unpublish-chat.
# --publish-artifact publishes beast-artifact at :8446 (→ the artifact
# server on ARTIFACT_PORT, default :3004): the gallery and the pages the
# model publishes, so an artifact URL opens on a phone. Requires
# BEAST_ARTIFACT=true in openbeast.conf. READ access is gated on the tailnet
# login ONLY when ARTIFACT_OPERATORS lists someone — an empty list means every
# signed-in tailnet device can read, and the flag says so out loud when it is.
# WRITES stay loopback-only either way, so nothing on the phone path can
# publish or delete. Undo with --unpublish-artifact.
# --publish-ntfy publishes the ntfy extension at :NTFY_TS_PORT (default 8447;
# → 127.0.0.1:NTFY_PORT, default 3005) so the phone's ntfy app can subscribe
# to beast-chat's and beast-den's notifications. Requires `./scripts/ext.sh
# enable ntfy`. Tailnet-only like everything here; access is whatever
# NTFY_DEFAULT_ACCESS says (open to the tailnet by default —
# extensions/ntfy/README.md). Undo with --unpublish-ntfy. On a host whose
# :8447 carries the status dashboard (spark-1 and the rig, docs/BEAST_SLOT.md)
# both refuse until NTFY_TS_PORT names another port, e.g. NTFY_TS_PORT=8448.
#
# The WebUI (:443) is published ONLY behind its login wall. Before mounting
# it the script persists WEBUI_AUTH=true, checks that the RUNNING WebUI
# actually enforces it (a container started before this run still has auth
# off — every visitor would be admin, with bash), and retires Open WebUI's
# built-in admin@localhost/"admin" account password. If the running WebUI has
# auth off, :443 is left unpublished until the stack is restarted and this
# script re-run. An explicit WEBUI_AUTH=false in openbeast.conf also blocks
# :443 unless --i-accept-open-webui says the open WebUI is intended. That
# acknowledgement is persisted as ALLOW_OPEN_WEBUI=true in openbeast.conf, so
# re-runs keep honouring it and doctor.sh reports the open :443 as a WARN
# (acknowledged) instead of a FAIL. Delete that line to take it back.
#
# Inference (:8443) is published ONLY behind something that knows who is
# calling: beast-gate (EDGE_GATE=true, per-device keys) or a shared
# LLAMA_API_KEY. With neither, llama-server would be open to every tailnet
# device, so :8443 is left unpublished unless --i-accept-open-inference says a
# keyless endpoint is intended. That acknowledgement is persisted as
# ALLOW_OPEN_INFERENCE=true in openbeast.conf; delete the line to take it back.
#
# --status prints which OpenBeast surface sits on which tailnet port and
# changes nothing: no sudo, no openbeast.conf write, no serve reconfiguring.
#
# Every mount targets the address its service actually BINDS (lib/net.sh
# ob_probe_host): BIND_HOST for the WebUI, inference, SearXNG, slot and
# artifact servers, OPENBEAST_CHAT_BIND for beast-chat. A hard-coded
# 127.0.0.1 served 502s on a rig bound to a specific LAN/tailnet address.
#
# Public internet exposure (tailscale funnel) is deliberately not offered.
# The tailnet is the security perimeter. See docs/REMOTE_ACCESS_PLAN.md.
set -euo pipefail

# `tailscale serve` changes go through ts_admin (scripts/lib/net.sh): no sudo
# for tailscaled's operator, so this runs unattended over ssh on a Spark, and
# the exact sudo command when a Unix-socket mount needs root. It lives in the
# lib because uninstall.sh unpublishes the same mounts the same way.
# The directory comes from a parameter expansion, not dirname: everything
# before the install step stays a bash builtin, so a box without coreutils on
# PATH still reaches the "install tailscale" steps.
_ts_here="${BASH_SOURCE[0]%/*}"
[[ "$_ts_here" == "${BASH_SOURCE[0]}" ]] && _ts_here=.
# shellcheck source=scripts/lib/net.sh
source "$_ts_here/lib/net.sh"

# beast-slot mount (--publish-slot). Mount ONLY /api/slot: a bare
# `--https=8444 → :3002` publishes the whole dashboard (HTML page +
# /api/status) to every tailnet device. The whole-dashboard mount is used
# ONLY on a tailscale build that has no --set-path at all, decided by asking
# its help text up front. Any failure of the path-scoped mount itself (a
# tailscaled hiccup, a cancelled sudo prompt, a conflicting :8444 config) used
# to be read as "no --set-path" and fell OPEN to the whole dashboard; now it
# is an error, and nothing wider is mounted.
_ts_has_set_path() {
  local _h
  # Captured, not piped into grep -q: under pipefail an early-exiting grep
  # SIGPIPEs tailscale and the pipeline reads as "no".
  _h="$(tailscale serve --help 2>&1 || true)"
  case "$_h" in *set-path*) return 0 ;; esac
  return 1
}
_publish_chat_mount() { # _publish_chat_mount <up-host>
  # CHAT_LOGIN_FROM=unix (lib/conf.sh): logins count only on CHAT_SOCKET, so
  # :8445 proxies to that socket and a host-network container dialling
  # 127.0.0.1 can no longer claim a login. Otherwise the TCP port, as before.
  if [[ "${CHAT_LOGIN_FROM:-loopback}" == unix ]]; then
    ts_admin serve --bg --https=8445 "unix:$CHAT_SOCKET"
    echo "      beast-chat published (tailnet-only, :8445 → unix:$CHAT_SOCKET)."
    [[ -S "$CHAT_SOCKET" ]] || echo "      NOTE: $CHAT_SOCKET does not exist yet — it appears when beast-chat starts."
  else
    ts_admin serve --bg --https=8445 "http://$1:${CHAT_PORT:-3003}"
    echo "      beast-chat published (tailnet-only, :8445 → :${CHAT_PORT:-3003})."
  fi
}

# _raw_inference_target <inference-url> <probe-host> <bind-host> — the URL a
# RAW :8443 mount proxies to: the engine at INFERENCE_URL, dialled the way a
# local client dials it. Fails (prints nothing) when INFERENCE_URL names
# another machine — that is never mounted raw.
_raw_inference_target() {
  local u="$1" h p
  # lib/backend.sh defines ob_url_is_local; a stripped copy without it has
  # no backends either, and conf.sh then resolves INFERENCE_URL to the local
  # llama default.
  if declare -F ob_url_is_local >/dev/null 2>&1; then
    ob_url_is_local "$u" "$2" "$3" || return 1
  fi
  u="${u#*://}"; u="${u%%/*}"
  if [[ "$u" == \[* ]]; then h="${u%%]*}]"; p="${u##*]}"; p="${p#:}"
  elif [[ "$u" == *:* ]]; then h="${u%:*}"; p="${u##*:}"
  else h="$u"; p=""; fi
  [[ -n "$p" ]] || { [[ "$1" == https://* ]] && p=443 || p=80; }
  printf 'http://%s:%s\n' "$(ob_probe_host "$h")" "$p"
}

_publish_artifact_mount() { # _publish_artifact_mount <up-host>
  # ARTIFACT_LOGIN_FROM=unix (lib/conf.sh): logins count only on
  # ARTIFACT_SOCKET, so :8446 proxies to that socket — the same move as
  # beast-chat's :8445. Otherwise the TCP port, as before.
  if [[ "${ARTIFACT_LOGIN_FROM:-loopback}" == unix ]]; then
    ts_admin serve --bg --https=8446 "unix:$ARTIFACT_SOCKET"
    echo "      beast-artifact published (tailnet-only, :8446 → unix:$ARTIFACT_SOCKET)."
    [[ -S "$ARTIFACT_SOCKET" ]] || echo "      NOTE: $ARTIFACT_SOCKET does not exist yet — it appears when beast-artifact starts."
  else
    ts_admin serve --bg --https=8446 "http://$1:${ARTIFACT_PORT:-3004}"
    echo "      beast-artifact published (tailnet-only, :8446 → :${ARTIFACT_PORT:-3004})."
  fi
}

_publish_slot_mount() { # _publish_slot_mount <upstream-host>
  if _ts_has_set_path; then
    # Reset :8444 first. tailscale serve keeps one handler per path, so
    # adding /api/slot left any earlier "/" (whole dashboard) handler in
    # place — from the no-set-path fallback below, or the old fall-open —
    # and "re-run to narrow it" narrowed nothing. A failed mount below thus
    # leaves :8444 unpublished, never wider.
    ts_admin serve --https=8444 off >/dev/null 2>&1 || true
    if ! ts_admin serve --bg --https=8444 --set-path=/api/slot "http://$1:${DASHBOARD_PORT:-3002}/api/slot"; then
      echo "      ERROR: could not mount :8444/api/slot (tailscale's message is above)." >&2
      echo "             NOT falling back to publishing the whole dashboard. Fix the cause" >&2
      echo "             and re-run: ./scripts/setup-tailscale.sh --publish-slot" >&2
      return 1
    fi
    echo "      beast-slot status API published (tailnet-only, :8444/api/slot)."
  else
    ts_admin serve --bg --https=8444 "http://$1:${DASHBOARD_PORT:-3002}"
    echo "      beast-slot published (tailnet-only, :8444 → :${DASHBOARD_PORT:-3002})."
    echo "      NOTE: this tailscale build has no --set-path, so the whole"
    echo "            dashboard (page + /api/status) is tailnet-visible."
    echo "            Update tailscale and re-run to narrow it to /api/slot."
  fi
}

# The upstream a tailnet port proxies now ("" when unmounted), from
# `tailscale serve status` (a "https://host:PORT" header, then "|-- / proxy URL").
_mount_upstream() { # _mount_upstream <port>
  tailscale serve status 2>/dev/null | awk -v p=":$1" '
    /^https:\/\// { h = $1; on = (length(h) > length(p) && substr(h, length(h) - length(p) + 1) == p); next }
    on && / proxy / { sub(/.* proxy /, ""); print; exit }'
}
# Is tailnet port PORT mounted now? The :443 header carries no port token,
# so it has its own pattern (as in _print_mounts).
_serve_mounted() { # _serve_mounted <port>
  local now
  now="$(tailscale serve status 2>/dev/null || true)"
  if [[ "$1" == 443 ]]; then
    printf '%s\n' "$now" | grep -qE '^https://[^ :]+(:443)?( |$)'
  else
    printf '%s\n' "$now" | grep -qE "^https://[^ ]+:$1( |$)"
  fi
}
# Take an earlier mount of PORT down because it must not stay published, and
# check that it went. tailscaled refuses any serve change from its operator
# once the config holds a Unix-socket mount; that refusal used to be thrown
# away and the report said "NOT published" with the surface still up.
# Returns 1 (and adds PORT to TAKEDOWN_REFUSED) when it is still mounted.
TAKEDOWN_REFUSED=""
_take_down() { # _take_down <port>
  # No mount seen: still send a quiet off. `serve status` errors are
  # swallowed above, so an empty table is no proof the port is down.
  if ! _serve_mounted "$1"; then
    ts_admin serve --https="$1" off >/dev/null 2>&1 || true
    return 0
  fi
  ts_admin serve --https="$1" off || true   # its output and errors shown
  _serve_mounted "$1" || { echo "      Took the earlier :$1 mount down."; return 0; }
  {
    echo "      ERROR: :$1 is STILL PUBLISHED — the take-down was refused."
    echo "             Take it down by hand, then re-run this script:"
    echo "               sudo tailscale serve --https=$1 off"
  } >&2
  TAKEDOWN_REFUSED+=" $1"
  return 1
}
# The dashboard's loopback port (openbeast.conf is not loaded yet when the flags are read).
_dashboard_port() {
  local v="${DASHBOARD_PORT:-}"
  [[ -n "$v" ]] || v="$(grep -E '^DASHBOARD_PORT=' "$(cd "$(dirname "$0")/.." && pwd)/openbeast.conf" 2>/dev/null \
    | tail -1 | cut -d= -f2- | tr -d "\"'")"
  echo "${v:-3002}"
}
# The tailnet port ntfy is published on: env OPENBEAST_NTFY_TS_PORT >
# openbeast.conf NTFY_TS_PORT > 8447 (read like _dashboard_port: the conf is
# not loaded when the flags are read, and --unpublish-ntfy stays conf.sh-free).
# Another OpenBeast surface's port is refused: mounting ntfy there would
# silently replace that surface.
_ntfy_ts_port() {
  local v="${OPENBEAST_NTFY_TS_PORT:-}"
  [[ -n "$v" ]] || v="$(grep -E '^[[:space:]]*NTFY_TS_PORT[[:space:]]*=' "$(cd "$(dirname "$0")/.." && pwd)/openbeast.conf" 2>/dev/null \
    | tail -1 | cut -d= -f2- | tr -d "\"' ")"
  v="${v:-8447}"
  if [[ ! "$v" =~ ^[0-9]{1,5}$ ]] || (( 10#$v < 1 || 10#$v > 65535 )); then
    echo "      ERROR: NTFY_TS_PORT='$v' is not a port number." >&2
    exit 2
  fi
  v=$((10#$v))   # 08448 → 8448: no octal surprise, no dodging the list below
  if [[ " 443 8443 8444 8445 8446 8889 " == *" $v "* ]]; then
    echo "      ERROR: NTFY_TS_PORT=$v is another OpenBeast surface's tailnet port (setup-tailscale.sh --status); pick a free one, e.g. 8448." >&2
    exit 2
  fi
  echo "$v"
}
# :8447 is ntfy's default port, but the status dashboard is mounted there by
# hand (docs/BEAST_SLOT.md): never re-point or unmount it from an ntfy flag.
_refuse_if_dashboard_on() { # _refuse_if_dashboard_on <tailnet-port>
  local up; up="$(_mount_upstream "$1")"; up="${up%/}"
  # Ask beast-watch uses a private socket instead of the loopback port.
  if [[ "$up" == *":$(_dashboard_port)" || "$up" == unix:*/beast-watch.sock ]]; then
    echo "      ERROR: :$1 serves the status dashboard ($up; docs/BEAST_SLOT.md)." >&2
    echo "             Publish ntfy on another port instead: NTFY_TS_PORT=8448 in openbeast.conf" >&2
    echo "             (extensions/ntfy/README.md § Port clash), or move the dashboard first." >&2
    exit 1
  fi
}

STATUS_ONLY=0
PUBLISH_SEARXNG=0
PUBLISH_SLOT=0
PUBLISH_CHAT=0
PUBLISH_ARTIFACT=0
PUBLISH_NTFY=0
ACCEPT_OPEN_WEBUI=0
ACCEPT_OPEN_INFERENCE=0
for _arg in "$@"; do
  case "$_arg" in
    --publish-searxng)   PUBLISH_SEARXNG=1 ;;
    --unpublish-searxng)
      ts_admin serve --https=8889 off
      echo "SearXNG unpublished from the tailnet (:8889 off)."
      exit 0 ;;
    --publish-slot)      PUBLISH_SLOT=1 ;;
    --unpublish-slot)
      ts_admin serve --https=8444 off
      echo "beast-slot status API unpublished from the tailnet (:8444 off)."
      exit 0 ;;
    --publish-chat)      PUBLISH_CHAT=1 ;;
    --unpublish-chat)
      # No conf needed to unpublish: the mount is keyed by the PUBLISHED port
      # (8445), not by CHAT_PORT. Keeping this branch conf-free means it still
      # works on a rig whose openbeast.conf is broken — exactly when you most
      # want to take a surface down.
      ts_admin serve --https=8445 off
      echo "beast-chat unpublished from the tailnet (:8445 off)."
      exit 0 ;;
    --publish-artifact)  PUBLISH_ARTIFACT=1 ;;
    --unpublish-artifact)
      ts_admin serve --https=8446 off
      echo "beast-artifact unpublished from the tailnet (:8446 off)."
      exit 0 ;;
    --publish-ntfy)      PUBLISH_NTFY=1; _NTFY_TS="$(_ntfy_ts_port)" || exit $? ;;
    --unpublish-ntfy)
      _NTFY_TS="$(_ntfy_ts_port)" || exit $?
      _refuse_if_dashboard_on "$_NTFY_TS"
      ts_admin serve --https="$_NTFY_TS" off
      echo "ntfy unpublished from the tailnet (:$_NTFY_TS off)."
      exit 0 ;;
    --i-accept-open-webui) ACCEPT_OPEN_WEBUI=1 ;;
    --i-accept-open-inference) ACCEPT_OPEN_INFERENCE=1 ;;
    --status)           STATUS_ONLY=1 ;;
    # The whole header block, however long it grows (a fixed line range cut
    # it short the moment a paragraph was added).
    -h|--help) awk 'NR > 1 && !/^#/ {exit} NR > 1 {sub(/^# ?/, ""); print}' "$0"; exit 0 ;;
    *) echo "Unknown option: $_arg (see --help)" >&2; exit 2 ;;
  esac
done

# The mount table: which OpenBeast surface sits on which tailnet port, and
# whether it is mounted right now. `tailscale serve status` names upstreams,
# not features. Purely informational — never fails the caller.
# :8447 and the ntfy port (NTFY_TS_PORT, :8447 by default) are labelled by
# what they proxy: ntfy, or the dashboard mounted by hand.
_label_shared() { # _label_shared <tailnet-port> <ntfy-loopback-port> <ntfy-tailnet-port>
  local up; up="$(_mount_upstream "$1")"; up="${up%/}"
  case "$up" in
    "") if [[ "$1" == "$3" ]]; then echo "ntfy push notifications (:$2)"
        else echo "status dashboard, by hand (:$(_dashboard_port))"; fi ;;
    *":$2") echo "ntfy push notifications (:$2)" ;;
    unix:*/beast-watch.sock) echo "status dashboard (beast-watch socket)" ;;
    *":$(_dashboard_port)") echo "status dashboard (:$(_dashboard_port))" ;;
    *) echo "other ($up)" ;;
  esac
}

_print_mounts() { # _print_mounts <chat-port> <artifact-port> [ntfy-port]
  local serve_now row port what state ntfy_ts extra=()
  ntfy_ts="$(_ntfy_ts_port)" || ntfy_ts=8447
  [[ "$ntfy_ts" == 8447 ]] || extra=("$ntfy_ts|$(_label_shared "$ntfy_ts" "${3:-3005}" "$ntfy_ts")")
  # beast-diffusion's page (scripts/video.sh publish, BEAST_VIDEO_TS_PORT),
  # unless ntfy was moved onto the same port and its row already names it.
  local bv_ts="${BEAST_VIDEO_TS_PORT:-8448}"
  [[ "$bv_ts" == "$ntfy_ts" || "$bv_ts" == 8447 ]] || extra+=("$bv_ts|beast-diffusion page (scripts/video.sh)")
  serve_now="$(tailscale serve status 2>/dev/null || true)"
  echo "      Tailnet serve mounts:"
  printf '        %-6s  %-34s  %s\n' "PORT" "SURFACE" "STATE"
  for row in \
    "443|Open WebUI (:3000)" \
    "8443|inference (llama-server / beast-gate)" \
    "8444|beast-slot status API (:${DASHBOARD_PORT:-3002})" \
    "8445|beast-chat console (:$1)" \
    "8446|beast-artifact pages (:$2)" \
    "8447|$(_label_shared 8447 "${3:-3005}" "$ntfy_ts")" \
    ${extra[@]+"${extra[@]}"} \
    "8889|SearXNG for thin clients (:8888)"; do
    port="${row%%|*}"; what="${row#*|}"
    # The default :443 entry prints WITHOUT a port token, so it needs its own
    # pattern; a port-keyed grep alone silently omits the WebUI.
    if [[ "$port" == "443" ]]; then
      printf '%s\n' "$serve_now" | grep -qE '^https://[^ :]+(:443)?( |$)' && state=published || state=-
    else
      printf '%s\n' "$serve_now" | grep -qE "^https://[^ ]+:$port( |$)" && state=published || state=-
    fi
    printf '        %-6s  %-34s  %s\n' "$port" "$what" "$state"
  done
}

# A plain read of one openbeast.conf key. lib/conf.sh is NOT sourced before
# the join or by --status (it may write a generated secret into
# openbeast.conf), so the keys needed that early are read with a grep.
_conf_file="$(cd "$(dirname "$0")/.." && pwd)/openbeast.conf"
_conf_get() { # _conf_get <KEY> <default>
  local v
  v="$(grep -E "^[[:space:]]*$1[[:space:]]*=" "$_conf_file" 2>/dev/null | tail -n1 \
       | sed -E 's/^[^=]*=[[:space:]]*//; s/[[:space:]]+(#.*)?$//; s/^["'\'']//; s/["'\'']$//' || true)"
  printf '%s\n' "${v:-$2}"
}

if [[ $STATUS_ONLY -eq 1 ]]; then
  # Read-only by construction: the two port labels come from the env / conf
  # through _conf_get.
  command -v tailscale >/dev/null 2>&1 || {
    echo "tailscale is not installed — nothing is published on a tailnet." >&2; exit 1; }
  echo "Current serve config (tailscale serve status):"
  tailscale serve status 2>/dev/null | sed 's/^/      /' || true
  echo ""
  _print_mounts "${OPENBEAST_CHAT_PORT:-$(_conf_get CHAT_PORT 3003)}" \
                "${OPENBEAST_ARTIFACT_PORT:-$(_conf_get ARTIFACT_PORT 3004)}" \
                "${OPENBEAST_NTFY_PORT:-$(_conf_get NTFY_PORT 3005)}"
  exit 0
fi

# Tailnet machine name — becomes https://<name>.<tailnet>.ts.net everywhere.
# env TS_HOSTNAME > openbeast.conf TS_HOSTNAME > a per-host-class default:
# "beast" on a rig (chosen 2026-07-07; independent of the system hostname),
# none on a DGX Spark, where a pair of boxes both joining as "beast" would
# collide, so _join_name refuses until the conf names the box.
TS_HOSTNAME="${TS_HOSTNAME:-$(_conf_get TS_HOSTNAME "")}"
if [[ -n "$TS_HOSTNAME" && ! "$TS_HOSTNAME" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]]; then
  echo "Error: TS_HOSTNAME='$TS_HOSTNAME' is not a tailnet machine name" \
       "(lowercase letters, digits, dashes; at most 63)." >&2
  exit 1
fi

# _join_name <host-class> — the name a FIRST join uses: TS_HOSTNAME, else the
# class default. Fails (prints why) when there is none.
_join_name() {
  if [[ -n "$TS_HOSTNAME" ]]; then printf '%s\n' "$TS_HOSTNAME"; return 0; fi
  if [[ "$1" == spark ]]; then
    echo "Error: set TS_HOSTNAME in openbeast.conf (e.g. TS_HOSTNAME=spark-1)" \
         "before this DGX Spark joins the tailnet — every box defaulting to" \
         "'beast' would collide." >&2
    return 1
  fi
  printf 'beast\n'
}

# _name_note <current-tailnet-name> — on an already-joined machine the name is
# never changed here; say so when the configured one differs.
_name_note() {
  if [[ -n "$TS_HOSTNAME" && -n "$1" && "$1" != "$TS_HOSTNAME" ]]; then
    echo "      NOTE: joined as '$1', but TS_HOSTNAME is '$TS_HOSTNAME'. This script"
    echo "            never renames a joined machine; to rename it (every URL"
    echo "            and client --host changes): tailscale set --hostname=$TS_HOSTNAME"
  fi
}

if [[ $EUID -eq 0 ]]; then
  echo "Run as your normal user — the script sudo's only where needed." >&2
  exit 1
fi

echo "=== OpenBeast remote access setup (Tailscale) ==="
echo ""

# --- 1. Install + enable -----------------------------------------------------
if ! command -v tailscale >/dev/null 2>&1; then
  echo "[1/4] Installing tailscale..."
  if command -v pacman >/dev/null 2>&1; then
    sudo pacman -S --needed --noconfirm tailscale
  else
    # NOT `curl https://tailscale.com/install.sh | sh`: that runs an
    # unverified remote script, which sudo's internally, as root on the rig.
    # Tailscale's packages come from its own signed apt/dnf repository —
    # adding that repo is a decision for the operator to see and make, so
    # print the steps and stop. (pacman above installs from the distro's
    # signed repo, which is why that branch may act.)
    {
      echo "Error: tailscale is not installed, and this script does not pipe a"
      echo "       remote installer into a root shell. Install it from Tailscale's"
      echo "       signed package repository, then re-run this script:"
      if command -v apt-get >/dev/null 2>&1; then
        echo ""
        echo "       Debian / Ubuntu — follow the steps for your release at"
        echo "         https://tailscale.com/download/linux"
        echo "       (they add pkgs.tailscale.com's signing key and apt source), then:"
        echo "         sudo apt-get update && sudo apt-get install tailscale"
      elif command -v dnf >/dev/null 2>&1; then
        echo ""
        echo "       Fedora / RHEL — follow the steps for your release at"
        echo "         https://tailscale.com/download/linux"
        echo "       (they add the pkgs.tailscale.com repo, gpgcheck on), then:"
        echo "         sudo dnf install tailscale"
      else
        echo ""
        echo "       No supported package manager found here — see"
        echo "         https://tailscale.com/download"
      fi
      echo ""
      echo "       Afterwards:  ./scripts/setup-tailscale.sh   (it is idempotent)"
    } >&2
    exit 1
  fi
else
  echo "[1/4] tailscale already installed."
fi

if ! systemctl is-active --quiet tailscaled; then
  echo "      Enabling tailscaled..."
  sudo systemctl enable --now tailscaled
  sleep 1
else
  echo "      tailscaled already running."
fi

# --- 2. Join the tailnet -----------------------------------------------------
if tailscale status >/dev/null 2>&1; then
  _ts_name="$(tailscale status --json 2>/dev/null | python3 -c '
import sys, json
try: print(json.load(sys.stdin).get("Self", {}).get("HostName", ""))
except Exception: print("")' 2>/dev/null || true)"
  echo "[2/4] Already joined a tailnet${_ts_name:+ as '$_ts_name'}."
  _name_note "$_ts_name"
else
  _host_class="$(REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)" bash -c \
    'source "$REPO_DIR/scripts/lib/engine.sh" >/dev/null 2>&1; ob_engine_host_class' 2>/dev/null || echo rig)"
  _join_as="$(_join_name "$_host_class")" || exit 1
  echo "[2/4] Joining your tailnet as '$_join_as' — a browser login URL will print below."
  echo "      (Sign in with any SSO account; the free plan is plenty.)"
  sudo tailscale up --hostname="$_join_as"
fi

# --- 3. Publish WebUI + API over HTTPS, tailnet-only -------------------------
# `tailscale serve --https` needs two one-time toggles on the tailnet
# (not on this machine): MagicDNS and HTTPS Certificates. Without them the
# serve command blocks silently-forever — learned the hard way on first
# run. Check proactively and walk the user through it instead.
_ts_ready() {
  tailscale status --json 2>/dev/null | python3 -c "
import sys, json
d = json.load(sys.stdin)
ok = bool(d.get('Self', {}).get('DNSName')) and bool(d.get('CertDomains'))
print('yes' if ok else 'no')"
}

echo "[3/4] Configuring tailscale serve (tailnet-only HTTPS)..."
if [[ "$(_ts_ready)" != "yes" ]]; then
  echo ""
  echo "      One-time tailnet setup needed (takes ~20 seconds, whole tailnet):"
  echo "        1. Open   https://login.tailscale.com/admin/dns"
  echo "        2. Enable 'MagicDNS'            (if not already on)"
  echo "        3. Enable 'HTTPS Certificates'  (further down the same page;"
  echo "           the cert-transparency warning is expected — only machine"
  echo "           NAMES become public, your services stay tailnet-only)"
  echo ""
  echo -n "      Waiting for the toggles"
  # Bounded (30 min): an unattended/scripted run must not hang forever on a
  # browser toggle nobody is going to click.
  _ts_waited=0
  while [[ "$(_ts_ready)" != "yes" ]]; do
    if [[ $_ts_waited -ge 1800 ]]; then
      echo ""
      echo "      Timed out after 30 min waiting for the admin-console toggles." >&2
      echo "      Enable MagicDNS + HTTPS Certificates, then re-run this script" >&2
      echo "      (it is idempotent)." >&2
      exit 1
    fi
    sleep 5
    _ts_waited=$((_ts_waited + 5))
    echo -n "."
  done
  echo " done!"
fi
# Resolve settings via lib/conf.sh, not an ad-hoc grep: that keeps the
# documented env-var-over-conf precedence and one parser for the whole repo.
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=/dev/null
source "$(dirname "$0")/lib/conf.sh"
# shellcheck source=/dev/null
source "$(dirname "$0")/lib/net.sh"   # ob_probe_host (conf.sh sources it too)

# beast-hydra holds the fleet's node keys and trusts identity only through
# the gate (docs/BEAST_HYDRA_PLAN.md §6.7, §10 decision 4): publishing a raw
# inference port under HYDRA=true would put an un-gated door in front of it.
# Refuse BEFORE anything is mounted. hydra's own :HYDRA_PORT is never
# published by this script, gate or no gate.
if [[ "${HYDRA:-false}" == "true" && "${EDGE_GATE:-false}" != "true" ]]; then
  echo "Error: hydra holds node keys: enable EDGE_GATE=true to publish inference." >&2
  echo "       (HYDRA=true refuses a raw :8443 → engine mount. Set EDGE_GATE=true in" >&2
  echo "       openbeast.conf, ./stop.sh && ./start.sh -d, then re-run this script.)" >&2
  exit 1
fi

# Where each mount must point: the address its service BINDS, dialled the
# way a local client dials it (wildcard -> loopback, IPv6 bracketed, a
# specific LAN/tailnet address as itself — a socket bound there refuses
# 127.0.0.1, so a loopback mount was a 502).
UP_HOST="$(ob_probe_host "$BIND_HOST")"
CHAT_UP_HOST="$(ob_probe_host "${OPENBEAST_CHAT_BIND:-127.0.0.1}")"
_is_loop() { case "$1" in 127.*|"[::1]") return 0 ;; *) return 1 ;; esac; }

# --- 3a. The WebUI login boundary, BEFORE the WebUI goes tailnet-wide -------
# Local-only installs run WEBUI_AUTH=false (no login wall). Going remote is
# exactly when per-user auth + RBAC start to matter, so persist it in
# openbeast.conf (idempotent) — and do it before :443 exists, not after.
CONF="$REPO_DIR/openbeast.conf"
touch "$CONF"
if ! grep -qE '^[[:space:]]*WEBUI_AUTH[[:space:]]*=' "$CONF"; then
  printf '\n# Remote access enabled — require a WebUI login (RBAC tiers apply).\nWEBUI_AUTH=true\n' >> "$CONF"
  WEBUI_AUTH=true
  echo "      Enabled WebUI login (WEBUI_AUTH=true in openbeast.conf)."
else
  # Conf and effective value separately: lib/conf.sh forces login ON while a
  # :443 mount is live (or BIND_HOST is not loopback), so "WEBUI_AUTH=false"
  # in the file can resolve to true here — saying only "true" hid that.
  _conf_auth="$(_ob_conf_value WEBUI_AUTH || true)"
  if [[ "${_conf_auth:-}" != "${WEBUI_AUTH:-false}" ]]; then
    echo "      WEBUI_AUTH already set — openbeast.conf says ${_conf_auth:-<empty>}, effective: ${WEBUI_AUTH:-false}"
    echo "      (an OPENBEAST_WEBUI_AUTH override, or login kept on because :443 is still"
    echo "       published or BIND_HOST is a network address — ALLOW_OPEN_WEBUI=true is the"
    echo "       only way to run it open there)"
  else
    echo "      WEBUI_AUTH already set — resolves to: ${WEBUI_AUTH:-false}"
  fi
  unset _conf_auth
fi

# What the RUNNING WebUI enforces (public /api/config → features.auth):
# true / false / unknown (not running — it will start from the conf).
# One word, always: a failed curl under pipefail must not print a second line.
_webui_live_auth() {
  local cfg
  cfg=$(curl -s -m 5 "http://$UP_HOST:3000/api/config" 2>/dev/null) || cfg=""
  printf '%s' "$cfg" | python3 -c "
import sys, json
try:
    a = json.load(sys.stdin).get('features', {}).get('auth')
except Exception:
    a = None
print('unknown' if a is None else ('true' if a else 'false'))" 2>/dev/null \
    || echo unknown
}

# When /api/config does not answer, "not running" and "an auth-off container
# still booting" look the same — and start.sh does not wait for the WebUI.
# Ask docker which it is: absent | unqueryable | <status>:<env auth>.
_webui_container() {
  command -v docker >/dev/null 2>&1 || { echo absent; return 0; }
  local out
  if ! out=$(docker inspect -f '{{.State.Status}}{{range .Config.Env}} {{.}}{{end}}' \
               open-webui 2>&1); then
    if printf '%s' "$out" | grep -qi 'no such'; then echo absent; else echo unqueryable; fi
    return 0
  fi
  local status=${out%% *} auth=false
  [[ " $out " == *" WEBUI_AUTH=true "* ]] && auth=true
  echo "${status}:${auth}"
}

WEBUI_PUBLISHED=0
_webui_block=""
# The flag given on an earlier run, persisted (see below), counts as given.
ACCEPT_FROM_FLAG=$ACCEPT_OPEN_WEBUI
[[ "${ALLOW_OPEN_WEBUI:-false}" == "true" ]] && ACCEPT_OPEN_WEBUI=1
if [[ "${WEBUI_AUTH:-false}" != "true" ]]; then
  if [[ $ACCEPT_OPEN_WEBUI -eq 1 ]]; then
    echo "      WARNING: WEBUI_AUTH=false and --i-accept-open-webui given — publishing"
    echo "               the WebUI with NO login. Every tailnet device is admin, with"
    echo "               bash through the privileged tool connection."
  else
    _webui_block="WEBUI_AUTH=false in openbeast.conf — publishing it would make every
               tailnet device an admin (with bash). Remove that line (or set it to
               true), restart the stack, and re-run; or pass --i-accept-open-webui
               if an open WebUI on your tailnet is really what you want."
  fi
else
  _live="$(_webui_live_auth)"
  _ct=""
  if [[ "$_live" == unknown ]]; then
    _ct="$(_webui_container)"
    if [[ "$_ct" == running:* ]]; then
      # Up but not answering: booting (migrations, embedding download).
      _wait_s="${WEBUI_WAIT_S:-90}"
      echo "      Open WebUI is starting — waiting up to ${_wait_s}s for it to answer..."
      _deadline=$((SECONDS + _wait_s))
      while [[ "$_live" == unknown ]] && (( SECONDS < _deadline )); do
        sleep 2
        _live="$(_webui_live_auth)"
      done
    fi
  fi
  case "$_live" in
    false)
      _webui_block="the RUNNING WebUI was started with auth OFF (the conf change only
               applies on restart). Publishing now would make every tailnet device
               an admin. Restart the stack (./stop.sh && ./start.sh), then re-run
               this script to publish the WebUI." ;;
    true)
      # Open WebUI's built-in admin@localhost was created with upstream's
      # fixed password "admin" while auth was off. Retire it before the
      # login page is reachable from the tailnet.
      if ! "$REPO_DIR/scripts/configure-webui.sh" --secure-default-admin; then
        _webui_block="admin@localhost still has upstream's default password, or the
               WebUI would not say whether it does, and it was not rotated (see
               the warning above). Change it, then re-run."
      fi ;;
    *)
      case "$_ct" in
        running:true)
          _webui_block="the WebUI container is up but never answered, so its default
               admin password could not be checked. Re-run this script once it is up." ;;
        absent|*:true)
          # Not running (no container: the normal state after ./stop.sh, or a
          # stopped one that restarts auth on). Its volume may still hold
          # admin@localhost with upstream's "admin" password from auth-off
          # use, and nothing here can check that until it answers. Publishing
          # anyway put a known admin password on the tailnet from the WebUI's
          # first boot until start.sh's backgrounded configure-webui got to
          # it — and for good if that rotation failed (it only warns).
          _webui_block="the WebUI is not running, so its default admin password could
               not be checked before going tailnet-wide. Start the stack
               (./start.sh), wait for the WebUI, then re-run this script." ;;
        running:*|*:false)
          # A container carrying WEBUI_AUTH=false keeps it (restart:
          # unless-stopped) until compose recreates it.
          _webui_block="the open-webui container was created with auth OFF and is not
               answering yet. Publishing now would make every tailnet device an
               admin once it boots. Restart the stack (./stop.sh && ./start.sh),
               wait for the WebUI, then re-run this script." ;;
        *)
          _webui_block="the WebUI is not answering and docker could not be asked
               whether an auth-off open-webui container exists. Start the stack
               (./start.sh), wait for the WebUI, then re-run this script." ;;
      esac ;;
  esac
fi
if [[ -n "$_webui_block" ]]; then
  echo "      NOT publishing the WebUI (:443): $_webui_block" >&2
  # An earlier run may have mounted it — take it down rather than leave an
  # open admin UI on the tailnet.
  _take_down 443 || true
else
  ts_admin serve --bg --https=443  "http://$UP_HOST:3000"
  WEBUI_PUBLISHED=1
  # Persist --i-accept-open-webui: without a recorded acknowledgement doctor
  # FAILed this deliberate configuration on every run, forever. Replace any
  # earlier assignment; keep the conf 0600 (it holds the stack's secrets);
  # write a temp file in the same dir and mv, so a crash never truncates it.
  if [[ "${WEBUI_AUTH:-false}" != "true" && $ACCEPT_FROM_FLAG -eq 1 \
        && "${ALLOW_OPEN_WEBUI:-false}" != "true" ]]; then
    _conf_tmp="$(umask 077; mktemp "$CONF.XXXXXX")"
    # An interrupt before the mv must not leave a copy of the conf (its
    # secrets) beside it: EXIT removes it, INT/TERM become an exit first.
    trap 'rm -f "${_conf_tmp:-}"' EXIT; trap 'exit 130' INT; trap 'exit 143' TERM
    { grep -vE '^[[:space:]]*ALLOW_OPEN_WEBUI[[:space:]]*=' "$CONF" || true
      printf '\n# --i-accept-open-webui: the WebUI is published on :443 with NO login, on purpose.\nALLOW_OPEN_WEBUI=true\n'
    } > "$_conf_tmp"
    chmod 600 "$_conf_tmp" && mv -f "$_conf_tmp" "$CONF"
    ALLOW_OPEN_WEBUI=true
    echo "      Recorded ALLOW_OPEN_WEBUI=true in openbeast.conf (delete it to take the"
    echo "      acknowledgement back; doctor.sh warns about the open :443 while it is set)."
  fi
fi

# :8443 = the inference endpoint remote clients use. When beast-gate is
# enabled (EDGE_GATE=true) publish IT instead of raw llama-server: the gate
# adds per-device keys, a path allowlist (no /lora-adapters, /slots,
# /v1/stream for remote callers), rate limits, and an inference audit. Raw
# llama-server stays on loopback for the local command center either way.
#
# A raw mount with NO key is the one case that needs a yes: every tailnet
# node — shared-in users included — would get the GPU plus llama-server's
# whole route table (/lora-adapters, /slots, /props, /v1/stream/<id>). The
# WebUI on :443 has needed --i-accept-open-webui for that; inference needed
# nothing. Same mechanism now: the gate, a shared key, or an explicit
# --i-accept-open-inference, which is persisted as ALLOW_OPEN_INFERENCE=true
# exactly as ALLOW_OPEN_WEBUI is (conf.sh resolves both, env over conf).
_EDGE_GATE="${EDGE_GATE:-false}"
_EDGE_PORT="${EDGE_PORT:-8090}"
# The raw mount's target is the engine itself, at INFERENCE_URL — the same
# address beast-gate's upstream follows (start.sh OPENBEAST_LLAMA_UPSTREAM).
# It was a fixed :8080, so on a TensorFold / vLLM box (:8000) the raw :8443
# proxied to a port nothing listened on (502) while saying "published".
# An INFERENCE_URL on ANOTHER machine is never mounted raw: tailscale serve
# would hand the tailnet that box's engine with no identity in front; the
# gate is the way to publish it.
RAW_TARGET="$(_raw_inference_target "${INFERENCE_URL:-http://127.0.0.1:8080}" \
                "${OPENBEAST_PROBE_HOST:-}" "$BIND_HOST")" || RAW_TARGET=""
INFERENCE_PUBLISHED=0
ALLOW_OPEN_INFERENCE="${ALLOW_OPEN_INFERENCE:-false}"
# The flag given on an earlier run, persisted (see below), counts as given.
ACCEPT_INFERENCE_FROM_FLAG=$ACCEPT_OPEN_INFERENCE
[[ "$ALLOW_OPEN_INFERENCE" == "true" ]] && ACCEPT_OPEN_INFERENCE=1
if [[ "$_EDGE_GATE" == "true" ]]; then
  ts_admin serve --bg --https=8443 "http://$UP_HOST:${_EDGE_PORT:-8090}"
  INFERENCE_PUBLISHED=1
  echo "      Inference published via beast-gate (:8443 → :${_EDGE_PORT:-8090} → llama-server)."
  echo "      Remote devices need an enrolled key: ./scripts/clients.sh enroll <id>"
elif [[ -z "$RAW_TARGET" ]]; then
  {
    echo "      NOT publishing inference (:8443): INFERENCE_URL=$INFERENCE_URL is another"
    echo "               machine, and a raw mount would hand the tailnet that engine with"
    echo "               no identity in front. Publish it through beast-gate: set"
    echo "               EDGE_GATE=true in openbeast.conf, ./stop.sh && ./start.sh -d, then"
    echo "               re-run this script (the gate follows INFERENCE_URL)."
  } >&2
  _take_down 8443 || true
elif [[ -n "${LLAMA_API_KEY:-}" ]]; then
  ts_admin serve --bg --https=8443 "$RAW_TARGET"
  INFERENCE_PUBLISHED=1
  echo "      Inference published RAW (:8443 → ${RAW_TARGET##*:}) behind the shared LLAMA_API_KEY."
  echo "      (If the stack was started before that key was set, restart it — the"
  echo "      running llama-server is keyless until then.) For per-device keys +"
  echo "      audit, set EDGE_GATE=true in openbeast.conf and re-run (docs/BEAST_SLOT.md)."
elif [[ $ACCEPT_OPEN_INFERENCE -eq 1 ]]; then
  echo "      WARNING: no EDGE_GATE, no LLAMA_API_KEY and --i-accept-open-inference given —"
  echo "               publishing llama-server with NO key. Every tailnet device can use"
  echo "               the GPU and reach its whole route table."
  ts_admin serve --bg --https=8443 "$RAW_TARGET"
  INFERENCE_PUBLISHED=1
  # Persist the acknowledgement the way --i-accept-open-webui is persisted:
  # replace any earlier assignment, keep the conf 0600, temp file + mv.
  if [[ $ACCEPT_INFERENCE_FROM_FLAG -eq 1 && "$ALLOW_OPEN_INFERENCE" != "true" ]]; then
    _conf_tmp="$(umask 077; mktemp "$CONF.XXXXXX")"
    # An interrupt before the mv must not leave a copy of the conf (its
    # secrets) beside it: EXIT removes it, INT/TERM become an exit first.
    trap 'rm -f "${_conf_tmp:-}"' EXIT; trap 'exit 130' INT; trap 'exit 143' TERM
    { grep -vE '^[[:space:]]*ALLOW_OPEN_INFERENCE[[:space:]]*=' "$CONF" || true
      printf '\n# --i-accept-open-inference: llama-server is published on :8443 with NO key and NO gate, on purpose.\nALLOW_OPEN_INFERENCE=true\n'
    } > "$_conf_tmp"
    chmod 600 "$_conf_tmp" && mv -f "$_conf_tmp" "$CONF"
    ALLOW_OPEN_INFERENCE=true
    echo "      Recorded ALLOW_OPEN_INFERENCE=true in openbeast.conf (delete it to take the"
    echo "      acknowledgement back)."
  fi
else
  {
    echo "      NOT publishing inference (:8443): llama-server has no key and beast-gate is"
    echo "               off, so EVERY tailnet device (shared-in users included) could use"
    echo "               the GPU and reach /lora-adapters, /slots and /props. Choose one,"
    echo "               then re-run this script:"
    echo "                 1. Per-device keys (recommended): set EDGE_GATE=true in"
    echo "                    openbeast.conf, ./stop.sh && ./start.sh -d, then enroll each"
    echo "                    device with ./scripts/clients.sh enroll <id>"
    echo "                 2. One shared key: set LLAMA_API_KEY=<secret> in openbeast.conf,"
    echo "                    ./stop.sh && ./start.sh -d"
    echo "                 3. Open on purpose: re-run with --i-accept-open-inference"
    echo "                    (recorded as ALLOW_OPEN_INFERENCE=true in openbeast.conf)"
  } >&2
  # An earlier run may have mounted it — take it down rather than leave a
  # keyless llama-server on the tailnet.
  _take_down 8443 || true
fi
if [[ $PUBLISH_SEARXNG -eq 1 ]]; then
  # Client mode (docs/BEAST_SLOT.md): the laptop's local web_search
  # tool calls the rig's SearXNG. Tailnet-only like everything else; see
  # the security note in the header.
  ts_admin serve --bg --https=8889 "http://$UP_HOST:8888"
  echo "      SearXNG published for thin clients (tailnet-only, :8889 → :8888)."
fi
if [[ $PUBLISH_SLOT -eq 1 ]]; then
  # beast-slot discovery (docs/BEAST_SLOT.md): read-only status JSON from
  # the dashboard extension. Best-effort preflight — publishing without the
  # extension enabled just serves 502s until it is.
  # The resolved list (lib/conf.sh, sourced above: OPENBEAST_EXTENSIONS over
  # the conf), the same check as ntfy's below.
  if [[ " ${EXTENSIONS:-} " != *" dashboard "* ]]; then
    echo "      WARNING: dashboard extension not in EXTENSIONS — the slot API"
    echo "               will 502 until: ./scripts/ext.sh enable dashboard && ./stop.sh && ./start.sh"
  fi
  _publish_slot_mount "$UP_HOST"
fi
if [[ $PUBLISH_CHAT -eq 1 ]]; then
  # beast-chat (docs/BEAST_CHAT.md). Unlike the slot API this mounts "/" on
  # purpose: the console is a page plus its own API, and every route under it
  # enforces the same two-tier auth in-process. There is nothing here to
  # narrow with --set-path.
  if [[ "${BEAST_CHAT:-false}" != "true" ]]; then
    echo "      WARNING: BEAST_CHAT is not true in openbeast.conf — :8445 will"
    echo "               502 until: set BEAST_CHAT=true && ./stop.sh && ./start.sh"
  fi
  _publish_chat_mount "$CHAT_UP_HOST"
  if [[ "${CHAT_LOGIN_FROM:-loopback}" != unix ]] && ! _is_loop "$CHAT_UP_HOST"; then
    # The console trusts Tailscale-User-Login only from a LOOPBACK peer (the
    # header is otherwise forgeable), and tailscaled dials this address from
    # itself — so logins are not honoured through this mount.
    echo "      NOTE: beast-chat binds $CHAT_UP_HOST, not loopback — tailnet logins are NOT"
    echo "            honoured through :8445 (identity headers count only from 127.0.0.1)."
    echo "            Unset OPENBEAST_CHAT_BIND to restore login-gated reads."
  fi
  if [[ -z "${CHAT_OPERATORS:-}" ]]; then
    echo "      NOTE: CHAT_OPERATORS is empty — EVERY login on your tailnet can"
    echo "            read every session. Set it in openbeast.conf to pin it to you."
  fi
  echo "      Writing (send/stop/start) needs a chat-scoped device key:"
  echo "        ./scripts/clients.sh enroll phone --label \"My phone\" --scope chat"
fi
if [[ $PUBLISH_ARTIFACT -eq 1 ]]; then
  # beast-artifact (docs/BEAST_ARTIFACT_PLAN.md): the gallery + the pages the
  # model publishes. Best-effort preflight — publishing while BEAST_ARTIFACT
  # is off just serves 502s until the server is running. conf.sh is already
  # sourced above, so ARTIFACT_PORT/BEAST_ARTIFACT are resolved here.
  if [[ "${BEAST_ARTIFACT:-false}" != "true" ]]; then
    echo "      WARNING: BEAST_ARTIFACT is not true — :8446 will 502 until:"
    echo "               set BEAST_ARTIFACT=true in openbeast.conf, then ./stop.sh && ./start.sh"
  fi
  _publish_artifact_mount "$UP_HOST"
  if [[ "${ARTIFACT_LOGIN_FROM:-loopback}" != unix ]] && ! _is_loop "$UP_HOST"; then
    # There is no 'public' visibility (private/tailnet only). The server
    # trusts Tailscale-User-Login from loopback OR from a peer whose address
    # is the one the connection was accepted on — tailscaled dialling the
    # BIND_HOST address from this box (artifact-security-1). So the mount
    # works; what BIND_HOST adds is a LAN-reachable port that answers 404.
    echo "      NOTE: beast-artifact binds $UP_HOST (BIND_HOST). tailnet logins are honoured"
    echo "            through :8446 from this host (tailscale serve dials $UP_HOST from"
    echo "            here); a LAN caller that dials :${ARTIFACT_PORT:-3004} directly is anonymous"
    echo "            and gets 404 for everything."
  fi
  # Honesty about the READ gate: "gated on ARTIFACT_OPERATORS" is only true
  # when that list has somebody in it. Empty means every signed-in device on
  # the tailnet reads the gallery — the operator must hear that now, at the
  # moment they open the port, not discover it later.
  _ART_OPS="${OPENBEAST_ARTIFACT_OPERATORS:-$(_ob_conf_value ARTIFACT_OPERATORS || true)}"
  if [[ -z "$_ART_OPS" ]]; then
    # conf.sh already resolved it (env override, then openbeast.conf).
    _ART_OPS="${CHAT_OPERATORS:-}"
  fi
  _ART_ADMINS="${OPENBEAST_ARTIFACT_ADMINS:-$(_ob_conf_value ARTIFACT_ADMINS || true)}"
  if [[ -z "${_ART_OPS// /}" ]]; then
    echo "      WARNING: neither ARTIFACT_OPERATORS nor CHAT_OPERATORS is set — reads"
    echo "            are NOT gated to a list. Every device signed in to your tailnet"
    echo "            can open the gallery and every artifact marked 'tailnet'."
    if [[ -z "${_ART_ADMINS// /}" ]]; then
      echo "            PRIVATE pages (the default) open for NOBODY from a phone, you"
      echo "            included: the rig owns them (owner 'rig') and no login is an"
      echo "            admin until an operator (or ARTIFACT_ADMINS) names one."
    fi
    echo "            Gate it:  echo 'ARTIFACT_OPERATORS=you@example.com' >> openbeast.conf"
    echo "                      ./stop.sh && ./start.sh"
  else
    echo "      Reads are gated on the tailnet login (ARTIFACT_OPERATORS=$_ART_OPS)."
  fi
  echo "      Publishing stays loopback-only — a phone can view, never write."
fi
if [[ $PUBLISH_NTFY -eq 1 ]]; then
  # The ntfy extension binds 127.0.0.1 whatever BIND_HOST says (its compose
  # fragment), so the mount always dials loopback.
  if [[ " ${EXTENSIONS:-} " != *" ntfy "* ]]; then
    echo "      WARNING: the ntfy extension is not in EXTENSIONS — :$_NTFY_TS will 502 until:"
    echo "               ./scripts/ext.sh enable ntfy && ./stop.sh && ./start.sh"
  fi
  _refuse_if_dashboard_on "$_NTFY_TS"
  ts_admin serve --bg --https="$_NTFY_TS" "http://127.0.0.1:${NTFY_PORT:-3005}"
  echo "      ntfy published (tailnet-only, :$_NTFY_TS → 127.0.0.1:${NTFY_PORT:-3005})."
  if [[ "${OPENBEAST_NTFY_DEFAULT_ACCESS:-read-write}" != "deny-all" ]]; then
    echo "      NOTE: ntfy access is ${OPENBEAST_NTFY_DEFAULT_ACCESS:-read-write} — every tailnet device can"
    echo "            subscribe to (and post on) a topic whose name it knows. Use a long"
    echo "            topic, or lock it down: extensions/ntfy/README.md § Locking it down."
  fi
  if [[ -z "${CHAT_NOTIFY_URL:-}" ]]; then
    echo "      NOTE: CHAT_NOTIFY_URL is empty — beast-chat sends nothing until it is set."
  fi
fi
echo "      Done. Current serve config:"
tailscale serve status | sed 's/^/      /'

# The rig publishes several ports now: print the mapping the operator
# actually reasons about (the same table `--status` prints on its own).
echo ""
_print_mounts "${CHAT_PORT:-3003}" "${ARTIFACT_PORT:-3004}" "${NTFY_PORT:-3005}"

# --- 4. Report ---------------------------------------------------------------
FQDN=$(tailscale status --json | python3 -c "import sys,json; print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))")
echo ""
echo "[4/4] OpenBeast is reachable from every device on your tailnet:"
echo ""
if [[ $WEBUI_PUBLISHED -eq 1 ]]; then
  echo "  Chat (Open WebUI):   https://$FQDN"
elif [[ " $TAKEDOWN_REFUSED " == *" 443 "* ]]; then
  echo "  Chat (Open WebUI):   STILL PUBLISHED (take-down refused) — run: sudo tailscale serve --https=443 off"
else
  echo "  Chat (Open WebUI):   NOT published yet — see the message above, then re-run."
fi
if [[ $INFERENCE_PUBLISHED -eq 1 ]]; then
  echo "  API (OpenAI-compat): https://$FQDN:8443/v1"
elif [[ " $TAKEDOWN_REFUSED " == *" 8443 "* ]]; then
  echo "  API (OpenAI-compat): STILL PUBLISHED (take-down refused) — run: sudo tailscale serve --https=8443 off"
else
  echo "  API (OpenAI-compat): NOT published — see the three options above, then re-run."
fi
echo ""
echo "  Phone:  install the Tailscale app, sign in, open the chat URL,"
echo "          then 'Add to Home Screen' — Open WebUI installs as an app."
echo "  Laptop: install Tailscale (tailscale.com/download), sign in —"
echo "          both URLs just work in any browser."
if [[ $INFERENCE_PUBLISHED -eq 1 ]]; then
  echo "  Agents: point OpenCode/any OpenAI client at the API:"
  echo "          \"baseURL\": \"https://$FQDN:8443/v1\""
fi
if [[ $PUBLISH_SEARXNG -eq 1 ]]; then
  echo ""
  echo "  Thin clients (scripts/setup-client.sh on the laptop):"
  echo "          SEARXNG_URL=https://$FQDN:8889"
  echo "          (any tailnet device can search through this — undo with"
  echo "           ./scripts/setup-tailscale.sh --unpublish-searxng)"
fi
if [[ $PUBLISH_SLOT -eq 1 ]]; then
  echo ""
  echo "  beast-slot discovery:  https://$FQDN:8444/api/slot"
  echo "          (read-only model/slots/health JSON — undo with"
  echo "           ./scripts/setup-tailscale.sh --unpublish-slot)"
fi
if [[ $PUBLISH_CHAT -eq 1 ]]; then
  echo ""
  echo "  beast-chat console:    https://$FQDN:8445"
  echo "          Open it on the phone and 'Add to Home Screen'. Reading is"
  echo "          your tailnet login; sending/stopping needs a chat-scoped"
  echo "          device key (./scripts/clients.sh enroll phone --scope chat)."
  echo "          Undo with ./scripts/setup-tailscale.sh --unpublish-chat"
fi
if [[ $PUBLISH_ARTIFACT -eq 1 ]]; then
  echo ""
  echo "  Artifacts (beast-artifact):  https://$FQDN:8446/"
  echo "          (gallery + published pages, view-only from the tailnet —"
  echo "           undo with ./scripts/setup-tailscale.sh --unpublish-artifact)"
fi
if [[ $PUBLISH_NTFY -eq 1 ]]; then
  echo ""
  echo "  Notifications (ntfy):  https://$FQDN:$_NTFY_TS"
  echo "          Subscribe in the ntfy app to the topic in CHAT_NOTIFY_URL."
  echo "          iPhone: read the iOS caveat in extensions/ntfy/README.md."
  echo "          Undo with ./scripts/setup-tailscale.sh --unpublish-ntfy"
fi
echo ""
echo "  Full walkthrough + verification checklist: docs/INSTALL.md §7"
echo "  Installing a client device (laptop):       docs/INSTALL.md §8"
echo ""
echo "  Note: services now bind 127.0.0.1 by default (see BIND_HOST in"
echo "  openbeast.conf.example). Devices reach them via the tailnet, not"
echo "  raw LAN IPs. Restart the stack (./stop.sh && ./start.sh) if it was"
echo "  running before this setup."
if [[ -n "$TAKEDOWN_REFUSED" ]]; then
  echo "" >&2
  echo "  ERROR: still published although it must not be:$TAKEDOWN_REFUSED (take-down refused; see above)." >&2
  exit 1
fi
