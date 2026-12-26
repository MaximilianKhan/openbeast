#!/bin/bash
# GPU-ops review fixes (2026-09-29) — behavior tests for the tools that put a
# model on the card outside the stack: gpu-lease.sh, measure-vram.sh, the
# profile-*-mtp.sh sweeps, and update.sh's llama.cpp / image paths.
#
# Usage: bash tests/test_gpu_ops.sh
#
# HERMETIC. Everything runs against THROWAWAY copies of the scripts under
# $TMPDIR, with stub `nvidia-smi`, `curl`, `docker`, `git`, `cmake` and a stub
# serve script / llama-server on PATH. No port is bound, the GPU is never
# queried, and `pkill` / `pgrep` / `killall` are RECORDING stubs: if a script
# under test ever reaches for a kill-by-pattern again, the test sees the call
# instead of the rig losing its llama-server. Every process this suite starts
# is recorded by pid and reaped by pid on exit.
#
# Doctrine (as in the other suites): each test BUILDS ITS OWN CASE, the stubs
# RECORD what the script did, and each positive assertion has a NEGATIVE
# CONTROL beside it.

set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
# OB_TEST_SRC: run the suite against another tree's scripts (e.g. an old
# revision from `git archive`) to see the regression cases FAIL there.
SRC="${OB_TEST_SRC:-$REPO_DIR}"
for _v in $(compgen -e | grep '^OPENBEAST_' || true); do unset "$_v"; done
# shellcheck source=lib/portable.sh
source "$REPO_DIR/tests/lib/portable.sh"
source "$REPO_DIR/tests/lib/skip.sh"
# gpu-lease.sh, measure-vram.sh and the profilers are rig (Linux) tools: on
# macOS gpu-lease.sh's GNU `date -Is` fails, and once these cases get past
# `timeout` the lease cases spin through thousands of stale-lease takeovers.
# Skip before anything starts; run this suite on the rig.
[[ "$(uname -s)" == Linux ]] \
  || ob_skip_suite_env "gpu-lease.sh / measure-vram.sh are Linux rig tools (GNU date -Is); run it on the rig"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
has()  { grep -qF -- "$2" <<< "$1"; }

T="$(mktemp -d "${TMPDIR:-/tmp}/ob-gpu-ops-XXXXXX")"
PIDS=()
cleanup() {
  local p
  # _is_pid: an empty or 0 entry must never reach kill (`kill 0` signals
  # this whole process group, tests/run_tests.sh included).
  for p in "${PIDS[@]}"; do _is_pid "$p" || continue; kill "$p" 2>/dev/null || true; done
  rm -rf "$T"
}
trap cleanup EXIT

# _pidfile FILE: the pid in FILE, or nothing when it is missing or not a pid
# (so `kill -0 "$(_pidfile f)"` reads a missing file as "not alive").
_pidfile() { local p; p="$(cat "$1" 2>/dev/null || true)"; _is_pid "$p" && echo "$p"; return 0; }
_track() { _is_pid "${1:-}" && PIDS+=("$1"); return 0; }

# Poll for a condition instead of sleeping and hoping — this suite runs under load.
wait_for() { local i; for i in $(seq 1 100); do eval "$1" && return 0; sleep 0.1; done; return 1; }

mkdir -p "$T/bin" "$T/state"
# GNU timeout (MV/PROF below run the scripts under `timeout 60`) is not on
# stock macOS: a perl stand-in in $T/bin, which is first on PATH.
ob_timeout_shim "$T/bin"
export OB_STUB_STATE="$T/state"
# nvidia-smi: a working driver, a 32 GB card, 1 GB in use.
cat > "$T/bin/nvidia-smi" <<'STUB'
#!/bin/bash
case " $* " in
  *memory.total*) echo 32607 ;;
  *memory.used*)  echo "$(cat "$OB_STUB_STATE/vram_used" 2>/dev/null || echo 1000)" ;;
esac
exit 0
STUB
for k in pkill pgrep killall; do
  printf '#!/bin/bash\necho "%s $*" >> "$OB_STUB_STATE/kills.log"\nexit 1\n' "$k" > "$T/bin/$k"
done
chmod +x "$T/bin/"*
: > "$T/state/kills.log"

# A sandbox repo: the REAL scripts under test, copied.
SB="$T/repo"
mkdir -p "$SB/scripts/lib" "$SB/.run"
install -m 755 "$SRC/scripts/gpu-lease.sh" "$SB/scripts/gpu-lease.sh"
GL="$SB/scripts/gpu-lease.sh"
export OPENBEAST_LEASE_VRAM_FLOOR=99999999
export PATH="$T/bin:$PATH"

echo "=== GPU-ops review fixes ==="

# ===========================================================================
echo ""
echo "gpu-lease.sh run — a --force takeover survives the first run's exit:"
# ===========================================================================
rm -f "$SB/.run/gpu.lease" "$T/state/go"
( "$GL" run "campaign A" -- bash -c 'while [[ ! -f "$1/go" ]]; do sleep 0.1; done' _ "$T/state" \
    > "$T/state/runA.out" 2>&1; echo "rc=$?" >> "$T/state/runA.out" ) &
PIDS+=($!)
wait_for 'grep -q "^label=campaign A$" "$SB/.run/gpu.lease" 2>/dev/null' \
  || fail "run A never took the lease"
# B takes the card by force. `acquire` records its CALLER, so the caller must
# outlive the command: a shell that execs into a long sleep keeps its pid AND
# its start time.
bash -c '"$1" acquire "manual B" --force >/dev/null 2>&1; exec sleep 30' _ "$GL" &
B_PID=$!; PIDS+=("$B_PID")
wait_for 'grep -q "^label=manual B$" "$SB/.run/gpu.lease" 2>/dev/null' \
  || fail "B never took the lease"
touch "$T/state/go"
wait_for 'grep -q "^rc=" "$T/state/runA.out"' || fail "run A never exited"
_st="$("$GL" status 2>/dev/null || true)"
if [[ "$_st" == "HELD by pid $B_PID"* ]] && has "$(cat "$T/state/runA.out")" "taken over"; then
  pass "run A's exit leaves B's lease in place (and says why)"
else
  fail "B's lease was deleted by run A's exit: status='$_st' out=$(tr '\n' ' ' < "$T/state/runA.out")"
fi
kill "$B_PID" 2>/dev/null || true
# NEGATIVE CONTROL: with no takeover, run still releases its own lease.
rm -f "$SB/.run/gpu.lease"
"$GL" run "plain" -- true >/dev/null 2>&1
_st="$("$GL" status 2>/dev/null || true)"
if [[ "$_st" == FREE* && ! -f "$SB/.run/gpu.lease" ]]; then
  pass "negative control: a run that was not taken over still releases its lease"
else
  fail "a plain run leaked its lease: $_st"
fi

# ===========================================================================
echo ""
echo "gpu-lease.sh check — ours / free / somebody else's, as an exit code:"
# ===========================================================================
rm -f "$SB/.run/gpu.lease"
_rc=0; _out="$("$GL" check 2>&1)" || _rc=$?
if [[ $_rc -eq 3 && "$_out" == FREE* ]]; then
  pass "no lease -> 3 (FREE)"
else
  fail "free lease: rc=$_rc out=$_out"
fi
_rc=0; _out="$("$GL" run "wrapper" -- bash -c 'r=0; o="$("$1" check)" || r=$?; echo "$r|$o"' _ "$GL" 2>/dev/null | tail -n 1)" || _rc=$?
if [[ "$_out" == "0|OURS"* ]]; then
  pass "a command running under 'run' is told the lease is ITS (0), through a \$(...) subshell"
else
  fail "check under run: '$_out' (rc=$_rc)"
fi
# NEGATIVE CONTROL: a live holder that is NOT our ancestor.
bash -c '"$1" acquire "someone else" >/dev/null 2>&1; exec sleep 30' _ "$GL" &
_H=$!; PIDS+=("$_H")
wait_for 'grep -q "^label=someone else$" "$SB/.run/gpu.lease" 2>/dev/null' || fail "holder never took the lease"
_rc=0; _out="$("$GL" check 2>&1)" || _rc=$?
if [[ $_rc -eq 4 && "$_out" == "HELD by pid $_H"* ]]; then
  pass "negative control: somebody else's live lease -> 4 (HELD)"
else
  fail "foreign lease: rc=$_rc out=$_out"
fi
kill "$_H" 2>/dev/null || true; wait "$_H" 2>/dev/null || true
rm -f "$SB/.run/gpu.lease"

# ===========================================================================
echo ""
echo "gpu-lease.sh run — a server that left the group (setsid) keeps the lease:"
# ===========================================================================
# Exactly benchmark_all.start_model's shape: Popen(start_new_session=True),
# then the launcher dies without stopping it (the SIGKILL case).
rm -f "$T/state/orphan.pid" "$T/state/runO.out"
( "$GL" run "cell" -- python3 -c '
import subprocess, sys
p = subprocess.Popen(["sleep", "30"], start_new_session=True)
open(sys.argv[1], "w").write(str(p.pid))
' "$T/state/orphan.pid" > "$T/state/runO.out" 2>&1; echo "rc=$?" >> "$T/state/runO.out" ) &
PIDS+=($!)
wait_for '[[ -s "$T/state/orphan.pid" ]]' || fail "the launcher never started its server"
_O="$(_pidfile "$T/state/orphan.pid")"; _track "$_O"
sleep 1.5
_st="$("$GL" status 2>/dev/null || true)"
if [[ "$_st" == HELD* ]] && ! grep -q '^rc=' "$T/state/runO.out"; then
  pass "the lease stays HELD while the launcher's setsid'd server is alive"
else
  fail "the lease went FREE over a live server outside the group: $_st / $(tr '\n' ' ' < "$T/state/runO.out")"
fi
_is_pid "$_O" && { kill "$_O" 2>/dev/null || true; }
wait_for 'grep -q "^rc=" "$T/state/runO.out"' || fail "run never exited after the server went"
_st="$("$GL" status 2>/dev/null || true)"
if [[ "$_st" == FREE* ]] && grep -q '^rc=0$' "$T/state/runO.out"; then
  pass "...and it is released, with the command's status, once that server is gone"
else
  fail "after the server went: $_st / $(tr '\n' ' ' < "$T/state/runO.out")"
fi

# ===========================================================================
echo ""
echo "measure-vram.sh — lease, port, teardown, and a bind failure is not an OOM:"
# ===========================================================================
install -m 755 "$SRC/scripts/measure-vram.sh" "$SB/scripts/measure-vram.sh"
# curl: 'port_busy' = somebody else's server answers; 'up' = the serve stub
# has come up. Otherwise connection refused (rc 7), as a free port says.
# measure-vram's loaded phase POSTs /tokenize and /completion: those get
# answers of their shape (into -o when the caller names one).
cat > "$T/bin/curl" <<'STUB'
#!/bin/bash
echo "curl $*" >> "$OB_STUB_STATE/curl.log"
if [[ -f "$OB_STUB_STATE/port_busy" || -f "$OB_STUB_STATE/up" ]]; then
  out=""; prev=""
  for a in "$@"; do [[ "$prev" == "-o" ]] && out="$a"; prev="$a"; done
  case "$*" in
    */tokenize*)   body='{"tokens":[1,2,3,4,5,6,7,8,9,10]}' ;;
    */completion*) body='{"content":"x","timings":{"prompt_n":100}}' ;;
    *)             body='{"status":"ok"}' ;;
  esac
  if [[ -n "$out" && "$out" != /dev/null ]]; then printf '%s' "$body" > "$out"; else echo "$body"; fi
  exit 0
fi
exit 7
STUB
# The serve script under test: records its launch (and the lease it saw),
# then behaves as the case asks. `ok` forks a child, so teardown has to take
# the whole group, not just the leader.
cat > "$SB/scripts/serve-fake.sh" <<'STUB'
#!/bin/bash
S="$OB_STUB_STATE"
echo "launched $*" >> "$S/serve.log"
echo $$ > "$S/serve.pid"
cat "$(dirname "$0")/../.run/gpu.lease" > "$S/lease_during" 2>/dev/null || echo none > "$S/lease_during"
case "$(cat "$S/serve_mode")" in
  bind) echo "couldn't bind HTTP server socket, hostname: 127.0.0.1, port: 8080"; exit 1 ;;
  oom)  echo "ggml_backend_cuda_buffer_type_alloc_buffer: allocating 9000 MiB failed: out of memory"; exit 1 ;;
  ok)   echo "llama_context: n_ctx         = 8192"
        sleep 60 & echo $! > "$S/serve_child.pid"; touch "$S/up"; wait ;;
esac
STUB
chmod +x "$T/bin/curl" "$SB/scripts/serve-fake.sh"
MV() {
  rm -f "$T/state/up" "$T/state/serve.pid" "$T/state/serve_child.pid" "$T/state/lease_during"
  : > "$T/state/serve.log"; : > "$T/state/kills.log"
  _rc=0
  _out="$(OPENBEAST_MEASURE_PORT=18080 timeout 60 "$SB/scripts/measure-vram.sh" serve-fake.sh "$@" 2>&1)" || _rc=$?
}

# --- somebody else's server already on the port ----------------------------
# A stand-in for the stack's llama-server, named so the OLD pattern kill
# ("llama-server.*--port 8080") would match it.
bash -c 'exec -a "llama-server -m /w/stack.gguf --port 8080" sleep 60' &
_STACK=$!; PIDS+=("$_STACK")
touch "$T/state/port_busy"; echo ok > "$T/state/serve_mode"
MV
rm -f "$T/state/port_busy"
if [[ $_rc -ne 0 ]] && has "$_out" "already listening" && ! has "$_out" "RESULT  " \
   && [[ ! -s "$T/state/serve.log" ]]; then
  pass "a busy :port is refused before anything is launched (no bogus RESULT)"
else
  fail "busy port (rc=$_rc, serve.log=$(cat "$T/state/serve.log")): $_out"
fi
if kill -0 "$_STACK" 2>/dev/null && [[ ! -s "$T/state/kills.log" ]]; then
  pass "the server already on the port survives, and no kill-by-pattern was attempted"
else
  fail "kill-by-pattern: $(cat "$T/state/kills.log"); stack alive=$(kill -0 "$_STACK" 2>/dev/null && echo y || echo n)"
fi

# --- somebody else's lease --------------------------------------------------
bash -c '"$1" acquire "campaign" >/dev/null 2>&1; exec sleep 60' _ "$GL" &
_H=$!; PIDS+=("$_H")
wait_for 'grep -q "^label=campaign$" "$SB/.run/gpu.lease" 2>/dev/null' || fail "holder never took the lease"
MV
if [[ $_rc -ne 0 ]] && has "$_out" "GPU lease is HELD by pid $_H" && [[ ! -s "$T/state/serve.log" ]]; then
  pass "a GPU lease held by someone else is refused before anything is launched"
else
  fail "foreign lease (rc=$_rc, serve.log=$(cat "$T/state/serve.log")): $_out"
fi
kill "$_H" 2>/dev/null || true; wait "$_H" 2>/dev/null || true
rm -f "$SB/.run/gpu.lease"

# --- the happy path ---------------------------------------------------------
MV
_child="$(_pidfile "$T/state/serve_child.pid")"; _track "$_child"
if [[ $_rc -eq 0 ]] && has "$_out" "RESULT  serve-fake.sh" && has "$_out" "[OK]" \
   && grep -q '^label=measure-vram serve-fake.sh$' "$T/state/lease_during" \
   && grep -q -- '--port 18080' "$T/state/serve.log"; then
  pass "a clean measurement runs under its own lease and reports a RESULT"
else
  fail "happy path (rc=$_rc, lease_during=$(tr '\n' ' ' < "$T/state/lease_during" 2>/dev/null)): $_out"
fi
_sp="$(_pidfile "$T/state/serve.pid")"
if ! kill -0 "$_sp" 2>/dev/null && ! kill -0 "$_child" 2>/dev/null \
   && [[ ! -s "$T/state/kills.log" ]] && [[ ! -f "$SB/.run/gpu.lease" ]]; then
  pass "teardown took exactly its own group (server + its child) and released the lease"
else
  fail "teardown: serve alive=$(kill -0 "$_sp" 2>/dev/null && echo y || echo n) child alive=$(kill -0 "$_child" 2>/dev/null && echo y || echo n) kills=$(cat "$T/state/kills.log") lease=$([[ -f "$SB/.run/gpu.lease" ]] && echo left || echo gone)"
fi

# --- a bind failure is a port conflict, an allocation failure is an OOM -----
echo bind > "$T/state/serve_mode"; MV
if [[ $_rc -ne 0 ]] && has "$_out" "PORT CONFLICT" && ! has "$_out" "likely OOM"; then
  pass "a server that could not bind is reported as a port conflict, not an OOM"
else
  fail "bind failure (rc=$_rc): $_out"
fi
echo oom > "$T/state/serve_mode"; MV
if [[ $_rc -eq 2 ]] && has "$_out" "FAILED TO LOAD" && ! has "$_out" "PORT CONFLICT"; then
  pass "negative control: a load that dies otherwise is still FAILED TO LOAD"
else
  fail "oom path (rc=$_rc): $_out"
fi
if kill -0 "$_STACK" 2>/dev/null; then
  pass "the stand-in stack server is still alive after every measure-vram case"
else
  fail "the stand-in stack server was killed"
fi

# ===========================================================================
echo ""
echo "profile-*-mtp.sh — never sweep into a campaign's server:"
# ===========================================================================
for f in profile-qwen38-uncensored-mtp.sh profile-heretic-v2-mtp.sh profile-fable-fusion-mtp.sh profile-mtp.sh \
         serve-qwen38-27b-uncensored-mtp-q5.sh serve-heretic-v2-27b-mtp-q5.sh serve-fable-fusion-27b-mtp-q5.sh; do
  install -m 755 "$SRC/scripts/$f" "$SB/scripts/$f"
done
install -m 644 "$SRC/scripts/lib/weights.sh" "$SB/scripts/lib/weights.sh"
mkdir -p "$T/w" "$SB/llama.cpp/build/bin"
for m in Qwen3.8-27B-Uncensored-Q5_K_M.gguf \
         Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-Q5_K_M.gguf \
         Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-MTP-Q5_K_M.gguf; do
  : > "$T/w/$m"
done
# The profilers exec llama-server themselves; the stub records the launch and
# the lease it ran under, then becomes the "server" (exec keeps the pid the
# profiler will signal, so nothing is orphaned).
cat > "$SB/llama.cpp/build/bin/llama-server" <<'STUB'
#!/bin/bash
S="$OB_STUB_STATE"
echo "launched $*" >> "$S/ls.log"
cat "$(dirname "$0")/../../../.run/gpu.lease" > "$S/lease_during" 2>/dev/null || echo none > "$S/lease_during"
if [[ "$(cat "$S/ls_mode")" == bind ]]; then
  echo "couldn't bind HTTP server socket, hostname: 127.0.0.1, port: 8080"; exit 1
fi
echo "eval time = 1000 ms / 100 tokens ( 10.00 ms per token, 100.00 tokens per second)"
touch "$S/up"
exec sleep 60
STUB
# stop.sh: records the call. Under a HELD lease the real one leaves every
# llama-server alone, so by default the port stays busy; `stop_frees` models
# a stack stop that did free it.
cat > "$SB/stop.sh" <<'STUB'
#!/bin/bash
echo "stop.sh $*" >> "$OB_STUB_STATE/stop.log"
[[ -f "$OB_STUB_STATE/stop_frees" ]] && rm -f "$OB_STUB_STATE/port_busy"
exit 0
STUB
chmod +x "$SB/llama.cpp/build/bin/llama-server" "$SB/stop.sh"
PROF() {  # PROF <script> [args] — output in _out, status in _rc
  rm -f "$T/state/up" "$T/state/lease_during"
  : > "$T/state/ls.log"; : > "$T/state/stop.log"; : > "$T/state/curl.log"; : > "$T/state/kills.log"
  _rc=0
  local script="$1"; shift
  _out="$(OPENBEAST_WEIGHTS_DIR="$T/w" SWEEP_N=1 timeout 60 "$SB/scripts/$script" "$@" 2>&1)" || _rc=$?
}
reqs() { grep -c 'chat/completions' "$T/state/curl.log" 2>/dev/null || true; }

# --- a campaign holds the card and its server is on :8080 -------------------
bash -c '"$1" acquire "campaign" >/dev/null 2>&1; exec sleep 60' _ "$GL" &
_H=$!; PIDS+=("$_H")
wait_for 'grep -q "^label=campaign$" "$SB/.run/gpu.lease" 2>/dev/null' || fail "holder never took the lease"
echo ok > "$T/state/ls_mode"
for _p in "profile-qwen38-uncensored-mtp.sh" "profile-heretic-v2-mtp.sh q5" "profile-fable-fusion-mtp.sh q5"; do
  touch "$T/state/port_busy"
  # shellcheck disable=SC2086
  PROF $_p
  if [[ $_rc -ne 0 ]] && has "$_out" "GPU lease is HELD by pid $_H" \
     && [[ ! -s "$T/state/ls.log" && ! -s "$T/state/stop.log" && "$(reqs)" == 0 ]]; then
    pass "${_p%% *}: a campaign's lease is refused — no stop, no launch, no requests into its server"
  else
    fail "${_p%% *} under a foreign lease (rc=$_rc, launches=$(wc -l < "$T/state/ls.log"), stop=$(cat "$T/state/stop.log"), reqs=$(reqs)): $_out"
  fi
done
kill "$_H" 2>/dev/null || true; wait "$_H" 2>/dev/null || true
rm -f "$SB/.run/gpu.lease"

# --- no lease, but stop.sh could not free the port --------------------------
touch "$T/state/port_busy"; rm -f "$T/state/stop_frees"
PROF profile-qwen38-uncensored-mtp.sh
if [[ $_rc -ne 0 ]] && has "$_out" "still answers on :8080" && [[ -s "$T/state/stop.log" ]] \
   && [[ ! -s "$T/state/ls.log" && "$(reqs)" == 0 ]]; then
  pass "a port still answering after stop.sh is a refusal, not a sweep into it"
else
  fail "port still busy after stop (rc=$_rc, launches=$(wc -l < "$T/state/ls.log"), reqs=$(reqs)): $_out"
fi

# --- the stack is up and stop.sh frees it: the sweep runs, under its lease --
touch "$T/state/port_busy" "$T/state/stop_frees"
PROF profile-qwen38-uncensored-mtp.sh
rm -f "$T/state/stop_frees"
if [[ $_rc -eq 0 ]] && [[ -s "$T/state/stop.log" ]] \
   && grep -q '^label=profile-qwen38-uncensored-mtp.sh' "$T/state/lease_during" \
   && has "$_out" "decode=100.00" && [[ ! -f "$SB/.run/gpu.lease" && ! -s "$T/state/kills.log" ]]; then
  pass "negative control: a free card is profiled under the sweep's own lease, released after"
else
  fail "happy path (rc=$_rc, lease_during=$(tr '\n' ' ' < "$T/state/lease_during" 2>/dev/null)): $_out"
fi

# --- our server could not bind ----------------------------------------------
echo bind > "$T/state/ls_mode"
PROF profile-qwen38-uncensored-mtp.sh
if has "$_out" "PORT_CONFLICT" && ! has "$_out" "FAILED_TO_START"; then
  pass "a bind failure is recorded as a port conflict, not as an OOM at this context"
else
  fail "bind failure (rc=$_rc): $_out"
fi

# --- --help and unknown arguments never reach the stack (review UX-10) ------
# The qwen38 profiler took no arguments and ignored whatever it was given, so
# `--help` stopped the live stack and started a sweep. The stack is "up" and
# stop.sh would free it: exactly the state in which the old code swept.
install -m 644 "$SRC/scripts/lib/usage.sh" "$SB/scripts/lib/usage.sh"
echo ok > "$T/state/ls_mode"
for _p in profile-qwen38-uncensored-mtp.sh profile-heretic-v2-mtp.sh profile-fable-fusion-mtp.sh; do
  touch "$T/state/port_busy" "$T/state/stop_frees"
  PROF "$_p" --help
  if [[ $_rc -eq 0 ]] && has "$_out" "Sweeps --spec-draft-n-max" && has "$_out" "Results: .run/" \
     && ! has "$_out" "set -uo pipefail" \
     && [[ ! -s "$T/state/stop.log" && ! -s "$T/state/ls.log" && "$(reqs)" == 0 ]]; then
    pass "$_p --help prints its header: no stop.sh, no launch, no requests"
  else
    fail "$_p --help (rc=$_rc, stop=$(cat "$T/state/stop.log"), launches=$(wc -l < "$T/state/ls.log")): $_out"
  fi
done
for _p in "profile-qwen38-uncensored-mtp.sh --ctx" "profile-qwen38-uncensored-mtp.sh q5" \
          "profile-heretic-v2-mtp.sh --dry-run" "profile-heretic-v2-mtp.sh q5 extra" \
          "profile-fable-fusion-mtp.sh q7" "profile-fable-fusion-mtp.sh q5 extra"; do
  touch "$T/state/port_busy" "$T/state/stop_frees"
  # shellcheck disable=SC2086
  PROF $_p
  if [[ $_rc -eq 2 ]] && has "$_out" "Unknown option: " && has "$_out" "--help" \
     && [[ ! -s "$T/state/stop.log" && ! -s "$T/state/ls.log" && "$(reqs)" == 0 ]]; then
    pass "'$_p' is refused (exit 2) before the stack is touched"
  else
    fail "'$_p' (rc=$_rc, stop=$(cat "$T/state/stop.log"), launches=$(wc -l < "$T/state/ls.log")): $_out"
  fi
done
# q6 named a Heretic v2 weight that was pruned 2026-08-20: nothing pins,
# fetches or serves it, so the profiler no longer offers it.
touch "$T/state/port_busy" "$T/state/stop_frees"
PROF profile-heretic-v2-mtp.sh q6
if [[ $_rc -eq 2 ]] && has "$_out" "q6 is gone" && has "$_out" "Usage: " && ! has "$_out" "{q5|q6}" \
   && [[ ! -s "$T/state/stop.log" && ! -s "$T/state/ls.log" && "$(reqs)" == 0 ]]; then
  pass "'profile-heretic-v2-mtp.sh q6' is refused (exit 2): the Q6 weight no longer exists"
else
  fail "'profile-heretic-v2-mtp.sh q6' (rc=$_rc, stop=$(cat "$T/state/stop.log")): $_out"
fi
rm -f "$T/state/stop_frees" "$T/state/port_busy"
# (Negative control: the valid invocations — no argument for qwen38, `q5` for
# the other two — still run; the lease and happy-path cases above use them.)

# ===========================================================================
echo ""
echo "update.sh --llama — not under somebody else's GPU lease:"
# ===========================================================================
SBU="$T/repo_update"
mkdir -p "$SBU/scripts/lib" "$SBU/.run" "$SBU/llama.cpp/.git" "$SBU/llama.cpp/build/bin" "$T/binu"
install -m 755 "$SRC/scripts/update.sh" "$SBU/scripts/update.sh"
install -m 755 "$SRC/scripts/gpu-lease.sh" "$SBU/scripts/gpu-lease.sh"
# every lib update.sh sources unconditionally (pyversions.sh: ob_py_versions)
install -m 644 "$SRC/scripts/lib/conf.sh" "$SRC/scripts/lib/hardware.sh" "$SRC/scripts/lib/pyversions.sh" "$SBU/scripts/lib/"
printf '#!/bin/bash\n' > "$SBU/llama.cpp/build/bin/llama-server"; chmod +x "$SBU/llama.cpp/build/bin/llama-server"
# git: records every call; the pull succeeds and HEAD does not move, so an
# allowed update ends at "already up to date" without a cmake anywhere.
cat > "$T/binu/git" <<'STUB'
#!/bin/bash
echo "git $*" >> "$OB_STUB_STATE/git.log"
case " $* " in
  *" rev-parse "*)    echo abc1234 ;;
  *" symbolic-ref "*) exit 0 ;;
esac
exit 0
STUB
printf '#!/bin/bash\necho "cmake $*" >> "$OB_STUB_STATE/git.log"; exit 1\n' > "$T/binu/cmake"
chmod +x "$T/binu/git" "$T/binu/cmake"
UPD() { : > "$T/state/git.log"; _rc=0; _out="$(PATH="$T/binu:$PATH" "$SBU/scripts/update.sh" "$@" 2>&1)" || _rc=$?; }
pulls() { grep -c ' pull ' "$T/state/git.log" 2>/dev/null || true; }

GLU="$SBU/scripts/gpu-lease.sh"
bash -c '"$1" acquire "master4" >/dev/null 2>&1; exec sleep 60' _ "$GLU" &
_H=$!; PIDS+=("$_H")
wait_for 'grep -q "^label=master4$" "$SBU/.run/gpu.lease" 2>/dev/null' || fail "holder never took the lease"
UPD --llama
if [[ $_rc -ne 0 ]] && has "$_out" "GPU lease is HELD by pid $_H" && [[ "$(pulls)" == 0 ]]; then
  pass "a held lease stops --llama before the pull (the engine does not move under a campaign)"
else
  fail "--llama under a foreign lease (rc=$_rc, pulls=$(pulls)): $_out"
fi
UPD --llama --ignore-lease
if [[ $_rc -eq 0 && "$(pulls)" -ge 1 ]] && has "$_out" "already up to date"; then
  pass "--ignore-lease is the operator's override"
else
  fail "--ignore-lease (rc=$_rc, pulls=$(pulls)): $_out"
fi
# Every component, not only llama.cpp: --images recreates the running WebUI
# and SearXNG, --python upgrades the packages an arm imports, in place.
for _c in --images --python --opencode ""; do
  UPD $_c
  if [[ $_rc -ne 0 ]] && has "$_out" "GPU lease is HELD by pid $_H" && [[ "$(pulls)" == 0 ]] \
     && ! has "$_out" "==> Container images" && ! has "$_out" "==> Python"; then
    pass "a held lease stops 'update.sh${_c:+ $_c}' before any component runs"
  else
    fail "'update.sh $_c' under a foreign lease (rc=$_rc): $_out"
  fi
done
UPD --llama --check
if [[ $_rc -eq 0 ]] && ! has "$_out" "GPU lease is"; then
  pass "negative control: --check changes nothing and is never refused"
else
  fail "--check under a lease (rc=$_rc): $_out"
fi
kill "$_H" 2>/dev/null || true; wait "$_H" 2>/dev/null || true
rm -f "$SBU/.run/gpu.lease"
UPD --llama
if [[ $_rc -eq 0 && "$(pulls)" -ge 1 ]]; then
  pass "negative control: with the lease free, --llama updates as before"
else
  fail "--llama with a free lease (rc=$_rc, pulls=$(pulls)): $_out"
fi

# The eval-arm lock (agents/eval_lock.py): an evals/profile.py or campaign.py
# arm on this host refuses the update as a lease does, from any checkout.
mkdir -p "$SBU/agents"; install -m 644 "$SRC/agents/eval_lock.py" "$SBU/agents/eval_lock.py"
export OPENBEAST_EVAL_LOCK="$T/state/eval-arm.lock"      # never the host's real lock
: > "$OPENBEAST_EVAL_LOCK"                                 # a hand-written lock is live
UPD --python
if [[ $_rc -ne 0 ]] && has "$_out" "an eval arm is running on this host" && ! has "$_out" "==> Python"; then
  pass "a live eval-arm lock stops update.sh before any component runs"
else
  fail "update under the eval-arm lock (rc=$_rc): $_out"
fi
UPD --llama --ignore-lease
if [[ $_rc -eq 0 && "$(pulls)" -ge 1 ]]; then
  pass "--ignore-lease overrides the eval-arm lock too"
else
  fail "--ignore-lease under the eval-arm lock (rc=$_rc, pulls=$(pulls)): $_out"
fi
rm -f "$OPENBEAST_EVAL_LOCK"
UPD --llama
if [[ $_rc -eq 0 && "$(pulls)" -ge 1 ]] && ! has "$_out" "eval arm"; then
  pass "negative control: no eval-arm lock, --llama updates as before"
else
  fail "--llama with no eval-arm lock (rc=$_rc, pulls=$(pulls)): $_out"
fi

# ===========================================================================
echo ""
echo "update.sh --llama — a failed rebuild rolls build/bin back:"
# ===========================================================================
# Hermetic: pin the CPU backend and hide the host's nvidia-smi, so the rebuild
# path never depends on the runner's hardware (CI has no GPU or nvcc).
printf '#!/bin/bash\nexit 127\n' > "$T/binu/nvidia-smi"; chmod +x "$T/binu/nvidia-smi"
UPDB() { : > "$T/state/git.log"; _rc=0; _out="$(OPENBEAST_GPU_BACKEND=cpu PATH="$T/binu:$PATH" "$SBU/scripts/update.sh" "$@" 2>&1)" || _rc=$?; }
# The cmake stub "relinks" a shared lib, then fails before llama-server: the
# exact half-updated state an in-place build used to leave behind.
printf 'old-bin\n' > "$SBU/llama.cpp/build/bin/llama-server"; chmod +x "$SBU/llama.cpp/build/bin/llama-server"
printf 'old-lib\n' > "$SBU/llama.cpp/build/bin/libggml.so"
cat > "$T/binu/cmake" <<STUB
#!/bin/bash
echo "cmake \$*" >> "\$OB_STUB_STATE/git.log"
if [[ " \$* " == *" --build "* ]]; then
  printf 'new-lib\n' > "$SBU/llama.cpp/build/bin/libggml.so"
  rm -f "$SBU/llama.cpp/build/bin/llama-server"
  exit 2
fi
exit 0
STUB
chmod +x "$T/binu/cmake"
UPDB --llama --force
if [[ $_rc -ne 0 ]] && has "$_out" "restored to the previous llama-server" \
   && [[ "$(cat "$SBU/llama.cpp/build/bin/libggml.so")" == old-lib \
         && "$(cat "$SBU/llama.cpp/build/bin/llama-server")" == old-bin \
         && ! -e "$SBU/llama.cpp/build/bin.pre-update" ]]; then
  pass "a build that dies mid-link leaves the previous engine intact (no lib/binary mix)"
else
  fail "failed rebuild (rc=$_rc, lib=$(cat "$SBU/llama.cpp/build/bin/libggml.so" 2>&1)): $_out"
fi
# Negative control: a build that succeeds keeps its new output, drops the snapshot.
cat > "$T/binu/cmake" <<STUB
#!/bin/bash
echo "cmake \$*" >> "\$OB_STUB_STATE/git.log"
if [[ " \$* " == *" --build "* ]]; then
  printf 'new-lib\n' > "$SBU/llama.cpp/build/bin/libggml.so"
  printf '#!/bin/bash\n# new-bin\n' > "$SBU/llama.cpp/build/bin/llama-server"; chmod +x "$SBU/llama.cpp/build/bin/llama-server"
fi
exit 0
STUB
UPDB --llama --force
if [[ $_rc -eq 0 && "$(cat "$SBU/llama.cpp/build/bin/libggml.so")" == new-lib \
      && ! -e "$SBU/llama.cpp/build/bin.pre-update" ]]; then
  pass "negative control: a successful rebuild keeps the new engine and removes the snapshot"
else
  fail "successful rebuild (rc=$_rc): $_out"
fi

# A build/ configured under ANOTHER source path (a tree built by hand
# elsewhere — the rig, 2026-11-17) is wiped for a clean reconfigure. That
# wipe ran BEFORE the snapshot and took bin/ with it: the failed build that
# followed left no llama-server at all, "restored" notwithstanding.
printf 'old-bin\n' > "$SBU/llama.cpp/build/bin/llama-server"; chmod +x "$SBU/llama.cpp/build/bin/llama-server"
printf 'old-lib\n' > "$SBU/llama.cpp/build/bin/libggml.so"
printf 'CMAKE_HOME_DIRECTORY:INTERNAL=/somewhere/else/llama.cpp\n' > "$SBU/llama.cpp/build/CMakeCache.txt"
mkdir -p "$SBU/llama.cpp/build/CMakeFiles"; : > "$SBU/llama.cpp/build/CMakeFiles/stale"
cat > "$T/binu/cmake" <<STUB
#!/bin/bash
echo "cmake \$*" >> "\$OB_STUB_STATE/git.log"
if [[ " \$* " == *" --build "* ]]; then
  mkdir -p "$SBU/llama.cpp/build/bin"; printf 'new-lib\n' > "$SBU/llama.cpp/build/bin/libggml.so"
  exit 2
fi
exit 0
STUB
UPDB --llama --force
if [[ $_rc -ne 0 ]] && has "$_out" "wiping for a clean reconfigure" && has "$_out" "restored to the previous llama-server" \
   && [[ "$(cat "$SBU/llama.cpp/build/bin/llama-server" 2>&1)" == old-bin \
         && "$(cat "$SBU/llama.cpp/build/bin/libggml.so")" == old-lib \
         && ! -e "$SBU/llama.cpp/build/bin.pre-update" ]]; then
  pass "a stale build/ is wiped AFTER the bin/ snapshot: the failed build restores the previous llama-server"
else
  fail "stale build/ + failed rebuild (rc=$_rc, bin=$(ls "$SBU/llama.cpp/build/bin" 2>&1 | paste -sd' ')): $_out"
fi
if [[ ! -e "$SBU/llama.cpp/build/CMakeCache.txt" && ! -e "$SBU/llama.cpp/build/CMakeFiles/stale" ]]; then
  pass "…and the stale cache itself is gone (the wipe still happens)"
else
  fail "the stale CMakeCache.txt / CMakeFiles survived the wipe"
fi

# The build number: a shallow llama.cpp/ makes cmake's own count 1, and its
# UI target then fetches the assets of "b1". update.sh passes the number.
printf '#!/bin/bash\necho "cmake $*" >> "$OB_STUB_STATE/git.log"; exit 0\n' > "$T/binu/cmake"
printf '#!/bin/bash\n' > "$SBU/llama.cpp/build/bin/llama-server"; chmod +x "$SBU/llama.cpp/build/bin/llama-server"
export OB_LLAMA_BUILD_NUMBER=12359; UPDB --llama --force; unset OB_LLAMA_BUILD_NUMBER
if [[ $_rc -eq 0 ]] && grep -q -- "-DLLAMA_BUILD_NUMBER=12359 " "$T/state/git.log"; then
  pass "update.sh passes the known build number to cmake (-DLLAMA_BUILD_NUMBER)"
else
  fail "build number not passed (rc=$_rc): $(grep cmake "$T/state/git.log")"
fi
UPDB --llama --force
if [[ $_rc -eq 0 ]] && grep -q -- "-ULLAMA_BUILD_NUMBER " "$T/state/git.log" && has "$_out" "build" \
   && ! grep -q -- "-DLLAMA_BUILD_NUMBER" "$T/state/git.log"; then
  pass "negative control: unknown (no history, no tag) → -U, so an earlier configure's cached number cannot stick"
else
  fail "unknown build number (rc=$_rc): $(grep cmake "$T/state/git.log")"
fi

# ===========================================================================
echo ""
echo "update.sh --llama — moves the llama.cpp pin, and only to a built upstream commit:"
# ===========================================================================
# scripts/llama.cpp.ref is what bootstrap.sh checks out. --llama is the bump:
# it may rewrite the pin only to a commit that was just pulled from upstream
# AND produced a llama-server. The git stub keeps HEAD / FETCH_HEAD in files;
# a successful pull fast-forwards HEAD to "upstream".
_OLD="$(printf '1%.0s' {1..40})"; _NEW="$(printf '2%.0s' {1..40})"; _LOCAL="$(printf '3%.0s' {1..40})"
cat > "$T/binu/git" <<'STUB'
#!/bin/bash
S="$OB_STUB_STATE"
echo "git $*" >> "$S/git.log"
case " $* " in
  *" rev-parse --short HEAD "*) head -c 7 "$S/llama_head"; echo ;;
  *" rev-parse FETCH_HEAD "*)   cat "$S/llama_fetch_head" ;;
  *" rev-parse HEAD "*)         cat "$S/llama_head" ;;
  *" symbolic-ref "*)           [[ ! -f "$S/llama_detached" ]] || exit 1 ;;
  *" pull "*)
    if [[ -f "$S/llama_pull_fails" ]]; then echo "fatal: unable to access 'https://x/': Could not resolve host: x" >&2; exit 1; fi
    cp "$S/llama_upstream" "$S/llama_fetch_head"
    [[ -f "$S/llama_local_commit" ]] || cp "$S/llama_upstream" "$S/llama_head" ;;
esac
exit 0
STUB
chmod +x "$T/binu/git"
pin_now() { sed -n 's/^LLAMA_CPP_REF=//p' "$SBU/scripts/llama.cpp.ref"; }
pin_case() {             # pin_case [state-flag...] : reset to "pin + HEAD at OLD, upstream at NEW"
  rm -f "$T/state"/llama_*; local f
  echo "$_OLD" > "$T/state/llama_head"; echo "$_OLD" > "$T/state/llama_fetch_head"; echo "$_NEW" > "$T/state/llama_upstream"
  for f in "$@"; do : > "$T/state/$f"; done
  printf '# the pin\nLLAMA_CPP_REF=%s\n' "$_OLD" > "$SBU/scripts/llama.cpp.ref"
  printf '#!/bin/bash\n' > "$SBU/llama.cpp/build/bin/llama-server"; chmod +x "$SBU/llama.cpp/build/bin/llama-server"
}
# (the cmake stub in force is the last one above: every build SUCCEEDS)
pin_case; UPDB --llama
if [[ $_rc -eq 0 && "$(pin_now)" == "$_NEW" ]] && has "$_out" "pinned llama.cpp -> ${_NEW:0:12}" \
   && has "$(cat "$SBU/scripts/llama.cpp.ref")" "# the pin"; then
  pass "a pull that moved upstream AND rebuilt rewrites LLAMA_CPP_REF in place (the file's comments survive)"
else
  fail "pin not moved after a good update (rc=$_rc pin=$(pin_now)): $_out"
fi
UPDB --llama
if [[ $_rc -eq 0 && "$(pin_now)" == "$_NEW" ]] && ! has "$_out" "pinned llama.cpp ->"; then
  pass "negative control: already at the pin — nothing is rewritten or announced"
else
  fail "second run (rc=$_rc pin=$(pin_now)): $_out"
fi
# A moved engine under a serve script whose card peak was measured on the
# pinned build (the 5090 default): the bare/--llama run says so, loudly, with
# the re-measure step and the way back. Not when the engine did not move, and
# not for a serve script without a measured peak.
export OPENBEAST_SERVE_SCRIPT=serve-qwen4-35b-a3b-abl-mix33g.sh
pin_case; UPDB --llama
if [[ $_rc -eq 0 ]] && has "$_out" "MEASURED-PEAK PROFILE ON A NEW ENGINE" && has "$_out" "scripts/measure-vram.sh serve-qwen4-35b-a3b-abl-mix33g.sh" \
   && has "$_out" "scripts/engine.sh rollback llama" && has "$_out" "git -C llama.cpp checkout ${_OLD:0:7}"; then
  pass "llama.cpp moved under the 5090 default's measured peak: a loud warning with the re-measure and rollback steps"
else
  fail "measured-peak warning (rc=$_rc): $_out"
fi
UPDB --llama
if [[ $_rc -eq 0 ]] && ! has "$_out" "MEASURED-PEAK"; then
  pass "negative control: the engine did not move, no warning"
else
  fail "measured-peak warning without a move (rc=$_rc): $_out"
fi
export OPENBEAST_SERVE_SCRIPT=serve-qwen38-27b-uncensored-mtp-q5.sh
pin_case; UPDB --llama
if [[ $_rc -eq 0 ]] && has "$_out" "pinned llama.cpp -> ${_NEW:0:12}" && ! has "$_out" "MEASURED-PEAK"; then
  pass "negative control: a serve script with no measured peak gets no warning"
else
  fail "measured-peak warning for another serve script (rc=$_rc): $_out"
fi
unset OPENBEAST_SERVE_SCRIPT
# The rebuild fails: the engine rolls back, and the pin must not name a commit
# that never produced a llama-server.
cat > "$T/binu/cmake" <<STUB
#!/bin/bash
[[ " \$* " == *" --build "* ]] && exit 2
exit 0
STUB
pin_case; UPDB --llama
if [[ $_rc -ne 0 && "$(pin_now)" == "$_OLD" ]]; then
  pass "a failed rebuild leaves the pin where it was"
else
  fail "pin after a failed rebuild (rc=$_rc pin=$(pin_now)): $_out"
fi
cat > "$T/binu/cmake" <<STUB
#!/bin/bash
if [[ " \$* " == *" --build "* ]]; then
  printf '#!/bin/bash\n# new-bin\n' > "$SBU/llama.cpp/build/bin/llama-server"; chmod +x "$SBU/llama.cpp/build/bin/llama-server"
fi
exit 0
STUB
# A hand-pinned (detached) checkout is rebuilt as-is and is not upstream's tip.
pin_case llama_detached; UPDB --llama --force
if [[ $_rc -eq 0 && "$(pin_now)" == "$_OLD" && "$(pulls)" == 0 ]]; then
  pass "a detached HEAD (the user's own pin) is built as-is and never written into the pin file"
else
  fail "detached HEAD (rc=$_rc pin=$(pin_now) pulls=$(pulls)): $_out"
fi
# The remote is unreachable: what gets rebuilt is whatever was checked out.
pin_case llama_pull_fails; echo "$_LOCAL" > "$T/state/llama_head"; UPDB --llama --force
if [[ $_rc -eq 0 && "$(pin_now)" == "$_OLD" ]] && has "$_out" "NOT a local problem"; then
  pass "an unreachable remote rebuilds the checked-out revision and does not pin it"
else
  fail "unreachable remote (rc=$_rc pin=$(pin_now)): $_out"
fi
# Local commits on top of upstream: `pull --ff-only` says "up to date" (rc 0).
pin_case llama_local_commit; echo "$_LOCAL" > "$T/state/llama_head"; UPDB --llama --force
if [[ $_rc -eq 0 && "$(pin_now)" == "$_OLD" ]] && has "$_out" "was NOT moved"; then
  pass "a HEAD that is not the commit just pulled (local commits) is never pinned, and it says so"
else
  fail "local commit (rc=$_rc pin=$(pin_now)): $_out"
fi
# A detached HEAD WITHOUT --force: no pull means the revision "has not moved",
# so an already-built tree is not rebuilt. The message must say so (it used to
# promise "building as-is", and docs/UPDATING.md's rollback relied on that).
rebuilt() { grep -q 'new-bin' "$SBU/llama.cpp/build/bin/llama-server"; }
pin_case llama_detached; UPDB --llama
if [[ $_rc -eq 0 && "$(pulls)" == 0 ]] && ! rebuilt && has "$_out" "pass --force to rebuild this revision" \
   && ! has "$_out" "building as-is"; then
  pass "a detached HEAD without --force does not rebuild a built tree, and says --force is how"
else
  fail "detached HEAD without --force (rc=$_rc pulls=$(pulls)): $_out"
fi
pin_case llama_detached; rm -f "$SBU/llama.cpp/build/bin/llama-server"; UPDB --llama
if [[ $_rc -eq 0 ]] && rebuilt && has "$_out" "building as-is"; then
  pass "negative control: a detached HEAD with no llama-server yet is built as-is"
else
  fail "detached HEAD, binary missing (rc=$_rc): $_out"
fi
# A SOURCE SNAPSHOT (offline bundle: llama.cpp/ with no .git) is reported and
# rebuilt on request, and does not stop the other components.
mv "$SBU/llama.cpp/.git" "$SBU/llama.cpp/.git.off"; : > "$SBU/llama.cpp/CMakeLists.txt"
pin_case; UPDB --llama --check
if [[ $_rc -eq 0 ]] && has "$_out" "source snapshot, no git history" && has "$_out" "Done"; then
  pass "--check on a source snapshot reports it and goes on"
else
  fail "--check on a snapshot (rc=$_rc): $_out"
fi
pin_case; UPDB --llama
if [[ $_rc -eq 0 && "$(pulls)" == 0 && "$(pin_now)" == "$_OLD" ]] && ! rebuilt && has "$_out" "--llama --force to rebuild"; then
  pass "a built source snapshot is left alone without --force (no pull, no pin move)"
else
  fail "snapshot without --force (rc=$_rc pulls=$(pulls) pin=$(pin_now)): $_out"
fi
pin_case; UPDB --llama --force
if [[ $_rc -eq 0 && "$(pulls)" == 0 && "$(pin_now)" == "$_OLD" ]] && rebuilt; then
  pass "--force rebuilds a source snapshot without a pull"
else
  fail "snapshot with --force (rc=$_rc pulls=$(pulls) pin=$(pin_now)): $_out"
fi
rm -f "$SBU/llama.cpp/CMakeLists.txt"
pin_case; UPDB --llama
if [[ $_rc -ne 0 ]] && has "$_out" "is not a git clone"; then
  pass "negative control: no .git and no source still stops with the bootstrap advice"
else
  fail "no source at all (rc=$_rc): $_out"
fi
mv "$SBU/llama.cpp/.git.off" "$SBU/llama.cpp/.git"
rm -f "$T/state"/llama_*

# ===========================================================================
echo ""
echo "update.sh --images — a bundle-installed compose is re-pinned, never silently skipped:"
# ===========================================================================
D_OW="sha256:$(printf 'a%.0s' $(seq 1 64))"
D_SX="sha256:$(printf 'b%.0s' $(seq 1 64))"
cat > "$T/binu/docker" <<STUB
#!/bin/bash
echo "docker \$*" >> "\$OB_STUB_STATE/docker.log"
case "\$1" in
  pull) exit 0 ;;
  inspect)
    case "\${@: -1}" in
      ghcr.io/open-webui/open-webui:main) echo "ghcr.io/open-webui/open-webui@$D_OW" ;;
      searxng/searxng:latest)             echo "searxng/searxng@$D_SX" ;;
    esac ;;
  compose) exit 0 ;;      # 'ps --status running' prints nothing: stack down
esac
exit 0
STUB
chmod +x "$T/binu/docker"
ORIG_OW="ghcr.io/open-webui/open-webui:main@sha256:$(printf '1%.0s' $(seq 1 64))"
ORIG_SX="searxng/searxng:latest@sha256:$(printf '2%.0s' $(seq 1 64))"
compose_with() {  # compose_with <open-webui image> <searxng image>
  printf 'services:\n  open-webui:\n    # the chat UI\n    image: %s\n    restart: unless-stopped\n  searxng:\n    image: %s\n' "$1" "$2"
}
# After bundle.sh install: content IDs in compose, the original kept aside.
compose_with "sha256:$(printf '3%.0s' $(seq 1 64))" "sha256:$(printf '4%.0s' $(seq 1 64))" > "$SBU/docker-compose.yml"
compose_with "$ORIG_OW" "$ORIG_SX" > "$SBU/docker-compose.yml.pre-bundle"
UPD --images
if [[ $_rc -eq 0 ]] \
   && grep -qx "    image: ghcr.io/open-webui/open-webui:main@$D_OW" "$SBU/docker-compose.yml" \
   && grep -qx "    image: searxng/searxng:latest@$D_SX" "$SBU/docker-compose.yml" \
   && grep -qx '    # the chat UI' "$SBU/docker-compose.yml" && has "$_out" "re-pinned 'open-webui'"; then
  pass "a bundle content ID is re-pinned to the freshly pulled registry digest (by service, comments kept)"
else
  fail "bundle compose after --images (rc=$_rc): $(tr '\n' '|' < "$SBU/docker-compose.yml") :: $_out"
fi
# No .pre-bundle to say which service is which: must be LOUD, never "done".
compose_with "sha256:$(printf '3%.0s' $(seq 1 64))" "sha256:$(printf '4%.0s' $(seq 1 64))" > "$SBU/docker-compose.yml"
rm -f "$SBU/docker-compose.yml.pre-bundle"
cp "$SBU/docker-compose.yml" "$T/state/compose.before"
UPD --images
if has "$_out" "NOT" && has "$_out" "updated" && ! has "$_out" "new images take effect on next" \
   && cmp -s "$SBU/docker-compose.yml" "$T/state/compose.before"; then
  pass "an unpinnable image line is warned about, and the run no longer claims the update took"
else
  fail "unpinnable compose (rc=$_rc): $_out"
fi
# NEGATIVE CONTROL: an ordinary digest-pinned compose bumps as it always did.
compose_with "$ORIG_OW" "$ORIG_SX" > "$SBU/docker-compose.yml"
UPD --images
if [[ $_rc -eq 0 ]] && grep -qx "    image: ghcr.io/open-webui/open-webui:main@$D_OW" "$SBU/docker-compose.yml" \
   && has "$_out" "new images take effect on next" && ! has "$_out" "re-pinned"; then
  pass "negative control: a registry-pinned compose is bumped exactly as before"
else
  fail "normal compose (rc=$_rc): $_out"
fi

# ===========================================================================
echo ""
echo "Summary: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
