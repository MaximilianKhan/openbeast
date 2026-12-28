#!/bin/bash
# beast-den's OPTIONAL herdr-core backend: scripts/den/herdr.sh, its conf
# keys (DEN_BACKEND, DEN_HERDR_BIN, DEN_HERDR_STATE_DIR) in lib/conf.sh,
# den-exec's HC_* scrub, and the doctor wiring.
#
# Usage: bash tests/test_den_herdr_sh.sh
#
# Runs against throwaway dirs: no real openbeast.conf, no real .run/, no
# herdr-core is started and nothing is downloaded. The Python side is
# tests/test_den_herdr.py; the Holder contract is
# tests/test_den_holder_conformance.py.

set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
HS="$REPO_DIR/scripts/den/herdr.sh"
EXEC="$REPO_DIR/scripts/den/den-exec"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }

T="$(mktemp -d /tmp/obdh-sh.XXXXXX)"
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/home" "$T/run"
# Isolation for every herdr.sh call.
export HOME="$T/home"
export OPENBEAST_RUN_DIR="$T/run"
export OPENBEAST_CONF="$T/absent.conf"
unset DEN_BACKEND OPENBEAST_DEN_BACKEND DEN_HERDR_BIN OPENBEAST_DEN_HERDR_BIN \
  DEN_HERDR_STATE_DIR OPENBEAST_DEN_HERDR_STATE_DIR OPENBEAST_DEN_TERMINAL \
  HC_SOCKET HC_SESSION HC_TRANSPORT 2>/dev/null || true

echo "=== herdr backend (scripts/den/herdr.sh, conf, den-exec) ==="

# --- 1. static ---------------------------------------------------------------
echo "Scripts:"
if [[ -x "$HS" ]]; then pass "herdr.sh is executable"; else fail "herdr.sh missing or not executable"; fi
if bash -n "$HS" 2>/dev/null; then pass "herdr.sh passes bash -n"; else fail "herdr.sh has a syntax error"; fi
code="$(grep -v '^[[:space:]]*#' "$HS")"
if ! grep -qE '(^|[^[:alnum:]_])(mapfile|readarray)([^[:alnum:]_]|$)|declare[[:space:]]+-A|\$\{[A-Za-z_]+(,,|\^\^)' <<< "$code"; then
  pass "herdr.sh has no bash-4-only constructs"
else
  fail "herdr.sh uses a bash-4-only construct"
fi
if ! grep -qE 'curl|wget|install\.sh|hc update|machine add' <<< "$code"; then
  pass "herdr.sh never downloads, never updates, never adds a machine"
else
  fail "herdr.sh mentions a network path in code"
fi
if ! grep -qE 'urllib|requests|http\.client|socket\.create_connection' "$REPO_DIR/agents/den_herdr.py"; then
  pass "den_herdr.py imports no HTTP client (offline by construction)"
else
  fail "den_herdr.py can reach the network"
fi

# --- 2. the CLI ----------------------------------------------------------------
echo "CLI:"
OUT="$("$HS" --help)"
if grep -q "install --from" <<< "$OUT"; then pass "--help prints the usage"; else fail "--help: $OUT"; fi
OUT="$("$HS" pin)"
if grep -q '"version": "0.1.23"' <<< "$OUT" && grep -q d21484342a1431b018f41e753b328ad049983649 <<< "$OUT"; then
  pass "pin prints the audited version and commit"
else
  fail "pin: $OUT"
fi
OUT="$(OPENBEAST_DEN_TERMINAL=d-123456789012-abcdef12 "$HS" check 2>&1)"; rc=$?
if [[ $rc -eq 2 ]] && grep -q "inside a den terminal" <<< "$OUT"; then
  pass "refuses inside a den terminal"
else
  fail "inside a den terminal: rc=$rc $OUT"
fi
OUT="$("$HS" install 2>&1)"; rc=$?
if [[ $rc -eq 1 ]] && grep -q "no --from" <<< "$OUT" && [[ ! -e "$HOME/.local/opt" ]]; then
  pass "install without --from plans, refuses and writes nothing"
else
  fail "install without --from: rc=$rc $OUT"
fi
printf 'not the release' > "$T/herdr-core-linux-x86_64.tar.gz"
cp "$T/herdr-core-linux-x86_64.tar.gz" "$T/herdr-core-linux-aarch64.tar.gz"
cp "$T/herdr-core-linux-x86_64.tar.gz" "$T/herdr-core-macos-aarch64.tar.gz"
OUT="$("$HS" install --from "$T" --run 2>&1)"; rc=$?
if [[ $rc -eq 1 ]] && grep -q "not the pinned" <<< "$OUT" && [[ ! -e "$HOME/.local/opt" ]]; then
  pass "install refuses a tarball whose sha256 is not the pin, and writes nothing"
else
  fail "install of a bad tarball: rc=$rc $OUT"
fi
printf '\177ELF..iroh::endpoint..' > "$T/bin"
OUT="$("$HS" scan "$T/bin")"; rc=$?
if [[ $rc -eq 1 ]] && grep -q "iroh::" <<< "$OUT" && grep -q "pinned   no" <<< "$OUT"; then
  pass "scan reports an unpinned binary with network code (exit 1)"
else
  fail "scan: rc=$rc $OUT"
fi
OUT="$("$HS" check --json)"; rc=$?
if [[ $rc -eq 0 ]] && [[ "$OUT" == "[]" ]]; then
  pass "check on a clean host (tmux backend, no herdr anywhere) reports nothing"
else
  fail "check on a clean host: rc=$rc $OUT"
fi
OUT="$(DEN_BACKEND=herdr "$HS" check 2>&1)"; rc=$?
if [[ $rc -eq 1 ]] && grep -q "not installed" <<< "$OUT"; then
  pass "check with DEN_BACKEND=herdr and no install warns (exit 1)"
else
  fail "check with herdr chosen but absent: rc=$rc $OUT"
fi
mkdir -p "$HOME/.config/herdr-app"
printf '{"updates":"off"}' > "$HOME/.config/herdr-app/settings.json"
OUT="$("$HS" check 2>&1)"; rc=$?
if [[ $rc -eq 1 ]] && grep -q "telemetry" <<< "$OUT"; then
  pass "check warns when your own Herdr app sends telemetry"
else
  fail "app telemetry: rc=$rc $OUT"
fi
rm -rf "$HOME/.config/herdr-app"
OUT="$(HC_SOCKET="$T/run/den/herdr/h.sock" "$HS" check 2>&1)"; rc=$?
if [[ $rc -eq 1 ]] && grep -q "HC_SOCKET" <<< "$OUT"; then
  pass "check warns when HC_SOCKET points a herdr client at the den's core"
else
  fail "HC_SOCKET at the den: rc=$rc $OUT"
fi
OUT="$("$HS" shred 2>&1)"; rc=$?
if [[ $rc -eq 0 ]] && grep -q "dry run" <<< "$OUT"; then
  pass "shred is a dry run without --run"
else
  fail "shred dry run: rc=$rc $OUT"
fi

# --- 3. den-exec scrubs herdr's variables ----------------------------------------
echo "den-exec:"
OUT="$(env HC_TERMINAL_ID=t1 HC_TERMINAL_SOCKET=/x HC_SCOPE=s HERDR_RELEASES_URL=u KEEP_ME=1 \
        "$EXEC" d-123456789012-abcdef12 -- /usr/bin/env)"
if ! grep -qE '^(HC_|HERDR_)' <<< "$OUT" && grep -q '^KEEP_ME=1$' <<< "$OUT"; then
  pass "HC_* and HERDR_* never reach a den terminal's program"
else
  fail "den-exec leaked: $(grep -E '^(HC_|HERDR_)' <<< "$OUT" | tr '\n' ' ')"
fi

# --- 4. conf keys and lint --------------------------------------------------------
echo "conf:"
SB="$T/rig"
mkdir -p "$SB/scripts/lib"
install -m 644 "$REPO_DIR/scripts/lib/conf.sh" "$SB/scripts/lib/"
install -m 644 "$REPO_DIR/openbeast.conf.example" "$SB/"
conf_eval() { # conf_eval <body> -- <snippet>
  # WEBUI_AUTH=true: conf.sh otherwise probes this host's real `tailscale serve`
  # and warns on a rig that publishes the WebUI on :443 (not hermetic).
  printf 'SEARXNG_SECRET=s\nWEBUI_AUTH=true\n%s\n' "$1" > "$SB/openbeast.conf"
  env -i HOME="$T/home" PATH="$PATH" REPO_DIR="$SB" bash -c "source '$SB/scripts/lib/conf.sh'; $3" 2>"$T/conf.err"
}
SHOW='for v in DEN_BACKEND DEN_HERDR_BIN DEN_HERDR_STATE_DIR; do
  if printenv "$v" >/dev/null; then printf "%s=%s\n" "$v" "$(printenv "$v")"; else printf "%s=ABSENT\n" "$v"; fi; done'
OUT="$(conf_eval $'BEAST_DEN=false\nDEN_BACKEND=herdr\nDEN_HERDR_BIN=/opt/h' -- "$SHOW")"
if [[ "$(grep -vc '=ABSENT$' <<< "$OUT")" == "0" ]]; then
  pass "den off: the herdr keys are never exported"
else
  fail "den off exported: $OUT"
fi
OUT="$(conf_eval $'BEAST_CHAT=true\nBEAST_DEN=true\nDEN_BACKEND=herdr\nDEN_HERDR_BIN=/opt/h/herdr-core\nDEN_HERDR_STATE_DIR=/dev/shm/x' -- "$SHOW")"
if grep -qxF DEN_BACKEND=herdr <<< "$OUT" && grep -qxF DEN_HERDR_BIN=/opt/h/herdr-core <<< "$OUT" \
   && grep -qxF DEN_HERDR_STATE_DIR=/dev/shm/x <<< "$OUT"; then
  pass "den on: DEN_BACKEND, DEN_HERDR_BIN, DEN_HERDR_STATE_DIR exported"
else
  fail "den on: $OUT"
fi
if [[ ! -s "$T/conf.err" ]]; then pass "a clean herdr conf produces no warnings"; else fail "warnings: $(cat "$T/conf.err")"; fi
conf_eval $'DEN_BACKEND=zellij\nDEN_HERDR_BIN=rel/herdr-core' -- 'ob_conf_lint' >"$T/lint.out"
if grep -q "DEN_BACKEND='zellij' is not tmux or herdr" "$T/lint.out" "$T/conf.err"; then
  pass "lint: an unknown DEN_BACKEND"
else
  fail "lint DEN_BACKEND: $(cat "$T/lint.out" "$T/conf.err")"
fi
if grep -q "DEN_HERDR_BIN='rel/herdr-core' is not an absolute path" "$T/lint.out" "$T/conf.err"; then
  pass "lint: a relative DEN_HERDR_BIN"
else
  fail "lint DEN_HERDR_BIN: $(cat "$T/lint.out" "$T/conf.err")"
fi
if grep -q '^#DEN_BACKEND=tmux$' "$REPO_DIR/openbeast.conf.example"; then
  pass "openbeast.conf.example documents DEN_BACKEND, default tmux"
else
  fail "openbeast.conf.example lacks DEN_BACKEND"
fi

# --- 5. doctor wiring ---------------------------------------------------------------
echo "doctor:"
if grep -q 'agents/den_herdr.py" doctor' "$REPO_DIR/scripts/doctor.sh"; then
  pass "doctor's beast-den section reads den_herdr.py's rows"
else
  fail "doctor.sh does not call den_herdr.py doctor"
fi
RC=0
OUT="$(DEN_BACKEND=herdr python3 "$REPO_DIR/agents/den_herdr.py" doctor)" || RC=$?
if [[ $RC -eq 0 && -n "$OUT" ]] \
   && awk -F'\t' 'NF < 2 || ($1 != "pass" && $1 != "warn" && $1 != "info") { bad=1 } END { exit bad }' <<< "$OUT"; then
  pass "den_herdr.py doctor prints level<TAB>message<TAB>fix rows"
else
  fail "doctor rows malformed (rc=$RC): $OUT"
fi

echo ""
echo "$PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
