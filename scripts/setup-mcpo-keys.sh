#!/bin/bash
# Enable RBAC Phase 2: per-profile tool-server keys (docs/RBAC_PLAN.md).
#
# Generates two random keys and persists them in openbeast.conf:
#   MCPO_ADMIN_KEY — admin profile: all 20 tools (the 19 MCP tools plus weather)
#   MCPO_GUEST_KEY — guest profile: web_search + fetch + weather ONLY
#                    (GUEST_TOOLS in agents/openapi_tools.py; anything else
#                    answers 404 for this key)
#
# The identity tool server (agents/openapi_tools.py, :3001) checks the
# Bearer key on every call, and configure-webui.sh binds each WebUI
# connection to its profile key — so a guest can't reach admin tools even
# if they bypass the WebUI's grant filter (below-app enforcement).
#
# With --with-jwt, additionally generates IDENTITY_JWT_SECRET: Open WebUI
# then signs every tool call's identity as an HS256 JWT (via
# FORWARD_USER_INFO_HEADER_JWT_SECRET in docker-compose) and the tool server
# verifies it — identity headers can no longer be forged (enterprise).
#
# Idempotent: existing keys are left untouched (use --rotate to replace). A
# key line that is present but EMPTY (`MCPO_ADMIN_KEY=`) counts as absent —
# that is how the stack reads it — and gets a generated value in place.
#
# Usage:
#   ./scripts/setup-mcpo-keys.sh              # generate profile keys if absent
#   ./scripts/setup-mcpo-keys.sh --with-jwt   # also enable signed identity
#   ./scripts/setup-mcpo-keys.sh --rotate     # replace existing keys
#   ./scripts/setup-mcpo-keys.sh --help       # this text; changes nothing

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
CONF="$REPO_DIR/openbeast.conf"

ROTATE=false
WITH_JWT=false
# Every argument is checked BEFORE anything is written: this script turns on
# keyed RBAC at the next restart, so `--help` or a typo must not run it.
for _arg in "$@"; do
  case "$_arg" in
    --rotate)   ROTATE=true ;;
    --with-jwt) WITH_JWT=true ;;
    -h|--help)
      # shellcheck source=scripts/lib/usage.sh
      source "$SCRIPT_DIR/lib/usage.sh"
      ob_usage "$0"; exit 0 ;;
    *) echo "Unknown option: $_arg (see --help)" >&2; exit 2 ;;
  esac
done

genkey() { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }

# Lock the conf down BEFORE any key lands in it: under the default umask,
# `touch` creates a 644 file — world-readable exactly while keys are being
# appended (and forever, if the script dies before the trailing chmod).
umask 077
touch "$CONF"
chmod 600 "$CONF"

# True when NAME has a non-empty value, read the way lib/conf.sh reads it
# (_ob_conf_value: last assignment wins, whitespace and one pair of quotes
# trimmed). `NAME=` and `NAME=""` are NOT set: the stack resolves them to
# empty and the tool server stays keyless.
_key_has_value() { # _key_has_value <NAME>
  local line
  line="$(grep -E "^[[:space:]]*${1}[[:space:]]*=" "$CONF" | tail -n1)" || return 1
  line="${line#*=}"
  line="${line#"${line%%[![:space:]]*}"}"
  line="${line%"${line##*[![:space:]]}"}"
  line="${line#\"}"; line="${line%\"}"
  line="${line#\'}"; line="${line%\'}"
  [[ -n "$line" ]]
}

# Replace every NAME= line with a freshly generated value, in place.
_write_key() { # _write_key <NAME>
  local name="$1" newval tmp
  newval="$(genkey)"
  # The new key reaches awk through its ENVIRONMENT, never argv: `sed -i
  # "s|…|NAME=<key>|"` put the fresh secret in /proc/<pid>/cmdline, which
  # every local uid can read. /proc/<pid>/environ is owner-only. The temp
  # file is created under umask 077 (above) in the conf's own directory,
  # so the rename is atomic and the result stays 0600.
  tmp="$(mktemp "$CONF.XXXXXX")"
  # Removed if the script is interrupted before the mv (a copy of the conf
  # with a fresh key in it): EXIT removes it, INT/TERM become an exit first.
  _KEY_TMP="$tmp"
  trap 'rm -f "${_KEY_TMP:-}"' EXIT; trap 'exit 130' INT; trap 'exit 143' TERM
  if OB_KEY_NAME="$name" OB_KEY_VAL="$newval" awk '
      BEGIN { n = ENVIRON["OB_KEY_NAME"]; v = ENVIRON["OB_KEY_VAL"] }
      {
        line = $0; sub(/^[[:space:]]+/, "", line)
        if (index(line, n) == 1) {
          rest = substr(line, length(n) + 1); sub(/^[[:space:]]+/, "", rest)
          if (substr(rest, 1, 1) == "=") { print n "=" v; next }
        }
        print
      }' "$CONF" > "$tmp"; then
    chmod 600 "$tmp"
    mv -f "$tmp" "$CONF"
  else
    rm -f "$tmp"
    echo "  ${name}: rewrite FAILED — openbeast.conf left unchanged." >&2
    return 1
  fi
}

set_key() { # set_key <NAME>
  local name="$1"
  if grep -qE "^[[:space:]]*${name}[[:space:]]*=" "$CONF"; then
    if ! _key_has_value "$name"; then
      # Present but empty — e.g. `#MCPO_ADMIN_KEY=` uncommented from
      # openbeast.conf.example. Reporting that as "already set" left the
      # tool server keyless behind a "Done … expect 401".
      _write_key "$name"
      echo "  ${name}: was present but EMPTY (the stack reads that as unset) — generated."
    elif $ROTATE; then
      _write_key "$name"
      echo "  ${name}: rotated."
    else
      echo "  ${name}: already set — leaving as-is (use --rotate to replace)."
    fi
  else
    # A hand-edited conf may lack its final newline: appending then glued
    # the key onto the last line (`WEBUI_AUTH=trueIDENTITY_JWT_SECRET=…`),
    # leaving the key unset and the last setting corrupted.
    if [[ -s "$CONF" && -n "$(tail -c1 "$CONF")" ]]; then
      printf '\n' >> "$CONF"
    fi
    printf '%s=%s\n' "$name" "$(genkey)" >> "$CONF"
    if ! _key_has_value "$name"; then
      echo "  ${name}: append FAILED — not set; check openbeast.conf." >&2
      return 1
    fi
    echo "  ${name}: generated."
  fi
}

echo "RBAC Phase 2 — per-profile MCPO keys"
if ! grep -qE '^[[:space:]]*MCPO_(ADMIN|GUEST)_KEY' "$CONF" && ! $ROTATE; then
  printf '\n# RBAC Phase 2 — per-profile tool-server keys (scripts/setup-mcpo-keys.sh).\n# Both set => the identity tool server (:3001) checks a Bearer key per call:\n# admin key = all tools, guest key = web_search+fetch+weather only. Delete both\n# lines to fall back to the open single-user default.\n' >> "$CONF"
fi
set_key MCPO_ADMIN_KEY
set_key MCPO_GUEST_KEY
if $WITH_JWT; then
  set_key IDENTITY_JWT_SECRET
fi

# Keys never printed — they live in openbeast.conf (gitignored).
chmod 600 "$CONF" 2>/dev/null || true

echo ""
echo "Done. Restart the stack to activate:"
echo "  ./stop.sh && ./start.sh -d"
echo "WebUI gets the new keys only when start.sh's configure-webui.sh can sign in"
echo "as admin (WEBUI_ADMIN_EMAIL / WEBUI_ADMIN_PASSWORD) — if it warns that it"
echo "could not, every WebUI tool call fails until it can."
echo ""
echo "Verify after restart:"
echo "  curl -s -X POST http://localhost:3001/bash -H 'Content-Type: application/json' \\"
echo "       -d '{\"command\":\"true\"}' -o /dev/null -w '%{http_code}'   # expect 401 (keyed)"
echo "  ./scripts/healthcheck.sh                                  # tool server OK"
