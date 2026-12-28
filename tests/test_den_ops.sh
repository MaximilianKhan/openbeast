#!/bin/bash
# beast-den STACK WIRING (docs/BEAST_DEN.md): scripts/lib/den_report.sh,
# doctor.sh, healthcheck.sh, stop.sh and start.sh's reserve arithmetic.
# The Python halves are tests/test_beast_slot.py (services.den) and
# tests/test_den_*.py; the client CLI is tests/test_client_chat.py.
#
# The load-bearing properties:
#   1. with BEAST_DEN unset, doctor / healthcheck / stop print not a word
#      about the den, and start.sh's reserve is unchanged;
#   2. every den row is REPORT ONLY: healthcheck --restart never restarts
#      anything for the den and the den never changes its exit code;
#   3. stop.sh says what happens to den terminals, and says it truthfully
#      (left alone, unless the tmux server sits inside the stack unit).
#
# Same rules as tests/test_hydra_instinct_wiring.sh: no GPU, docker, network
# or stack. curl is a stub that answers by URL; pkill/pgrep reach only
# patterns inside the sandbox.
#
# Usage: bash tests/test_den_ops.sh
set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
has()  { grep -qF -- "$2" <<< "$1"; }

T="$(mktemp -d "${TMPDIR:-/tmp}/ob-den-ops-XXXXXX")"
cleanup() { rm -rf "$T"; }
trap cleanup EXIT

echo "=== beast-den stack wiring ==="

# ── 1. lib/den_report.sh ────────────────────────────────────────────────────
echo ""
echo "1. lib/den_report.sh (facts, read only):"
_facts() { # _facts <repo-dir>
  ( REPO_DIR="$1"; unset OPENBEAST_RUN_DIR OPENBEAST_DEN_DIR
    source "$REPO_DIR/scripts/lib/den_report.sh"; ob_den_facts )
}
L="$T/lib"; mkdir -p "$L/scripts/lib" "$L/.run"
cp "$REPO_DIR/scripts/lib/den_report.sh" "$L/scripts/lib/"
_f="$(_facts "$L")"
if has "$_f" "dir_state=absent" && has "$_f" "registry=absent" && has "$_f" "live=0" \
   && has "$_f" "in_stack=0" && has "$_f" "socket_present=0"; then
  pass "no den directory: absent, zero counts, nothing created"
else
  fail "absent den: $_f"
fi
[[ ! -e "$L/.run/den" ]] && pass "reading created nothing" || fail "ob_den_facts created .run/den"
mkdir -m 700 "$L/.run/den"
printf '%s' '{"version":1,"terms":[{"tid":"d-1765800000-0badc0de","state":"live"},{"tid":"d-1765800000-0badc0df","state":"live"},{"tid":"d-1765800000-0badc0e0","state":"exited"},{"tid":"d-1765700000-0badc0e1","state":"lost"}]}' \
  > "$L/.run/den/terms.json"
chmod 600 "$L/.run/den/terms.json"
_f="$(_facts "$L")"
if has "$_f" "dir_state=ok" && has "$_f" "registry=ok" && has "$_f" "live=2" \
   && has "$_f" "exited=1" && has "$_f" "lost=1"; then
  pass "0700 dir and 0600 registry: ok, counts 2 live / 1 exited / 1 lost"
else
  fail "counts: $_f"
fi
chmod 755 "$L/.run/den"; chmod 644 "$L/.run/den/terms.json"
_f="$(_facts "$L")"
if has "$_f" "dir_state=mode 755" && has "$_f" "registry=mode 644"; then
  pass "loose modes are named (dir 755, registry 644)"
else
  fail "loose modes: $_f"
fi
chmod 700 "$L/.run/den"; printf 'not json' > "$L/.run/den/terms.json"
has "$(_facts "$L")" "registry=corrupt" && pass "an unreadable registry is 'corrupt'" || fail "corrupt registry"
rm -rf "$L/.run/den"; mkdir -p "$T/elsewhere"; ln -s "$T/elsewhere" "$L/.run/den"
has "$(_facts "$L")" "dir_state=a symlink" && pass "a symlinked den dir is refused by name" || fail "symlink: $(_facts "$L")"
rm -f "$L/.run/den"; mkdir -m 700 "$L/.run/den"
printf '%s\n' "/tmp/somewhere/tmux.sock" > "$L/.run/den/socket-path"
has "$(_facts "$L")" "socket=/tmp/somewhere/tmux.sock" && pass "the recorded socket fallback path is used" \
  || fail "socket-path: $(_facts "$L")"
: > "$L/.run/eval-arm.lock"
has "$(_facts "$L")" "eval_lock=1" && pass "an eval-arm.lock is reported" || fail "eval lock"
if grep -qE '(^|[^_])(kill|rm|mkdir|chmod|tmux) ' <(sed -n '/^ob_den_facts()/,/^PY$/p' "$REPO_DIR/scripts/lib/den_report.sh" | grep -v '^ *#'); then
  fail "den_report.sh runs a mutating command"
else
  pass "den_report.sh runs no mutating command (no kill/rm/mkdir/chmod/tmux)"
fi

# ── sandbox rig ─────────────────────────────────────────────────────────────
SB="$T/rig"
mkdir -p "$SB/scripts/lib" "$SB/.run" "$SB/bin" "$SB/home" "$SB/agents"
cp "$REPO_DIR/stop.sh" "$SB/"
cp "$REPO_DIR/scripts/healthcheck.sh" "$REPO_DIR/scripts/doctor.sh" "$SB/scripts/"
cp "$REPO_DIR"/scripts/lib/*.sh "$REPO_DIR"/scripts/lib/*.py "$SB/scripts/lib/" 2>/dev/null
cp "$REPO_DIR/scripts/skill-import.sh" "$SB/scripts/" 2>/dev/null || true
cp -r "$REPO_DIR/skills" "$SB/skills" 2>/dev/null || true
cp "$REPO_DIR/agents/den.py" "$REPO_DIR/agents/den_status.py" "$REPO_DIR/agents/den_push.py" \
   "$REPO_DIR/agents/den_opencode.py" "$REPO_DIR/agents/eval_lock.py" \
   "$REPO_DIR/agents/den_isolated.py" "$REPO_DIR/agents/obconf.py" \
   "$REPO_DIR/agents/noredirect.py" "$SB/agents/"
if ! PATH=/usr/bin:/bin command -v timeout >/dev/null 2>&1; then
  printf '%s\n' '#!/usr/bin/perl' 'my $s = shift @ARGV; $s =~ s/s$//; my $p = fork();' \
    'if ($p == 0) { exec @ARGV or exit 127 }' \
    '$SIG{ALRM} = sub { kill "TERM", $p; sleep 1; kill "KILL", $p; exit 124 }; alarm $s;' \
    'waitpid($p, 0); exit($? >> 8);' > "$SB/bin/timeout"
  chmod +x "$SB/bin/timeout"
fi
for c in docker nvidia-smi sudo systemd-run smartctl systemctl tailscale; do
  printf '#!/bin/bash\nexit 1\n' > "$SB/bin/$c"; chmod +x "$SB/bin/$c"
done
for c in pkill pgrep; do
  printf '#!/bin/bash\nfor a in "$@"; do [[ "$a" == *%s* ]] && exec /usr/bin/%s "$@"; done\nexit 1\n' \
    "$SB" "$c" > "$SB/bin/$c"
  chmod +x "$SB/bin/$c"
done
# tmux: a stub that only reports a version (doctor's row), never a server.
printf '#!/bin/bash\n[[ "$1" == -V ]] && { echo "tmux 3.8"; exit 0; }\necho "tmux stub: $*" >> "%s/tmux.calls"\nexit 1\n' \
  "$T" > "$SB/bin/tmux"
chmod +x "$SB/bin/tmux"
# curl: answers by URL; chat and den health steered by CHAT_UP / DEN_MOUNTED.
cat > "$SB/bin/curl" <<'STUB'
#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
url, w = "", False
i = 0
while i < len(args):
    a = args[i]
    if a in ("--config", "-K"): i += 2; continue
    if a == "%{http_code}": w = True
    if a.startswith("http"): url = a
    i += 1
def out(o):
    sys.stdout.write(o if isinstance(o, str) else json.dumps(o, separators=(",", ":")))
    sys.exit(0)
if "/api/den/health" in url:
    if os.environ.get("CHAT_UP", "1") != "1": sys.exit(7)
    if os.environ.get("DEN_MOUNTED", "1") != "1": out({"detail": "Not Found"})
    out({"enabled": True, "holder": "tmux", "server": False, "live": 2, "streams": 0,
         "problem": None, "pump": True, "role": "local"})
if "/api/chat/health" in url:
    if os.environ.get("CHAT_UP", "1") != "1": sys.exit(7)
    out({"status": "ok", "reads": "allowlist", "running": 0, "login_from": "unix"})
if w: out("200")
if url.endswith(":8080/health"): out({"status": "ok"})
if url.endswith("/slots"): out([])
if ":3001/health" in url: out({"status": "ok", "auth": "open", "identity": "headers"})
if url.endswith("/api/version"): out({"version": "stub"})
if url.endswith(":8888") or url.endswith(":8888/") or "/search" in url: out("<html></html>")
sys.exit(7)
STUB
chmod +x "$SB/bin/curl"
printf '%s' "local-tok" > "$SB/.run/chat-local.token"
RUN_ENV=()
run_sb() {
  env -i HOME="$SB/home" PATH="$SB/bin:/usr/bin:/bin" OPENBEAST_DEN_TMUX="$SB/bin/tmux" \
    ${RUN_ENV[@]+"${RUN_ENV[@]}"} timeout 120 nice -n 10 bash "$@" 2>&1
}
conf() { printf '%s\n' "SEARXNG_SECRET=x" "$@" > "$SB/openbeast.conf"; chmod 600 "$SB/openbeast.conf"; }
_reset_den() {
  rm -rf "$SB/.run/den"; mkdir -m 700 "$SB/.run/den"
  printf '%s' '{"version":1,"terms":[{"tid":"d-1765800000-0badc0de","state":"live"},{"tid":"d-1765800000-0badc0df","state":"live"}]}' \
    > "$SB/.run/den/terms.json"
  chmod 600 "$SB/.run/den/terms.json"
}

# ── 2. healthcheck.sh ───────────────────────────────────────────────────────
echo ""
echo "2. healthcheck.sh (report only):"
_reset_den
conf BEAST_CHAT=true
_O="$(run_sb "$SB/scripts/healthcheck.sh")"; _rc_off=$?
if grep -qi 'den' <<< "$_O"; then
  fail "den off: healthcheck mentions the den: $(grep -i den <<< "$_O" | tr '\n' ' ')"
else
  pass "den off: not a word about the den"
fi
conf BEAST_CHAT=true BEAST_DEN=true
_O="$(run_sb "$SB/scripts/healthcheck.sh")"; _rc_on=$?
if has "$_O" "INFO beast-den: 2 live terminal(s) registered, no tmux server — report only, never restarted"; then
  pass "den on: one INFO line with the registry count"
else
  fail "den on: $(grep -i den <<< "$_O" | tr '\n' ' ')"
fi
[[ $_rc_on -eq $_rc_off ]] && pass "the den line never changes the exit code ($_rc_on)" \
  || fail "exit code off=$_rc_off on=$_rc_on"
_O="$(run_sb "$SB/scripts/healthcheck.sh" --restart)"
if grep -i 'den' <<< "$_O" | grep -qiE 'restarting|relaunch|→ restarted'; then
  fail "--restart acts on the den: $(grep -i den <<< "$_O" | tr '\n' ' ')"
else
  pass "--restart: the den is reported, never restarted"
fi
[[ ! -s "$T/tmux.calls" ]] && pass "healthcheck never ran tmux" || fail "tmux ran: $(cat "$T/tmux.calls")"
chmod 755 "$SB/.run/den"
_O="$(run_sb "$SB/scripts/healthcheck.sh")"
has "$_O" "WARNING: beast-den directory: mode 755" && pass "a loose den dir is a WARNING line" \
  || fail "loose dir: $(grep -i den <<< "$_O" | tr '\n' ' ')"
chmod 700 "$SB/.run/den"

# ── 3. doctor.sh ────────────────────────────────────────────────────────────
echo ""
echo "3. doctor.sh:"
_reset_den
conf BEAST_CHAT=true CHAT_LOGIN_FROM=unix "CHAT_SOCKET=$T/chat.sock"
_O="$(run_sb "$SB/scripts/doctor.sh")"
if grep -q 'beast-den' <<< "$_O"; then
  fail "den off: doctor has a den row: $(grep beast-den <<< "$_O" | head -2 | tr '\n' ' ')"
else
  pass "den off: no beast-den section"
fi
conf BEAST_CHAT=true BEAST_DEN=true CHAT_LOGIN_FROM=unix "CHAT_SOCKET=$T/chat.sock"
_O="$(run_sb "$SB/scripts/doctor.sh")"
for want in \
  "✓ tmux 3.8 at " \
  "✓ den directory is 0700 and owned by this account" \
  "- den registry: 2 live, 0 exited, 0 lost" \
  "✓ beast-den routes mounted in beast-chat — 2 live terminal(s), tmux server not started yet"; do
  has "$_O" "$want" && pass "row: $want" || fail "missing row: $want :: $(sed -n '/beast-den/,/^$/p' <<< "$_O" | tr '\n' '|')"
done
if grep -q 'trusts the login header from any loopback peer — the den' <<< "$_O"; then
  fail "unix login mode still warned"
else
  pass "CHAT_LOGIN_FROM=unix: no login-header warning"
fi
# M5 + D7 rows (agents/den_opencode.py, agents/den_push.py), report only.
conf BEAST_CHAT=true BEAST_DEN=true CHAT_LOGIN_FROM=unix "CHAT_SOCKET=$T/chat.sock" \
  DEN_OPENCODE=true DEN_OPENCODE_PORT=49397 CHAT_NOTIFY_URL=http://127.0.0.1:9/chat DEN_NOTIFY_TOPIC=den-topic-m5
_O="$(run_sb "$SB/scripts/doctor.sh")"
has "$_O" "OpenCode service (terminal mode) is not running on 127.0.0.1:49397" \
  && pass "M5: doctor reports the den's OpenCode service" || fail "M5 row: $(grep -i opencode <<< "$_O" | tr '\n' '|')"
has "$_O" "den push to iOS: on app open (DEN_PUSH_IOS=open" \
  && pass "D7: doctor states the iOS push choice" || fail "D7 row: $(grep -i ios <<< "$_O" | tr '\n' '|')"
conf BEAST_CHAT=true BEAST_DEN=true CHAT_LOGIN_FROM=unix "CHAT_SOCKET=$T/chat.sock"
_O="$(run_sb "$SB/scripts/doctor.sh")"
grep -qi 'opencode' <<< "$_O" && fail "DEN_OPENCODE unset: doctor named OpenCode" \
  || pass "DEN_OPENCODE unset: no OpenCode row"
conf BEAST_CHAT=true BEAST_DEN=true
RUN_ENV=(DEN_MOUNTED=0)
_O="$(run_sb "$SB/scripts/doctor.sh")"
has "$_O" "the running beast-chat has no den routes — it was started before BEAST_DEN=true" \
  && pass "a beast-chat without the den mounted is named" || fail "unmounted: $(grep -A1 'den routes' <<< "$_O")"
has "$_O" "beast-chat trusts the login header from any loopback peer — the den's list tier rides it" \
  && pass "loopback login mode is a den warning" || fail "loopback warning missing"
RUN_ENV=()
conf BEAST_DEN=true
_O="$(run_sb "$SB/scripts/doctor.sh")"
has "$_O" "BEAST_DEN=true but BEAST_CHAT is not" && pass "den without beast-chat is a warning" \
  || fail "den without chat: $(grep -i den <<< "$_O" | head -3 | tr '\n' ' ')"
conf BEAST_CHAT=true BEAST_DEN=true CHAT_LOGIN_FROM=unix "CHAT_SOCKET=$T/chat.sock"
chmod 644 "$SB/.run/den/terms.json"
_O="$(run_sb "$SB/scripts/doctor.sh")"
has "$_O" "den registry terms.json is mode 644, not 600" && pass "a loose registry is a warning" \
  || fail "loose registry: $(grep -i registry <<< "$_O")"
chmod 600 "$SB/.run/den/terms.json"
# Mode S (M6): DEN_MODE=S without the isolated install is a warning.
conf BEAST_CHAT=true BEAST_DEN=true DEN_MODE=S CHAT_LOGIN_FROM=unix "CHAT_SOCKET=$T/chat.sock"
_O="$(run_sb "$SB/scripts/doctor.sh")"
has "$_O" "den mode S (DEN_MODE=S) is incomplete" && pass "mode S without its install is a warning" \
  || fail "mode S: $(grep -i 'mode S' <<< "$_O")"
conf BEAST_CHAT=true BEAST_DEN=true CHAT_LOGIN_FROM=unix "CHAT_SOCKET=$T/chat.sock"
_O="$(run_sb "$SB/scripts/doctor.sh")"
if grep -q 'den mode S' <<< "$_O"; then fail "mode O has a mode S row"; else pass "mode O: no mode S row"; fi
printf '#!/bin/bash\n[[ "$1" == -V ]] && { echo "tmux 3.1"; exit 0; }\necho "tmux stub: $*" >> "%s/tmux.calls"\nexit 1\n' \
  "$T" > "$SB/bin/tmux"
_O="$(run_sb "$SB/scripts/doctor.sh")"
has "$_O" "no tmux 3.2 or newer found — the den cannot start a terminal" && pass "tmux 3.1 is too old" \
  || fail "old tmux: $(grep -i tmux <<< "$_O")"
# Back to the logging 3.8 stub: every later "never ran tmux" check is live.
printf '#!/bin/bash\n[[ "$1" == -V ]] && { echo "tmux 3.8"; exit 0; }\necho "tmux stub: $*" >> "%s/tmux.calls"\nexit 1\n' \
  "$T" > "$SB/bin/tmux"
[[ ! -s "$T/tmux.calls" ]] && pass "doctor ran tmux for its version only" || fail "tmux ran: $(cat "$T/tmux.calls")"

# ── 4. stop.sh ──────────────────────────────────────────────────────────────
echo ""
echo "4. stop.sh:"
_reset_den
conf BEAST_CHAT=true
_O="$(run_sb "$SB/stop.sh")"
if grep -qi 'den' <<< "$_O"; then
  fail "den off: stop.sh mentions the den: $(grep -i den <<< "$_O" | tr '\n' ' ')"
else
  pass "den off: not a word about the den"
fi
conf BEAST_CHAT=true BEAST_DEN=true
_O="$(run_sb "$SB/stop.sh")"
has "$_O" "beast-den: leaving den terminals alone (2 live) — they are not part of the stack." \
  && pass "den on: says it leaves den terminals alone" || fail "den on: $(grep -i den <<< "$_O" | tr '\n' ' ')"
has "$_O" "./scripts/den.sh kill <tid>" && pass "…and how to end one" || fail "no kill hint"
[[ -f "$SB/.run/den/terms.json" && -d "$SB/.run/den" ]] && pass "the den directory and registry are untouched" \
  || fail "stop.sh removed den state"
[[ ! -s "$T/tmux.calls" ]] && pass "stop.sh never ran tmux" || fail "tmux ran: $(cat "$T/tmux.calls")"
grep -q "OpenCode" <<< "$_O" && fail "DEN_OPENCODE unset: stop.sh named OpenCode" \
  || pass "DEN_OPENCODE unset: stop.sh says nothing about OpenCode"
conf BEAST_CHAT=true BEAST_DEN=true DEN_OPENCODE=true
_O="$(run_sb "$SB/stop.sh")"
has "$_O" "beast-den: leaving the den's OpenCode service alone" \
  && pass "M5: stop.sh leaves the den's OpenCode service alone, and says so" \
  || fail "M5 stop: $(grep -i opencode <<< "$_O" | tr '\n' ' ')"
conf BEAST_CHAT=true BEAST_DEN=true
# The other branch: the den's tmux server sat inside the stack unit. The
# facts come from /proc (Linux), so the sandbox copy of den_report.sh is
# given an ob_den_facts that says so.
cp "$SB/scripts/lib/den_report.sh" "$T/den_report.sh.orig"
cat >> "$SB/scripts/lib/den_report.sh" <<EOF_FACTS

ob_den_facts() { printf 'dir=%s\\ndir_state=ok\\nlive=2\\nin_stack=1\\n' "$SB/.run/den"; }
EOF_FACTS
_O="$(run_sb "$SB/stop.sh")"
has "$_O" "its tmux server ran inside the stack unit" && has "$_O" "ended its 2 live terminal(s)" \
  && pass "in the stack unit: says stopping the stack ended them" \
  || fail "in_stack: $(grep -i den <<< "$_O" | tr '\n' ' ')"
has "$_O" "leaving den terminals alone" && fail "in_stack: still claims it left them alone" \
  || pass "…and does not claim it left them alone"
cp "$T/den_report.sh.orig" "$SB/scripts/lib/den_report.sh"

# ── 5. start.sh: the reserve and no tmux at start ───────────────────────────
echo ""
echo "5. start.sh:"
_blk="$(awk '/^_DEN_RESERVE_NOTE=""$/{p=1} p{print} p && /^fi$/{exit}' "$REPO_DIR/start.sh")"
if [[ -z "$_blk" ]]; then
  fail "the DEN_MEM_MAX reserve block was not found in start.sh"
else
  _res() { # _res <BEAST_DEN> <DEN_MEM_MAX> -> "MEM_RESERVE_GB|note"
    BEAST_DEN="$1" DEN_MEM_MAX="$2" MEM_RESERVE_GB=3 bash -c "$_blk"'
      printf "%s|%s" "$MEM_RESERVE_GB" "$_DEN_RESERVE_NOTE"'
  }
  [[ "$(_res false 2)" == "3|" ]] && pass "den off: reserve unchanged (3)" || fail "den off: $(_res false 2)"
  [[ "$(_res true "")" == "3|" ]] && pass "den on, DEN_MEM_MAX unset: unchanged" || fail "unset: $(_res true "")"
  [[ "$(_res true 2)" == "5|, of which DEN_MEM_MAX=2G is the den's" ]] && pass "DEN_MEM_MAX=2 adds 2 GiB" \
    || fail "2: $(_res true 2)"
  [[ "$(_res true 0.5)" == "4|, of which DEN_MEM_MAX=1G is the den's" ]] && pass "DEN_MEM_MAX=0.5 rounds up to 1" \
    || fail "0.5: $(_res true 0.5)"
  [[ "$(_res true 2.0)" == "5|, of which DEN_MEM_MAX=2G is the den's" ]] && pass "DEN_MEM_MAX=2.0 is 2" \
    || fail "2.0: $(_res true 2.0)"
  [[ "$(_res true junk)" == "3|" ]] && pass "a non-number is ignored (conf.sh lint names it)" \
    || fail "junk: $(_res true junk)"
fi
_runs="$(grep -nE '(den\.sh|den\.py|tmux)( |"|$)' "$REPO_DIR/start.sh" | grep -vE '^[0-9]+: *(#|echo )')"
if [[ -n "$_runs" ]]; then
  fail "start.sh runs the den or tmux: $(head -3 <<< "$_runs")"
else
  pass "start.sh never runs den.sh, den.py or tmux (the boot gate)"
fi

echo ""
echo "$PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
