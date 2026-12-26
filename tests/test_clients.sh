#!/bin/bash
# Per-device enrollment/revocation CLI (scripts/clients.sh) — behavior tests.
#
# Usage: ./tests/test_clients.sh
#
# Everything runs against a THROWAWAY repo under $TMPDIR: the real
# .run/clients.json is never read or written, and no service is contacted.
# The CLI is exercised for real (not grepped), because the load-bearing
# properties here are runtime ones: the plaintext key must never reach the
# registry, the file must never be group/world-readable, and a rewrite must
# not drop fields a newer agents/edge.py wrote (last_seen, future fields).

set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
# _with_timeout <secs> <cmd…> — GNU `timeout` is not on stock macOS (a client
# platform), where it made the lock control below fail on every run. perl is.
_with_timeout() {
  if command -v timeout >/dev/null 2>&1; then timeout "$@"
  elif command -v gtimeout >/dev/null 2>&1; then gtimeout "$@"
  else perl -e 'alarm shift; exec @ARGV or exit 127' "$@"
  fi
}
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }

echo "=== clients.sh (per-device enrollment) tests ==="
echo ""

# --- 1. The script itself ---
echo "Script:"
if [[ -x "$REPO_DIR/scripts/clients.sh" ]]; then
  pass "scripts/clients.sh exists and is executable"
else
  fail "scripts/clients.sh missing or not executable"
  echo ""
  echo "Results: $PASS passed, $FAIL failed"
  exit 1
fi
if bash -n "$REPO_DIR/scripts/clients.sh" 2>/dev/null; then
  pass "scripts/clients.sh passes bash -n"
else
  fail "scripts/clients.sh has a syntax error"
fi
# Bash 3.2 (stock macOS) has no mapfile/readarray/associative arrays — the
# CLI ships to client Macs too.
if ! grep -qE '(^|[^[:alnum:]_])(mapfile|readarray)([^[:alnum:]_]|$)|declare[[:space:]]+-A' \
     "$REPO_DIR/scripts/clients.sh"; then
  pass "no bash-4-only constructs (mapfile/readarray/declare -A)"
else
  fail "clients.sh uses a bash-4-only construct (breaks stock macOS bash 3.2)"
fi

# --- 2. Isolated sandbox ---
TMPROOT="$(mktemp -d "${TMPDIR:-/tmp}/openbeast-clients-test.XXXXXX")"
# Every background process (the lock holder and writer, the stub servers,
# which serve_forever with no deadline) is appended to BG_PIDS and killed
# here, so an abort under set -e between a start and its kill orphans no
# listener. A plain space-separated string: this file holds clients.sh to
# bash 3.2, and an empty "${arr[@]}" is an unbound error under set -u there.
BG_PIDS=""
cleanup() {
  for p in $BG_PIDS; do kill "$p" 2>/dev/null || true; done
  rm -rf "$TMPROOT"
}
trap cleanup EXIT

SANDBOX="$TMPROOT/repo"
mkdir -p "$SANDBOX/scripts/lib" "$TMPROOT/home"
cp "$REPO_DIR/scripts/clients.sh" "$SANDBOX/scripts/"
cp "$REPO_DIR"/scripts/lib/*.sh "$SANDBOX/scripts/lib/"
export HOME="$TMPROOT/home"          # conf.sh derives paths from $HOME
CLI="$SANDBOX/scripts/clients.sh"
REG="$SANDBOX/.run/clients.json"

_mode() { stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"; }
# Query the registry with python (never hand-parse JSON in the test either).
_q() { # _q <python-expr over `doc`>
  python3 -c '
import json, sys
doc = json.load(open(sys.argv[1]))
devs = doc["devices"]
def dev(i):
    return devs[i]
print(eval(sys.argv[2]))
' "$REG" "$1"
}
_sha() { printf '%s' "$1" | { sha256sum 2>/dev/null || shasum -a 256; } | awk '{print $1}'; }

# --- 3. Empty state ---
echo ""
echo "Empty state:"
if out="$("$CLI" list 2>&1)" && echo "$out" | grep -q "No devices enrolled yet"; then
  pass "list with no registry prints the friendly 'enroll one' hint"
else
  fail "list with no registry unfriendly: $out"
fi
if ! "$CLI" revoke ghost >/dev/null 2>&1; then
  pass "revoke with no registry exits non-zero"
else
  fail "revoke with no registry exited 0"
fi

# --- 4. enroll ---
echo ""
echo "enroll:"
ENROLL_OUT="$("$CLI" enroll laptop-air --label "Max's MacBook Air" --slot 0 --rate 60)"
KEY="$(printf '%s' "$ENROLL_OUT" | grep -Eo '[0-9a-f]{64}' | head -1)"
if [[ ${#KEY} -eq 64 ]]; then
  pass "enroll prints a 32-byte hex key"
else
  fail "enroll printed no 64-char hex key"
fi
if echo "$ENROLL_OUT" | grep -qi "not recoverable" \
   && echo "$ENROLL_OUT" | grep -q -- "./scripts/setup-client.sh --host" \
   && echo "$ENROLL_OUT" | grep -q -- "--api-key-stdin"; then
  pass "enroll warns the key is unrecoverable + prints the setup-client command"
else
  fail "enroll output missing the copy-now notice or the client command"
fi
# The printed command must never carry the key itself: pasted as-is it lands
# in shell history and in the client's world-readable /proc/<pid>/cmdline.
if echo "$ENROLL_OUT" | grep -q -- "--api-key $KEY"; then
  fail "enroll prints the key on a setup-client command line (--api-key <key>)"
else
  pass "enroll's setup-client command keeps the key off argv (--api-key-stdin)"
fi
if [[ -f "$REG" ]]; then
  pass "registry created at .run/clients.json"
else
  fail "registry not created"
fi
if [[ "$(_mode "$REG")" == "600" ]]; then
  pass "registry mode is 600"
else
  fail "registry mode is $(_mode "$REG"), want 600"
fi

# THE property: the plaintext key must exist nowhere on disk.
if ! grep -qF "$KEY" "$REG"; then
  pass "plaintext key is NOT in the registry"
else
  fail "PLAINTEXT KEY LEAKED INTO THE REGISTRY"
fi
if ! grep -rqF "$KEY" "$SANDBOX" 2>/dev/null; then
  pass "plaintext key is nowhere under the repo (no stray temp/log file)"
else
  fail "plaintext key found in a file under the sandbox repo"
fi
if [[ "$(_q 'dev(0)["key_sha256"]')" == "$(_sha "$KEY")" ]]; then
  pass "stored key_sha256 is the sha256 of the printed key"
else
  fail "stored hash does not match sha256(key)"
fi

# Contract shape.
MISSING="$(_q '",".join(k for k in ["id","label","key_sha256","enrolled_at","revoked_at","slot","rate_limit_per_min","last_seen","scopes"] if k not in dev(0))')"
if [[ -z "$MISSING" ]]; then
  pass "device row carries every field of the version-1 contract"
else
  fail "device row missing contract fields: $MISSING"
fi
if [[ "$(_q 'doc["version"]')" == "1" ]]; then
  pass "registry declares version 1"
else
  fail "registry version is $(_q 'doc["version"]'), want 1"
fi
# TYPE, not just value: agents/edge.py does isinstance(slot, int) to decide
# whether to inject affinity, so a "0" string would silently disable slot
# pinning while this assertion still passed on the printed value alone.
if [[ "$(_q 'type(dev(0)["slot"]).__name__')" == "int" \
   && "$(_q 'type(dev(0)["rate_limit_per_min"]).__name__')" == "int" \
   && "$(_q 'dev(0)["slot"]')" == "0" \
   && "$(_q 'dev(0)["rate_limit_per_min"]')" == "60" ]]; then
  pass "--slot / --rate land as JSON integers (the type edge.py requires)"
else
  fail "--slot / --rate wrong value or type: slot=$(_q 'repr(dev(0)["slot"])') rate=$(_q 'repr(dev(0)["rate_limit_per_min"])')"
fi
# A JSON bool is an int in Python — edge.py must not treat true/false as a
# slot index, and the CLI must never write one.
if [[ "$(_q 'isinstance(dev(0)["slot"], bool)')" == "False" ]]; then
  pass "--slot is not a JSON boolean"
else
  fail "--slot stored as a boolean — edge.py would inject id_slot=True"
fi
if [[ "$(_q 'dev(0)["revoked_at"] is None')" == "True" && "$(_q 'dev(0)["last_seen"] is None')" == "True" ]]; then
  pass "revoked_at / last_seen start null"
else
  fail "revoked_at / last_seen not null on a fresh enroll"
fi

# --- 5. list / show never print key material ---
echo ""
echo "list / show:"
LIST_OUT="$("$CLI" list)"
if echo "$LIST_OUT" | grep -q "laptop-air" && echo "$LIST_OUT" | grep -q "Max's MacBook Air" \
   && echo "$LIST_OUT" | grep -q "active"; then
  pass "list shows the device, its label and 'active'"
else
  fail "list output missing the enrolled device"
fi
if ! echo "$LIST_OUT" | grep -qF "$KEY" && ! echo "$LIST_OUT" | grep -qF "$(_sha "$KEY")"; then
  pass "list prints neither the key nor the full hash"
else
  fail "list leaked key material"
fi
SHOW_OUT="$("$CLI" show laptop-air)"
if ! echo "$SHOW_OUT" | grep -qF "$KEY" && ! echo "$SHOW_OUT" | grep -qF "$(_sha "$KEY")" \
   && echo "$SHOW_OUT" | grep -q "laptop-air"; then
  pass "show prints the device without key material"
else
  fail "show leaked key material (or lost the device)"
fi
if "$CLI" list --json | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["devices"][0]["id"]=="laptop-air"; assert "key_sha256" not in d["devices"][0]; assert len(d["devices"][0]["key_sha256_prefix"])==8; assert d["devices"][0]["status"]=="active"' 2>/dev/null; then
  pass "list --json parses, is redacted to an 8-char hash prefix, carries status"
else
  fail "list --json malformed or unredacted"
fi
if "$CLI" show laptop-air --json | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["id"]=="laptop-air"; assert "key_sha256" not in d' 2>/dev/null; then
  pass "show --json parses and is redacted"
else
  fail "show --json malformed or unredacted"
fi

# --- 5b. Device scopes (beast-chat write auth, docs/BEAST_CHAT.md) ---
#
# A scope is the difference between a device that may WATCH the rig and one
# that may ACT on it (send a message to a live agent, stop it, start a new
# one — remote code execution). So the properties under test are: a grant is
# only ever explicit, absence is never a grant, and revoking one takes no
# re-enrollment.
echo ""
echo "scopes:"
# A device's scopes as a plain comma-joined string — comparing python reprs
# through two layers of shell quoting is how this section first went wrong.
_scopes() { _q '",".join([d for d in devs if d["id"]=="'"$1"'"][0].get("scopes") or [])'; }
# Devices enrolled before scopes existed have no `scopes` key at all. That row
# must round-trip AND read as "no scopes" — never as an unknown that some
# consumer decides to treat generously.
python3 - "$REG" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["devices"].append({
    "id": "legacy-box", "label": "pre-scopes device",
    "key_sha256": "f" * 64, "enrolled_at": "2026-01-01T00:00:00Z",
    "revoked_at": None, "slot": None, "rate_limit_per_min": None,
    "last_seen": None,
})
json.dump(doc, open(sys.argv[1], "w"), indent=2)
PY
if "$CLI" show legacy-box | grep -qE '^[[:space:]]*scopes:[[:space:]]+-[[:space:]]*$'; then
  pass "a device with no scopes field reports no scopes"
else
  fail "a pre-scopes device did not report an empty scope list"
fi
if "$CLI" show legacy-box --json | python3 -c 'import json,sys; d=json.load(sys.stdin); assert not d.get("scopes")' 2>/dev/null; then
  pass "show --json reports no scopes for a pre-scopes device"
else
  fail "show --json invented scopes for a pre-scopes device"
fi

PHONE_OUT="$("$CLI" enroll phone --label "Max's phone" --scope chat)"
PHONE_KEY="$(printf '%s' "$PHONE_OUT" | grep -Eo '[0-9a-f]{64}' | head -1)"
if [[ "$(_scopes phone)" == "chat" ]]; then
  pass "enroll --scope chat persists the scope"
else
  fail "enroll --scope did not persist: $(_scopes phone)"
fi
# The key discipline must survive the new flag: the plaintext is shown on
# stdout at enroll time and NOWHERE else, ever again — not in the registry,
# not in a later `show`, not in a `scope` grant.
# Capture first, then grep: `! cmd | grep -q` under pipefail asserts the
# command's exit status, not its output (a failing `show` would pass). R7-08.
_SHOW_OUT="$("$CLI" show phone 2>&1)"
_SCOPE_OUT="$("$CLI" scope phone add extra 2>&1)"
if grep -qi "not recoverable" <<< "$PHONE_OUT" \
   && ! grep -qF "$PHONE_KEY" "$REG" \
   && [[ -n "$_SHOW_OUT" ]] && ! grep -qF "$PHONE_KEY" <<< "$_SHOW_OUT" \
   && [[ -n "$_SCOPE_OUT" ]] && ! grep -qF "$PHONE_KEY" <<< "$_SCOPE_OUT"; then
  pass "the plaintext key is printed only at enroll — never by show or scope"
else
  fail "a scoped device's key was recoverable after enrollment"
fi
"$CLI" scope phone remove extra >/dev/null
if ! grep -rqF "$PHONE_KEY" "$SANDBOX" 2>/dev/null; then
  pass "a scoped device's plaintext key is still nowhere on disk"
else
  fail "PLAINTEXT KEY LEAKED after enrolling with a scope"
fi
if "$CLI" list | grep -q "chat"; then
  pass "list shows the SCOPES column"
else
  fail "list does not show scopes"
fi
if "$CLI" enroll multi --scope chat --scope admin >/dev/null \
   && [[ "$(_scopes multi)" == "chat,admin" ]]; then
  pass "--scope is repeatable and preserves order"
else
  fail "repeated --scope did not accumulate"
fi
# beast-artifact binds a key to the login it answers for (review, spark-scale).
if "$CLI" enroll bound --scope artifact --login Max@Example.com >/dev/null \
   && [[ "$(_q '[d.get("login") for d in devs if d["id"] == "bound"][0]')" == "max@example.com" ]] \
   && "$CLI" rotate bound >/dev/null \
   && [[ "$(_q '[d.get("login") for d in devs if d["id"] == "bound"][0]')" == "max@example.com" ]] \
   && ! "$CLI" enroll unbound-x --login >/dev/null 2>&1; then
  pass "--login binds a key (lowercased), survives rotate, needs a value"
else
  fail "--login did not bind the key"
fi
# An unbound artifact key still enrolls (old phones keep working) but says so
# on stderr, and a bound one, or a rotate that kept its binding, is quiet.
_unb_err="$("$CLI" enroll unbound-art --scope artifact 2>&1 >/dev/null)" || _unb_err="FAILED"
_bnd_err="$("$CLI" enroll bound-art --scope artifact --login max@example.com 2>&1 >/dev/null)" || _bnd_err="FAILED"
_rot_err="$("$CLI" rotate bound-art 2>&1 >/dev/null)" || _rot_err="FAILED"
_add_err="$("$CLI" scope multi add artifact 2>&1 >/dev/null)" || _add_err="FAILED"
if [[ "$_unb_err" == *"not bound to a login"* && "$_unb_err" == *"rotate unbound-art --login"* \
      && "$_bnd_err" != *"not bound to a login"* && "$_bnd_err" != FAILED \
      && "$_rot_err" != *"not bound to a login"* && "$_rot_err" != FAILED \
      && "$_add_err" == *"not bound to a login"* ]]; then
  pass "an artifact key without --login enrolls with a warning; a bound one is quiet"
else
  fail "unbound artifact warning wrong (unbound: ${_unb_err:0:80} | bound: ${_bnd_err:0:80} | rotate: ${_rot_err:0:80} | scope add: ${_add_err:0:80})"
fi
"$CLI" scope multi remove artifact >/dev/null 2>&1 || true
"$CLI" remove unbound-art --yes >/dev/null
"$CLI" remove bound-art --yes >/dev/null
"$CLI" remove bound --yes >/dev/null
if ! "$CLI" enroll bad-scope --scope "Chat Admin" >/dev/null 2>&1; then
  pass "an invalid scope name is refused at enroll"
else
  fail "an invalid scope name was accepted"
fi
if "$CLI" scope legacy-box add chat >/dev/null \
   && [[ "$(_scopes legacy-box)" == "chat" ]]; then
  pass "scope add grants a scope to a device that never had the field"
else
  fail "scope add did not grant the scope"
fi
if "$CLI" scope legacy-box add chat 2>&1 | grep -q "already has scope" \
   && [[ "$(_scopes legacy-box)" == "chat" ]]; then
  pass "granting an existing scope is an idempotent no-op"
else
  fail "a repeated scope add duplicated the entry"
fi
if "$CLI" scope legacy-box remove chat >/dev/null \
   && [[ -z "$(_scopes legacy-box)" ]]; then
  pass "scope remove revokes it"
else
  fail "scope remove did not revoke the scope"
fi
if "$CLI" scope legacy-box remove chat 2>&1 | grep -q "does not have scope"; then
  pass "removing an absent scope is an idempotent no-op"
else
  fail "removing an absent scope was not reported as a no-op"
fi
if ! "$CLI" scope legacy-box grant chat >/dev/null 2>&1 \
   && ! "$CLI" scope ghost-device add chat >/dev/null 2>&1; then
  pass "scope rejects a bad action and an unknown device"
else
  fail "scope accepted a bad action or an unknown device"
fi

# --- 5c. beast-den scopes and --expires (docs/BEAST_DEN.md) ---
# `den` (write) and `den-read` (screen content) are ordinary scope names to
# this CLI; what is new is a per-scope expiry beast-chat honours, and the
# refusal of key-printing and grant-widening commands inside a den terminal.
_exp() { _q '(([d for d in devs if d["id"]=="'"$1"'"][0].get("scope_expires") or {}).get("'"$2"'") or "NONE")'; }
_days_until() { python3 -c 'import datetime,sys; t=datetime.datetime.strptime(sys.argv[1],"%Y-%m-%dT%H:%M:%SZ"); print(round((t-datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)).total_seconds()/86400))' "$1" 2>/dev/null || echo "?"; }
if "$CLI" enroll den-phone --scope den --scope chat --expires 90 >/dev/null \
   && [[ "$(_scopes den-phone)" == "den,chat" ]] \
   && [[ "$(_days_until "$(_exp den-phone den)")" == "90" ]] \
   && [[ "$(_days_until "$(_exp den-phone chat)")" == "90" ]]; then
  pass "enroll --scope den --expires 90 stores a 90-day expiry per granted scope"
else
  fail "den scope expiry not stored: $(_exp den-phone den)"
fi
if "$CLI" show den-phone | grep -qE 'scopes: +den \(until [0-9T:-]+Z\)'; then
  pass "show prints each scope with its expiry"
else
  fail "show does not print the scope expiry"
fi
if "$CLI" scope den-phone add den-read --expires 30 >/dev/null \
   && [[ "$(_scopes den-phone)" == "den,chat,den-read" ]] \
   && [[ "$(_days_until "$(_exp den-phone den-read)")" == "30" ]]; then
  pass "scope add den-read --expires 30 grants it with its own expiry"
else
  fail "scope add --expires did not set den-read's expiry"
fi
if "$CLI" scope den-phone add den --expires never >/dev/null \
   && [[ "$(_exp den-phone den)" == "NONE" && "$(_scopes den-phone)" == "den,chat,den-read" ]]; then
  pass "scope add <held scope> --expires never lifts the expiry, keeps the grant"
else
  fail "--expires never did not lift den's expiry"
fi
if "$CLI" scope den-phone remove den-read >/dev/null && [[ "$(_exp den-phone den-read)" == "NONE" ]]; then
  pass "scope remove drops the scope's expiry with it"
else
  fail "a removed scope left its expiry behind"
fi
if ! "$CLI" enroll art-exp --scope artifact --expires 3 >/dev/null 2>&1 \
   && ! "$CLI" enroll no-scope-exp --expires 3 >/dev/null 2>&1 \
   && ! "$CLI" enroll bad-exp --scope den --expires 0 >/dev/null 2>&1 \
   && ! "$CLI" enroll bad-exp2 --scope den --expires 9999 >/dev/null 2>&1 \
   && ! "$CLI" enroll bad-exp3 --scope den --expires 010 >/dev/null 2>&1 \
   && ! "$CLI" enroll bad-exp4 --scope den --expires 08 >/dev/null 2>&1 \
   && ! "$CLI" scope den-phone add artifact --expires 3 >/dev/null 2>&1 \
   && ! "$CLI" scope den-phone remove den --expires 3 >/dev/null 2>&1; then
  pass "--expires is refused for scopes beast-chat does not check, without a scope, and out of range"
else
  fail "--expires accepted a scope or a value it cannot honour"
fi
if ! _q '[d["id"] for d in devs]' | grep -qE "art-exp|no-scope-exp|bad-exp"; then
  pass "a refused --expires enrolls nothing"
else
  fail "a refused --expires still enrolled a device"
fi
_den_refused=1
for _c in "enroll den-x --scope den" "rotate den-phone" "show den-phone" \
          "scope den-phone add den" "unrevoke den-phone" "max-tokens den-phone 10" \
          "max-inflight den-phone 4" "remove den-phone --yes"; do
  # shellcheck disable=SC2086  # word-split on purpose: one command per string
  if _o="$(OPENBEAST_DEN_TERMINAL=d-1700000000-0badcafe "$CLI" $_c 2>&1)"; then
    _den_refused=0; echo "    (ran inside a den terminal: $_c)"
  elif ! printf '%s' "$_o" | grep -q "refuses inside a beast-den terminal"; then
    _den_refused=0; echo "    (wrong refusal for: $_c: $_o)"
  fi
done
if [[ $_den_refused -eq 1 ]] && [[ "$(_scopes den-phone)" == "den,chat" ]] \
   && OPENBEAST_DEN_TERMINAL=d-1700000000-0badcafe "$CLI" list >/dev/null; then
  pass "inside a den terminal, key-printing and grant-widening commands refuse; list works"
else
  fail "a key-printing or grant-widening command ran inside a den terminal"
fi
if OPENBEAST_DEN_TERMINAL=d-1700000000-0badcafe "$CLI" revoke den-phone >/dev/null 2>&1 \
   && "$CLI" unrevoke den-phone >/dev/null; then
  pass "revoke still works inside a den terminal (cutting access off is always allowed)"
else
  fail "revoke refused inside a den terminal"
fi
"$CLI" remove den-phone --yes >/dev/null    # later sections count devices

# --- 5d. device classes: the recommended den grants (D6, docs/TAILNET_POLICY.md) ---
_cls() { _q '([d for d in devs if d["id"]=="'"$1"'"][0].get("device_class") or "NONE")'; }
if "$CLI" enroll cls-mbp --class macbook >/dev/null 2>&1 \
   && [[ "$(_scopes cls-mbp)" == "den" && "$(_cls cls-mbp)" == "laptop" && "$(_exp cls-mbp den)" == "NONE" ]]; then
  pass "--class macbook (laptop): den, no expiry, class stored"
else
  fail "laptop class: scopes=$(_scopes cls-mbp) class=$(_cls cls-mbp) exp=$(_exp cls-mbp den)"
fi
if _o="$("$CLI" enroll cls-phone --class phone --scope chat 2>&1)" \
   && [[ "$(_scopes cls-phone)" == "chat,den" && "$(_cls cls-phone)" == "phone" ]] \
   && [[ "$(_days_until "$(_exp cls-phone den)")" == "90" && "$(_exp cls-phone chat)" == "NONE" ]] \
   && grep -q "is a phone: its den grant expires" <<< "$_o"; then
  pass "--class phone: den with a 90-day expiry by default, said aloud; other scopes untouched"
else
  fail "phone class: scopes=$(_scopes cls-phone) exp=$(_exp cls-phone den) chat=$(_exp cls-phone chat)"
fi
if "$CLI" enroll cls-phone2 --class phone --expires 30 >/dev/null 2>&1 \
   && [[ "$(_days_until "$(_exp cls-phone2 den)")" == "30" ]]; then
  pass "--class phone --expires 30: a shorter expiry is kept"
else
  fail "phone --expires 30: $(_exp cls-phone2 den)"
fi
if ! "$CLI" enroll cls-phone3 --class phone --expires 120 >/dev/null 2>&1 \
   && ! _q '[d["id"] for d in devs]' | grep -q cls-phone3; then
  pass "--class phone --expires 120 is refused and enrolls nothing"
else
  fail "a phone was enrolled with a den grant past 90 days"
fi
if ! "$CLI" scope cls-phone add den --expires never >/dev/null 2>&1 \
   && ! "$CLI" scope cls-phone add den --expires 91 >/dev/null 2>&1 \
   && [[ "$(_days_until "$(_exp cls-phone den)")" == "90" ]]; then
  pass "a phone's den expiry cannot be lifted or pushed past 90 days"
else
  fail "phone den expiry widened: $(_exp cls-phone den)"
fi
if "$CLI" scope cls-phone add den --expires 7 >/dev/null 2>&1 \
   && [[ "$(_days_until "$(_exp cls-phone den)")" == "7" ]]; then
  pass "a phone's den expiry can be shortened (or renewed within 90 days)"
else
  fail "phone den --expires 7: $(_exp cls-phone den)"
fi
if "$CLI" enroll cls-mini --class mini >/dev/null 2>&1 \
   && [[ "$(_scopes cls-mini)" == "den-read" && "$(_cls cls-mini)" == "server" ]]; then
  pass "--class mini (server): den-read only"
else
  fail "server class: $(_scopes cls-mini) $(_cls cls-mini)"
fi
if ! "$CLI" scope cls-mini add den >/dev/null 2>&1 \
   && ! "$CLI" rotate cls-mini --scope den >/dev/null 2>&1 \
   && ! "$CLI" enroll cls-mini2 --class server --scope den >/dev/null 2>&1 \
   && [[ "$(_scopes cls-mini)" == "den-read" ]] \
   && ! _q '[d["id"] for d in devs]' | grep -q cls-mini2; then
  pass "a server-class device is refused den by scope add, rotate and enroll"
else
  fail "a server-class device got den: $(_scopes cls-mini)"
fi
if "$CLI" rotate cls-phone >/dev/null 2>&1 \
   && [[ "$(_cls cls-phone)" == "phone" && "$(_days_until "$(_exp cls-phone den)")" == "7" ]]; then
  pass "rotate keeps the class and the expiry"
else
  fail "rotate lost the class or expiry: $(_cls cls-phone) $(_exp cls-phone den)"
fi
# class on an existing device: adds the grant, applies the limit at once.
"$CLI" enroll cls-old --scope den >/dev/null 2>&1
if _o="$("$CLI" class cls-old phone 2>&1)" \
   && [[ "$(_cls cls-old)" == "phone" && "$(_days_until "$(_exp cls-old den)")" == "90" ]] \
   && grep -q "is now class phone" <<< "$_o"; then
  pass "class <id> phone on an existing den device puts the 90-day ceiling on it"
else
  fail "class phone: $(_cls cls-old) $(_exp cls-old den) :: $_o"
fi
if ! "$CLI" class cls-old server >/dev/null 2>&1 && [[ "$(_cls cls-old)" == "phone" ]]; then
  pass "class server is refused while the device holds den (remove den first)"
else
  fail "class server accepted a device holding den: $(_cls cls-old)"
fi
if "$CLI" class cls-old none >/dev/null 2>&1 && [[ "$(_cls cls-old)" == "NONE" ]] \
   && "$CLI" scope cls-old add den --expires never >/dev/null 2>&1 && [[ "$(_exp cls-old den)" == "NONE" ]]; then
  pass "class none clears the class and its limit"
else
  fail "class none: $(_cls cls-old) $(_exp cls-old den)"
fi
if ! "$CLI" enroll cls-bad --class tablet >/dev/null 2>&1 && ! "$CLI" class cls-old tablet >/dev/null 2>&1 \
   && ! "$CLI" class ghost-device laptop >/dev/null 2>&1; then
  pass "an unknown class or device is refused"
else
  fail "an unknown class or device was accepted"
fi
if "$CLI" show cls-phone | grep -qE 'device_class: +phone' \
   && "$CLI" show cls-phone | grep -qE 'scopes: +.*den \(until [0-9T:-]+Z\)'; then
  pass "show prints the class"
else
  fail "show does not print the class"
fi
# An expiry in the past reads EXPIRED, as beast-chat treats it.
python3 - "$REG" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
for x in d["devices"]:
    if x["id"] == "cls-phone2":
        x["scope_expires"]["den"] = "2020-01-01T00:00:00Z"
json.dump(d, open(p, "w"))
PY
chmod 600 "$REG"
if "$CLI" show cls-phone2 | grep -qE 'den \(EXPIRED 2020-01-01T00:00:00Z\)'; then
  pass "show marks a lapsed scope EXPIRED"
else
  fail "show does not mark a lapsed scope: $("$CLI" show cls-phone2 | grep scopes)"
fi
if ! OPENBEAST_DEN_TERMINAL=d-1700000000-0badcafe "$CLI" class cls-mbp phone >/dev/null 2>&1; then
  pass "class refuses inside a den terminal"
else
  fail "class ran inside a den terminal"
fi
for _d in cls-mbp cls-phone cls-phone2 cls-mini cls-old; do "$CLI" remove "$_d" --yes >/dev/null; done
# max-tokens: the device's default max_tokens for beast-gate (edge.py
# device_max_tokens reads `max_tokens_default`). No key rotation.
_maxtok() { python3 -c 'import json,sys; d=[x for x in json.load(open(sys.argv[1]))["devices"] if x["id"]==sys.argv[2]][0]; print(d.get("max_tokens_default","ABSENT"))' "$REG" "$1"; }
_keyhash() { python3 -c 'import json,sys; print([x for x in json.load(open(sys.argv[1]))["devices"] if x["id"]==sys.argv[2]][0]["key_sha256"])' "$REG" "$1"; }
_h0="$(_keyhash legacy-box)"
if "$CLI" max-tokens legacy-box 4096 | grep -q "max_tokens=4096" \
   && [[ "$(_maxtok legacy-box)" == "4096" && "$(_keyhash legacy-box)" == "$_h0" ]] \
   && "$CLI" show legacy-box | grep -q "max_tokens_default: *4096"; then
  pass "max-tokens N sets the device default, keeps the key, shows in show"
else
  fail "max-tokens N did not set max_tokens_default ($(_maxtok legacy-box))"
fi
if "$CLI" max-tokens legacy-box 0 | grep -q "never adds" && [[ "$(_maxtok legacy-box)" == "0" ]]; then
  pass "max-tokens 0 opts the device out"
else
  fail "max-tokens 0 did not store 0"
fi
if "$CLI" max-tokens legacy-box default >/dev/null && [[ "$(_maxtok legacy-box)" == "ABSENT" ]]; then
  pass "max-tokens default clears the field (the gate's default applies)"
else
  fail "max-tokens default did not clear the field"
fi
if ! "$CLI" max-tokens legacy-box lots >/dev/null 2>&1 \
   && ! "$CLI" max-tokens legacy-box -1 >/dev/null 2>&1 \
   && ! "$CLI" max-tokens ghost-device 100 >/dev/null 2>&1 \
   && ! "$CLI" max-tokens legacy-box >/dev/null 2>&1; then
  pass "max-tokens refuses a non-number, a negative, an unknown device, no value"
else
  fail "max-tokens accepted bad input"
fi
"$CLI" max-tokens legacy-box 2048 >/dev/null
"$CLI" rotate legacy-box >/dev/null
if [[ "$(_maxtok legacy-box)" == "2048" ]]; then
  pass "rotate preserves a device's max_tokens_default"
else
  fail "rotate dropped max_tokens_default"
fi
"$CLI" max-tokens legacy-box default >/dev/null

# max-inflight (beast-den M4): the device's in-flight cap for beast-gate
# (edge.py device_max_inflight reads `max_inflight`); den-* ids get 1 and a
# rate of 30 a minute on a fresh enroll, and nothing else changes for others.
_field() { python3 -c 'import json,sys; d=[x for x in json.load(open(sys.argv[1]))["devices"] if x["id"]==sys.argv[2]][0]; v=d.get(sys.argv[3], "ABSENT"); print("null" if v is None else v)' "$REG" "$1" "$2"; }
"$CLI" enroll den-sparkhost --label "den agents" >/dev/null
if [[ "$(_field den-sparkhost max_inflight)" == "1" && "$(_field den-sparkhost rate_limit_per_min)" == "30" ]] \
   && "$CLI" show den-sparkhost | grep -q "max_inflight: *1"; then
  pass "a fresh den-* enroll gets max_inflight 1 and rate 30, shown by show"
else
  fail "den-* enroll defaults: inflight=$(_field den-sparkhost max_inflight) rate=$(_field den-sparkhost rate_limit_per_min)"
fi
"$CLI" enroll den-wide --max-inflight 2 --rate 90 >/dev/null
if [[ "$(_field den-wide max_inflight)" == "2" && "$(_field den-wide rate_limit_per_min)" == "90" ]]; then
  pass "--max-inflight / --rate on a den-* enroll win over its defaults"
else
  fail "den-* explicit caps: $(_field den-wide max_inflight) / $(_field den-wide rate_limit_per_min)"
fi
"$CLI" enroll plain-box >/dev/null
if [[ "$(_field plain-box max_inflight)" == "ABSENT" && "$(_field plain-box rate_limit_per_min)" == "null" ]]; then
  pass "a non-den enroll carries no max_inflight (the gate's default applies)"
else
  fail "plain enroll got caps: $(_field plain-box max_inflight) / $(_field plain-box rate_limit_per_min)"
fi
if "$CLI" max-inflight plain-box 3 | grep -q "at most 3" && [[ "$(_field plain-box max_inflight)" == "3" ]] \
   && "$CLI" max-inflight den-sparkhost default | grep -q "den-\* device's default" \
   && [[ "$(_field den-sparkhost max_inflight)" == "1" ]] \
   && "$CLI" max-inflight plain-box default >/dev/null \
   && [[ "$(_field plain-box max_inflight)" == "ABSENT" ]]; then
  pass "max-inflight N sets the field; default clears it (writes 1 for den-*)"
else
  fail "max-inflight set/clear failed"
fi
if ! "$CLI" max-inflight plain-box 0 >/dev/null 2>&1 \
   && ! "$CLI" max-inflight plain-box many >/dev/null 2>&1 \
   && ! "$CLI" max-inflight ghost-device 2 >/dev/null 2>&1 \
   && ! "$CLI" enroll bad-cap --max-inflight 0 >/dev/null 2>&1; then
  pass "max-inflight refuses 0, a non-number and an unknown device"
else
  fail "max-inflight accepted bad input"
fi
"$CLI" max-inflight plain-box 3 >/dev/null
"$CLI" rotate plain-box >/dev/null
if [[ "$(_field plain-box max_inflight)" == "3" ]]; then
  pass "rotate preserves max_inflight"
else
  fail "rotate dropped max_inflight"
fi
"$CLI" remove den-sparkhost --yes >/dev/null
"$CLI" remove den-wide --yes >/dev/null
"$CLI" remove plain-box --yes >/dev/null

# Rotating a scoped device must not silently drop its grants — the key
# changes, the authorization does not.
"$CLI" rotate phone >/dev/null
if [[ "$(_scopes phone)" == "chat" ]]; then
  pass "rotate preserves a device's scopes"
else
  fail "rotate dropped the device's scopes"
fi
if "$CLI" rotate phone --scope admin >/dev/null \
   && [[ "$(_scopes phone)" == "admin" ]]; then
  pass "rotate --scope REPLACES the list (the only way to say 'these and no others')"
else
  fail "rotate --scope did not replace the scope list"
fi
# Put the fixtures back so the sections below still see exactly one device.
"$CLI" remove phone --yes >/dev/null
"$CLI" remove multi --yes >/dev/null
"$CLI" remove legacy-box --yes >/dev/null
if [[ "$(_q 'len(devs)')" == "1" ]]; then
  pass "scope fixtures cleaned up; the original device is untouched"
else
  fail "scope fixtures left $(_q 'len(devs)') devices behind"
fi
if [[ "$(_q 'dev(0)["id"]')" == "laptop-air" && -z "$(_scopes laptop-air)" ]]; then
  pass "an unscoped device stayed unscoped through all of the above"
else
  fail "the unscoped device picked up a scope it was never granted"
fi

# --- 6. Duplicates and rotation ---
echo ""
echo "duplicate / rotate:"
HASH_BEFORE="$(_q 'dev(0)["key_sha256"]')"
ENROLLED_AT="$(_q 'dev(0)["enrolled_at"]')"
if ! DUP_OUT="$("$CLI" enroll laptop-air 2>&1)"; then
  pass "duplicate enroll is refused"
else
  fail "duplicate enroll succeeded: $DUP_OUT"
fi
if [[ "$(_q 'dev(0)["key_sha256"]')" == "$HASH_BEFORE" ]]; then
  pass "refused duplicate left the existing key untouched"
else
  fail "refused duplicate still mutated the registry"
fi
ROT_OUT="$("$CLI" enroll laptop-air --force)"
ROT_KEY="$(printf '%s' "$ROT_OUT" | grep -Eo '[0-9a-f]{64}' | head -1)"
if [[ ${#ROT_KEY} -eq 64 && "$ROT_KEY" != "$KEY" ]]; then
  pass "--force issues a NEW key"
else
  fail "--force did not issue a new key"
fi
if [[ "$(_q 'dev(0)["key_sha256"]')" == "$(_sha "$ROT_KEY")" ]]; then
  pass "--force stored the new key's hash"
else
  fail "--force did not store the new hash"
fi
if [[ "$(_q 'dev(0)["enrolled_at"]')" == "$ENROLLED_AT" \
   && "$(_q 'dev(0)["label"]')" == "Max's MacBook Air" \
   && "$(_q 'dev(0)["slot"]')" == "0" \
   && "$(_q 'len(devs)')" == "1" ]]; then
  pass "--force preserves enrolled_at, label, slot and does not duplicate the row"
else
  fail "--force clobbered enrolled_at/label/slot (or duplicated the device)"
fi
ALIAS_KEY="$("$CLI" rotate laptop-air | grep -Eo '[0-9a-f]{64}' | head -1)"
if [[ "$(_q 'dev(0)["key_sha256"]')" == "$(_sha "$ALIAS_KEY")" ]]; then
  pass "rotate is a working alias for enroll --force"
else
  fail "rotate alias did not rotate the key"
fi

# The rotate pre-check is unlocked; the locked enroll must refuse too, or a
# `remove` racing between the two would turn the rotate into a brand-new live
# device. Simulated with a python3 shim whose `-c` (the pre-check) says the
# device exists while the registry has no such row (review S5-24, U065-20).
RACE_BIN="$TMPROOT/race-bin"; mkdir -p "$RACE_BIN"
_real_py="$(command -v python3)"
cat > "$RACE_BIN/python3" <<SHIM
#!/bin/bash
if [[ "\$1" == "-c" && "\$2" == *'any('* ]]; then echo 1; exit 0; fi
exec "$_real_py" "\$@"
SHIM
chmod +x "$RACE_BIN/python3"
_n_before="$(_q 'len(devs)')"
_race_rc=0
_race_out="$(PATH="$RACE_BIN:$PATH" "$CLI" rotate gone-meanwhile 2>&1)" || _race_rc=$?
if [[ $_race_rc -eq 3 ]] && [[ "$_race_out" == *"no device 'gone-meanwhile' to rotate"* ]] \
   && [[ "$(_q 'len(devs)')" == "$_n_before" ]] \
   && [[ "$(_q 'any(d.get("id") == "gone-meanwhile" for d in devs)')" == "False" ]]; then
  pass "rotate re-checks under the lock: a device removed meanwhile is not re-enrolled"
else
  fail "rotate after a racing remove (rc=$_race_rc): ${_race_out:0:160}"
fi

# --- 7. Revocation ---
echo ""
echo "revoke / unrevoke:"
REV_OUT="$("$CLI" revoke laptop-air)"
if echo "$REV_OUT" | grep -qi "no restart"; then
  pass "revoke reminds that the gate hot-reloads (no restart)"
else
  fail "revoke output missing the hot-reload reminder"
fi
if [[ "$(_q 'dev(0)["revoked_at"] is not None')" == "True" ]] \
   && "$CLI" list | grep -q "REVOKED"; then
  pass "revoke sets revoked_at and list reports REVOKED"
else
  fail "revoke did not flip the status"
fi
if [[ "$(_q 'len(devs)')" == "1" ]]; then
  pass "revoked device STAYS in the registry (audit trail)"
else
  fail "revoke deleted the device row"
fi
if [[ "$(_q 'dev(0)["key_sha256"]')" == "$(_sha "$ALIAS_KEY")" ]]; then
  pass "revoke leaves the key hash intact"
else
  fail "revoke mutated the key hash"
fi
"$CLI" unrevoke laptop-air >/dev/null
if [[ "$(_q 'dev(0)["revoked_at"] is None')" == "True" ]] && "$CLI" list | grep -q "active"; then
  pass "unrevoke clears revoked_at"
else
  fail "unrevoke did not restore the device"
fi

# --- 8. Round-tripping fields this CLI does not know about ---
echo ""
echo "forward compatibility (edge.py writes here too):"
python3 -c '
import json, sys
p = sys.argv[1]
doc = json.load(open(p))
doc["devices"][0]["last_seen"] = "2026-07-30T19:00:00Z"
doc["devices"][0]["future_field"] = {"nested": ["a", 1]}
doc["future_top_level"] = "keep-me"
json.dump(doc, open(p, "w"), indent=2)
' "$REG"
"$CLI" revoke laptop-air >/dev/null
if [[ "$(_q 'dev(0)["last_seen"]')" == "2026-07-30T19:00:00Z" ]]; then
  pass "last_seen (written by edge.py) survives a CLI rewrite"
else
  fail "CLI rewrite DROPPED last_seen"
fi
if [[ "$(_q 'dev(0)["future_field"]["nested"]')" == "['a', 1]" ]]; then
  pass "unknown device field survives a CLI rewrite"
else
  fail "CLI rewrite dropped an unknown device field"
fi
if [[ "$(_q 'doc["future_top_level"]')" == "keep-me" ]]; then
  pass "unknown top-level field survives a CLI rewrite"
else
  fail "CLI rewrite dropped an unknown top-level field"
fi
if [[ "$(_mode "$REG")" == "600" ]]; then
  pass "registry is still mode 600 after a rewrite"
else
  fail "rewrite left the registry at mode $(_mode "$REG")"
fi
if [[ -z "$(find "$SANDBOX/.run" -name '.clients.json.*' 2>/dev/null)" ]]; then
  pass "atomic rewrite leaves no temp file behind"
else
  fail "temp file left in .run/ after a rewrite"
fi
"$CLI" unrevoke laptop-air >/dev/null

# --- 9. Multiple devices + independence ---
echo ""
echo "multi-device:"
SECOND_KEY="$("$CLI" enroll rig-mini --label "Mac mini" | grep -Eo '[0-9a-f]{64}' | head -1)"
if [[ "$(_q 'len(devs)')" == "2" ]] && [[ "$SECOND_KEY" != "$ALIAS_KEY" ]]; then
  pass "a second device enrolls with its own key"
else
  fail "second enroll did not add an independent device"
fi
"$CLI" revoke rig-mini >/dev/null
if [[ "$(_q '[d["revoked_at"] is None for d in devs]')" == "[True, False]" ]]; then
  pass "revoking one device does not touch the other"
else
  fail "revocation bled across devices"
fi

# --- 10. Input validation and destructive-op guards ---
echo ""
echo "guards:"
BADIDS_OK=1
for bad in "Bad_ID" "-leading" "has space" "way-too-long-device-identifier-abcdefghijklmnop" ""; do
  if "$CLI" enroll "$bad" >/dev/null 2>&1; then BADIDS_OK=0; fi
done
if [[ $BADIDS_OK -eq 1 ]]; then
  pass "invalid ids are rejected (case, leading dash, spaces, length, empty)"
else
  fail "an invalid id was accepted"
fi
if ! "$CLI" enroll ok-id --slot notanint >/dev/null 2>&1 && ! "$CLI" enroll ok-id --rate -3 >/dev/null 2>&1; then
  pass "non-integer --slot / --rate are rejected"
else
  fail "non-integer --slot / --rate accepted"
fi
if ! "$CLI" show nosuchdevice >/dev/null 2>&1 && ! "$CLI" revoke nosuchdevice >/dev/null 2>&1; then
  pass "operations on an unknown id exit non-zero"
else
  fail "unknown id treated as success"
fi
if ! RM_OUT="$("$CLI" remove rig-mini 2>&1)" && echo "$RM_OUT" | grep -qi "audit"; then
  pass "remove without --yes refuses and warns about the audit trail"
else
  fail "remove without --yes was not refused"
fi
if [[ "$(_q 'len(devs)')" == "2" ]]; then
  pass "refused remove left the device in place"
else
  fail "refused remove still deleted the row"
fi
"$CLI" remove rig-mini --yes >/dev/null
if [[ "$(_q 'len(devs)')" == "1" && "$(_q 'dev(0)["id"]')" == "laptop-air" ]]; then
  pass "remove --yes hard-deletes exactly that device"
else
  fail "remove --yes deleted the wrong row(s)"
fi

# --- 11. A corrupt registry is never clobbered ---
echo ""
echo "corrupt registry:"
cp "$REG" "$TMPROOT/good.json"
echo '{ this is not json' > "$REG"
if ! "$CLI" list >/dev/null 2>&1 && ! "$CLI" enroll another >/dev/null 2>&1; then
  pass "malformed registry makes the CLI fail loudly"
else
  fail "CLI carried on over a malformed registry"
fi
if [[ "$(cat "$REG")" == '{ this is not json' ]]; then
  pass "malformed registry is left untouched (never truncated/overwritten)"
else
  fail "CLI overwrote a malformed registry"
fi
cp "$TMPROOT/good.json" "$REG"

# --- 12. `update` re-syncs the opencode catalog (2026-08-19) ---
# Regression: setup-client.sh copied the model list ONCE at install, and update
# only pulled source + deps — so the client picker froze on install day. A model
# added to the rig never appeared, and models whose weights were deleted never
# left. Both were live simultaneously. The refresh must also be SURGICAL: it
# runs on every update, so it can never clobber the baseURL, the key, the MCP
# block, or the user's own config, and must not widen a 0600 file.
echo ""
echo "opencode catalog refresh:"
OCDIR="$TMPROOT/oc"; mkdir -p "$OCDIR"; OCFG="$OCDIR/opencode.json"
python3 -c "
import json,sys
json.dump({'\$schema':'https://opencode.ai/config.json',
 'mcp':{'openbeast-tools':{'environment':{'OPENBEAST_API_KEY':'SEKRIT'}}},
 'provider':{'openbeast-rig':{'options':{'baseURL':'http://127.0.0.1:59999/v1','apiKey':'not-needed'},
   'models':{'ghost-deleted-model':{'name':'gone'}}}},
 'model':'openbeast-rig/ghost-deleted-model','theme':'user-choice'},
 open(sys.argv[1],'w'),indent=2)" "$OCFG"
chmod 600 "$OCFG"
# Drive the function in isolation (no git pull, no venv) against a dead rig, so
# the assertion is about the catalog merge and not about network reachability.
RF="$(sed -n '/^_refresh_oc_catalog() {/,/^}/p' "$REPO_DIR/scripts/client.sh")"
bash -c "OC_CONFIG='$OCFG'; REPO='$REPO_DIR'; PY_BIN=python3
$RF
_refresh_oc_catalog" >/dev/null 2>&1

_ocq() { python3 -c "
import json,sys
c=json.load(open('$OCFG')); print(eval(sys.argv[1]))" "$1"; }

if [[ "$(_ocq "'ghost-deleted-model' in c['provider']['openbeast-rig']['models']")" == "False" ]]; then
  pass "refresh drops catalog entries the checkout no longer ships"
else
  fail "a model absent from the checkout survived the refresh"
fi
if [[ "$(_ocq "'qwen38-27b-uncensored-mtp-q5' in c['provider']['openbeast-rig']['models']")" == "True" ]]; then
  pass "refresh picks up models added to the checkout since install"
else
  fail "refresh did not add the checkout's current models"
fi
if [[ "$(_ocq "c['mcp']['openbeast-tools']['environment']['OPENBEAST_API_KEY']")" == "SEKRIT" \
   && "$(_ocq "c['provider']['openbeast-rig']['options']['baseURL']")" == "http://127.0.0.1:59999/v1" \
   && "$(_ocq "c.get('theme')")" == "user-choice" ]]; then
  pass "refresh preserves baseURL, the API key, and unrelated user config"
else
  fail "refresh clobbered config it has no business touching"
fi
if [[ "$(stat -c%a "$OCFG" 2>/dev/null || stat -f%Lp "$OCFG")" == "600" ]]; then
  pass "refresh preserves a keyed config's 0600 mode"
else
  fail "refresh widened the file mode on a keyed config"
fi
if [[ "$(_ocq "c['model'].split('/')[1] in c['provider']['openbeast-rig']['models']")" == "True" ]]; then
  pass "refresh repoints a default that pointed at a now-gone model"
else
  fail "default model still points at an entry that no longer exists"
fi
# An unreadable checkout must leave the config alone rather than blank the list.
cp "$OCFG" "$TMPROOT/oc-before.json"
bash -c "OC_CONFIG='$OCFG'; REPO='/nonexistent-repo'; PY_BIN=python3
$RF
_refresh_oc_catalog" >/dev/null 2>&1
if diff -q "$OCFG" "$TMPROOT/oc-before.json" >/dev/null; then
  pass "unreadable checkout leaves the client catalog untouched"
else
  fail "a bad checkout path modified the client catalog"
fi
if grep -q '_refresh_oc_catalog' "$REPO_DIR/scripts/client.sh" \
   && sed -n '/^  update)/,/^    ;;/p' "$REPO_DIR/scripts/client.sh" | grep -q '_refresh_oc_catalog'; then
  pass "client.sh update actually calls the refresh"
else
  fail "client.sh update does not call _refresh_oc_catalog (the original bug)"
fi

# --- 2026-10-09 review fixes ---
# Each case gets its OWN throwaway repo, so the conf file under test is the
# only thing that differs and the sections above keep their fixtures.
_fresh_repo() { # _fresh_repo <name> -> prints the repo path
  local r="$TMPROOT/$1"
  mkdir -p "$r/scripts/lib"
  cp "$REPO_DIR/scripts/clients.sh" "$r/scripts/"
  cp "$REPO_DIR"/scripts/lib/*.sh "$r/scripts/lib/"
  printf '%s\n' "$r"
}
_has() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }

echo ""
echo "gate-off warning (UX-07):"
# Device keys are enforced by beast-gate only. With EDGE_GATE off, enroll,
# rotate and revoke must say that the key/revocation does nothing.
G="$(_fresh_repo gateoff)"
unset OPENBEAST_EDGE_GATE OPENBEAST_EDGE_ALLOW_ANON
GW="EDGE_GATE is not true"
out="$("$G/scripts/clients.sh" enroll lap 2>&1)" || true
if _has "$out" "$GW" && _has "$out" "NOT enforced" && _has "$out" "setup-tailscale.sh"; then
  pass "enroll with no EDGE_GATE in conf warns that keys are not enforced"
else
  fail "enroll printed no gate-off warning"
fi
out="$("$G/scripts/clients.sh" rotate lap 2>&1)" || true
if _has "$out" "$GW"; then pass "rotate warns too"; else fail "rotate printed no gate-off warning"; fi
out="$("$G/scripts/clients.sh" revoke lap 2>&1)" || true
if _has "$out" "$GW" && _has "$out" "Revoked 'lap'"; then
  pass "revoke warns that the revocation is not enforced (and still records it)"
else
  fail "revoke printed no gate-off warning"
fi
echo 'EDGE_GATE=false' > "$G/openbeast.conf"
out="$("$G/scripts/clients.sh" rotate lap 2>&1)" || true
if _has "$out" "$GW"; then pass "explicit EDGE_GATE=false warns"; else fail "EDGE_GATE=false did not warn"; fi
# Negative controls: a gate that IS on must not cry wolf — in each spelling
# conf.sh accepts, and through the env override.
printf 'EDGE_GATE=false\nEDGE_GATE="true"   # per-device keys\n' > "$G/openbeast.conf"
out="$("$G/scripts/clients.sh" rotate lap 2>&1)" || true
out2="$("$G/scripts/clients.sh" revoke lap 2>&1)" || true
if ! _has "$out" "$GW" && ! _has "$out2" "$GW" && _has "$out" "Rotated the key"; then
  pass "EDGE_GATE=true (quoted, with a trailing comment, last line wins) is silent"
else
  fail "warned although EDGE_GATE=true"
fi
echo 'EDGE_GATE=false' > "$G/openbeast.conf"
out="$(OPENBEAST_EDGE_GATE=yes "$G/scripts/clients.sh" rotate lap 2>&1)" || true
if ! _has "$out" "$GW"; then
  pass "env OPENBEAST_EDGE_GATE overrides the conf file"
else
  fail "env override ignored"
fi
before="$(cat "$G/openbeast.conf")"
"$G/scripts/clients.sh" list >/dev/null 2>&1 || true
out="$("$G/scripts/clients.sh" list 2>&1)" || true
if [[ "$(cat "$G/openbeast.conf")" == "$before" ]] && ! _has "$out" "$GW"; then
  pass "reading the setting never writes openbeast.conf; list stays quiet"
else
  fail "clients.sh mutated openbeast.conf or list warned"
fi

echo ""
echo "list timestamps (UX-29):"
out="$("$G/scripts/clients.sh" list 2>&1)" || true
if _has "$out" "ENROLLED (UTC)" && _has "$out" "LAST-SEEN (UTC)"; then
  pass "list labels its stamps as UTC"
else
  fail "list shows unlabeled timestamps: $out"
fi

echo ""
echo "remove that empties the registry (netsec S7, review 2026-11-15):"
# An emptied registry still EXISTS to beast-gate (edge.py Registry.exists),
# so EDGE_ALLOW_ANON stays ignored and the gate answers 401. `remove` must
# say that true thing — not that the gate reopened — and only then.
A="$(_fresh_repo anon)"
AW="registry is now EMPTY"
printf 'EDGE_GATE=true\nEDGE_ALLOW_ANON=true\n' > "$A/openbeast.conf"
"$A/scripts/clients.sh" enroll one >/dev/null 2>&1
"$A/scripts/clients.sh" enroll two >/dev/null 2>&1
out="$("$A/scripts/clients.sh" remove one --yes 2>&1)" || true
if ! _has "$out" "$AW" && _has "$out" "Removed 'one'"; then
  pass "removing one of two devices does not warn (the registry is not empty)"
else
  fail "warned although a device is still enrolled"
fi
out="$("$A/scripts/clients.sh" remove two --yes 2>&1)" || true
if _has "$out" "$AW" && _has "$out" "stays CLOSED" && _has "$out" "401" \
   && _has "$out" "'two'" && _has "$out" "clients.sh enroll" \
   && ! _has "$out" "admits EVERY" && ! _has "$out" "EDGE_ALLOW_ANON=false"; then
  pass "removing the LAST device under EDGE_ALLOW_ANON=true says the gate stays closed (401)"
else
  fail "remove of the last device misstated the gate's state: $out"
fi
printf 'EDGE_GATE=true\nEDGE_ALLOW_ANON=false\n' > "$A/openbeast.conf"
"$A/scripts/clients.sh" enroll three >/dev/null 2>&1
out="$("$A/scripts/clients.sh" remove three --yes 2>&1)" || true
if ! _has "$out" "$AW" && _has "$out" "Removed 'three'"; then
  pass "the fail-closed default (EDGE_ALLOW_ANON=false) empties without the warning"
else
  fail "warned although EDGE_ALLOW_ANON=false"
fi

echo ""
echo "remove + re-enroll of one id is a fresh device (review 2026-11-15):"
# The gate keys last-seen by id and device_uid by id:enrolled_at(:nonce).
# Without the prune, `list` showed the new device as seen at its
# predecessor's last use; without the nonce, a same-second re-enroll shared
# the predecessor's uid (limiter bucket, audit identity).
R="$(_fresh_repo reenroll)"
"$R/scripts/clients.sh" enroll lap >/dev/null 2>&1
"$R/scripts/clients.sh" enroll keep >/dev/null 2>&1
printf '{"lap": "2026-01-02T03:04:05Z", "keep": "2026-01-02T03:04:06Z"}' \
  > "$R/.run/clients-lastseen.json"
_nonce() { python3 -c 'import json,sys; print(next(d.get("enroll_nonce") or "" for d in json.load(open(sys.argv[1]))["devices"] if d["id"]=="lap"))' "$R/.run/clients.json"; }
n1="$(_nonce)"
"$R/scripts/clients.sh" remove lap --yes >/dev/null 2>&1
"$R/scripts/clients.sh" enroll lap >/dev/null 2>&1
n2="$(_nonce)"
if [[ -n "$n1" && -n "$n2" && "$n1" != "$n2" ]]; then
  pass "each enrollment writes its own enroll_nonce"
else
  fail "enroll_nonce missing or reused across re-enroll ('$n1' vs '$n2')"
fi
out="$("$R/scripts/clients.sh" show lap --json 2>&1)" || true
if ! _has "$out" "2026-01-02T03:04:05Z"; then
  pass "a re-enrolled id does not inherit its predecessor's last-seen"
else
  fail "re-enrolled id shows the removed device's last-seen: $out"
fi
out="$("$R/scripts/clients.sh" show keep --json 2>&1)" || true
if _has "$out" "2026-01-02T03:04:06Z"; then
  pass "control: other devices keep their last-seen after a remove"
else
  fail "remove pruned another device's last-seen: $out"
fi
"$R/scripts/clients.sh" rotate lap >/dev/null 2>&1
if [[ "$(_nonce)" == "$n2" ]]; then
  pass "rotate keeps the enroll_nonce (same device, same uid)"
else
  fail "rotate changed the enroll_nonce"
fi
# beast-gate's sticky marker: without it, deleting or moving clients.json
# aside reopened EDGE_ALLOW_ANON to the whole tailnet.
if [[ -f "$R/.run/clients.enrolled" ]]; then
  pass "a registry write leaves the gate's clients.enrolled marker"
else
  fail "enroll did not write .run/clients.enrolled"
fi

echo ""
echo "registry write lock (supply S15):"
# load -> modify -> save without a lock lets an overlapping writer put a stale
# copy back (a revoke lost to a concurrent enroll). Hold the lock from here
# and prove a writer waits for it, then finishes once it is released.
L="$(_fresh_repo lock)"
"$L/scripts/clients.sh" enroll lap >/dev/null 2>&1
_revoked() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["devices"][0]["revoked_at"] is not None)' "$L/.run/clients.json"; }
python3 -c '
import fcntl, os, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX)
open(sys.argv[2], "w").close()
deadline = time.time() + 30
while not os.path.exists(sys.argv[3]) and time.time() < deadline:
    time.sleep(0.05)
' "$L/.run/clients.json.lock" "$TMPROOT/lock-held" "$TMPROOT/lock-release" &
HOLDER=$!; BG_PIDS="$BG_PIDS $!"
for _ in $(seq 1 100); do [[ -e "$TMPROOT/lock-held" ]] && break; sleep 0.05; done
"$L/scripts/clients.sh" revoke lap >"$TMPROOT/lock-revoke.out" 2>&1 &
WRITER=$!; BG_PIDS="$BG_PIDS $!"
sleep 1
if kill -0 "$WRITER" 2>/dev/null && [[ "$(_revoked)" == "False" ]]; then
  pass "a writer waits while another process holds the registry lock"
else
  fail "revoke wrote the registry while the lock was held elsewhere"
fi
# Negative control: readers take no lock, so list must not hang behind it.
if out="$(_with_timeout 10 "$L/scripts/clients.sh" list 2>&1)" && _has "$out" "lap"; then
  pass "list does not wait for the lock (reads stay lock-free)"
else
  fail "list blocked on (or failed under) the writer lock"
fi
: > "$TMPROOT/lock-release"
wait "$HOLDER" 2>/dev/null || true
if wait "$WRITER" && [[ "$(_revoked)" == "True" ]]; then
  pass "the waiting writer completes once the lock is released"
else
  fail "the waiting revoke never landed after the lock was released"
fi
if [[ "$(_mode "$L/.run/clients.json.lock")" == "600" ]]; then
  pass "the lock file is 0600"
else
  fail "lock file mode is $(_mode "$L/.run/clients.json.lock")"
fi

echo ""
echo "client.sh live model row (ops F8):"
# The live row's KEY is what opencode sends as "model". It must be the id the
# rig serves — vLLM and hydra 404 an id they do not serve — not an invented
# one. A stub rig on an ephemeral loopback port serves a known id.
LIVE_DIR="$TMPROOT/live"; mkdir -p "$LIVE_DIR"
python3 - "$LIVE_DIR/port" <<'PY' &
import http.server, json, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/v1/models":
            body = {"data": [{"id": "qwen38-27b-nvfp4"}]}
        elif self.path == "/props":
            body = {"default_generation_settings": {"n_ctx": 131072}}
        else:
            self.send_error(404); return
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers(); self.wfile.write(raw)
    def log_message(self, *a):
        pass
srv = http.server.HTTPServer(("127.0.0.1", 0), H)
open(sys.argv[1] + ".tmp", "w").write(str(srv.server_address[1]))
import os; os.replace(sys.argv[1] + ".tmp", sys.argv[1])
srv.serve_forever()
PY
LIVE_PID=$!; BG_PIDS="$BG_PIDS $!"
for _ in $(seq 1 100); do [[ -s "$LIVE_DIR/port" ]] && break; sleep 0.05; done
LIVE_PORT="$(cat "$LIVE_DIR/port")"
LCFG="$LIVE_DIR/opencode.json"
# An install made by the previous client: default and small_model on rig-live.
python3 -c "
import json, sys
json.dump({'model': 'openbeast-rig/rig-live', 'small_model': 'openbeast-rig/rig-live',
           'provider': {'openbeast-rig': {'options': {'baseURL': 'http://127.0.0.1:%s/v1' % sys.argv[2], 'apiKey': 'not-needed'},
                                          'models': {'rig-live': {'name': 'old  [live on rig]'}}}}},
          open(sys.argv[1], 'w'), indent=2)" "$LCFG" "$LIVE_PORT"
LIVE_OUT="$(bash -c "OC_CONFIG='$LCFG'; REPO='$REPO_DIR'; PY_BIN=python3
$RF
_refresh_oc_catalog" 2>&1)" || true
kill "$LIVE_PID" 2>/dev/null || true
wait "$LIVE_PID" 2>/dev/null || true
_lq() { python3 -c "
import json,sys
c=json.load(open('$LCFG')); m=c['provider']['openbeast-rig']['models']; print(eval(sys.argv[1]))" "$1"; }
if [[ "$(_lq "c['model']")" == "openbeast-rig/qwen38-27b-nvfp4" \
   && "$(_lq "'qwen38-27b-nvfp4' in m")" == "True" ]]; then
  pass "the live row and the default model carry the id the rig serves"
else
  fail "default is '$(_lq "c['model']")' — want openbeast-rig/qwen38-27b-nvfp4 :: $LIVE_OUT"
fi
if [[ "$(_lq "'rig-live' in m")" == "False" \
   && "$(_lq "c['small_model']")" == "openbeast-rig/qwen38-27b-nvfp4" ]]; then
  pass "no invented 'rig-live' id survives — not as a row, not in small_model"
else
  fail "rig-live survived: row=$(_lq "'rig-live' in m") small_model=$(_lq "c['small_model']")"
fi
if [[ "$(_lq "m['qwen38-27b-nvfp4']['limit']['context']")" == "131072" ]] \
   && _has "$LIVE_OUT" "rig is serving 'qwen38-27b-nvfp4'"; then
  pass "the live row still carries the rig's real n_ctx"
else
  fail "live row lost its context limit :: $LIVE_OUT"
fi
# A TensorFold rig (the Spark pair): no /props (404, and beast-gate blocks it
# anyway), the window is /health's context_length. A vLLM rig's is /v1/models
# max_model_len. Both rows used to ship with no limit (ops review, client mode).
for _be in tensorfold vllm; do
  TF_DIR="$TMPROOT/live-$_be"; mkdir -p "$TF_DIR"
  python3 - "$TF_DIR/port" "$_be" <<'PY' &
import http.server, json, sys
be = sys.argv[2]
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/v1/models":
            row = {"id": "GLM-5.3-Flash-EXL3"}
            if be == "vllm":
                row["max_model_len"] = 262144
            body = {"data": [row]}
        elif self.path == "/health" and be == "tensorfold":
            body = {"ok": True, "backend": "tensorfold", "context_length": 1048576}
        else:
            self.send_error(404); return
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers(); self.wfile.write(raw)
    def log_message(self, *a):
        pass
srv = http.server.HTTPServer(("127.0.0.1", 0), H)
open(sys.argv[1] + ".tmp", "w").write(str(srv.server_address[1]))
import os; os.replace(sys.argv[1] + ".tmp", sys.argv[1])
srv.serve_forever()
PY
  TF_PID=$!; BG_PIDS="$BG_PIDS $!"
  for _ in $(seq 1 100); do [[ -s "$TF_DIR/port" ]] && break; sleep 0.05; done
  LCFG="$TF_DIR/opencode.json"
  python3 -c "
import json, sys
json.dump({'provider': {'openbeast-rig': {'options': {'baseURL': 'http://127.0.0.1:%s/v1' % sys.argv[2], 'apiKey': 'not-needed'},
                                          'models': {}}}},
          open(sys.argv[1], 'w'), indent=2)" "$LCFG" "$(cat "$TF_DIR/port")"
  TF_OUT="$(bash -c "OC_CONFIG='$LCFG'; REPO='$REPO_DIR'; PY_BIN=python3
$RF
_refresh_oc_catalog" 2>&1)" || true
  kill "$TF_PID" 2>/dev/null || true
  wait "$TF_PID" 2>/dev/null || true
  _want=1048576; [[ $_be == vllm ]] && _want=262144
  if [[ "$(_lq "m['GLM-5.3-Flash-EXL3'].get('limit', {}).get('context')")" == "$_want" ]]; then
    pass "a $_be rig's live row carries its real context window ($_want)"
  else
    fail "$_be live row has no context limit :: $TF_OUT"
  fi
done
# Negative control: the dead-rig run above (section 9) must not have invented
# a live row either — every key is a catalog id.
if [[ "$(_ocq "'rig-live' in c['provider']['openbeast-rig']['models']")" == "False" ]]; then
  pass "control: an unreachable rig adds no live row at all"
else
  fail "a dead rig still produced a rig-live row"
fi

echo ""
echo "client.sh status on a box that never installed (UX-29):"
NH="$TMPROOT/never-home"; mkdir -p "$NH"
out="$(env -i HOME="$NH" PATH="/usr/bin:/bin" bash "$REPO_DIR/scripts/client.sh" status 2>&1)" && rc=0 || rc=$?
if [[ $rc -eq 1 ]] && _has "$out" "client mode is not installed" && _has "$out" "setup-client.sh --host" \
   && ! _has "$out" "venv broken"; then
  pass "never installed → 'not installed' + the install command, not 'venv broken'"
else
  fail "never-installed status (rc=$rc): $out"
fi
# Negative control: an install that LOST its venv is still diagnosed as such.
IH="$TMPROOT/half-home"; mkdir -p "$IH/.openbeast-client" "$TMPROOT/nobin"
echo "# no rig url" > "$IH/.openbeast-client.env"
out="$(env -i HOME="$IH" PATH="$TMPROOT/nobin:/usr/bin:/bin" bash "$REPO_DIR/scripts/client.sh" status 2>&1)" && rc=0 || rc=$?
if [[ $rc -eq 1 ]] && _has "$out" "no venv at" && ! _has "$out" "not installed"; then
  pass "control: an existing install without a venv reports the missing venv"
else
  fail "half-installed status (rc=$rc): $out"
fi

echo ""
echo "client.sh status probes (review 2026-11-16):"
# curl stub: records argv, never dials. /health answers nothing (a blackholed
# rig), /healthz says OK, a query-less format=json answers $SX_FMT.
SH="$TMPROOT/status-home"; SB="$TMPROOT/status-bin"; mkdir -p "$SH/.openbeast-client" "$SB"
cat > "$SB/curl" <<'STUB'
#!/bin/bash
printf '%s\n' "$*" >> "$CURL_LOG"
url="${@: -1}"; w=""; prev=""; null=0
for a in "$@"; do
  [[ "$prev" == "-w" ]] && w="$a"
  [[ "$prev" == "-o" && "$a" == /dev/null ]] && null=1
  prev="$a"
done
case "$url" in
  */healthz)               body="OK"; code=200 ;;
  */search\?format=json)   body='{"error": "No query"}'; code="${SX_FMT:-400}" ;;
  *)                       body=""; code=000 ;;
esac
[[ $null -eq 1 ]] || printf '%s' "$body"
[[ -n "$w" ]] && printf '%b' "${w//%\{http_code\}/$code}"
[[ "$code" == 000 ]] && exit 7
exit 0
STUB
chmod +x "$SB/curl"
{ echo "OPENBEAST_AGENT_INFERENCE_URL=https://rig.invalid:8443/v1"
  echo "SEARXNG_URL=https://rig.invalid:8889"; } > "$SH/.openbeast-client.env"
_status() { : > "$TMPROOT/curl.log"
  out="$(env -i HOME="$SH" PATH="$SB:/usr/bin:/bin" CURL_LOG="$TMPROOT/curl.log" "$@" \
         bash "$REPO_DIR/scripts/client.sh" status 2>&1)" || true; }
_status
if [[ "$(grep -c '/health$' "$TMPROOT/curl.log")" == "1" ]] && _has "$out" "no response from"; then
  pass "a silent rig is asked for /health ONCE (body + status in one request)"
else
  fail "health requests: $(grep -c '/health$' "$TMPROOT/curl.log") :: $out"
fi
if ! grep -q 'q=' "$TMPROOT/curl.log" && grep -q '/healthz$' "$TMPROOT/curl.log" \
   && _has "$out" "search reachable"; then
  pass "search is checked with /healthz + a query-less format probe: no live search"
else
  fail "search probe: $(tr '\n' '|' < "$TMPROOT/curl.log") :: $out"
fi
if grep -q -- '-m 2 .*healthz$' "$TMPROOT/curl.log"; then
  pass "with the rig silent, the later probes wait 2 s, not 5"
else
  fail "later probe timeout: $(tr '\n' '|' < "$TMPROOT/curl.log")"
fi
_status SX_FMT=403
if _has "$out" "JSON output is off" && ! _has "$out" "search reachable"; then
  pass "a SearXNG without JSON output is named as such (web_search needs it)"
else
  fail "json-off search: $out"
fi

# The 000 message names the timeout the slot probe really used: 2 s once
# /health was silent, not a hard-coded 5 (review S5-24, U065-14).
{ echo "OPENBEAST_AGENT_INFERENCE_URL=https://rig.invalid:8443/v1"
  echo "OPENBEAST_SLOT_URL=https://rig.invalid:8444/api/slot"
  echo "SEARXNG_URL=https://rig.invalid:8889"; } > "$SH/.openbeast-client.env"
_status
if _has "$out" "did not answer within 2 s" && ! _has "$out" "within 5 s"; then
  pass "a silent beast-slot is reported with the probe's real timeout (2 s)"
else
  fail "slot timeout message: $out"
fi

# --- Summary ---
echo ""
echo "================================"
echo "Results: $PASS passed, $FAIL failed"
echo "================================"

[[ $FAIL -eq 0 ]]
