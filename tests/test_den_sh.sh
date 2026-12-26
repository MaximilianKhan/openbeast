#!/bin/bash
# beast-den CLI (scripts/den.sh) and terminal wrapper (scripts/den/den-exec).
#
# Usage: ./tests/test_den_sh.sh
#
# Everything runs against a THROWAWAY run dir under /tmp (short, so the tmux
# socket path fits): the real .run/, the session ledger and the user's own
# tmux server are never touched. The CLI is exercised for real. The parts
# that need tmux >= 3.2 are skipped LOUDLY when it is missing; the off-switch,
# the wrapper's environment scrub and the static checks run everywhere.

set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "$REPO_DIR/tests/lib/skip.sh"   # ob_skip / ob_skip_env / ob_skip_suite (CI=true, --strict)
DEN="$REPO_DIR/scripts/den.sh"
EXEC="$REPO_DIR/scripts/den/den-exec"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }

echo "=== den.sh (beast-den) tests ==="
echo ""

WORK="$(mktemp -d /tmp/obden-sh.XXXXXX)"
TMUX_BIN=""
cleanup() {
  if [[ -n "$TMUX_BIN" && -S "$WORK/run/den/tmux.sock" ]]; then
    "$TMUX_BIN" -S "$WORK/run/den/tmux.sock" kill-server >/dev/null 2>&1 || true
  fi
  rm -rf "$WORK"
}
trap cleanup EXIT

# Isolation for every den.sh call below.
mkdir -p "$WORK/run" "$WORK/work/proj"
export OPENBEAST_RUN_DIR="$WORK/run"
export OPENBEAST_DEN_DIR="$WORK/run/den"
export OPENBEAST_CONF="$WORK/absent.conf"
export DEN_WORK_ROOTS="$WORK/work"
unset BEAST_DEN DEN_MAX_TERMINALS OPENBEAST_DEN_TERMINAL TMUX TMUX_PANE 2>/dev/null || true
# The OPENBEAST_* overrides win over the conf (agents/den.py conf_value, as
# lib/conf.sh): none may leak in from the caller's shell.
unset OPENBEAST_BEAST_DEN OPENBEAST_DEN_MAX_TERMINALS OPENBEAST_DEN_WORK_ROOTS \
  OPENBEAST_DEN_HOST_ROLE OPENBEAST_DEN_SPAWN_FLOOR_GIB 2>/dev/null || true

# --- 1. Static checks ---
echo "Scripts:"
for f in "$DEN" "$EXEC"; do
  name="${f#"$REPO_DIR"/}"
  if [[ -x "$f" ]]; then pass "$name is executable"; else fail "$name missing or not executable"; fi
  if bash -n "$f" 2>/dev/null; then pass "$name passes bash -n"; else fail "$name has a syntax error"; fi
  # Code only (comments may name the constructs they avoid). Captured, then
  # grepped, so a SIGPIPE under pipefail cannot turn a match into a pass.
  code="$(grep -v '^[[:space:]]*#' "$f")"
  if ! grep -qE '(^|[^[:alnum:]_])(mapfile|readarray)([^[:alnum:]_]|$)|declare[[:space:]]+-A|\$\{[A-Za-z_]+(,,|\^\^)' <<< "$code"; then
    pass "$name has no bash-4-only constructs"
  else
    fail "$name uses a bash-4-only construct"
  fi
done
code="$(grep -v '^[[:space:]]*#' "$DEN")"
if ! grep -q 'lib/conf.sh' <<< "$code"; then
  pass "den.sh does not source lib/conf.sh"
else
  fail "den.sh sources lib/conf.sh (a read must not mutate openbeast.conf)"
fi
if [[ -f "$REPO_DIR/scripts/den/tmux.conf" ]]; then
  pass "scripts/den/tmux.conf exists"
else
  fail "scripts/den/tmux.conf missing"
fi

# --- 2. Off by default ---
echo ""
echo "Off switch:"
out="$("$DEN" ls 2>&1)"; rc=$?
if [[ $rc -eq 3 && "$out" == *"BEAST_DEN"* ]]; then
  pass "den.sh refuses with exit 3 while BEAST_DEN is unset"
else
  fail "den.sh while off: rc=$rc out=$out"
fi
if [[ ! -e "$WORK/run/den" ]]; then
  pass "nothing is created while off"
else
  fail "den dir created while off"
fi
printf 'BEAST_DEN=false\n' > "$WORK/off.conf"
out="$(OPENBEAST_CONF="$WORK/off.conf" "$DEN" new shell --dry-run 2>&1)"; rc=$?
if [[ $rc -eq 3 ]]; then pass "BEAST_DEN=false in the conf keeps it off"; else fail "conf false: rc=$rc"; fi
out="$("$DEN" --help 2>&1)"; rc=$?
if [[ $rc -eq 0 && "$out" == *"attach"* ]]; then pass "--help works while off"; else fail "--help: rc=$rc"; fi
# The env override, as lib/conf.sh documents it (Env override:
# $OPENBEAST_BEAST_DEN). The inside-a-terminal refusal proves the switch was
# read as on without touching tmux.
out="$(OPENBEAST_BEAST_DEN=true OPENBEAST_DEN_TERMINAL=d-1700000000-0011aabb "$DEN" ls 2>&1)"; rc=$?
if [[ $rc -eq 2 && "$out" == *"inside a den terminal"* ]]; then
  pass "OPENBEAST_BEAST_DEN=true with no conf turns the CLI on"
else
  fail "OPENBEAST_BEAST_DEN=true: rc=$rc out=$out"
fi
printf 'BEAST_DEN=true\n' > "$WORK/on.conf"
out="$(OPENBEAST_CONF="$WORK/on.conf" OPENBEAST_BEAST_DEN=false "$DEN" ls 2>&1)"; rc=$?
if [[ $rc -eq 3 ]]; then pass "OPENBEAST_BEAST_DEN=false wins over BEAST_DEN=true in the conf"; else fail "override false: rc=$rc"; fi

export BEAST_DEN=true
out="$(OPENBEAST_DEN_TERMINAL=d-1700000000-0011aabb "$DEN" ls 2>&1)"; rc=$?
if [[ $rc -eq 2 && "$out" == *"inside a den terminal"* ]]; then
  pass "den.sh refuses inside a den terminal"
else
  fail "inside a den terminal: rc=$rc out=$out"
fi

# --- 3. den-exec ---
echo ""
echo "den-exec:"
"$EXEC" not-an-id -- /usr/bin/true 2>/dev/null; rc=$?
if [[ $rc -eq 64 ]]; then pass "a malformed terminal id is refused"; else fail "bad id: rc=$rc"; fi
"$EXEC" d-1700000000-0011aabb -- 2>/dev/null; rc=$?
if [[ $rc -eq 64 ]]; then pass "a missing command is refused"; else fail "no command: rc=$rc"; fi
envout="$(env TMUX=/tmp/x,1,0 TMUX_PANE=%1 OPENBEAST_CHAT_KEY=s FOO_TOKEN=s BAR_PASSWORD=s \
  KEEP_ME=1 PATH="$REPO_DIR/scripts/den:/usr/bin:/bin" \
  "$EXEC" d-1700000000-0011aabb -- /usr/bin/env)"
if ! grep -qE '^(TMUX|TMUX_PANE|OPENBEAST_CHAT_KEY|FOO_TOKEN|BAR_PASSWORD)=' <<< "$envout"; then
  pass "TMUX, TMUX_PANE, OPENBEAST_* and secret-named variables are unset"
else
  fail "env leak: $(grep -E '^(TMUX|OPENBEAST|FOO|BAR)' <<< "$envout" | tr '\n' ' ')"
fi
if grep -qx 'OPENBEAST_DEN_TERMINAL=d-1700000000-0011aabb' <<< "$envout" && grep -qx 'KEEP_ME=1' <<< "$envout"; then
  pass "the marker is set and ordinary variables are kept"
else
  fail "marker or ordinary variable missing"
fi
if grep -qx 'PATH=/usr/bin:/bin' <<< "$envout"; then
  pass "scripts/den is removed from PATH"
else
  fail "PATH: $(grep '^PATH=' <<< "$envout")"
fi
lit="$("$EXEC" d-1700000000-0011aabb -- /usr/bin/printf '%s|' '$(echo pwned)' 'a;b' '*')"
if [[ "$lit" == '$(echo pwned)|a;b|*|' ]]; then
  pass "argv is exec'd literally, never through a shell"
else
  fail "argv not literal: $lit"
fi

# --- 4. The CLI against real tmux ---
echo ""
echo "CLI with tmux:"
for c in "${OPENBEAST_DEN_TMUX:-}" "$(command -v tmux 2>/dev/null || true)" /opt/homebrew/bin/tmux /usr/local/bin/tmux; do
  if [[ -n "$c" && -x "$c" ]]; then
    v="$("$c" -V 2>/dev/null | sed -n 's/[^0-9]*\([0-9][0-9]*\)\.\([0-9][0-9]*\).*/\1 \2/p')"
    set -- $v
    if [[ $# -eq 2 ]] && { [[ $1 -gt 3 ]] || { [[ $1 -eq 3 ]] && [[ $2 -ge 2 ]]; }; }; then
      TMUX_BIN="$c"
      break
    fi
  fi
done
if [[ -z "$TMUX_BIN" ]]; then
  echo "  SKIPPED LOUDLY: tmux >= 3.2 not found; the live CLI checks did not run"
  # A failure under CI=true / --strict (tests/lib/skip.sh).
  if ob_strict_skips; then fail "skipped under CI=true or OB_STRICT_SKIPS=1: no tmux >= 3.2"; fi
else
  export OPENBEAST_DEN_TMUX="$TMUX_BIN"
  out="$("$DEN" watch --for 0.5 2>&1)"; rc=$?
  if [[ $rc -eq 0 && ! -S "$WORK/run/den/tmux.sock" ]]; then
    pass "watch never starts a tmux server"
  else
    fail "watch: rc=$rc socket=$(ls "$WORK/run/den" 2>&1)"
  fi
  plan="$("$DEN" new shell --cwd "$WORK/work/proj" --dry-run 2>&1)"; rc=$?
  sha="$(sed -n 's/^sha256 *//p' <<< "$plan")"
  if [[ $rc -eq 0 && ${#sha} -eq 64 && ! -S "$WORK/run/den/tmux.sock" ]]; then
    pass "new --dry-run prints a plan with a sha256 and starts nothing"
  else
    fail "dry run: rc=$rc plan=$plan"
  fi
  out="$("$DEN" new shell --cwd "$WORK/work/proj" --confirm "$(printf '0%.0s' $(seq 64))" 2>&1)"; rc=$?
  if [[ $rc -eq 1 && "$out" == *"plan changed"* ]]; then
    pass "a stale --confirm is refused"
  else
    fail "stale confirm: rc=$rc out=$out"
  fi
  out="$("$DEN" new shell --cwd /etc 2>&1)"; rc=$?
  if [[ $rc -eq 1 && "$out" == *"DEN_WORK_ROOTS"* ]]; then
    pass "a cwd outside DEN_WORK_ROOTS is refused"
  else
    fail "cwd outside roots: rc=$rc out=$out"
  fi
  tid="$("$DEN" new shell --cwd "$WORK/work/proj" --confirm "$sha" 2>&1)"; rc=$?
  if [[ $rc -eq 0 && "$tid" =~ ^d-[0-9]+-[0-9a-f]{8}$ ]]; then
    pass "new shell starts a terminal ($tid)"
  else
    fail "new shell: rc=$rc out=$tid"
    tid=""
  fi
  perms="$(ls -ld "$WORK/run/den" | cut -c1-10)"
  if [[ "$perms" == "drwx------" && -S "$WORK/run/den/tmux.sock" ]]; then
    pass "the tmux socket lives in a 0700 dir under the run dir"
  else
    fail "den dir perms: $perms"
  fi
  if [[ -n "$tid" ]]; then
    ls_out="$("$DEN" ls 2>&1)"
    if [[ "$ls_out" == *"$tid"*"live"*"shell"* ]]; then pass "ls shows it live"; else fail "ls: $ls_out"; fi
    if "$DEN" ls --json | python3 -c 'import json,sys; t=json.load(sys.stdin); sys.exit(0 if t and t[0]["state"]=="live" and t[0]["read_only"] is False else 1)'; then
      pass "ls --json is valid JSON"
    else
      fail "ls --json"
    fi
    out="$("$DEN" watch --for 1 2>&1)"; rc=$?
    if [[ $rc -eq 0 && "$out" == *"$tid"* ]]; then pass "watch --for reports the terminal and exits"; else fail "watch: rc=$rc out=$out"; fi
    out="$("$DEN" attach -r d-1-2 2>&1)"; rc=$?
    if [[ $rc -eq 1 ]]; then pass "attach refuses a malformed id"; else fail "attach bad id: rc=$rc"; fi
    # Terminals outlive den.sh itself: every call above was its own process.
    if "$TMUX_BIN" -S "$WORK/run/den/tmux.sock" has-session -t "=$tid" 2>/dev/null; then
      pass "the terminal outlives the den.sh process that started it"
    else
      fail "terminal gone after den.sh exited"
    fi
    out="$("$DEN" kill "$tid" 2>&1)"; rc=$?
    if [[ $rc -eq 0 && "$out" == *"exited"* ]]; then pass "kill ends it"; else fail "kill: rc=$rc out=$out"; fi
    if [[ "$("$DEN" ls 2>&1)" == "no den terminals" ]] && [[ "$("$DEN" ls --all 2>&1)" == *"$tid"*"exited"* ]]; then
      pass "ls hides ended terminals; ls --all keeps them"
    else
      fail "ls after kill"
    fi
    out="$("$DEN" kill "$tid" 2>&1)"; rc=$?
    if [[ $rc -eq 0 ]]; then pass "kill is idempotent"; else fail "second kill: rc=$rc out=$out"; fi
  fi
  # A reboot is a new server: every live entry becomes lost, nothing respawns.
  tid2="$("$DEN" new shell --cwd "$WORK/work/proj" 2>/dev/null)"
  "$TMUX_BIN" -S "$WORK/run/den/tmux.sock" kill-server >/dev/null 2>&1
  ls_all="$("$DEN" ls --all 2>&1)"
  if [[ -n "$tid2" && "$ls_all" == *"$tid2"*"lost"* ]] && ! "$TMUX_BIN" -S "$WORK/run/den/tmux.sock" has-session 2>/dev/null; then
    pass "after the server is gone the terminal is lost and nothing is respawned"
  else
    fail "lost after server death: $ls_all"
  fi
fi

echo ""
echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
