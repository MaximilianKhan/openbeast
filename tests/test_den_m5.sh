#!/bin/bash
# beast-den M5 (OpenCode's service behind the den gate) and D7 (iOS push
# choice): their openbeast.conf keys, lint, and the shell entry points.
#
# Usage: bash tests/test_den_m5.sh
#
# What is pinned:
#   - off by default: with BEAST_DEN unset, none of DEN_OPENCODE*,
#     DEN_PUSH_IOS, DEN_PUSH_UPSTREAM is exported, whatever the conf says;
#   - on, they are exported under their plain names (what den.py reads);
#   - ob_conf_lint reports values that cannot work, and a clean conf with
#     every new key is silent (the keys are in openbeast.conf.example);
#   - `den.sh opencode` refuses (exit 3) unless BEAST_DEN and DEN_OPENCODE
#     are both true, and works under the system bash (3.2 on macOS);
#   - the wrapper scripts/den/opencode-serve is Bash 3.2 clean (bash -n).
# The Python halves are tests/test_den_opencode.py and tests/test_den_push.py.

set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }

T="$(mktemp -d "${TMPDIR:-/tmp}/ob-den-m5-XXXXXX")"
trap 'rm -rf "$T"' EXIT

SB="$T/rig"
mkdir -p "$SB/scripts/lib" "$T/home/work"
install -m 644 "$REPO_DIR/scripts/lib/conf.sh" "$SB/scripts/lib/"
install -m 644 "$REPO_DIR/openbeast.conf.example" "$SB/"

conf_eval() {
  local body="$1"; shift
  local envs=()
  while [[ $# -gt 0 && "$1" != "--" ]]; do envs+=("$1"); shift; done
  shift
  # WEBUI_AUTH=true: conf.sh otherwise probes this host's real `tailscale serve`
  # and warns on a rig that publishes the WebUI on :443 (not hermetic).
  printf 'SEARXNG_SECRET=s\nWEBUI_AUTH=true\n%s\n' "$body" > "$SB/openbeast.conf"
  env -i HOME="$T/home" PATH="$PATH" REPO_DIR="$SB" ${envs[@]+"${envs[@]}"} \
    bash -c "source '$SB/scripts/lib/conf.sh'; $1" 2>"$T/conf.err"
}

SHOW='for v in DEN_OPENCODE DEN_OPENCODE_PORT DEN_OPENCODE_MODE DEN_PUSH_IOS DEN_PUSH_UPSTREAM; do
  if printenv "$v" >/dev/null; then printf "%s=%s\n" "$v" "$(printenv "$v")"; else printf "%s=ABSENT\n" "$v"; fi; done'

want_line() {
  if grep -qxF "$2" <<< "$1"; then pass "$3"; else fail "$3 (want $2; got: $(tr '\n' ' ' <<< "$1"))"; fi
}

echo "=== beast-den M5 + D7 conf keys and entry points ==="

KEYS=$'DEN_OPENCODE=true\nDEN_OPENCODE_PORT=49390\nDEN_OPENCODE_MODE=service\nDEN_PUSH_IOS=instant\nDEN_PUSH_UPSTREAM=https://ntfy.sh\nNTFY_BASE_URL=https://rig.tailnet.example:8447'

OUT="$(conf_eval "BEAST_CHAT=true
$KEYS" -- "$SHOW")"
if [[ "$(grep -vc '=ABSENT$' <<< "$OUT")" == "0" ]]; then
  pass "den off: no M5/D7 key is exported, though the conf sets them"
else
  fail "den off leaked: $(grep -v '=ABSENT$' <<< "$OUT" | tr '\n' ' ')"
fi

OUT="$(conf_eval "BEAST_CHAT=true
BEAST_DEN=true
$KEYS" -- "$SHOW")"
for kv in DEN_OPENCODE=true DEN_OPENCODE_PORT=49390 DEN_OPENCODE_MODE=service \
          DEN_PUSH_IOS=instant DEN_PUSH_UPSTREAM=https://ntfy.sh; do
  want_line "$OUT" "$kv" "den on exports $kv"
done
if [[ ! -s "$T/conf.err" ]]; then
  pass "a clean conf with every M5/D7 key produces no warnings"
else
  fail "warnings from a clean M5/D7 conf: $(cat "$T/conf.err")"
fi
OUT="$(conf_eval $'BEAST_CHAT=true\nBEAST_DEN=true' -- "$SHOW")"
if [[ "$(grep -vc '=ABSENT$' <<< "$OUT")" == "0" ]]; then
  pass "den on, keys unset: nothing exported (the defaults live in the readers)"
else
  fail "unset keys exported: $(grep -v '=ABSENT$' <<< "$OUT" | tr '\n' ' ')"
fi

lint_has() {
  conf_eval "$1" -- ':' >/dev/null
  if grep -qE "$2" "$T/conf.err"; then pass "$3"; else fail "$3 (stderr: $(cat "$T/conf.err"))"; fi
}
lint_has $'BEAST_CHAT=true\nDEN_OPENCODE_PORT=80' "DEN_OPENCODE_PORT='80' is not a port" "lint: a privileged port"
lint_has $'BEAST_CHAT=true\nDEN_OPENCODE_PORT=abc' "DEN_OPENCODE_PORT='abc'" "lint: a word for a port"
lint_has $'BEAST_CHAT=true\nDEN_OPENCODE_MODE=daemon' "DEN_OPENCODE_MODE='daemon' is not terminal or service" "lint: a bad mode"
lint_has $'BEAST_CHAT=true\nDEN_PUSH_IOS=always' "DEN_PUSH_IOS='always' is not open or instant" "lint: a bad iOS choice"
lint_has $'BEAST_CHAT=true\nDEN_PUSH_IOS=instant' "needs NTFY_BASE_URL" "lint: instant without NTFY_BASE_URL"
lint_has $'BEAST_CHAT=true\nOFFLINE=true\nDEN_PUSH_IOS=instant\nNTFY_BASE_URL=https://rig.tailnet.example:8447' \
  "DEN_PUSH_IOS=instant with OFFLINE=true" "lint: instant on an offline box"
lint_has $'BEAST_CHAT=true\nDEN_PUSH_UPSTREAM=http://ntfy.sh' "DEN_PUSH_UPSTREAM='http://ntfy.sh' is not an https origin" \
  "lint: a plain-http relay"
lint_has $'BEAST_CHAT=true\nDEN_PUSH_UPSTREAM=https://ntfy.sh/topic' "is not an https origin" "lint: a relay with a path"

# den.sh opencode: refusals, under the system bash (3.2 on macOS)
OUT="$(env -i HOME="$T/home" PATH="$PATH" OPENBEAST_CONF="$T/absent.conf" \
        /bin/bash "$REPO_DIR/scripts/den.sh" opencode status 2>&1)"; rc=$?
[[ $rc -eq 3 && "$OUT" == *"BEAST_DEN=false"* ]] && pass "den.sh opencode: den off is exit 3" \
  || fail "den off: rc=$rc out=$OUT"
OUT="$(env -i HOME="$T/home" PATH="$PATH" OPENBEAST_CONF="$T/absent.conf" BEAST_DEN=true \
        /bin/bash "$REPO_DIR/scripts/den.sh" opencode status 2>&1)"; rc=$?
[[ $rc -eq 3 && "$OUT" == *"DEN_OPENCODE=false"* ]] && pass "den.sh opencode: M5 off is exit 3" \
  || fail "M5 off: rc=$rc out=$OUT"
OUT="$(env -i HOME="$T/home" PATH="$PATH" OPENBEAST_CONF="$T/absent.conf" BEAST_DEN=true \
        DEN_OPENCODE=true OPENBEAST_DEN_DIR="$T/den" \
        /bin/bash "$REPO_DIR/scripts/den.sh" opencode password-path 2>&1)"; rc=$?
[[ $rc -eq 0 && "$OUT" == "$T/den/opencode.password" ]] && pass "den.sh opencode password-path prints a path, never a password" \
  || fail "password-path: rc=$rc out=$OUT"
[[ ! -e "$T/den/opencode.password" ]] && pass "printing the path generated nothing" \
  || fail "password-path created the file"

if /bin/bash -n "$REPO_DIR/scripts/den/opencode-serve"; then
  pass "opencode-serve parses under $(/bin/bash -c 'echo $BASH_VERSION')"
else
  fail "opencode-serve does not parse under /bin/bash"
fi
[[ -x "$REPO_DIR/scripts/den/opencode-serve" ]] && pass "opencode-serve is executable" \
  || fail "opencode-serve is not executable"

echo ""
echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
