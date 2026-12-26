#!/bin/bash
# Job-session wrapper (scripts/job.sh) — behavior tests.
#
# Usage: ./tests/test_job_sh.sh
#
# Everything runs against a THROWAWAY repo under $TMPDIR: the real
# .run/sessions ledger is never read or written, no service is contacted, and
# no GPU work happens. The CLI is exercised for real rather than grepped,
# because every load-bearing property here is a runtime one:
#
#   * the job outlives the shell that launched it
#   * it lands in its OWN process group, so `stop` reaches a campaign
#     script's grandchildren and nothing else
#   * the terminal state is the truth — exit 0 is not "failed", exit 7 is
#     not "done", and an operator stop is not a crash
#   * a read-only subcommand does not mutate the rig's config
#
# Real jobs on this rig are multi-hour campaigns; the fixtures here are
# sleeps measured in seconds, which is why the whole file runs in ~20s.

set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "$REPO_DIR/tests/lib/skip.sh"   # ob_skip / ob_skip_env / ob_skip_suite (CI=true, --strict)
source "$REPO_DIR/tests/lib/portable.sh"   # _mode, _setsid (no setsid(1) on macOS), _is_pid

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }

echo "=== job.sh (beast-chat job sessions) tests ==="
echo ""

# --- 1. The script itself ---
echo "Script:"
if [[ -x "$REPO_DIR/scripts/job.sh" ]]; then
  pass "scripts/job.sh exists and is executable"
else
  fail "scripts/job.sh missing or not executable"
  echo ""
  echo "Results: $PASS passed, $FAIL failed"
  exit 1
fi
if bash -n "$REPO_DIR/scripts/job.sh" 2>/dev/null; then
  pass "scripts/job.sh passes bash -n"
else
  fail "scripts/job.sh has a syntax error"
fi
# Both checks below read CODE, not prose: job.sh documents the rules it holds
# to ("no mapfile/readarray", "deliberately does NOT source lib/conf.sh"), and
# a grep over the raw file would match those very sentences and fail the
# script for explaining itself. Strip whole-line comments first.
# CAPTURED, then grepped: `! _code | grep -q …` under pipefail passes
# vacuously when grep -q matches early and the writer dies of SIGPIPE (141),
# which `!` turns into a PASS — the forbidden construct present, the check
# green (reproduced: 2 in ~350 runs).
_CODE="$(grep -v '^[[:space:]]*#' "$REPO_DIR/scripts/job.sh")"
# Bash 3.2 (stock macOS) has no mapfile/readarray/associative arrays — job.sh
# sits beside clients.sh in the client-facing CLI and holds the same floor.
if ! grep -qE '(^|[^[:alnum:]_])(mapfile|readarray)([^[:alnum:]_]|$)|declare[[:space:]]+-A' <<< "$_CODE"; then
  pass "no bash-4-only constructs (mapfile/readarray/declare -A)"
else
  fail "job.sh uses a bash-4-only construct (breaks stock macOS bash 3.2)"
fi
# Sourcing lib/conf.sh has a SIDE EFFECT (it generates and appends a SearXNG
# secret to openbeast.conf). `job.sh list` must never do that.
if ! grep -qE '(^|[^[:alnum:]_])(source|\.)[[:space:]]+[^;]*lib/conf\.sh' <<< "$_CODE"; then
  pass "job.sh does not source lib/conf.sh (no secret-generating side effect)"
else
  fail "job.sh sources lib/conf.sh — a read-only subcommand would mutate openbeast.conf"
fi

if [[ ! -f "$REPO_DIR/agents/sessions.py" ]]; then
  echo ""
  ob_skip "agents/sessions.py is not present — the runtime tests below"
  echo "        need the session ledger. Structural checks above still ran."
  echo ""
  echo "Results: $PASS passed, $FAIL failed"
  [[ $FAIL -eq 0 ]]
  exit $?
fi

# --- 2. Isolated sandbox ---
TMPROOT="$(mktemp -d "${TMPDIR:-/tmp}/openbeast-job-test.XXXXXX")"
# The process groups THIS test launched and may still own. Cleanup reaps only
# these, never whatever pgid a ledger record names: a record of a job that
# ended long ago can name a group number the OS has since given to someone
# else, and SIGKILLing it would take an unrelated process group down.
OWNED=()
# _own <pgid>: record a group the test just started (pruning dead ones first).
# Never the test's own group (pgid 1 or ours): cleanup SIGKILLs what is owned.
_SELF_PG="$(ps -o pgid= -p $$ | tr -d ' ')"
_own() { _prune_owned; _is_pid "${1:-}" && [[ "$1" -gt 1 && "$1" != "$_SELF_PG" ]] && OWNED+=("$1"); return 0; }
# _own_job <id>: the group of a job the test itself just launched.
_own_job() { _own "$(_q "$1" 'rec.get("pgid") or 0' 2>/dev/null || true)"; }
# Drop every owned group that has no live member left (its number is free to
# be reused from now on, so it must no longer be ours to signal).
_prune_owned() {
  local keep=() g
  for g in ${OWNED[@]+"${OWNED[@]}"}; do
    ps -eo pgid= | awk -v g="$g" '$1==g {f=1} END {exit !f}' && keep+=("$g")
  done
  OWNED=(${keep[@]+"${keep[@]}"})
}
cleanup() {
  # Never leave a fixture job running, whatever happened above.
  local g
  _prune_owned
  for g in ${OWNED[@]+"${OWNED[@]}"}; do kill -KILL -- "-$g" 2>/dev/null; done
  rm -rf "$TMPROOT"
}
trap cleanup EXIT

SANDBOX="$TMPROOT/repo"
mkdir -p "$SANDBOX/scripts" "$SANDBOX/agents"
cp "$REPO_DIR/scripts/job.sh" "$SANDBOX/scripts/"
cp "$REPO_DIR/agents/sessions.py" "$SANDBOX/agents/"
CLI="$SANDBOX/scripts/job.sh"
LEDGER="$SANDBOX/.run/sessions"

# Query one record with python (the test never hand-parses JSON either).
_q() { # _q <id> <python-expr over `rec`>
  python3 -c '
import json, sys
rec = json.load(open(sys.argv[1]))
print(eval(sys.argv[2]))
' "$LEDGER/$1.json" "$2"
}
# The id of the most recently started job.
_latest() {
  OPENBEAST_SESSIONS_DIR="$LEDGER" python3 -c '
import json, os, sys
d = sys.argv[1]
rows = []
for name in os.listdir(d):
    if name.endswith(".json"):
        try:
            rows.append(json.load(open(os.path.join(d, name))))
        except Exception:
            pass
rows.sort(key=lambda r: r.get("started_at") or "")
print(rows[-1]["id"] if rows else "")
' "$LEDGER"
}
# Poll the ledger until a session leaves "running" (or the budget runs out).
_await_terminal() { # _await_terminal <id> <seconds>
  local i=0
  while [[ $i -lt $2 ]]; do
    [[ "$(_q "$1" 'rec["state"]')" != "running" ]] && return 0
    sleep 1
    i=$((i + 1))
  done
  return 1
}

# --- 3. Empty state ---
echo ""
echo "Empty state:"
if out="$("$CLI" list 2>&1)" && echo "$out" | grep -q "No jobs registered"; then
  pass "list with no ledger prints the friendly 'register one' hint"
else
  fail "list with no ledger unfriendly: $out"
fi
if [[ ! -f "$SANDBOX/openbeast.conf" ]]; then
  pass "a read-only subcommand did NOT generate openbeast.conf"
else
  fail "job.sh list created openbeast.conf (it sourced lib/conf.sh)"
fi
if ! "$CLI" show ghost >/dev/null 2>&1; then
  pass "show of an unknown id exits non-zero"
else
  fail "show of an unknown id exited 0"
fi
if ! "$CLI" run --title "no command" >/dev/null 2>&1; then
  pass "run without a '-- <command>' is refused"
else
  fail "run accepted an empty command"
fi

# --- 4. A job that succeeds ---
echo ""
echo "run (exit 0):"
RUN_OUT="$("$CLI" run --title "demo job" -- bash -c 'echo hi; sleep 2; echo bye' 2>&1)"
OK_ID="$(_latest)"; _own_job "$OK_ID"
if [[ -n "$OK_ID" && -f "$LEDGER/$OK_ID.json" ]]; then
  pass "run registered a ledger record at .run/sessions/<id>.json"
else
  fail "run left no ledger record: $RUN_OUT"
  echo ""
  echo "Results: $PASS passed, $FAIL failed"
  exit 1
fi
if echo "$RUN_OUT" | grep -q "$OK_ID" && echo "$RUN_OUT" | grep -q "Stop:"; then
  pass "run prints the id and how to watch/stop it"
else
  fail "run output missing the id or the follow-up commands"
fi
if [[ "$(_q "$OK_ID" 'rec["kind"]')" == "job" ]]; then
  pass "record kind is 'job'"
else
  fail "record kind is $(_q "$OK_ID" 'rec["kind"]'), want 'job'"
fi
if [[ "$(_q "$OK_ID" 'rec["title"]')" == "demo job" ]]; then
  pass "--title lands in the record"
else
  fail "title is $(_q "$OK_ID" 'repr(rec["title"])')"
fi
# THE property `stop` depends on: both pid AND pgid, and the pgid is the
# job's own group (== the supervisor pid), not the caller's.
if [[ "$(_q "$OK_ID" 'type(rec["pid"]).__name__')" == "int" \
   && "$(_q "$OK_ID" 'type(rec["pgid"]).__name__')" == "int" \
   && "$(_q "$OK_ID" 'rec["pgid"] == rec["pid"]')" == "True" ]]; then
  pass "pid and pgid are recorded as ints, and the job leads its own group"
else
  fail "pid/pgid wrong: pid=$(_q "$OK_ID" 'repr(rec["pid"])') pgid=$(_q "$OK_ID" 'repr(rec["pgid"])')"
fi
if [[ "$(_q "$OK_ID" 'rec["pgid"]')" != "$(ps -o pgid= -p $$ | tr -d " ")" ]]; then
  pass "the job's process group is NOT this shell's (stop can't hit the caller)"
else
  fail "the job shares the test shell's process group — stop would kill the caller"
fi
LOG="$(_q "$OK_ID" 'rec["transcript"]')"
if [[ -f "$LOG" && "$(_mode "$LOG")" == "600" ]]; then
  pass "combined-output log exists at mode 600"
else
  fail "log missing or mode is $(_mode "$LOG" 2>/dev/null), want 600"
fi
if _await_terminal "$OK_ID" 20; then
  pass "the job reached a terminal state"
else
  fail "the job never left 'running'"
fi
if [[ "$(_q "$OK_ID" 'rec["state"]')" == "done" ]]; then
  pass "exit 0 => state 'done'"
else
  fail "exit 0 gave state $(_q "$OK_ID" 'rec["state"]'), want 'done'"
fi
if grep -q "^hi$" "$LOG" && grep -q "^bye$" "$LOG"; then
  pass "stdout was captured to the log"
else
  fail "the job's stdout is not in the log"
fi

# --- 5. A job that fails, and one that writes only to stderr ---
echo ""
echo "run (exit 7):"
"$CLI" run --title "failing job" -- bash -c 'echo boom >&2; exit 7' >/dev/null 2>&1
BAD_ID="$(_latest)"
_await_terminal "$BAD_ID" 15
if [[ "$(_q "$BAD_ID" 'rec["state"]')" == "failed" ]]; then
  pass "a non-zero exit => state 'failed'"
else
  fail "exit 7 gave state $(_q "$BAD_ID" 'rec["state"]'), want 'failed'"
fi
if [[ "$(_q "$BAD_ID" 'rec["summary"]')" == "exit 7" ]]; then
  pass "the exit code survives as the summary"
else
  fail "summary is $(_q "$BAD_ID" 'repr(rec.get("summary"))'), want 'exit 7'"
fi
if grep -q "boom" "$(_q "$BAD_ID" 'rec["transcript"]')"; then
  pass "stderr was merged into the same log as stdout"
else
  fail "stderr did not reach the log"
fi

echo ""
echo "run (killed by SIGKILL, as the OOM killer does):"
"$CLI" run --title "oom job" -- bash -c 'kill -KILL $$' >/dev/null 2>&1
OOM_ID="$(_latest)"
_await_terminal "$OOM_ID" 15
if [[ "$(_q "$OOM_ID" 'rec["state"]')" == "failed" \
      && "$(_q "$OOM_ID" 'rec["summary"]')" == *"out of memory"* ]]; then
  pass "a SIGKILLed job is 'failed' and its summary names the likely OOM"
else
  fail "SIGKILL gave $(_q "$OOM_ID" 'rec["state"]') / $(_q "$OOM_ID" 'repr(rec.get("summary"))')"
fi

# --- 6. Surviving the launching shell ---
echo ""
echo "detachment:"
bash -c "cd '$SANDBOX' && ./scripts/job.sh run --title 'orphan job' -- bash -c 'sleep 4; echo survived' >/dev/null 2>&1"
ORPHAN_ID="$(_latest)"; _own_job "$ORPHAN_ID"
sleep 1
if [[ "$(_q "$ORPHAN_ID" 'rec["state"]')" == "running" ]]; then
  pass "the job is still running after the launching shell exited"
else
  fail "the job died with its launching shell (state $(_q "$ORPHAN_ID" 'rec["state"]'))"
fi
if _await_terminal "$ORPHAN_ID" 20 && [[ "$(_q "$ORPHAN_ID" 'rec["state"]')" == "done" ]] \
   && grep -q "survived" "$(_q "$ORPHAN_ID" 'rec["transcript"]')"; then
  pass "the orphaned job ran to completion and recorded its own terminal state"
else
  fail "the orphaned job did not finish cleanly"
fi

# --- 7. stop signals the whole process group ---
echo ""
echo "stop:"
# A campaign script is a shell with children. Killing only the supervisor
# would leave the real work running and the operator lied to, so the fixture
# has a grandchild and the assertion is that the GROUP is gone.
"$CLI" run --title "long job" -- bash -c 'sleep 300 & wait' >/dev/null 2>&1
LONG_ID="$(_latest)"
sleep 1
LONG_PG="$(_q "$LONG_ID" 'rec["pgid"]')"; _own "$LONG_PG"
GROUP_BEFORE="$(ps -eo pgid= -o pid= | awk -v g="$LONG_PG" '$1==g' | wc -l | tr -d ' ')"
if [[ "$GROUP_BEFORE" -ge 2 ]]; then
  pass "the job's group holds the supervisor and its children ($GROUP_BEFORE procs)"
else
  fail "expected a multi-process group, saw $GROUP_BEFORE"
fi
STOP_OUT="$("$CLI" stop "$LONG_ID" --timeout 15 2>&1)"
if [[ "$(_q "$LONG_ID" 'rec["state"]')" == "stopped" ]]; then
  pass "stop => state 'stopped' (an operator stop is not a crash, not a failure)"
else
  fail "stop gave state $(_q "$LONG_ID" 'rec["state"]'): $STOP_OUT"
fi
sleep 1
GROUP_AFTER="$(ps -eo pgid= -o pid= | awk -v g="$LONG_PG" '$1==g' | wc -l | tr -d ' ')"
if [[ "$GROUP_AFTER" -eq 0 ]]; then
  pass "the entire process group is gone — no orphaned grandchildren"
else
  fail "$GROUP_AFTER process(es) survived the stop"
fi
if "$CLI" stop "$LONG_ID" 2>&1 | grep -q "already 'stopped'"; then
  pass "stopping an already-stopped job is a no-op, not an error"
else
  fail "a second stop did not report the job as already stopped"
fi

# --- 7b. stop, when the job IGNORES the polite signal ---
echo ""
echo "stop (SIGTERM ignored):"
# The section above stops a job that dies on SIGTERM, so the escalation path
# never ran. `trap "" TERM` sets the disposition to SIG_IGN, which fork+exec
# INHERITS: the fixture's shell and its sleep both ignore the polite signal,
# the way a process wedged in an uninterruptible syscall does. The operator
# then force-kills the group — including the supervisor, before it can write
# its own terminal state — and the record must still say a person did this.
# Reading the state back through the reconciling accessor at that moment
# always answered `lost`, which made the `stopped` finalize dead code.
"$CLI" run --title "stubborn job" -- bash -c 'trap "" TERM; sleep 300 & wait' >/dev/null 2>&1
STUB_ID="$(_latest)"
sleep 1
STUB_PG="$(_q "$STUB_ID" 'rec["pgid"]')"; _own "$STUB_PG"
STOP_OUT2="$("$CLI" stop "$STUB_ID" --timeout 2 2>&1)"
if echo "$STOP_OUT2" | grep -q "escalating to SIGKILL"; then
  pass "the polite signal was ignored, so stop escalated (the path under test)"
else
  fail "stop never escalated — the fixture died on SIGTERM: $STOP_OUT2"
fi
STUB_STATE="$(_q "$STUB_ID" 'rec["state"]')"
if [[ "$STUB_STATE" == "stopped" ]]; then
  pass "a force-killed job records 'stopped' — an operator stop is not a crash"
else
  fail "force-kill gave state '$STUB_STATE', want 'stopped': $STOP_OUT2"
fi
if [[ "$STUB_STATE" != "lost" ]]; then
  pass "the record is NOT 'lost' (that state is for a process that vanished)"
else
  fail "the record says 'lost': $(_q "$STUB_ID" 'repr(rec.get("summary"))')"
fi
if [[ "$(_q "$STUB_ID" 'rec.get("summary") or ""')" == *operator* ]]; then
  pass "the summary names the operator, not a vanished process"
else
  fail "summary is $(_q "$STUB_ID" 'repr(rec.get("summary"))')"
fi
if echo "$STOP_OUT2" | grep -q "is now 'stopped'"; then
  pass "stop reports the state it actually recorded"
else
  fail "stop reported something else: $STOP_OUT2"
fi
sleep 1
STUB_AFTER="$(ps -eo pgid= -o pid= | awk -v g="$STUB_PG" '$1==g' | wc -l | tr -d ' ')"
if [[ "$STUB_AFTER" -eq 0 ]]; then
  pass "the stubborn group is gone after the escalation"
else
  fail "$STUB_AFTER process(es) survived the SIGKILL escalation"
fi

# --- 7c. stop, when the reconciler got to the record first ---
echo ""
echo "stop (the record already reads 'lost'):"
# finalize() is a compare-and-set that refuses a terminal record, and `lost`
# IS terminal — so both of stop's "an operator did this" corrections were
# no-ops that still PRINTED "is now 'stopped'" over a ledger saying `lost`.
# The fixture is a session whose process dies on SIGTERM without ever writing
# a terminal state (what a SIGKILLed or crashed supervisor looks like): the
# wait loop's own reconciling read then persists `lost` before the correction
# runs, which is exactly the ordering that made it dead code.
# No job control in a script, so the background child is not a group leader
# and setsid execs in place: $! IS the sleep, leading its own new group.
_setsid sleep 300 </dev/null >/dev/null 2>&1 &
MUTE_PID=$!; _own "$MUTE_PID"
sleep 0.5
MUTE_ID="mute-$$"
OPENBEAST_SESSIONS_DIR="$LEDGER" python3 - "$SANDBOX/agents" "$MUTE_ID" "$MUTE_PID" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sessions
pid = int(sys.argv[3])
assert sessions.register(sys.argv[2], kind="job", title="mute", pid=pid, pgid=pid)
PY
if [[ "$(_q "$MUTE_ID" 'rec["state"]')" == "running" ]]; then
  pass "fixture: a live session that cannot write its own terminal state"
else
  fail "fixture did not register as running"
fi
MUTE_OUT="$("$CLI" stop "$MUTE_ID" --timeout 5 2>&1)"
MUTE_STATE="$(_q "$MUTE_ID" 'rec["state"]')"
if [[ "$MUTE_STATE" == "stopped" ]]; then
  pass "an operator stop that raced the reconciler is recorded 'stopped'"
else
  fail "the ledger says '$MUTE_STATE' while stop printed: $MUTE_OUT"
fi
if [[ "$(_q "$MUTE_ID" 'rec.get("summary") or ""')" == *operator* ]]; then
  pass "and the reconciler's guess left with it (summary names the operator)"
else
  fail "summary is $(_q "$MUTE_ID" 'repr(rec.get("summary"))')"
fi
# U066-24: with no --timeout, stop waits the supervisor's grace PLUS a margin
# before its group SIGKILL, so it never races the supervisor's own orderly
# escalation (both used to be 30 s). Grace 0 here keeps the test short: the
# default must read 15 s, not a fixed 30. The fixture ignores SIGTERM and
# never writes a terminal state, so the escalation is what ends it.
_setsid bash -c 'trap "" TERM; exec sleep 300' </dev/null >/dev/null 2>&1 &
DEF_PID=$!; _own "$DEF_PID"
sleep 0.5
DEF_ID="deftimeout-$$"
OPENBEAST_SESSIONS_DIR="$LEDGER" python3 - "$SANDBOX/agents" "$DEF_ID" "$DEF_PID" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sessions
pid = int(sys.argv[3])
assert sessions.register(sys.argv[2], kind="job", title="deftimeout", pid=pid, pgid=pid)
PY
DEF_OUT="$(OPENBEAST_JOB_STOP_GRACE_S=0 "$CLI" stop "$DEF_ID" 2>&1)"
if echo "$DEF_OUT" | grep -q "Still running after 15s"; then
  pass "stop's default --timeout is the supervisor grace + 15 s"
else
  fail "stop's default timeout is not grace + 15: $DEF_OUT"
fi
# Negative control: override_lost replaces `lost` and NOTHING else — a verdict
# somebody wrote on purpose is never re-decided.
KEEP="$(OPENBEAST_SESSIONS_DIR="$LEDGER" python3 - "$SANDBOX/agents" <<'PY'
import os, sys
sys.path.insert(0, sys.argv[1])
import sessions
# pgid=0 ON PURPOSE: left to default it would be the process group of this
# test itself. (No apostrophe in this heredoc: it sits inside a command
# substitution, and macOS /bin/bash 3.2 then fails to parse the whole file.)
sessions.register("keep-done", kind="job", title="k", pid=os.getpid(), pgid=0)
sessions.finalize("keep-done", "done", summary="exit 0")
print(sessions.finalize("keep-done", "stopped", summary="x", override_lost=True),
      sessions.get("keep-done")["state"])
PY
)"
if [[ "$KEEP" == "False done" ]]; then
  pass "override_lost never re-decides a real verdict (done stays done)"
else
  fail "override_lost re-decided a real verdict: $KEEP"
fi

# --- 7d. review 2026-09-29 ---
echo ""
echo "review 2026-09-29:"
# (a) The job knows its own session id (chat<->artifact link, F-C5).
"$CLI" run --title "sid job" -- bash -c 'echo "sid=${OPENBEAST_SESSION_ID:-unset}"' >/dev/null 2>&1
SID_ID="$(_latest)"
_await_terminal "$SID_ID" 15
if grep -q "^sid=$SID_ID\$" "$(_q "$SID_ID" 'rec["transcript"]')"; then
  pass "the job's environment carries OPENBEAST_SESSION_ID=<its id>"
else
  fail "OPENBEAST_SESSION_ID missing from the job env: $(grep '^sid=' "$(_q "$SID_ID" 'rec["transcript"]')")"
fi

# (b) The supervisor's own verdict replaces a `lost` GUESS a reader persisted
# while the job ran (a failed ps probe on a busy macOS client, say). Built
# case: flip the live record to `lost` by hand, then let the job exit 0.
"$CLI" run --title "guessed lost" -- bash -c 'sleep 3; exit 0' >/dev/null 2>&1
GUESS_ID="$(_latest)"; _own_job "$GUESS_ID"
sleep 1
OPENBEAST_SESSIONS_DIR="$LEDGER" python3 - "$SANDBOX/agents" "$GUESS_ID" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import sessions
path = sessions.record_path(sys.argv[2])
rec = json.load(open(path))
rec["state"], rec["summary"] = "lost", "process gone without a terminal event"
assert sessions._write_record(rec)
PY
if [[ "$(_q "$GUESS_ID" 'rec["state"]')" == "lost" ]]; then
  pass "fixture: a running job whose record a reader filed 'lost'"
else
  fail "fixture did not take"
fi
sleep 4
if [[ "$(_q "$GUESS_ID" 'rec["state"]')" == "done" ]]; then
  pass "the supervisor's exit-0 verdict replaced the reconciler's guess"
else
  fail "the job exited 0 but the ledger still says '$(_q "$GUESS_ID" 'rec["state"]')'"
fi

# (c) stop refuses to signal a pid it cannot prove is still the job: with no
# start time on record, "PID N" is whoever holds that integer now.
_setsid sleep 300 </dev/null >/dev/null 2>&1 &
NOPROOF_PID=$!; _own "$NOPROOF_PID"
sleep 0.5
NOPROOF_ID="noproof-$$"
OPENBEAST_SESSIONS_DIR="$LEDGER" python3 - "$SANDBOX/agents" "$NOPROOF_ID" "$NOPROOF_PID" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import sessions
pid = int(sys.argv[3])
assert sessions.register(sys.argv[2], kind="job", title="np", pid=pid, pgid=pid)
path = sessions.record_path(sys.argv[2])
rec = json.load(open(path))
rec["meta"].pop("pid_start", None)          # a pre-start-time record
assert sessions._write_record(rec)
PY
NP_RC=0
NP_OUT="$("$CLI" stop "$NOPROOF_ID" --timeout 2 2>&1)" || NP_RC=$?
if [[ $NP_RC -ne 0 ]] && echo "$NP_OUT" | grep -q "refusing to signal" \
   && kill -0 "$NOPROOF_PID" 2>/dev/null; then
  pass "stop refuses a record with no start-time proof, and signals nothing"
else
  fail "stop signalled an unproven pid (rc=$NP_RC): $NP_OUT"
fi
kill -KILL "$NOPROOF_PID" 2>/dev/null || true
wait "$NOPROOF_PID" 2>/dev/null || true

# (d) A console-started job records its command as the STRING typed (the
# supervisor's list is merged over by chat_server); `show` must print it,
# not space out every character.
OPENBEAST_SESSIONS_DIR="$LEDGER" python3 - "$SANDBOX/agents" <<'PY'
import os, sys
sys.path.insert(0, sys.argv[1])
import sessions
sessions.register("strcmd", kind="job", title="s", pid=os.getpid(), pgid=0,
                  meta={"command": "make test"})
sessions.finalize("strcmd", "done", summary="exit 0")
PY
if "$CLI" show strcmd | grep -q "^  command:     make test$"; then
  pass "show prints a string command as typed"
else
  fail "show mangled a string command: $("$CLI" show strcmd | grep command:)"
fi

# --- 7e. review 2026-11 (beast-chat): stop and process-group LEADERSHIP ---
echo ""
echo "stop (a session that does not lead its group):"
# An agent exec'd by a non-interactive campaign script registers with no
# pgid, so the ledger records the SCRIPT's group. `stop` used to send TERM
# (then KILL) to that whole group: campaign + every sibling stage gone.
# The host leads its own group via setsid so the test shell is never in it.
_setsid bash -c 'sleep 300 & sleep 300 & wait' </dev/null >/dev/null 2>&1 &
HOST_PID=$!; _own "$HOST_PID"
sleep 0.5
MEMBERS="$(ps -eo pid= -o pgid= | awk -v g="$HOST_PID" '$2==g && $1!=g {print $1}')"
VICTIM_PID="$(printf '%s\n' "$MEMBERS" | sed -n 1p)"
SIBLING_PID="$(printf '%s\n' "$MEMBERS" | sed -n 2p)"
NL_ID="nonleader-$$"
OPENBEAST_SESSIONS_DIR="$LEDGER" python3 - "$SANDBOX/agents" "$NL_ID" "$VICTIM_PID" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sessions
# no pgid, exactly like runner.py: register() fills in os.getpgid(pid)
assert sessions.register(sys.argv[2], kind="agent", title="nl", pid=int(sys.argv[3]))
PY
NL_OUT="$("$CLI" stop "$NL_ID" --timeout 3 2>&1)"
sleep 0.5
if kill -0 "$HOST_PID" 2>/dev/null && kill -0 "$SIBLING_PID" 2>/dev/null; then
  pass "stop left the host script and its sibling stage alone"
else
  fail "stop killed the session's host group: $NL_OUT"
fi
if ! kill -0 "$VICTIM_PID" 2>/dev/null && echo "$NL_OUT" | grep -q "does not lead"; then
  pass "and signalled the session's own pid only, saying why"
else
  fail "the session itself was not stopped by pid: $NL_OUT"
fi
kill -KILL -- "-$HOST_PID" 2>/dev/null || true
wait "$HOST_PID" 2>/dev/null || true
_prune_owned

echo ""
echo "stop (a TERM-ignoring worker under a TERM-dying wrapper):"
# The supervisor used to finalize 'stopped' the moment its DIRECT child
# exited, which also ended every SIGKILL escalation; a grandchild that
# ignores TERM kept running (and holding the GPU) behind a 'stopped' record.
OPENBEAST_JOB_STOP_GRACE_S=2 "$CLI" run --title "worker job" -- \
  bash -c 'bash -c "trap \"\" TERM; exec sleep 300" & wait' >/dev/null 2>&1
WK_ID="$(_latest)"
sleep 1
WK_PG="$(_q "$WK_ID" 'rec["pgid"]')"; _own "$WK_PG"
WK_OUT="$("$CLI" stop "$WK_ID" --timeout 15 2>&1)"
WK_STATE="$(_q "$WK_ID" 'rec["state"]')"
sleep 0.5
WK_AFTER="$(ps -eo pgid= -o pid= | awk -v g="$WK_PG" '$1==g' | wc -l | tr -d ' ')"
if [[ "$WK_AFTER" -eq 0 ]]; then
  pass "no member of the job's group outlives a 'stopped' verdict"
else
  fail "$WK_AFTER process(es) of group $WK_PG still alive after: $WK_OUT"
fi
if [[ "$WK_STATE" == "stopped" ]] && ! echo "$WK_OUT" | grep -q "escalating"; then
  pass "the supervisor drained its group itself and recorded 'stopped'"
else
  fail "state '$WK_STATE' / output: $WK_OUT"
fi
# Negative control at the DEFAULT grace: a job that dies on TERM must not sit
# in the drain. (The first cut listed its own command-substitution subshell
# as a group member and waited out the full grace on every stop.)
"$CLI" run --title "quick job" -- bash -c 'sleep 300 & wait' >/dev/null 2>&1
QK_ID="$(_latest)"; _own_job "$QK_ID"
sleep 1
QK_T0=$(date +%s)
QK_OUT="$("$CLI" stop "$QK_ID" --timeout 20 2>&1)"
QK_DT=$(( $(date +%s) - QK_T0 ))
if [[ "$(_q "$QK_ID" 'rec["state"]')" == "stopped" && $QK_DT -le 8 ]] \
   && ! echo "$QK_OUT" | grep -q "escalating"; then
  pass "a TERM-obeying job is recorded 'stopped' promptly (${QK_DT}s), no drain wait"
else
  fail "stop took ${QK_DT}s: $QK_OUT"
fi

# show reads a bounded tail, not the whole log (multi-GB campaign logs)
BIG_LOG="$TMPROOT/big.log"
python3 -c '
import sys
with open(sys.argv[1], "w") as f:
    for i in range(200000):
        f.write("line %d\n" % i)' "$BIG_LOG"
OPENBEAST_SESSIONS_DIR="$LEDGER" python3 - "$SANDBOX/agents" "$BIG_LOG" <<'PY'
import os, sys
sys.path.insert(0, sys.argv[1])
import sessions
sessions.register("biglog", kind="job", title="b", pid=os.getpid(), pgid=0,
                  transcript=sys.argv[2])
sessions.finalize("biglog", "done", summary="exit 0")
PY
BIG_TAIL="$("$CLI" show biglog | sed -n '/--- last 20 lines/,$p' | sed 1d)"
if [[ "$(printf '%s\n' "$BIG_TAIL" | wc -l | tr -d ' ')" -eq 20 ]] \
   && [[ "$(printf '%s\n' "$BIG_TAIL" | head -1)" == "  line 199980" ]] \
   && [[ "$(printf '%s\n' "$BIG_TAIL" | tail -1)" == "  line 199999" ]]; then
  pass "show prints exactly the last 20 lines of a large log"
else
  fail "show tail wrong: $(printf '%s\n' "$BIG_TAIL" | head -2)"
fi
if ! grep -q 'readlines()' <<< "$_CODE"; then
  pass "show never materialises the whole log (no readlines())"
else
  fail "job.sh still calls readlines() on a log"
fi

# --- 8. list / show ---
echo ""
echo "list / show:"
LIST_OUT="$("$CLI" list)"
if echo "$LIST_OUT" | grep -q "$OK_ID" && echo "$LIST_OUT" | grep -q "demo job" \
   && echo "$LIST_OUT" | grep -q "done"; then
  pass "list shows the job, its title and its state"
else
  fail "list output missing a registered job"
fi
_FAILED_LIST="$("$CLI" list --state failed)"
if grep -q "$BAD_ID" <<< "$_FAILED_LIST" && ! grep -q "$OK_ID" <<< "$_FAILED_LIST"; then
  pass "--state filters the listing"
else
  fail "--state did not filter"
fi
if "$CLI" list --json | python3 -c 'import json,sys; d=json.load(sys.stdin); assert isinstance(d["sessions"], list); assert all(s["kind"]=="job" for s in d["sessions"])' 2>/dev/null; then
  pass "list --json parses and contains only job-kind sessions"
else
  fail "list --json malformed or leaking agent sessions"
fi
SHOW_OUT="$("$CLI" show "$OK_ID")"
if echo "$SHOW_OUT" | grep -q "demo job" && echo "$SHOW_OUT" | grep -q "^  command:" \
   && echo "$SHOW_OUT" | grep -q "hi"; then
  pass "show prints the record, the command, and a tail of the log"
else
  fail "show output incomplete"
fi
if "$CLI" show "$OK_ID" --json | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["state"]=="done"; assert d["meta"]["wrapper"]=="scripts/job.sh"' 2>/dev/null; then
  pass "show --json parses and stamps the wrapper in meta"
else
  fail "show --json malformed"
fi

# --- Summary ---
echo ""
echo "================================"
echo "Results: $PASS passed, $FAIL failed"
echo "================================"

[[ $FAIL -eq 0 ]]
