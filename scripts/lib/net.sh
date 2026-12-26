#!/bin/bash
# Network helpers shared by start.sh, scripts/doctor.sh and
# scripts/healthcheck.sh — the three scripts that PROBE the stack's services —
# and ts_admin, the one way setup-tailscale.sh and uninstall.sh change
# `tailscale serve`.
# Sourced, never executed; defines functions only (no `set --`, no
# shell-option changes, no output).
#
# One mapping, one place. Each of the three used to carry its own `case` on
# BIND_HOST and they drifted: healthcheck learned `::`, start.sh and doctor.sh
# did not, so with BIND_HOST=:: every probe they built was `http://:::8080/…`
# (curl rc=3, "malformed") — start.sh then waited forever on a healthy model.

# ob_probe_host <bind-address> — the host a LOCAL client must dial to reach a
# service bound to <bind-address>, URL-ready (IPv6 literals come back
# bracketed). Wildcards map to loopback; a specific address — a LAN or tailnet
# IP, or a non-default loopback such as 127.0.0.2 — must be dialled as
# itself, because a socket bound to it refuses every other destination.
#   0.0.0.0 / empty / localhost -> 127.0.0.1
#   :: / [::]                   -> [::1]  (answers whether or not the kernel
#                                         made the socket v6-only; 127.0.0.1
#                                         only reaches a dual-stack one)
#   ::1, fd7a::5, [fd7a::5]     -> [::1], [fd7a::5], [fd7a::5]
#   192.168.1.50, 127.0.0.2     -> unchanged
ob_probe_host() {
  local h="${1:-}"
  h="${h#[}"; h="${h%]}"
  case "$h" in
    ""|0.0.0.0|localhost)       printf '127.0.0.1\n' ;;
    ::|::0|0:0:0:0:0:0:0:0)     printf '[::1]\n' ;;
    *:*)                        printf '[%s]\n' "$h" ;;
    *)                          printf '%s\n' "$h" ;;
  esac
}

# ob_llama_ready <base-url> — 0 only when llama-server is READY: HTTP 200 with
# a {"status":"ok"} body. llama-server binds its port BEFORE it loads the
# model and answers /health with 503 {"error":{"message":"Loading model"}}
# for the whole load; `curl -s` exits 0 on that 503, so a bare "did curl
# succeed" probe calls a model healthy the moment the port binds — minutes
# before it can serve, and whether or not the load then OOMs.
ob_llama_ready() {
  local body
  body="$(curl -fsS -m 3 "${1%/}/health" 2>/dev/null)" || return 1
  [[ "$body" =~ \"status\"[[:space:]]*:[[:space:]]*\"ok\" ]]
}

# ob_ts_8443_raw_to <port> — what `tailscale serve` publishes on :8443:
#   0  :8443 proxies straight to <port> (a RAW inference mount, no gate)
#   1  tailscale answered and it does not
#   2  no answer (not installed, not running, >3 s, unparseable)
# `serve --bg` mounts persist across reboots and restarts, so a raw :8443
# made while LLAMA_API_KEY was set outlives that key. serve.sh asks this
# before it starts a keyless llama-server: the inference counterpart of
# conf.sh's _ob_webui_on_443.
ob_ts_8443_raw_to() {
  local out
  command -v tailscale >/dev/null 2>&1 || return 2
  # Captured, not piped: under a caller's pipefail a failing tailscale would
  # override the parser's answer.
  if command -v timeout >/dev/null 2>&1; then
    out="$(timeout 3 tailscale serve status --json 2>/dev/null)" || return 2
  else
    out="$(tailscale serve status --json 2>/dev/null)" || return 2
  fi
  printf '%s' "$out" | python3 -c '
import json, re, sys
try:
    web = json.load(sys.stdin).get("Web") or {}
except Exception:
    sys.exit(2)
pat = re.compile(r"^https?://[^/]+:" + re.escape(sys.argv[1]) + r"/?$")
for hp, cfg in web.items():
    if hp.endswith(":8443") and any(pat.match(str((h or {}).get("Proxy", "")))
                                    for h in ((cfg or {}).get("Handlers") or {}).values()):
        sys.exit(0)
sys.exit(1)' "$1" 2>/dev/null
}

# ob_webui_host_guard <webui-base-url> — is Open WebUI's Host allowlist
# (scripts/webui/sitecustomize.py, loaded through PYTHONPATH in compose)
# actually live in the RUNNING container? It fails open by design (a broken
# hook must not brick the chat UI on an image bump), and an image whose
# entrypoint resets PYTHONPATH or runs python -I never loads it at all — so
# nothing short of asking the container can tell. One request whose Host
# names a host no allowlist contains; the guard answers 400 (review
# 2026-11-16). Used by doctor.sh, start.sh and update.sh --images. Prints
# one word, and returns:
#   off  0  OPENBEAST_WEBUI_HOSTS is '*': no allowlist, by design (login on,
#           or the WebUI opened on purpose)
#   ok   0  the rebound Host was refused (400)
#   open 1  the rebound Host was SERVED: the guard is not installed
#   down 2  the WebUI did not answer at all
ob_webui_host_guard() {
  local code
  if [[ "${OPENBEAST_WEBUI_HOSTS:-}" == "*" ]]; then echo off; return 0; fi
  code="$(curl -s -o /dev/null -m 5 -w '%{http_code}' -H 'Host: rebind.invalid' \
            "${1%/}/api/version" 2>/dev/null)" || true
  case "$code" in
    400)                 echo ok;   return 0 ;;
    000)                 echo down; return 2 ;;
    [1-5][0-9][0-9])     echo open; return 1 ;;
    *)                   echo down; return 2 ;;   # no status at all
  esac
}

# ts_admin <tailscale args…> — run a tailscale admin command (a `serve`
# change) as this user when it is tailscaled's operator, else with sudo.
# Why: `tailscale serve` changes need root, OR the operator tailscaled was given
# (`tailscale up --operator=$USER`, as spark-root-setup.sh does on a Spark).
# As the operator a plain TCP mount needs no sudo, so the script runs
# unattended over ssh with no password prompt.
# The exception is a Unix socket: tailscaled answers "must be root to serve a
# path or Unix socket" to the operator, and it does so for ANY serve change
# once the serve config holds a socket mount (beast-chat's or beast-artifact's
# unix mode; seen on spark-1 with tailscale 1.106.4, 2026-12-04). That refusal
# gets its own message with the exact sudo command.
# A refused `serve` (no operator and no usable sudo: "Access denied: serve
# config denied", a sudo with no tty over ssh) says how to make this account
# the operator, once; the call's exit status is kept.
ts_admin() {
  local rc=0
  if [[ "$(tailscale debug prefs 2>/dev/null | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("OperatorUser", ""))
except Exception: print("")' 2>/dev/null)" == "$(id -un)" ]]; then
    local out=""
    out="$(tailscale "$@" 2>&1)" || rc=$?
    [[ -z "$out" ]] || printf '%s\n' "$out"
    if (( rc )) && grep -q 'must be root' <<< "$out"; then
      {
        echo "      ERROR: tailscale $* was refused (exit $rc)."
        echo "             tailscaled lets only root change a serve config that holds a"
        echo "             Unix socket; being the operator is not enough. Run this one"
        echo "             command with sudo, then re-run this script's --status:"
        echo "               sudo tailscale $*"
      } >&2
      return "$rc"
    fi
  else
    sudo tailscale "$@" || rc=$?
  fi
  if (( rc )) && [[ "${1:-}" == serve ]]; then
    {
      echo "      ERROR: tailscale $* was refused (exit $rc)."
      echo "             Serve changes need root or tailscaled's operator. Make $(id -un) the"
      echo "             operator once (then nothing here needs sudo):"
      echo "               sudo tailscale set --operator=$(id -un)"
      echo "             and re-run this script."
    } >&2
  fi
  return "$rc"
}
