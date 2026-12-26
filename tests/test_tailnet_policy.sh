#!/bin/bash
# The tailnet policy's doctor hook (docs/TAILNET_POLICY.md):
# scripts/lib/tailnet_policy.sh and its section in scripts/doctor.sh.
# The checker itself is tests/test_tailnet_policy.py.
#
# Load-bearing:
#   1. with no TAILNET_POLICY_FILE and the den off, doctor prints no
#      "Tailnet policy" section at all;
#   2. with a file set, every checker finding is a doctor row, and a broken
#      policy is a FAIL (doctor exits 1);
#   3. nothing here changes Tailscale: the only tailscale call is
#      `debug prefs`, read only, and only with the den on.
#
# No network, no stack, no Tailscale: tailscale is a stub that logs its argv.
# Usage: bash tests/test_tailnet_policy.sh
set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
has()  { grep -qF -- "$2" <<< "$1"; }

T="$(mktemp -d "${TMPDIR:-/tmp}/ob-tailnet-policy-XXXXXX")"
cleanup() { rm -rf "$T"; }
trap cleanup EXIT

echo "=== tailnet policy: doctor hook ==="

GOOD="$REPO_DIR/scripts/tailnet/policy.example.hujson"
BAD="$T/bad.hujson"
PYTHONDONTWRITEBYTECODE=1 python3 - "$GOOD" "$BAD" <<'PY'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("pc", sys.argv[1].replace("policy.example.hujson", "policy-check.py"))
pc = importlib.util.module_from_spec(spec); spec.loader.exec_module(pc)
doc = pc.load_policy(open(sys.argv[1]).read())
doc["nodeAttrs"] = [{"target": ["tag:openbeast-spark"], "attr": ["funnel"]}]
doc["ssh"] = [{"action": "accept", "src": ["group:openbeast-owner"], "dst": ["tag:openbeast-spark"], "users": ["root"]}]
json.dump(doc, open(sys.argv[2], "w"))
PY
printf '{"groups": {' > "$T/garbage.hujson"

# ── 1. the library, with doctor's row functions stubbed ────────────────────
echo ""
echo "1. scripts/lib/tailnet_policy.sh:"
_rows() { # _rows <file> → the rows the lib emits
  ( REPO_DIR="$REPO_DIR"
    pass() { echo "PASS $1"; }; warn() { echo "WARN $1"; }; fail() { echo "FAIL $1 → $2"; }
    info() { echo "INFO $1"; }
    source "$REPO_DIR/scripts/lib/tailnet_policy.sh"; ob_tailnet_policy_rows "$1" )
}
_O="$(_rows "$GOOD")"
if [[ "$(grep -c '^PASS tailnet policy TP' <<< "$_O")" -ge 8 ]] && ! grep -qE '^(WARN|FAIL)' <<< "$_O"; then
  pass "the template gives only pass rows ($(grep -c '^PASS' <<< "$_O"))"
else
  fail "template rows: $_O"
fi
_O="$(_rows "$BAD")"
if has "$_O" "FAIL tailnet policy TP08" && has "$_O" "FAIL tailnet policy TP07" \
   && has "$_O" "python3 scripts/tailnet/policy-check.py $BAD"; then
  pass "a policy with Funnel and Tailscale SSH on the Sparks gives FAIL rows with the command to rerun"
else
  fail "bad rows: $_O"
fi
_O="$(_rows "$T/garbage.hujson")"
has "$_O" "does not parse" && pass "an unparsable policy is one FAIL row" || fail "garbage: $_O"
_O="$(_rows "$T/missing.hujson")"
has "$_O" "WARN TAILNET_POLICY_FILE=$T/missing.hujson does not exist" \
  && pass "a missing file is a warning, not a crash" || fail "missing: $_O"

_pf() { ( REPO_DIR="$REPO_DIR"; HOME="$T/home"; unset OPENBEAST_TAILNET_POLICY_FILE
          [[ -n "${1:-}" ]] && export OPENBEAST_TAILNET_POLICY_FILE="$1"
          _ob_conf_value() { [[ "$1" == TAILNET_POLICY_FILE ]] && printf '%s' "${CONFV:-}"; }
          source "$REPO_DIR/scripts/lib/tailnet_policy.sh"; ob_tailnet_policy_file ); }
[[ "$(_pf /x/env.hujson)" == "/x/env.hujson" ]] && pass "the env var names the file" || fail "env: $(_pf /x/env.hujson)"
# shellcheck disable=SC2088  # a literal ~ as a conf file holds it
[[ "$(CONFV='~/p.hujson  # mine' _pf)" == "$T/home/p.hujson" ]] \
  && pass "the conf value: ~ expanded, inline comment dropped" || fail "conf: $(CONFV='~/p.hujson  # mine' _pf)"
[[ -z "$(_pf)" ]] && pass "nothing set → no file" || fail "unset: $(_pf)"
# U073-4: a relative conf value means the checkout (as WEIGHTS_DIR does);
# the env override, typed in a shell, stays relative to that shell's cwd.
[[ "$(CONFV='policy/tailnet.hujson' _pf)" == "$REPO_DIR/policy/tailnet.hujson" ]] \
  && pass "a relative conf value resolves against REPO_DIR" || fail "relative conf: $(CONFV='policy/tailnet.hujson' _pf)"
[[ "$(_pf rel/env.hujson)" == "rel/env.hujson" ]] \
  && pass "…a relative env override is left as typed (cwd-relative)" || fail "relative env: $(_pf rel/env.hujson)"

# U073-3: a checker that crashes (a traceback, rc 1 like "has failures") gave
# no tab-shaped row, and doctor printed an empty section that read as fine.
mkdir -p "$T/crashrepo/scripts/tailnet"
printf 'import sys\nraise RuntimeError("boom")\n' > "$T/crashrepo/scripts/tailnet/policy-check.py"
_LIB="$REPO_DIR/scripts/lib/tailnet_policy.sh"
_O="$( REPO_DIR="$T/crashrepo"
       pass() { echo "PASS $1"; }; warn() { echo "WARN $1 → $2"; }; fail() { echo "FAIL $1 → $2"; }
       source "$_LIB"; ob_tailnet_policy_rows "$GOOD" )"
if has "$_O" "WARN tailnet policy check produced no result (rc=1): RuntimeError: boom" \
   && has "$_O" "python3 scripts/tailnet/policy-check.py $GOOD"; then
  pass "a crashing checker is a warning naming its rc and last line, not an empty section"
else
  fail "crashing checker: $_O"
fi

mkdir -p "$T/bin"
_ts_stub() { # _ts_stub <RunSSH json value>
  printf '#!/bin/bash\necho "$*" >> "%s/tailscale.calls"\n[[ "$1 $2" == "debug prefs" ]] && echo '"'"'{"RunSSH": %s}'"'"'\n' \
    "$T" "$1" > "$T/bin/tailscale"; chmod +x "$T/bin/tailscale"; }
_ssh_row() { ( PATH="$T/bin:$PATH"; REPO_DIR="$REPO_DIR"
               pass() { echo "PASS $1"; }; warn() { echo "WARN $1 → $2"; }
               source "$REPO_DIR/scripts/lib/tailnet_policy.sh"; ob_tailnet_runssh_row ); }
_ts_stub true
has "$(_ssh_row)" "WARN Tailscale SSH is ON" && pass "RunSSH true → a warning with the fix" || fail "runssh on: $(_ssh_row)"
_ts_stub false
has "$(_ssh_row)" "PASS Tailscale SSH is off" && pass "RunSSH false → pass" || fail "runssh off: $(_ssh_row)"
if [[ "$(sort -u "$T/tailscale.calls")" == "debug prefs" ]]; then
  pass "the only tailscale call is 'debug prefs' (read only)"
else
  fail "tailscale was called with: $(sort -u "$T/tailscale.calls" | tr '\n' '|')"
fi
rm -f "$T/bin/tailscale"
[[ -z "$( PATH="/usr/bin:/bin"; REPO_DIR="$REPO_DIR"; pass() { echo P; }; warn() { echo W; }
          source "$REPO_DIR/scripts/lib/tailnet_policy.sh"; ob_tailnet_runssh_row )" ]] \
  && pass "no tailscale binary → no row" || fail "no-tailscale printed a row"
# Outside comments, the only tailscale verbs are `debug prefs` (run) and the
# `sudo tailscale set` the warning TELLS the operator to run (text, not run).
_verbs="$(grep -vE '^\s*#' "$REPO_DIR/scripts/lib/tailnet_policy.sh" | grep -v 'sudo tailscale set --ssh=false' \
          | grep -oE 'tailscale +[a-z]+' | sort -u | tr '\n' ' ')"
if [[ "$_verbs" == "tailscale debug " ]]; then
  pass "tailnet_policy.sh runs no tailscale command but 'debug prefs'"
else
  fail "tailnet_policy.sh tailscale verbs: $_verbs"
fi

# ── 2. doctor.sh, in a sandbox ─────────────────────────────────────────────
echo ""
echo "2. doctor.sh:"
SB="$T/rig"
mkdir -p "$SB/scripts/lib" "$SB/scripts/tailnet" "$SB/.run" "$SB/bin" "$SB/home" "$SB/agents"
cp "$REPO_DIR/scripts/doctor.sh" "$SB/scripts/"
cp "$REPO_DIR"/scripts/lib/*.sh "$REPO_DIR"/scripts/lib/*.py "$SB/scripts/lib/" 2>/dev/null
cp "$REPO_DIR"/scripts/tailnet/*.py "$REPO_DIR"/scripts/tailnet/*.hujson "$SB/scripts/tailnet/"
cp "$REPO_DIR/agents/den.py" "$REPO_DIR/agents/den_status.py" "$SB/agents/"
cp -r "$REPO_DIR/skills" "$SB/skills" 2>/dev/null || true
for c in docker nvidia-smi sudo systemd-run smartctl systemctl curl; do
  printf '#!/bin/bash\nexit 7\n' > "$SB/bin/$c"; chmod +x "$SB/bin/$c"
done
printf '#!/bin/bash\necho "$*" >> "%s/sb-tailscale.calls"\n[[ "$1 $2" == "debug prefs" ]] && echo '"'"'{"RunSSH": true}'"'"'\nexit 0\n' \
  "$T" > "$SB/bin/tailscale"; chmod +x "$SB/bin/tailscale"
printf '#!/bin/bash\n[[ "$1" == -V ]] && { echo "tmux 3.8"; exit 0; }\nexit 1\n' > "$SB/bin/tmux"; chmod +x "$SB/bin/tmux"
if ! PATH=/usr/bin:/bin command -v timeout >/dev/null 2>&1; then
  printf '%s\n' '#!/usr/bin/perl' 'my $s = shift @ARGV; $s =~ s/s$//; my $p = fork();' \
    'if ($p == 0) { exec @ARGV or exit 127 }' \
    '$SIG{ALRM} = sub { kill "TERM", $p; sleep 1; kill "KILL", $p; exit 124 }; alarm $s;' \
    'waitpid($p, 0); exit($? >> 8);' > "$SB/bin/timeout"
  chmod +x "$SB/bin/timeout"
fi
conf() { printf '%s\n' "SEARXNG_SECRET=x" "$@" > "$SB/openbeast.conf"; chmod 600 "$SB/openbeast.conf"; }
run_sb() { env -i HOME="$SB/home" PATH="$SB/bin:/usr/bin:/bin" OPENBEAST_DEN_TMUX="$SB/bin/tmux" \
             "$@" timeout 180 bash "$SB/scripts/doctor.sh" 2>&1; }

conf
_O="$(run_sb)"
if has "$_O" "Tailnet policy" || has "$_O" "tailnet policy"; then
  fail "no file, den off: doctor printed a policy section"
else
  pass "no file and the den off: no Tailnet policy section"
fi
[[ ! -s "$T/sb-tailscale.calls" ]] || ! grep -q "debug prefs" "$T/sb-tailscale.calls" \
  && pass "den off: doctor never asked tailscale for prefs" || fail "prefs read with the den off"

conf "TAILNET_POLICY_FILE=$GOOD"
_O="$(run_sb)"
if has "$_O" "Tailnet policy" && has "$_O" "✓ tailnet policy TP05" && ! has "$_O" "✗ tailnet policy"; then
  pass "TAILNET_POLICY_FILE=template: a Tailnet policy section of pass rows"
else
  fail "good file: $(grep -i 'tailnet policy' <<< "$_O" | tr '\n' '|')"
fi
_rc_good=0; grep -q "✗ tailnet policy" <<< "$_O" && _rc_good=1

conf "TAILNET_POLICY_FILE=$BAD"
_O="$(run_sb)"; _rc=$?
if has "$_O" "✗ tailnet policy TP08" && [[ $_rc -eq 1 ]]; then
  pass "a policy with Funnel on is a doctor FAIL (exit 1)"
else
  fail "bad file: rc=$_rc $(grep -i 'tailnet policy' <<< "$_O" | tr '\n' '|')"
fi
_O="$(run_sb OPENBEAST_TAILNET_POLICY_FILE="$GOOD")"
has "$_O" "✓ tailnet policy TP08" && ! has "$_O" "✗ tailnet policy" \
  && pass "OPENBEAST_TAILNET_POLICY_FILE overrides the conf" || fail "env override: $(grep -i 'tailnet policy' <<< "$_O" | tr '\n' '|')"

conf BEAST_DEN=true BEAST_CHAT=true CHAT_LOGIN_FROM=unix
_O="$(run_sb)"
if has "$_O" "no TAILNET_POLICY_FILE set" && has "$_O" "Tailscale SSH is ON on this node"; then
  pass "den on, no file: an info row and the RunSSH warning"
else
  fail "den on: $(sed -n '/Tailnet policy/,/^$/p' <<< "$_O" | tr '\n' '|')"
fi
if grep -vE '^debug prefs$|^serve status|^funnel status|^status' "$T/sb-tailscale.calls" | grep -q .; then
  fail "doctor called tailscale with: $(sort -u "$T/sb-tailscale.calls" | tr '\n' '|')"
else
  pass "doctor's tailscale calls are all read only ($(sort -u "$T/sb-tailscale.calls" | tr '\n' ',' ))"
fi

echo ""
echo "================================"
echo "Results: $PASS passed, $FAIL failed"
echo "================================"
[[ $FAIL -eq 0 ]]
