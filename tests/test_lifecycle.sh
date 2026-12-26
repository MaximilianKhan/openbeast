#!/bin/bash
# Stack lifecycle tests: start.sh / stop.sh / healthcheck.sh / doctor.sh /
# ext.sh and the libs they share (lib/net.sh, lib/proc.sh). The 2026-09-29
# review's "lifecycle" findings, each pinned by a case that FAILS on the old
# code.
#
# Same rules as tests/test_scripts.sh: no GPU, no docker, no network, no real
# stack. Everything that would touch one is a stub on PATH or a throwaway
# HTTP server on an ephemeral loopback port; every process this file starts
# exits on its own or is reaped by the EXIT trap. Never `pkill -f` here: the
# harness's own command line would match.
#
# GNU/Linux userland: GNU timeout, the 127/8 loopback aliases ($_LO is a
# random 127.x.y.z, which macOS does not route) and, for the SIGINT case,
# `env --default-signal` (GNU coreutils >= 8.31). Run it on the rig or a
# Spark; on macOS it prints SKIP and exits 0 (tests/run_tests.sh: NOT RUN).
# Sandboxes a later case reads, or that reused a name an earlier case had,
# have their own variable (_DEPS_DIR, _DPORT_DIR, _LINT_DIR, _PYDEPS_DIR,
# _RESTART_DIR), so moving one section cannot re-point another.
#
# Usage: bash tests/test_lifecycle.sh

set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "$REPO_DIR/tests/lib/skip.sh"   # ob_skip / ob_skip_env / ob_skip_suite (CI=true, --strict)
source "$REPO_DIR/tests/lib/portable.sh"   # _mode (stat -c || stat -f)
[[ "$(uname -s)" == Linux ]] \
  || ob_skip_suite_env "needs the GNU/Linux userland (127/8 loopback aliases, GNU timeout); run it on the rig"
command -v timeout >/dev/null 2>&1 || ob_skip_suite "needs GNU timeout (coreutils)"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }

# No `.` or other ERE metacharacter in the path: the pkill guard below
# recognises sandbox-anchored patterns by the literal path.
_T="$(mktemp -d "${TMPDIR:-/tmp}/oblifecycleXXXXXX")"
_PIDS=""
cleanup() {
  local p
  for p in $_PIDS; do kill "$p" 2>/dev/null || true; done
  rm -rf "$_T"
}
trap cleanup EXIT

# A sandbox copy of the repo's scripts: the scripts under test resolve
# everything relative to their own location, so a copy runs against a .run/
# and an openbeast.conf that belong to this test and nothing else.
_sandbox() { # _sandbox <dir>
  local d="$1"
  mkdir -p "$d/scripts/lib" "$d/.run" "$d/bin" "$d/home" "$d/extensions"
  cp "$REPO_DIR/start.sh" "$REPO_DIR/stop.sh" "$d/"
  cp "$REPO_DIR/scripts/healthcheck.sh" "$REPO_DIR/scripts/doctor.sh" \
     "$REPO_DIR/scripts/ext.sh" "$d/scripts/"
  cp "$REPO_DIR"/scripts/lib/*.sh "$d/scripts/lib/"
  : > "$d/openbeast.conf"
  # Every host tool that could reach the real machine answers "not here".
  local c
  for c in curl docker tailscale nvidia-smi sudo systemctl systemd-run smartctl; do
    printf '#!/bin/bash\nexit 1\n' > "$d/bin/$c"; chmod +x "$d/bin/$c"
  done
  # pkill/pgrep reach the REAL process table. Let through only patterns
  # anchored inside this sandbox (stop.sh once carried an unanchored legacy
  # `pkill -f "mcpo --port"`, which must never run against the host).
  for c in pkill pgrep; do
    printf '#!/bin/bash\nfor a in "$@"; do [[ "$a" == *%s* ]] && exec /usr/bin/%s "$@"; done\nexit 1\n' \
      "$d" "$c" > "$d/bin/$c"
    chmod +x "$d/bin/$c"
  done
}
# Run a sandbox script with a clean environment and the stubs first on PATH.
_run() { # _run <dir> <script> [args...]   (extra env via RUN_ENV array)
  local d="$1"; shift
  env -i HOME="$d/home" PATH="$d/bin:/usr/bin:/bin" ${RUN_ENV[@]+"${RUN_ENV[@]}"} \
    bash "$@" 2>&1 || true
}
RUN_ENV=()

# ---------------------------------------------------------------------------
echo "=== Lifecycle tests ==="
echo ""
echo "lib/net.sh — one BIND_HOST -> probe-host mapping:"
_ph() { bash -c "source '$REPO_DIR/scripts/lib/net.sh'; ob_probe_host \"\$1\"" _ "$1"; }
while IFS='|' read -r _in _want; do
  _got="$(_ph "$_in")"
  if [[ "$_got" == "$_want" ]]; then
    pass "ob_probe_host '$_in' -> '$_want'"
  else
    fail "ob_probe_host '$_in' gave '$_got', want '$_want'"
  fi
done <<'CASES'
127.0.0.1|127.0.0.1
0.0.0.0|127.0.0.1
|127.0.0.1
localhost|127.0.0.1
::|[::1]
[::]|[::1]
::1|[::1]
fd7a:115c:a1e0::5|[fd7a:115c:a1e0::5]
[fd7a:115c:a1e0::5]|[fd7a:115c:a1e0::5]
192.168.1.50|192.168.1.50
127.0.0.2|127.0.0.2
CASES
_NA="$(bash -c "set -- keep these; source '$REPO_DIR/scripts/lib/net.sh'; echo \"\$*\"")"
[[ "$_NA" == "keep these" ]] && pass "sourcing lib/net.sh leaves \$@ alone" \
  || fail "sourcing lib/net.sh clobbered \$@: '$_NA'"

# No script keeps a private copy of the mapping (that is how they drifted).
for _f in start.sh scripts/doctor.sh scripts/healthcheck.sh; do
  if grep -qE 'case "\$(BIND_HOST|CHAT_HEALTH_HOST|_chat_host)"' "$REPO_DIR/$_f"; then
    fail "$_f still carries its own BIND_HOST case instead of ob_probe_host"
  elif grep -q 'ob_probe_host' "$REPO_DIR/$_f"; then
    pass "$_f derives its probe host from lib/net.sh"
  else
    fail "$_f does not use ob_probe_host"
  fi
done

# doctor.sh, run for real: which URLs does it ask for?
echo ""
echo "doctor.sh probes (stubbed curl records every URL):"
_D="$_T/doctor"; _sandbox "$_D"
printf '#!/bin/bash\nfor a in "$@"; do [[ "$a" == http* ]] && echo "$a" >> "$CURL_LOG"; done\nexit 1\n' > "$_D/bin/curl"
_doctor_urls() { # _doctor_urls <conf-lines...> -> prints the URL log
  printf '%s\n' "$@" > "$_D/openbeast.conf"
  : > "$_D/curl.log"
  RUN_ENV=(CURL_LOG="$_D/curl.log")
  _run "$_D" "$_D/scripts/doctor.sh" >/dev/null
  RUN_ENV=()
  cat "$_D/curl.log"
}
_U="$(_doctor_urls 'BIND_HOST=::')"
if grep -q '^http://\[::1\]:8080/health' <<< "$_U" && ! grep -q ':::' <<< "$_U"; then
  pass "BIND_HOST=:: -> doctor probes http://[::1]:8080 (was http://:::8080, curl rc=3)"
else
  fail "doctor with BIND_HOST=:: built: $(tr '\n' ' ' <<< "$_U")"
fi
_U="$(_doctor_urls 'BIND_HOST=192.0.2.9' 'BEAST_CHAT=true')"
if grep -q '^http://127.0.0.1:3003/api/chat/health' <<< "$_U" \
   && ! grep -q '^http://192.0.2.9:3003' <<< "$_U"; then
  pass "doctor probes beast-chat on OPENBEAST_CHAT_BIND (loopback), not a LAN BIND_HOST"
else
  fail "doctor probed beast-chat at: $(grep 3003 <<< "$_U" | tr '\n' ' ')"
fi
if grep -q '^http://192.0.2.9:8080/health' <<< "$_U"; then
  pass "…while the core services are still probed on BIND_HOST (control)"
else
  fail "doctor stopped probing llama on BIND_HOST: $(tr '\n' ' ' <<< "$_U")"
fi

# lifecycle-6: with a specific-address BIND_HOST the services refuse
# localhost, which is exactly what Open WebUI dials. Every probe that follows
# BIND_HOST reads green; doctor must dial what the frontend dials.
# This curl answers ONLY URLs matching $CURL_OK (a server bound to one address).
cat > "$_D/bin/curl" <<'SH'
#!/bin/bash
url=""; w=0
for a in "$@"; do [[ "$a" == http* ]] && url="$a"; [[ "$a" == "%{http_code}" ]] && w=1; done
echo "$url" >> "$CURL_LOG"
if [[ -n "${CURL_OK:-}" && "$url" =~ $CURL_OK ]]; then
  [[ $w -eq 1 ]] && { printf '200'; exit 0; }
  printf '{"status":"ok"}'; exit 0
fi
[[ $w -eq 1 ]] && printf '000'
exit 7
SH
chmod +x "$_D/bin/curl"
_doctor_out() { # _doctor_out <CURL_OK-regex> <conf-lines...>
  local ok="$1"; shift
  printf '%s\n' "$@" > "$_D/openbeast.conf"
  RUN_ENV=(CURL_LOG="$_D/curl.log" CURL_OK="$ok")
  _run "$_D" "$_D/scripts/doctor.sh"
  RUN_ENV=()
}
# Round 2 closed the conf.sh half: OPENBEAST_MODEL_URL (what compose hands
# Open WebUI) now follows the probe host, so on a LAN BIND_HOST the frontend
# dials the address llama binds and doctor's endpoint row stays quiet —
# while it still dials OPENBEAST_MODEL_URL, not a URL of its own.
_O="$(_doctor_out '^http://192\.0\.2\.9:' 'BIND_HOST=192.0.2.9')"
if ! grep -q "model endpoint" <<< "$_O" && grep -q '^http://192.0.2.9:8080/v1/models' "$_D/curl.log"; then
  pass "on a LAN BIND_HOST, WebUI's model URL is http://192.0.2.9:8080/v1 — doctor dials it and it answers"
else
  fail "doctor on a LAN BIND_HOST: $(grep -iE 'llama|model endpoint' <<< "$_O" | tr '\n' ' ') :: $(grep models "$_D/curl.log" | tr '\n' ' ')"
fi
# Negative control: a server that answers ONLY its LAN address, while the
# frontend URL points elsewhere (the router, which hard-binds loopback, is
# down) is still a FAIL.
_O="$(_doctor_out '^http://192\.0\.2\.9:' 'BIND_HOST=192.0.2.9' 'AGENT_ROUTER=true')"
if grep -q "model endpoint (http://localhost:8088/v1)" <<< "$_O"; then
  pass "…and a frontend URL that refuses connections (router down) still FAILs (control)"
else
  fail "doctor missed an unreachable frontend model URL: $(grep -iE 'model endpoint' <<< "$_O" | tr '\n' ' ')"
fi
# ops F5: with the router on, that endpoint IS the router — say so, and name
# the repair healthcheck.sh now really has (it had no router branch, so the
# old "check the router: healthcheck.sh --restart" did nothing). On a LAN
# BIND_HOST the row used to blame the bind, which the router never follows.
if grep -q "is the agent router, and it is not answering" <<< "$_O" \
   && grep -A1 "is the agent router" <<< "$_O" | grep -qF "fix: ./scripts/healthcheck.sh --restart (relaunches the router)" \
   && ! grep -q "refuses connections: services bind only" <<< "$_O"; then
  pass "…named as a dead agent router, with the healthcheck --restart that now relaunches it"
else
  fail "doctor's router advice: $(grep -A1 -iE 'model endpoint' <<< "$_O" | tr '\n' ' ')"
fi
if grep -qE '^# Agent-spawn router' "$REPO_DIR/scripts/healthcheck.sh" \
   && grep -q 'agents/router.py" >>"\$_rt_log"' "$REPO_DIR/scripts/healthcheck.sh"; then
  pass "…and healthcheck.sh has the router branch that advice depends on (run in test_hydra_instinct_wiring.sh)"
else
  fail "doctor sends the operator to healthcheck.sh --restart, which has no router branch"
fi
_O="$(_doctor_out '^http://(127\.0\.0\.1|localhost):' 'BIND_HOST=127.0.0.1')"
if grep -q "llama.cpp server (:8080)" <<< "$_O" && ! grep -q "model endpoint" <<< "$_O"; then
  pass "…and stays quiet on a loopback rig where the frontend reaches the model (control)"
else
  fail "doctor flagged a reachable model endpoint: $(grep -iE 'llama|model endpoint' <<< "$_O" | tr '\n' ' ')"
fi
# The inter-service upstreams follow the probe host too.
if grep -qE 'OPENBEAST_(LLAMA_UPSTREAM|MCPO_URL)="http://127\.0\.0\.1' "$REPO_DIR/start.sh" "$REPO_DIR/scripts/healthcheck.sh"; then
  fail "router/beast-gate upstreams are still hardcoded to 127.0.0.1 (a specific BIND_HOST refuses it)"
else
  pass "router/beast-gate upstreams follow BIND_HOST's probe host"
fi

# ---------------------------------------------------------------------------
# lifecycle-1: a model is healthy when /health says so — not when it binds.
# llama-server binds before it loads and answers 503 "Loading model" for the
# whole load; `curl -s` exits 0 on that 503. The stub below is a real HTTP
# server on an ephemeral port that behaves the same way.
# ---------------------------------------------------------------------------
echo ""
echo "start.sh model readiness + rollback (stub llama-server, real HTTP):"
_L="$_T/load"; mkdir -p "$_L/scripts" "$_L/.run"
cat > "$_L/scripts/stub_llama.py" <<'PY'
import http.server, json, sys, threading, time, os
mode, port = sys.argv[1], int(sys.argv[2])
host = os.environ.get("STUB_HOST", "127.0.0.1")
t0 = time.time()
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        ok = mode == "ok"
        body = json.dumps({"status": "ok"} if ok else
                          {"error": {"code": 503, "message": "Loading model"}}).encode()
        self.send_response(200 if ok else 503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
srv = http.server.HTTPServer((host, port), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
# loading-then-die: the OOM-mid-load shape. Everything else has a hard
# lifetime so nothing outlives the test even if the harness is killed.
life = {"loading-then-die": 3, "ok": 20, "loading-forever": 60}[mode]
time.sleep(life)
os._exit(1 if mode != "ok" else 0)
PY
for _m in loading-then-die ok loading-forever; do
  _n="serve-${_m}.sh"
  printf '#!/bin/bash\nexec python3 "$(dirname "$0")/stub_llama.py" %s "$STUB_PORT" >/dev/null 2>&1\n' "$_m" > "$_L/scripts/$_n"
  chmod +x "$_L/scripts/$_n"
done
# The functions under test, lifted out of start.sh verbatim.
{
  echo 'set -euo pipefail'
  echo "source '$REPO_DIR/scripts/lib/net.sh'"
  echo "source '$REPO_DIR/scripts/lib/portown.sh'"
  echo 'SCRIPT_DIR="$SANDBOX"; RUN_DIR="$SANDBOX/.run"'
  echo 'HEALTH_HOST=127.0.0.1; LLAMA_BASE="http://127.0.0.1:$STUB_PORT"; LLAMA_PORT="$STUB_PORT"'
  echo 'LLAMA_LOAD_GRACE="${OPENBEAST_LLAMA_LOAD_GRACE:-900}"'
  echo 'reconfigure_webui_for_model() { :; }'
  echo 'LLAMA_PID=""'
  # (_port_busy & co. arrived with the 2026-10-09 review; absent on an older
  # start.sh, where sed simply prints nothing for them.)
  for _fn in _port_busy _port_holder _port_refuse launch_llama _llama_port_ours \
             wait_llama_health record_last_good launch_and_wait; do
    sed -n "/^${_fn}() {/,/^}/p" "$REPO_DIR/start.sh"
  done
  echo 'rc=0; launch_and_wait || rc=$?'
  echo 'echo "RC=$rc SERVING=$SERVE_SCRIPT LASTGOOD=$(cat "$RUN_DIR/last-good-serve-script" 2>/dev/null) FAIL=${LLAMA_FAIL:-} PID=$LLAMA_PID"'
} > "$_L/harness.sh"
_free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
# [foreign]: somebody ELSE's healthy server on the same port — "pre" is up
# before the launch, "late" binds one second after it (the bind race).
_launch_case() { # _launch_case <serve-script> <last-good or ""> [grace] [foreign] -> result line
  local port; port="$(_free_port)"
  rm -f "$_L/.run/last-good-serve-script"
  [[ -n "$2" ]] && echo "$2" > "$_L/.run/last-good-serve-script"
  case "${4:-}" in
    pre)  python3 "$_L/scripts/stub_llama.py" ok "$port" >/dev/null 2>&1 & _PIDS="$_PIDS $!"
          for _ in 1 2 3 4 5 6 7 8 9 10; do
            (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null && break; sleep 0.2
          done ;;
    late) ( sleep 1; exec python3 "$_L/scripts/stub_llama.py" ok "$port" >/dev/null 2>&1 ) & _PIDS="$_PIDS $!" ;;
  esac
  SANDBOX="$_L" STUB_PORT="$port" SERVE_SCRIPT="$1" MODEL_ROLLBACK=true LLAMA_RELAUNCH="${_RELAUNCH:-0}" \
    OPENBEAST_LLAMA_LOAD_GRACE="${3:-900}" \
    timeout 40 bash "$_L/harness.sh" > "$_L/out" 2>&1 || true
  local line; line="$(grep '^RC=' "$_L/out" || echo "RC=hung $(tail -n 2 "$_L/out" | tr '\n' ' ')")"
  # Reap whatever stub is still up (by its recorded pid, never a pattern).
  local p="${line##*PID=}"; [[ "$p" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $p"
  echo "$line"
}
_R="$(_launch_case serve-loading-then-die.sh serve-ok.sh)"
if [[ "$_R" == "RC=0 SERVING=serve-ok.sh LASTGOOD=serve-ok.sh "* ]]; then
  pass "a model that 503s 'Loading model' then dies is NOT recorded last-good; rollback serves the real last-good"
else
  fail "load-then-die was treated as healthy (MODEL_ROLLBACK dead, last-good overwritten): $_R"
fi
_T0=$SECONDS
_R="$(_launch_case serve-loading-forever.sh "" 2)"
_WEDGED="${_R##*PID=}"
if [[ "$_R" == "RC=1 "* ]] && (( SECONDS - _T0 < 35 )); then
  pass "a load wedged on 'Loading model' fails after OPENBEAST_LLAMA_LOAD_GRACE (was: waited forever)"
else
  fail "wedged load did not fail at the grace: $_R"
fi
if [[ "$_WEDGED" =~ ^[0-9]+$ ]] && ! kill -0 "$_WEDGED" 2>/dev/null; then
  pass "…and the wedged server is stopped, freeing the port/VRAM for a rollback"
else
  fail "the wedged llama-server (pid $_WEDGED) was left running past the grace"
fi
_R="$(_launch_case serve-ok.sh "")"
if [[ "$_R" == "RC=0 SERVING=serve-ok.sh LASTGOOD=serve-ok.sh "* ]]; then
  pass "a model answering 200 {\"status\":\"ok\"} is healthy and recorded last-good (control)"
else
  fail "a healthy stub was not accepted: $_R"
fi
# ops F1 (2026-10-09): READY also means OURS. A healthy server that is not
# the one this start launched — a campaign's llama-server on the same port —
# used to make a start whose own server died on the bind report "ready".
printf '#!/bin/bash\necho launched >> "%s/launched.log"\nexit 1\n' "$_L" > "$_L/scripts/serve-die.sh"
printf '#!/bin/bash\nexec sleep 5\n' > "$_L/scripts/serve-sleeper.sh"
chmod +x "$_L/scripts/serve-die.sh" "$_L/scripts/serve-sleeper.sh"
rm -f "$_L/launched.log"
_R="$(_launch_case serve-die.sh "" 900 pre)"
if [[ "$_R" == "RC=1 SERVING=serve-die.sh LASTGOOD= FAIL=port "* && ! -e "$_L/launched.log" ]] \
   && grep -q "is already in use by pid" "$_L/out"; then
  pass "a foreign server already on the port: nothing is launched, not 'ready', not last-good, and the holder is named"
else
  fail "a foreign llama-server was accepted as ours: $_R :: $(tr '\n' ' ' < "$_L/out")"
fi
# ux UX-08: serve.sh exits 4 for a weight that is not on disk, having named
# the file and the fetch command. A start must show that, not load some
# other model in its place.
printf '#!/bin/bash\necho "Error: weight not downloaded: /w/x.gguf" >&2\nexit 4\n' > "$_L/scripts/serve-noweight.sh"
chmod +x "$_L/scripts/serve-noweight.sh"
_R="$(_launch_case serve-noweight.sh serve-ok.sh)"
if [[ "$_R" == "RC=1 SERVING=serve-noweight.sh LASTGOOD=serve-ok.sh FAIL=weight "* ]] \
   && grep -q "Not rolling back to another model" "$_L/out"; then
  pass "a missing weight (serve.sh exit 4) is not answered by rolling back to a different model"
else
  fail "a missing weight was rolled back past: $_R :: $(tr '\n' ' ' < "$_L/out")"
fi
_R="$(_RELAUNCH=1 _launch_case serve-noweight.sh serve-ok.sh)"
if [[ "$_R" == "RC=0 SERVING=serve-ok.sh LASTGOOD=serve-ok.sh "* ]] && grep -q "is no longer on disk" "$_L/out"; then
  pass "…except in the supervisor's unattended relaunch, which falls back and says the weight is gone"
else
  fail "the relaunch path did not fall back from a vanished weight: $_R :: $(tr '\n' ' ' < "$_L/out")"
fi
# serve.sh exits 3 for a WEIGHT_ENFORCE=strict refusal. With a healthy
# last-good on record and MODEL_ROLLBACK on, the start must still fail: a
# rollback here serves a model the operator did not configure, which is what
# strict exists to stop. (test_scripts.sh only grepped start.sh for the words.)
printf '#!/bin/bash\necho "weight rejected by the registry" >&2\nexit 3\n' > "$_L/scripts/serve-refused.sh"
chmod +x "$_L/scripts/serve-refused.sh"
_R="$(_launch_case serve-refused.sh serve-ok.sh)"
if [[ "$_R" == "RC=1 SERVING=serve-refused.sh LASTGOOD=serve-ok.sh FAIL=refused "* ]] \
   && grep -q "Refusing to roll back: 'serve-refused.sh' was refused by serve.sh" "$_L/out"; then
  pass "a strict weight refusal (serve.sh exit 3) is NOT rolled back past, even with a last-good and MODEL_ROLLBACK=true"
else
  fail "a weight-registry refusal was rolled back past: $_R :: $(tr '\n' ' ' < "$_L/out")"
fi
# control: the same last-good IS used when the model merely crashes (exit 1)
printf '#!/bin/bash\nexit 1\n' > "$_L/scripts/serve-crash.sh"; chmod +x "$_L/scripts/serve-crash.sh"
_R="$(_launch_case serve-crash.sh serve-ok.sh)"
[[ "$_R" == "RC=0 SERVING=serve-ok.sh LASTGOOD=serve-ok.sh "* ]] \
  && pass "…while an ordinary crash (exit 1) does roll back to it (control)" \
  || fail "an ordinary crash did not roll back: $_R :: $(tr '\n' ' ' < "$_L/out")"
# engine-serve.sh (a managed non-llama engine) is never a last-good: it exits
# 2 under INFERENCE_BACKEND=llama, so recording it lost the real rollback.
cp "$_L/scripts/serve-ok.sh" "$_L/scripts/engine-serve.sh"
_R="$(_launch_case engine-serve.sh serve-ok.sh)"
[[ "$_R" == "RC=0 SERVING=engine-serve.sh LASTGOOD=serve-ok.sh "* ]] \
  && pass "a healthy managed-engine launch (engine-serve.sh) does not overwrite the last-good serve script" \
  || fail "engine-serve.sh was recorded as last-good: $_R :: $(tr '\n' ' ' < "$_L/out")"
rm -f "$_L/.run/serve-script"
_R="$(_launch_case serve-crash.sh engine-serve.sh)"
if [[ "$_R" == "RC=1 SERVING=serve-crash.sh LASTGOOD=engine-serve.sh "* ]] \
   && ! grep -q "Rollback:" "$_L/out" && ! grep -qx "engine-serve.sh" "$_L/.run/serve-script" 2>/dev/null; then
  pass "…and a last-good file that already names engine-serve.sh is not rolled back to"
else
  fail "rolled back to engine-serve.sh: $_R :: $(tr '\n' ' ' < "$_L/out")"
fi
# A rollback that does not serve either leaves the record on the configured script.
cp "$_L/scripts/serve-crash.sh" "$_L/scripts/serve-crash2.sh"
_R="$(_launch_case serve-crash.sh serve-crash2.sh)"
if [[ "$_R" == "RC=1 SERVING=serve-crash.sh "* ]] && grep -q "Rollback:" "$_L/out" \
   && grep -qx "serve-crash.sh" "$_L/.run/serve-script"; then
  pass "a rollback that fails too puts .run/serve-script back on the configured script"
else
  fail "failed rollback left the record on the tried script: $_R serve-script=$(cat "$_L/.run/serve-script" 2>/dev/null) :: $(tr '\n' ' ' < "$_L/out")"
fi
_R="$(_launch_case serve-sleeper.sh "" 900 late)"
if [[ "$_R" == "RC=1 SERVING=serve-sleeper.sh LASTGOOD= "* ]] && grep -q "not the one this stack launched" "$_L/out"; then
  pass "a foreign server that wins the bind race is not ours either: our child must HOLD the listener"
else
  fail "health from a server we did not launch counted as ready: $_R :: $(tr '\n' ' ' < "$_L/out")"
fi
for _p in $_PIDS; do kill "$_p" 2>/dev/null || true; done
# The -d launcher's readiness probe uses the same helper, not `curl -s`.
if grep -q 'curl -s -m 2 "http://$HEALTH_HOST:8080/health"' "$REPO_DIR/start.sh"; then
  fail "start.sh -d still treats any /health answer (a 503 included) as ready"
else
  pass "start.sh -d readiness requires ob_llama_ready, not any /health answer"
fi

# ---------------------------------------------------------------------------
# lifecycle-11 / lifecycle-5 / extensions-client-5: a pidfile is a number on
# disk, and .run/ survives a reboot. What it names must be the process that
# was RECORDED, not merely something alive whose command line looks right.
# ---------------------------------------------------------------------------
echo ""
echo "Recorded pids are identities (supervisor + extensions):"
_P="$_T/pids"; _sandbox "$_P"
# A stranger that merely MENTIONS start.sh — another project's dev server.
bash -c 'exec -a "bash /home/someone/proj2/start.sh" sleep 300' & _STRANGER=$!; _PIDS="$_PIDS $!"
sleep 0.3
_proc() { bash -c "source '$REPO_DIR/scripts/lib/proc.sh'; $1"; }
echo "$_STRANGER" > "$_P/.run/supervisor.pid"; echo "1" > "$_P/.run/supervisor.start"
if _proc "ob_recorded_pid_ours '$_P/.run/supervisor.pid' 'start\\.sh'"; then
  fail "a recycled pid running some other start.sh passed as our supervisor"
else
  pass "a recycled pid whose command line mentions start.sh is NOT our supervisor"
fi
_proc "ob_pid_record '$_P/.run/supervisor.pid' $_STRANGER"
if _proc "ob_recorded_pid_ours '$_P/.run/supervisor.pid' 'start\\.sh'"; then
  pass "…while the process actually recorded (pid + start time) is (control)"
else
  fail "ob_recorded_pid_ours rejected the very process ob_pid_record wrote"
fi
# stop.sh, run for real: it must not SIGTERM (then SIGKILL) the stranger.
echo "$_STRANGER" > "$_P/.run/supervisor.pid"; echo "1" > "$_P/.run/supervisor.start"
# An extension whose recorded pid is ALSO the stranger (no sidecar: the old
# format, so only the path fallback can judge it), plus a real extension
# process whose record was lost — the orphan the path sweep exists for.
mkdir -p "$_P/extensions/fake"
printf 'import time\ntime.sleep(300)\n' > "$_P/extensions/fake/server.py"
python3 "$_P/extensions/fake/server.py" & _EXT_ORPHAN=$!; _PIDS="$_PIDS $!"
echo "$_STRANGER" > "$_P/.run/ext-fake.pid"
mkdir -p "$_P/extensions/real"
printf 'import time\ntime.sleep(300)\n' > "$_P/extensions/real/server.py"
python3 "$_P/extensions/real/server.py" & _EXT_REAL=$!; _PIDS="$_PIDS $!"
sleep 0.3
_proc "ob_pid_record '$_P/.run/ext-real.pid' $_EXT_REAL"
_O="$(timeout 60 bash -c "$(declare -f _run); RUN_ENV=(); _run '$_P' '$_P/stop.sh'")"
sleep 0.3
if kill -0 "$_STRANGER" 2>/dev/null && [[ "$_O" != *"Stopping supervisor"* ]]; then
  pass "stop.sh leaves a stranger holding a stale supervisor.pid alone (was: TERM, then KILL)"
else
  fail "stop.sh signalled a stranger via a stale supervisor.pid: $(grep -i supervisor <<< "$_O" | tr '\n' ' ')"
fi
if kill -0 "$_STRANGER" 2>/dev/null && ! grep -q 'extension stopped (fake)\.' <<< "$_O"; then
  pass "stop.sh does not SIGTERM a stranger that inherited a stale ext-*.pid"
else
  fail "stop.sh killed a stranger via ext-fake.pid: $(grep extension <<< "$_O" | tr '\n' ' ')"
fi
if ! kill -0 "$_EXT_ORPHAN" 2>/dev/null && grep -q 'extension stopped (fake, by path' <<< "$_O"; then
  pass "…and still reaps the real extension orphan by its path"
else
  fail "the extension orphan survived stop.sh: $(grep extension <<< "$_O" | tr '\n' ' ')"
fi
if ! kill -0 "$_EXT_REAL" 2>/dev/null && grep -q 'extension stopped (real)\.' <<< "$_O"; then
  pass "a correctly recorded extension is stopped by its pid (control)"
else
  fail "stop.sh did not stop a recorded extension: $(grep extension <<< "$_O" | tr '\n' ' ')"
fi
if [[ ! -e "$_P/.run/ext-fake.pid" && ! -e "$_P/.run/ext-real.start" ]]; then
  pass "…and the extension records (pid + start time) are removed"
else
  fail "stop.sh left extension records behind: $(ls "$_P/.run")"
fi
kill "$_STRANGER" "$_EXT_ORPHAN" "$_EXT_REAL" 2>/dev/null || true
if [[ -s "$_P/.run/stopped" ]]; then
  pass "stop.sh records that the stack was stopped on purpose (.run/stopped)"
else
  fail "stop.sh left no .run/stopped marker — the watchdog will bring the stack back"
fi

# ---------------------------------------------------------------------------
# lifecycle-2: the watchdog must not undo ./stop.sh, and must not relaunch a
# crash-looping model forever once the supervisor has given up.
# ---------------------------------------------------------------------------
echo ""
echo "healthcheck.sh --restart vs a stack stopped on purpose:"
_W="$_T/wd"; _sandbox "$_W"
# llama-server is down; every other core service answers.
cat > "$_W/bin/curl" <<'SH'
#!/bin/bash
url=""; for a in "$@"; do [[ "$a" == http* ]] && url="$a"; done
case "$url" in
  *:3001/*) printf '{"status":"ok"}' ;;
  *:3000/*) printf '{"version":"x"}' ;;
  *:8888*)  printf '<title>searxng</title>' ;;
  *) exit 7 ;;
esac
SH
chmod +x "$_W/bin/curl"
printf '#!/bin/bash\necho "$*" >> "$DOCKER_LOG"\nexit 0\n' > "$_W/bin/docker"; chmod +x "$_W/bin/docker"
# The serve script the stack was started with: records that it ran, exits.
printf '#!/bin/bash\necho ran >> "%s/serve.log"\nexit 1\n' "$_W" > "$_W/scripts/serve-stub.sh"
chmod +x "$_W/scripts/serve-stub.sh"
echo "serve-stub.sh" > "$_W/.run/serve-script"
_wd() { # run one watchdog tick; prints its output
  : > "$_W/serve.log"; : > "$_W/docker.log"
  RUN_ENV=(DOCKER_LOG="$_W/docker.log")
  timeout 60 bash -c "$(declare -f _run); RUN_ENV=(${RUN_ENV[*]}); _run '$_W' '$_W/scripts/healthcheck.sh' --restart"
  RUN_ENV=()
}
echo "2026-09-29T10:00:00 ./stop.sh" > "$_W/.run/stopped"
_O="$(_wd)"
if [[ ! -s "$_W/serve.log" && "$_O" == *"stopped on purpose"* ]]; then
  pass "after ./stop.sh the watchdog relaunches nothing (was: the model within 5 minutes)"
else
  fail "the watchdog relaunched a stack stopped on purpose: serve ran $(wc -l < "$_W/serve.log")x"
fi
rm -f "$_W/.run/stopped" "$_W/.run/watchdog-relaunches"
_O="$(_wd)"
if [[ -s "$_W/serve.log" && "$_O" == *"relaunch FAILED"* ]]; then
  pass "with no marker a crashed model IS relaunched, and a relaunch that dies is reported at once (control)"
else
  fail "the watchdog did not relaunch a crashed stack: $(grep -F '→' <<< "$_O" | tr '\n' ' ')"
fi
_wd >/dev/null; _wd >/dev/null      # relaunches 2 and 3 of the hour
_O="$(_wd)"
if [[ ! -s "$_W/serve.log" && -s "$_W/.run/stopped" && "$_O" == *"crash-looping"* ]]; then
  pass "a 4th relaunch within the hour is refused and the stack is marked stopped"
else
  fail "the watchdog relaunched a crash-looping model without limit: $(grep -F '→' <<< "$_O" | tr '\n' ' ')"
fi
if grep -q 'rm -f "$RUN_DIR/stopped"' "$REPO_DIR/start.sh" && grep -q '_mark_gave_up' "$REPO_DIR/start.sh"; then
  pass "start.sh clears the marker on start and sets it when the supervisor gives up"
else
  fail "start.sh does not manage .run/stopped"
fi

# ---------------------------------------------------------------------------
# extensions-client-4: an extension name is a directory name, nothing else.
# ---------------------------------------------------------------------------
echo ""
echo "ext.sh names + start.sh's extension launch:"
_X="$_T/ext"; _sandbox "$_X"
for _e in dashboard other; do
  mkdir -p "$_X/extensions/$_e"
  printf 'NAME=%s\nKIND=process\n' "$_e" > "$_X/extensions/$_e/manifest"
  printf 'import time\ntime.sleep(300)\n' > "$_X/extensions/$_e/server.py"
  printf '#!/bin/bash\nexec python3 "$(cd "$(dirname "$0")" && pwd)/server.py"\n' > "$_X/extensions/$_e/run.sh"
  chmod +x "$_X/extensions/$_e/run.sh"
done
_ext_conf() { grep '^EXTENSIONS=' "$_X/openbeast.conf" || true; }
_ext() { _run "$_X" "$_X/scripts/ext.sh" "$@"; }
echo 'EXTENSIONS="dashboard other"' > "$_X/openbeast.conf"
for _bad in 'dashboard/' 'dash/' '.*' '../x'; do
  _verb=disable; [[ "$_bad" == dashboard/ ]] && _verb=enable
  _O="$(_ext "$_verb" "$_bad")"
  if [[ "$(_ext_conf)" == 'EXTENSIONS="dashboard other"' && "$_O" == *"Invalid extension name"* ]]; then
    pass "ext.sh $_verb '$_bad' is refused and leaves EXTENSIONS alone"
  else
    fail "ext.sh $_verb '$_bad' -> $(_ext_conf) ($(tr '\n' ' ' <<< "$_O"))"
    echo 'EXTENSIONS="dashboard other"' > "$_X/openbeast.conf"
  fi
done
_O="$(_ext disable nope)"
if [[ "$(_ext_conf)" == 'EXTENSIONS="dashboard other"' && "$_O" == *"not enabled"* ]]; then
  pass "disabling an extension that is not enabled says so and changes nothing"
else
  fail "ext.sh disable nope -> $(_ext_conf) ($(tr '\n' ' ' <<< "$_O"))"
fi
_O="$(_ext disable dashboard)"
if [[ "$(_ext_conf)" == 'EXTENSIONS="other"' ]]; then
  pass "disable removes exactly the named extension (control)"
else
  fail "ext.sh disable dashboard -> $(_ext_conf) ($(tr '\n' ' ' <<< "$_O"))"
fi
# extensions-ntfy review: enable/disable built the new conf line from the
# env-resolved list, writing a one-off OPENBEAST_EXTENSIONS into the conf.
echo 'EXTENSIONS="other"' > "$_X/openbeast.conf"
RUN_ENV=(OPENBEAST_EXTENSIONS=dashboard)
_O="$(_ext enable dashboard)"
if [[ "$(_ext_conf)" == 'EXTENSIONS="other dashboard"' && "$_O" == *"OPENBEAST_EXTENSIONS=\"dashboard\" is set"* ]]; then
  pass "enable with an env override adds to the conf's own list, and says the override is set"
else
  fail "ext.sh enable under OPENBEAST_EXTENSIONS -> $(_ext_conf) ($(tr '\n' ' ' <<< "$_O"))"
fi
_O="$(_ext disable dashboard)"
if [[ "$(_ext_conf)" == 'EXTENSIONS="other"' ]]; then
  pass "…and disable removes it from the conf's list, keeping what only the conf named"
else
  fail "ext.sh disable under OPENBEAST_EXTENSIONS -> $(_ext_conf) ($(tr '\n' ' ' <<< "$_O"))"
fi
RUN_ENV=()
# start.sh's launch loop, lifted verbatim, under set -euo pipefail.
python3 - "$REPO_DIR/start.sh" "$_X/launch.sh" <<'PY'
import sys
src = open(sys.argv[1]).read()
a = src.index("while IFS= read -r _ext; do")
b = src.index("done < <(ob_ext_processes)", a) + len("done < <(ob_ext_processes)")
open(sys.argv[2], "w").write(
    'set -euo pipefail\nREPO_DIR="$SANDBOX"; RUN_DIR="$SANDBOX/.run"\n'
    'source "$SANDBOX/scripts/lib/proc.sh"; source "$SANDBOX/scripts/lib/extensions.sh"\n'
    + src[a:b] + '\necho LAUNCH-LOOP-DONE\n')
PY
_launch() { SANDBOX="$_X" EXTENSIONS="$1" timeout 30 bash "$_X/launch.sh" 2>&1 || true; }
_O="$(_launch "dashboard/ other")"
_OTHER_PID="$(cat "$_X/.run/ext-other.pid" 2>/dev/null || true)"
[[ "$_OTHER_PID" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_OTHER_PID"
# (The warning comes from start.sh's own guard or, since round 2, from
# lib/extensions.sh's ob_ext_enabled filtering it first — either wording.)
if [[ "$_O" == *LAUNCH-LOOP-DONE* && "$_O" == *"invalid extension name 'dashboard/'"* ]]; then
  pass "start.sh skips EXTENSIONS=\"dashboard/\" instead of dying on .run/ext-dashboard/.pid"
else
  fail "start.sh's extension loop aborted on 'dashboard/': $(tr '\n' ' ' <<< "$_O")"
fi
sleep 0.3
if [[ "$_OTHER_PID" =~ ^[0-9]+$ ]] && kill -0 "$_OTHER_PID" 2>/dev/null && [[ -s "$_X/.run/ext-other.start" ]]; then
  pass "…and still launches the valid one, recorded with its start time"
else
  fail "the valid extension was not launched/recorded: $(ls "$_X/.run")"
fi
_O="$(_launch "other")"
if [[ "$_O" == *"already running"* && "$(cat "$_X/.run/ext-other.pid")" == "$_OTHER_PID" ]]; then
  pass "a live extension is not spawned over (its record is kept)"
else
  fail "start.sh spawned over a live extension: $(tr '\n' ' ' <<< "$_O")"
  _p="$(cat "$_X/.run/ext-other.pid" 2>/dev/null || true)"; [[ "$_p" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_p"
fi
[[ "$_OTHER_PID" =~ ^[0-9]+$ ]] && kill "$_OTHER_PID" 2>/dev/null || true

# extensions-client-9: `ext.sh disable x` then `./stop.sh` (as ext.sh says)
# must still bring x's containers down.
echo ""
echo "stop.sh brings down compose extensions, enabled or just disabled:"
_C="$_T/compose"; _sandbox "$_C"
mkdir -p "$_C/extensions/cx"
printf 'NAME=cx\nKIND=compose\n' > "$_C/extensions/cx/manifest"
printf 'services: {}\n' > "$_C/extensions/cx/compose.yaml"
printf '#!/bin/bash\necho "$*" >> "$DOCKER_LOG"\nexit 0\n' > "$_C/bin/docker"; chmod +x "$_C/bin/docker"
: > "$_C/openbeast.conf"   # cx NOT enabled: it was just disabled
RUN_ENV=(DOCKER_LOG="$_C/docker.log")
_run "$_C" "$_C/stop.sh" >/dev/null
RUN_ENV=()
if grep -q -- "down" "$_C/docker.log" && grep -q -- "-f $_C/extensions/cx/compose.yaml" "$_C/docker.log"; then
  pass "a disabled compose extension's fragment is still passed to 'docker compose down'"
else
  fail "stop.sh left a just-disabled compose extension running: $(tr '\n' ' ' < "$_C/docker.log")"
fi
if grep -q -- "-f $_C/docker-compose.yml" "$_C/docker.log"; then
  pass "…alongside the core compose file (control)"
else
  fail "stop.sh no longer passes the core compose file: $(tr '\n' ' ' < "$_C/docker.log")"
fi

# ===========================================================================
# 2026-10-09 review: the entry points themselves (start.sh / stop.sh).
# ===========================================================================
echo ""
echo "start.sh --help describes the stack that ships (UX-19):"
# --help exits inside the argument loop, before conf.sh or anything else runs.
_H="$(bash "$REPO_DIR/start.sh" --help 2>&1)" && _HRC=0 || _HRC=$?
_DEF="$(sed -n 's/^DEFAULT_SERVE_SCRIPT=.*|| echo \([A-Za-z0-9._-]*\)).*/\1/p' "$REPO_DIR/scripts/lib/conf.sh")"
if [[ $_HRC -eq 0 && -n "$_DEF" && "$_H" == *"$_DEF"* ]]; then
  pass "the help names the default serve script conf.sh resolves ($_DEF)"
else
  fail "start.sh --help (rc=$_HRC) does not name the default '$_DEF'"
fi
if [[ "$_H" != *MCPO* && "$_H" != *"MemoryMax=96G"* && "$_H" != *"Qwen3.6-27B Uncensored Q5_K_P"* ]]; then
  pass "…and no longer describes the MCPO proxy, a 96G cap or the old default"
else
  fail "start.sh --help still carries stale facts: $(grep -E 'MCPO|96G|Q5_K_P' <<< "$_H" | tr '\n' ' ')"
fi
if [[ "$_H" == *"Usage:"* && "$_H" == *MEM_LIMIT_PCT* && "$_H" != *"set -euo"* && "$_H" != *'SCRIPT_DIR='* ]]; then
  pass "…and prints the whole header, usage included, with no code leaking in (control)"
else
  fail "start.sh --help is cut short or leaks code: $(tail -n 3 <<< "$_H" | tr '\n' ' ')"
fi
if grep -qE 'echo .*MCPO (tools|proxy)' "$REPO_DIR/start.sh" "$REPO_DIR/stop.sh"; then
  fail "a runtime banner still says MCPO: $(grep -nE 'echo .*MCPO (tools|proxy)' "$REPO_DIR/start.sh" "$REPO_DIR/stop.sh" | tr '\n' ' ')"
else
  pass "runtime banners say 'Tool server', not MCPO"
fi

# Run the sandbox's start.sh for real, bound to a loopback address picked at
# random for THIS run ($_LO): nothing of a live stack binds there, and neither
# does another suite or a second copy of this one running beside it (the core
# port numbers are fixed, so the address is the only thing that can differ).
# Every probe start.sh makes is therefore against an address this test owns.
# Sets _SO (output) and _SRC (exit code).
_LO="127.$((20 + RANDOM % 200)).$((RANDOM % 250)).$((2 + RANDOM % 250))"
_start_rc() { # _start_rc <dir> <timeout-s> [args...]   (extra env via RUN_ENV)
  local d="$1" t="$2"; shift 2
  _SRC=0
  _SO="$(env -i HOME="$d/home" PATH="$d/bin:/usr/bin:/bin" OPENBEAST_SEARXNG_SECRET=x \
    OPENBEAST_BIND=$_LO OPENBEAST_LOGROTATE_AUTOINSTALL=false \
    ${RUN_ENV[@]+"${RUN_ENV[@]}"} timeout "$t" bash "$d/start.sh" "$@" 2>&1)" || _SRC=$?
}

echo ""
echo "start.sh takes commands as words (UX-20):"
_CW="$_T/words"; _sandbox "$_CW"
printf '#!/bin/bash\necho "$*" >> "%s/docker.log"\nexit 0\n' "$_CW" > "$_CW/bin/docker"
_start_rc "$_CW" 30 status
if [[ $_SRC -eq 0 && "$_SO" == *"OpenBeast stack status:"* && "$_SO" == *"tool server: not running"* ]]; then
  pass "'./start.sh status' is --status (was: \"scripts/status not found or not executable\")"
else
  fail "start.sh status (rc=$_SRC): $(tr '\n' ' ' <<< "$_SO")"
fi
# An unreadable openbeast.conf: status used to print the header and exit 1
# with no diagnosis (conf.sh's message went to /dev/null, its return tripped
# set -e). Root reads any file, so the case cannot be built there.
if [[ "$(id -u)" -ne 0 ]]; then
  _HAD_CONF=0; [[ -e "$_CW/openbeast.conf" ]] && _HAD_CONF=1
  [[ $_HAD_CONF -eq 1 ]] || : > "$_CW/openbeast.conf"
  _CONF_MODE="$(stat -c %a "$_CW/openbeast.conf" 2>/dev/null || stat -f %Lp "$_CW/openbeast.conf")"
  chmod 000 "$_CW/openbeast.conf"
  _start_rc "$_CW" 30 status
  chmod "$_CONF_MODE" "$_CW/openbeast.conf"
  [[ $_HAD_CONF -eq 1 ]] || rm -f "$_CW/openbeast.conf"
  if [[ $_SRC -eq 0 && "$_SO" == *"not readable"* && "$_SO" == *"showing recorded pids only"* \
        && "$_SO" == *"tool server: not running"* ]]; then
    pass "status with an unreadable openbeast.conf says why and still reports the pid rows"
  else
    fail "start.sh status, unreadable conf (rc=$_SRC): $(tr '\n' ' ' <<< "$_SO")"
  fi
fi
_start_rc "$_CW" 60 stop
if [[ $_SRC -eq 0 && -s "$_CW/.run/stopped" ]] && grep -q -- "down" "$_CW/docker.log"; then
  pass "'./start.sh stop' runs stop.sh"
else
  fail "start.sh stop (rc=$_SRC): $(tr '\n' ' ' <<< "$_SO")"
fi
rm -f "$_CW/.run/stopped" "$_CW/docker.log"
_start_rc "$_CW" 30 help
[[ $_SRC -eq 0 && "$_SO" == *"Usage:"* ]] && pass "'./start.sh help' prints the usage" \
  || fail "start.sh help (rc=$_SRC): $(head -n 2 <<< "$_SO" | tr '\n' ' ')"
_start_rc "$_CW" 30 frobnicate
if [[ $_SRC -eq 2 && "$_SO" == *"Unknown command 'frobnicate'"* && "$_SO" == *"status | stop | restart | doctor | help"* \
      && ! -e "$_CW/.run/supervisor.pid" ]]; then
  pass "an unknown word exits 2 with the valid commands, and starts nothing"
else
  fail "start.sh frobnicate (rc=$_SRC): $(tr '\n' ' ' <<< "$_SO")"
fi
_start_rc "$_CW" 30 stat
[[ $_SRC -eq 2 && "$_SO" == *"did you mean: ./start.sh status"* ]] \
  && pass "…and a near miss names the nearest command ('stat' -> status)" \
  || fail "start.sh stat (rc=$_SRC): $(tr '\n' ' ' <<< "$_SO")"
_start_rc "$_CW" 30 serve-nope.sh
if [[ $_SRC -eq 1 && "$_SO" == *"scripts/serve-nope.sh not found or not executable"* ]]; then
  pass "a word spelled like a serve script is still a serve script (control)"
else
  fail "start.sh serve-nope.sh (rc=$_SRC): $(tr '\n' ' ' <<< "$_SO")"
fi
# restart = stop.sh, then a -d start. The start half is cut short on purpose
# (a serve script that does not exist), so nothing is launched here.
rm -f "$_CW/docker.log"
_start_rc "$_CW" 60 restart serve-nope.sh
if [[ $_SRC -eq 1 && "$_SO" == *"not found or not executable"* ]] && grep -q -- "down" "$_CW/docker.log"; then
  pass "'./start.sh restart' stops the stack first, then goes on to start"
else
  fail "start.sh restart (rc=$_SRC): $(tr '\n' ' ' <<< "$_SO")"
fi
# A status report writes nothing (UX-12): on a fresh checkout — no conf, no
# secret in the environment — conf.sh would mint SEARXNG_SECRET into a new
# openbeast.conf. _start_rc hands the secret in, so this one runs without it.
for _w in --status status; do
  rm -f "$_CW/openbeast.conf"
  _SO="$(env -i HOME="$_CW/home" PATH="$_CW/bin:/usr/bin:/bin" OPENBEAST_BIND=$_LO \
    timeout 30 bash "$_CW/start.sh" "$_w" 2>&1)" && _SRC=0 || _SRC=$?
  if [[ $_SRC -eq 0 && "$_SO" == *"OpenBeast stack status:"* && ! -e "$_CW/openbeast.conf" ]]; then
    pass "'./start.sh $_w' on a fresh checkout creates no openbeast.conf"
  else
    fail "start.sh $_w wrote the conf (rc=$_SRC, conf=$([[ -e "$_CW/openbeast.conf" ]] && echo created || echo absent)): $(tr '\n' ' ' <<< "$_SO")"
  fi
done
: > "$_CW/openbeast.conf"

echo ""
echo "start.sh refuses to run as root (UX-11):"
_RT="$_T/root"; _sandbox "$_RT"
rm -f "$_RT/openbeast.conf"
# "root" is a stub `id` — the only thing the guard asks.
printf '#!/bin/bash\n[[ "$1" == -u ]] && { echo "${FAKE_UID:-1000}"; exit 0; }\nexec /usr/bin/id "$@"\n' > "$_RT/bin/id"
chmod +x "$_RT/bin/id"
RUN_ENV=(FAKE_UID=0)
_start_rc "$_RT" 30 serve-nope.sh
if [[ $_SRC -eq 1 && "$_SO" == *"do not run ./start.sh as root"* && "$_SO" == *"usermod -aG docker"* \
      && ! -e "$_RT/openbeast.conf" && ! -e "$_RT/.run/supervisor.pid" ]]; then
  pass "as root: refused with the reason and the docker-group fix, before openbeast.conf is created"
else
  fail "start.sh as root (rc=$_SRC, conf=$([[ -e "$_RT/openbeast.conf" ]] && echo created || echo absent)): $(tr '\n' ' ' <<< "$_SO")"
fi
_start_rc "$_RT" 30 status
[[ $_SRC -eq 1 && "$_SO" == *"as root"* ]] && pass "…for every command that reads the config ('status' too)" \
  || fail "start.sh status as root (rc=$_SRC): $(tr '\n' ' ' <<< "$_SO")"
RUN_ENV=(FAKE_UID=1000)
_start_rc "$_RT" 30 serve-nope.sh
RUN_ENV=()
if [[ "$_SO" != *"as root"* && "$_SO" == *"scripts/serve-nope.sh not found"* ]]; then
  pass "a normal user gets past the guard (control)"
else
  fail "the root guard fired for uid 1000: $(tr '\n' ' ' <<< "$_SO")"
fi

echo ""
echo "start.sh preflight: the port and the GPU lease, before anything is launched (ops F1):"
_PF="$_T/preflight"; _sandbox "$_PF"
cp "$REPO_DIR/scripts/gpu-lease.sh" "$_PF/scripts/"
# The serve script leaves a marker and dies: "was the model launched?"
printf '#!/bin/bash\necho launched >> "%s/launched.log"\nexit 1\n' "$_PF" > "$_PF/scripts/serve-mark.sh"
chmod +x "$_PF/scripts/serve-mark.sh"
_PFPORT="$(_free_port)"
_pf_env() { RUN_ENV=(OPENBEAST_SERVE_SCRIPT=serve-mark.sh "OPENBEAST_INFERENCE_URL=http://$_LO:$_PFPORT" "$@"); }
# Somebody else's healthy llama-server on the address+port ours would bind.
STUB_HOST=$_LO python3 "$_L/scripts/stub_llama.py" ok "$_PFPORT" >/dev/null 2>&1 & _FOREIGN=$!; _PIDS="$_PIDS $!"
for _ in 1 2 3 4 5 6 7 8 9 10; do
  (exec 3<>"/dev/tcp/$_LO/$_PFPORT") 2>/dev/null && break; sleep 0.2
done
for _mode in "" -d; do
  rm -f "$_PF/launched.log"; rm -rf "$_PF/.run"; mkdir -p "$_PF/.run"
  _pf_env
  _start_rc "$_PF" 40 $_mode
  if [[ $_SRC -eq 1 && "$_SO" == *"port $_PFPORT (the model server) is already in use by pid $_FOREIGN"* \
        && "$_SO" == *"Nothing was started"* && ! -e "$_PF/launched.log" && ! -e "$_PF/.run/supervisor.pid" \
        && ! -e "$_PF/.run/last-good-serve-script" ]]; then
    pass "./start.sh ${_mode:-(foreground)}: a foreign server on the model port is refused up front, naming its pid"
  else
    fail "start.sh $_mode with the model port held (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
  fi
done
kill "$_FOREIGN" 2>/dev/null || true; wait "$_FOREIGN" 2>/dev/null || true
rm -f "$_PF/launched.log"; rm -rf "$_PF/.run"; mkdir -p "$_PF/.run"
_pf_env
_start_rc "$_PF" 40
if [[ $_SRC -eq 1 && -s "$_PF/launched.log" && "$_SO" != *"already in use"* && "$_SO" == *"llama-server did not come up"* ]]; then
  pass "…and with the port free the model IS launched (control)"
else
  fail "start.sh with the port free (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
fi
# The GPU lease, held by a live process that is not our ancestor.
sleep 300 & _HOLDER=$!; _PIDS="$_PIDS $!"
_lease_write() { # _lease_write <pid>
  printf 'pid=%s\nstart=%s\nlabel=%s\nsince=%s\n' "$1" \
    "$(_proc "ob_pid_start $1")" "T1.17 pair" "2026-10-09T10:00:00" > "$_PF/.run/gpu.lease"
}
rm -f "$_PF/launched.log"; rm -rf "$_PF/.run"; mkdir -p "$_PF/.run"; _lease_write "$_HOLDER"
_pf_env
_start_rc "$_PF" 40
if [[ $_SRC -eq 1 && "$_SO" == *"the GPU is leased"* && "$_SO" == *"HELD by pid $_HOLDER"* && "$_SO" == *"T1.17 pair"* \
      && "$_SO" == *"gpu-lease.sh status"* && ! -e "$_PF/launched.log" && ! -e "$_PF/.run/supervisor.pid" ]]; then
  pass "a GPU lease held by someone else refuses the start (holder, label and the status command named)"
else
  fail "start.sh under a foreign GPU lease (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
fi
# Unmanaged backend: no local model, so neither the lease nor the port is ours
# to ask about. The start goes on to wait for the remote server.
rm -f "$_PF/launched.log"
_pf_env OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=http://$_LO:$_PFPORT" OPENBEAST_LLAMA_LOAD_GRACE=1
_start_rc "$_PF" 40
if [[ "$_SO" != *"GPU is leased"* && "$_SO" != *"already in use"* && "$_SO" == *"Waiting for the vLLM server"* \
      && ! -e "$_PF/launched.log" ]]; then
  pass "an unmanaged backend (INFERENCE_MANAGED=false) is not held up by the lease or the port check"
else
  fail "the preflight fired on an unmanaged stack (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
fi
# A lease whose holder is gone is stale: free.
kill "$_HOLDER" 2>/dev/null || true; wait "$_HOLDER" 2>/dev/null || true
rm -f "$_PF/launched.log"; rm -rf "$_PF/.run"; mkdir -p "$_PF/.run"; _lease_write "$_HOLDER"
_pf_env
_start_rc "$_PF" 40
RUN_ENV=()
if [[ "$_SO" != *"GPU is leased"* && -s "$_PF/launched.log" ]]; then
  pass "…and a stale lease (holder gone) does not block the start (control)"
else
  fail "a stale lease blocked the start (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
fi

echo ""
echo "start.sh preflight: the fixed core ports (UX-04):"
# The port NUMBERS are the real ones (they are not configurable); the address
# ($_LO) is this run's own.
_PP="$_T/ports"; _sandbox "$_PP"
cat > "$_PP/listen.py" <<'PY'
import socket, sys, time
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind((sys.argv[1], int(sys.argv[2]))); s.listen(4)
time.sleep(60)
PY
_listen() { # _listen <port> -> sets _LP (pid), returns once it accepts
  # By RELATIVE name: start.sh clips the holder's command line, and under a
  # long TMPDIR the absolute path lost the "listen.py" the checks look for.
  (cd "$_PP" && exec python3 listen.py $_LO "$1") & _LP=$!; _PIDS="$_PIDS $!"
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    (exec 3<>"/dev/tcp/$_LO/$1") 2>/dev/null && return 0; sleep 0.2
  done
}
_unlisten() { kill "$_LP" 2>/dev/null || true; wait "$_LP" 2>/dev/null || true; }
# Unmanaged, so the only thing between the preflight and the (stubbed-out)
# tool server is a one-second wait for a backend that is not there.
_pp_env() { RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm
                     OPENBEAST_INFERENCE_URL=http://$_LO:9 OPENBEAST_LLAMA_LOAD_GRACE=1 "$@"); }
_listen 3001
_pp_env; _start_rc "$_PP" 40
if [[ $_SRC -eq 1 && "$_SO" == *"port 3001 (the tool server) is already in use by pid $_LP ("*"listen.py"* \
      && "$_SO" == *"Nothing was started"* && "$_SO" != *"Waiting for"* && ! -e "$_PP/.run/supervisor.pid" ]]; then
  pass "port 3001 held: refused before anything is waited for, naming the pid and its command"
else
  fail "start.sh with 3001 held (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
fi
_unlisten
_listen 3000
_pp_env; _start_rc "$_PP" 40
if [[ $_SRC -eq 1 && "$_SO" == *"port 3000 (Open WebUI) is already in use by pid $_LP"* && "$_SO" != *"Waiting for"* ]]; then
  pass "port 3000 held by a process that is not our container: refused, naming it"
else
  fail "start.sh with 3000 held (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
fi
# The same listener, but docker says our open-webui container is running
# (left up by the last Ctrl+C, as designed): not a conflict.
printf '#!/bin/bash\n[[ "$1" == inspect && "$*" == *State.Running* ]] && { echo true; exit 0; }\nexit 1\n' > "$_PP/bin/docker"
_pp_env; _start_rc "$_PP" 40
if [[ "$_SO" != *"already in use"* && "$_SO" == *"Waiting for the vLLM server"* ]]; then
  pass "…but our own still-running container on 3000 is not a conflict"
else
  fail "the preflight refused our own WebUI container (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
fi
# A holder this user cannot name (ss shows no pid) and no container docker
# will admit to: warn, do not refuse — it is most likely ours behind a docker
# daemon this user cannot reach.
printf '#!/bin/bash\nexit 1\n' > "$_PP/bin/docker"
printf '#!/bin/bash\nexit 0\n' > "$_PP/bin/ss"; chmod +x "$_PP/bin/ss"
_pp_env; _start_rc "$_PP" 40
if [[ "$_SO" == *"Warning: port 3000 (Open WebUI) is already in use"* && "$_SO" == *"Waiting for the vLLM server"* ]]; then
  pass "…and an unnameable holder is a warning, not a refusal"
else
  fail "unnameable 3000 holder (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
fi
rm -f "$_PP/bin/ss"
_unlisten
_listen 8888
_pp_env; _start_rc "$_PP" 40
[[ $_SRC -eq 1 && "$_SO" == *"port 8888 (SearXNG) is already in use by pid $_LP"* ]] \
  && pass "port 8888 held: refused, naming it" \
  || fail "start.sh with 8888 held (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
_unlisten
_pp_env; _start_rc "$_PP" 40
RUN_ENV=()
if [[ "$_SO" != *"already in use"* && "$_SO" == *"Waiting for the vLLM server"* ]]; then
  pass "with all four free the start goes ahead (control)"
else
  fail "the preflight fired with every port free (rc=$_SRC): $(tail -n 6 <<< "$_SO" | tr '\n' ' ')"
fi

echo ""
echo "start.sh cleanup keeps a replacement's pidfile (ops F9):"
# cleanup(), lifted verbatim. "Ours" are pids above any kernel's pid_max (so
# the kills in cleanup can never land on a real process); the "replacement"
# is a live process healthcheck --restart recorded.
_CU="$_T/cleanup"; mkdir -p "$_CU/.run"
{
  echo 'set -euo pipefail'
  echo 'RUN_DIR="$SANDBOX/.run"; SCRIPT_DIR="$SANDBOX"; REPO_DIR="$SANDBOX"; CLEANED=0'
  echo 'ob_ext_reap() { :; }'
  sed -n '/^_rm_own_pidfile() {/,/^}/p' "$REPO_DIR/start.sh"
  sed -n '/^cleanup() {/,/^}/p' "$REPO_DIR/start.sh"
  echo 'LLAMA_PID="$1"; MCPO_PID="$2"; ROUTER_PID="$3"; EDGE_PID="$4"'
  echo 'cleanup >/dev/null 2>&1'
} > "$_CU/harness.sh"
_OURS=(2147483001 2147483002 2147483003 2147483004)
sleep 300 & _REPL=$!; _PIDS="$_PIDS $!"
for _n in llama mcpo router edge; do echo "$_REPL" > "$_CU/.run/$_n.pid"; done
echo x > "$_CU/.run/supervisor.pid"
SANDBOX="$_CU" bash "$_CU/harness.sh" "${_OURS[@]}" || true
_kept=""; for _n in llama mcpo router edge; do [[ "$(cat "$_CU/.run/$_n.pid" 2>/dev/null)" == "$_REPL" ]] && _kept+="$_n "; done
if [[ "$_kept" == "llama mcpo router edge " ]] && kill -0 "$_REPL" 2>/dev/null; then
  pass "pidfiles naming a watchdog replacement survive the supervisor's exit (tool server, router, gate, model)"
else
  fail "cleanup erased a replacement's record: kept only '$_kept' of llama mcpo router edge"
fi
[[ ! -e "$_CU/.run/supervisor.pid" ]] && pass "…the supervisor's own pidfile is always removed" \
  || fail "cleanup left supervisor.pid behind"
_i=0; for _n in llama mcpo router edge; do echo "${_OURS[$_i]}" > "$_CU/.run/$_n.pid"; _i=$((_i + 1)); done
SANDBOX="$_CU" bash "$_CU/harness.sh" "${_OURS[@]}" || true
if ! ls "$_CU/.run"/*.pid >/dev/null 2>&1; then
  pass "…and pidfiles that still name OUR children are removed (control)"
else
  fail "cleanup left its own children's pidfiles: $(ls "$_CU/.run")"
fi
kill "$_REPL" 2>/dev/null || true

echo ""
echo "Ctrl+C on a foreground start is a stop on purpose (ops F4):"
_IN="$_T/intr"; _sandbox "$_IN"
printf '#!/bin/bash\nexec sleep 60\n' > "$_IN/scripts/serve-sleep.sh"       # never healthy, never dies
printf '#!/bin/bash\nexit 1\n' > "$_IN/scripts/serve-dies.sh"
chmod +x "$_IN/scripts/serve-sleep.sh" "$_IN/scripts/serve-dies.sh"
# A foreground start.sh, parked in its model wait, then signalled. Background
# jobs of a script inherit SIGINT ignored, and bash cannot trap a signal it
# was born ignoring — `env --default-signal` hands start.sh a normal one.
# Where env(1) lacks the flag (GNU coreutils < 8.31) only the INT case is
# skipped: TERM is not ignored in background jobs, so it needs no flag.
_DEFSIG=(); env --default-signal=INT true 2>/dev/null && _DEFSIG=(--default-signal=INT)
_signal_case() { # _signal_case <INT|TERM> -> sets _SRC, leaves $_IN/.run to inspect
  local sig="$1" p i
  rm -rf "$_IN/.run"; mkdir -p "$_IN/.run"
  env -i ${_DEFSIG[@]+"${_DEFSIG[@]}"} HOME="$_IN/home" PATH="$_IN/bin:/usr/bin:/bin" OPENBEAST_SEARXNG_SECRET=x \
    OPENBEAST_BIND=$_LO OPENBEAST_LOGROTATE_AUTOINSTALL=false OPENBEAST_SERVE_SCRIPT=serve-sleep.sh \
    "OPENBEAST_INFERENCE_URL=http://$_LO:$(_free_port)" \
    bash "$_IN/start.sh" > "$_IN/out" 2>&1 & p=$!; _PIDS="$_PIDS $p"
  for i in $(seq 1 100); do [[ -s "$_IN/.run/llama.pid" ]] && break; sleep 0.1; done
  _SLEEPER="$(cat "$_IN/.run/llama.pid" 2>/dev/null || true)"
  [[ "$_SLEEPER" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_SLEEPER"
  kill "-$sig" "$p" 2>/dev/null || true
  _SRC=0; wait "$p" 2>/dev/null || _SRC=$?
}
if [[ ${#_DEFSIG[@]} -gt 0 ]]; then
  _signal_case INT
  if [[ $_SRC -eq 143 ]] && grep -q "Ctrl+C on a foreground" "$_IN/.run/stopped" 2>/dev/null; then
    pass "SIGINT writes .run/stopped (reason: Ctrl+C) — the watchdog will not resurrect the stack"
  else
    fail "Ctrl+C left no stopped-on-purpose marker (rc=$_SRC): $(ls "$_IN/.run" | tr '\n' ' ') :: $(tail -n 3 "$_IN/out" | tr '\n' ' ')"
  fi
  if [[ "$_SLEEPER" =~ ^[0-9]+$ ]] && ! kill -0 "$_SLEEPER" 2>/dev/null && [[ ! -e "$_IN/.run/supervisor.pid" ]]; then
    pass "…and the shutdown itself is unchanged: the model is stopped, the pidfiles are gone"
  else
    fail "the INT trap no longer cleans up: sleeper=$_SLEEPER $(ls "$_IN/.run" | tr '\n' ' ')"
  fi
else
  ob_skip "this env(1) has no --default-signal (GNU coreutils >= 8.31); SIGINT cannot be delivered to a background start.sh"
fi
_signal_case TERM
if [[ $_SRC -eq 143 ]] && grep -q "SIGTERM to a foreground" "$_IN/.run/stopped" 2>/dev/null; then
  pass "SIGTERM to a foreground start writes the marker too"
else
  fail "SIGTERM left no marker (rc=$_SRC): $(ls "$_IN/.run" | tr '\n' ' ')"
fi
# A start that FAILS was not stopped on purpose: no marker.
RUN_ENV=(OPENBEAST_SERVE_SCRIPT=serve-dies.sh "OPENBEAST_INFERENCE_URL=http://$_LO:$(_free_port)")
rm -rf "$_IN/.run"; mkdir -p "$_IN/.run"
_start_rc "$_IN" 40
RUN_ENV=()
if [[ $_SRC -eq 1 && ! -e "$_IN/.run/stopped" ]]; then
  pass "a start that fails on its own leaves no marker (control)"
else
  fail "a failed start wrote a stopped-on-purpose marker (rc=$_SRC): $(cat "$_IN/.run/stopped" 2>/dev/null)"
fi
# The detached supervisor must not write it: stop.sh does, with its own reason.
if grep -q '\[\[ \$DAEMONIZED -eq 0 && ! -e "\$RUN_DIR/stopped" \]\] || return 0' "$REPO_DIR/start.sh"; then
  pass "the marker is written by a foreground start only, and never over stop.sh's"
else
  fail "_mark_stopped lost its foreground-only / do-not-overwrite guard"
fi

echo ""
echo "start.sh -d does not silently drop a secret from the environment (supply S5):"
_SE="$_T/secretenv"; _sandbox "$_SE"
# systemd-run "works" here: the capability probe passes, and the real launch
# is RECORDED, not run — then the stub ends the launcher instead of letting
# it wait for a stack that was never spawned.
cat > "$_SE/bin/systemd-run" <<SH
#!/bin/bash
[[ "\$*" == *"--scope"* ]] && exit 0
printf '%s\n' "\$*" >> "$_SE/systemd-run.log"
kill "\$PPID"
SH
_se_env() { RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm OPENBEAST_INFERENCE_URL=http://$_LO:9 "$@"); }
: > "$_SE/openbeast.conf"; rm -f "$_SE/systemd-run.log"
_se_env OPENBEAST_API_KEY=sekrit-from-env
_start_rc "$_SE" 30 -d
if [[ $_SRC -eq 1 && "$_SO" == *"cannot take these secrets from your environment"* \
      && "$_SO" == *"OPENBEAST_API_KEY  ->  LLAMA_API_KEY="* && "$_SO" == *"openbeast.conf"* \
      && "$_SO" != *sekrit-from-env* && ! -e "$_SE/systemd-run.log" ]]; then
  pass "-d with OPENBEAST_API_KEY in the env and no LLAMA_API_KEY in the conf: refused, nothing spawned, value not echoed"
else
  fail "-d dropped a secret env override silently (rc=$_SRC): $(tail -n 5 <<< "$_SO" | tr '\n' ' ') :: $(cat "$_SE/systemd-run.log" 2>/dev/null)"
fi
# The conf carries the key: the daemon will read it from there, so go ahead —
# and still never put it in the unit's environment.
# (SEARXNG_SECRET too: _start_rc exports OPENBEAST_SEARXNG_SECRET for every run.)
printf 'LLAMA_API_KEY=sekrit-from-conf\nSEARXNG_SECRET=x\n' > "$_SE/openbeast.conf"; rm -f "$_SE/systemd-run.log"
_se_env OPENBEAST_API_KEY=sekrit-from-env OPENBEAST_MEM_LIMIT_PCT=50
_start_rc "$_SE" 30 -d
if [[ "$_SO" != *"cannot take these secrets"* ]] && grep -q -- "--unit=openbeast-stack" "$_SE/systemd-run.log" 2>/dev/null \
   && grep -q -- "--setenv=OPENBEAST_MEM_LIMIT_PCT=50" "$_SE/systemd-run.log" \
   && ! grep -q "sekrit\|API_KEY" "$_SE/systemd-run.log"; then
  pass "…with the key in openbeast.conf the daemon is launched, non-secret overrides forwarded, the key is not (control)"
else
  fail "-d with the key in the conf (rc=$_SRC): $(tail -n 4 <<< "$_SO" | tr '\n' ' ') :: $(cat "$_SE/systemd-run.log" 2>/dev/null)"
fi
# The unit's description names the backend, never the unused llama.cpp default.
if grep -q -- "--description=OpenBeast stack (inference: .* at http://$_LO:9, not managed here)" "$_SE/systemd-run.log" 2>/dev/null \
   && ! grep -o -- "--description=OpenBeast stack ([^)]*)" "$_SE/systemd-run.log" | grep -q "serve-"; then
  pass "…and on an unmanaged backend the unit description names the backend, not a serve script"
else
  fail "-d unit description on an unmanaged backend: $(grep -o -- '--description=[^-]*' "$_SE/systemd-run.log" 2>/dev/null)"
fi
: > "$_SE/openbeast.conf"; rm -f "$_SE/systemd-run.log"
_se_env
_start_rc "$_SE" 30 -d
RUN_ENV=()
# (_start_rc itself exports OPENBEAST_SEARXNG_SECRET=x with an empty conf.)
if [[ $_SRC -eq 1 && "$_SO" == *"OPENBEAST_SEARXNG_SECRET  ->  SEARXNG_SECRET="* && "$_SO" != *"API_KEY"* ]]; then
  pass "…and only the secrets actually exported are named"
else
  fail "-d secret check named the wrong variables (rc=$_SRC): $(tail -n 8 <<< "$_SO" | tr '\n' ' ')"
fi

echo ""
echo "start.sh -d raises the memory scope for a big-mode profile only (docs/WEIGHT_STREAMING.md):"
# The 128 GB rig's MemTotal, whatever box runs this; host class forced to rig.
printf 'MemTotal:       127926272 kB\nMemAvailable:  120000000 kB\n' > "$_SE/meminfo"
printf '#!/bin/bash\n# openbeast-scope: mem-limit-pct=90 memlock=infinity host-class=rig min-mem-gib=118\nexit 0\n' \
  > "$_SE/scripts/serve-big-test.sh"
printf '#!/bin/bash\nexit 0\n' > "$_SE/scripts/serve-daily-test.sh"
chmod +x "$_SE/scripts/serve-big-test.sh" "$_SE/scripts/serve-daily-test.sh"
printf 'SEARXNG_SECRET=x\n' > "$_SE/openbeast.conf"
_big() { # _big <serve script> [extra env...]
  rm -f "$_SE/systemd-run.log"
  RUN_ENV=(OB_MEMINFO="$_SE/meminfo" OB_ENGINE_HOST_CLASS="${_BIG_CLASS:-rig}" "${@:2}")
  _start_rc "$_SE" 30 -d "$1"
  RUN_ENV=()
}
# 90% of 127926272 kB, computed the way start.sh does it.
_MAX90=$(( 127926272 * 1024 / 100 * 90 )); _MAX75=$(( 127926272 * 1024 / 100 * 75 ))
_big serve-big-test.sh
if grep -q -- "-p MemoryMax=$_MAX90 " "$_SE/systemd-run.log" 2>/dev/null \
   && grep -q -- "--setenv=OPENBEAST_MEM_LIMIT_PCT=90" "$_SE/systemd-run.log" \
   && grep -q -- "--_daemonized serve-big-test.sh" "$_SE/systemd-run.log" \
   && { grep -q -- "-p LimitMEMLOCK=infinity" "$_SE/systemd-run.log" || [[ "$_SO" == *"asks for memlock=infinity"* ]]; }; then
  # (The banner after systemd-run never prints here: the stub ends the
  # launcher right after recording the launch, so the launch IS the evidence.)
  pass "a big profile's scope is 90% of RAM, the daemon is told so, and memlock is passed (or the limit is named)"
else
  fail "big profile scope (rc=$_SRC): $(tail -n 4 <<< "$_SO" | tr '\n' ' ') :: $(cat "$_SE/systemd-run.log" 2>/dev/null)"
fi
_big serve-daily-test.sh
if grep -q -- "-p MemoryMax=$_MAX75 " "$_SE/systemd-run.log" 2>/dev/null \
   && ! grep -q -- "LimitMEMLOCK\|OPENBEAST_MEM_LIMIT_PCT" "$_SE/systemd-run.log"; then
  pass "…any other profile keeps 75%, no memlock, nothing forwarded (control)"
else
  fail "daily profile scope changed: $(cat "$_SE/systemd-run.log" 2>/dev/null)"
fi
_BIG_CLASS=spark _big serve-big-test.sh
if [[ $_SRC -ne 0 && "$_SO" == *"rig-only profile"* && "$_SO" == *"Nothing was started"* && ! -e "$_SE/systemd-run.log" ]]; then
  pass "…and the big profile is refused on a Spark before anything is spawned"
else
  fail "big profile on a spark (rc=$_SRC): $(tail -n 3 <<< "$_SO" | tr '\n' ' ')"
fi

echo ""
echo "start.sh -d after a stop that has not finished (2026-11-23: openbeast.service restart after a model switch):"
# systemctl: openbeast-stack reports "deactivating" for $_SE/deact more polls
# ("forever": until a KILL), then inactive; every call is logged.
cat > "$_SE/bin/systemctl" <<SH
#!/bin/bash
printf '%s\n' "\$*" >> "$_SE/systemctl.log"
if [[ "\$*" == *"show -p ActiveState --value openbeast-stack"* ]]; then
  n=\$(cat "$_SE/deact" 2>/dev/null || echo 0)
  if [[ "\$n" == forever ]]; then echo deactivating
  elif (( n > 0 )); then echo deactivating; echo \$((n - 1)) > "$_SE/deact"
  else echo inactive; fi
  exit 0
fi
[[ "\$*" == *"kill -s KILL openbeast-stack"* ]] && { echo 0 > "$_SE/deact"; exit 0; }
[[ "\$*" == *"reset-failed openbeast-stack"* ]] && exit 0
exit 1
SH
chmod +x "$_SE/bin/systemctl"
printf 'SEARXNG_SECRET=x\n' > "$_SE/openbeast.conf"
_settle() { rm -f "$_SE/systemd-run.log" "$_SE/systemctl.log"; echo "$1" > "$_SE/deact"
  RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=http://$_LO:9" "${@:2}")
  _start_rc "$_SE" 40 -d; RUN_ENV=(); }
_settle 3
if [[ "$_SO" == *"the previous openbeast-stack unit is still stopping"* && "$_SO" == *"the previous openbeast-stack unit is down (inactive)"* ]] \
   && grep -q -- "--unit=openbeast-stack" "$_SE/systemd-run.log" 2>/dev/null \
   && ! grep -q "kill -s KILL" "$_SE/systemctl.log" \
   && [[ "$(grep -n 'reset-failed openbeast-stack' "$_SE/systemctl.log" | head -1 | cut -d: -f1)" -gt \
         "$(grep -n 'show -p ActiveState' "$_SE/systemctl.log" | tail -1 | cut -d: -f1)" ]]; then
  pass "-d waits for a previous openbeast-stack still stopping, then launches (systemd-run no longer refuses the name)"
else
  fail "-d with a stack unit still deactivating (rc=$_SRC): $(tail -n 4 <<< "$_SO" | tr '\n' ' ') :: $(paste -sd';' "$_SE/systemctl.log" 2>/dev/null)"
fi
_settle forever OB_STACK_SETTLE_S=1
if [[ "$_SO" == *"still stopping after 1s: SIGKILL"* ]] && grep -q "kill -s KILL openbeast-stack" "$_SE/systemctl.log" \
   && grep -q -- "--unit=openbeast-stack" "$_SE/systemd-run.log" 2>/dev/null; then
  pass "…bounded: one that never finishes is SIGKILLed after OB_STACK_SETTLE_S, then the launch goes ahead"
else
  fail "-d with a stuck stack unit (rc=$_SRC): $(tail -n 4 <<< "$_SO" | tr '\n' ' ') :: $(paste -sd';' "$_SE/systemctl.log" 2>/dev/null)"
fi
_settle 0
if [[ "$_SO" != *"still stopping"* ]] && grep -q -- "-p TimeoutStopSec=30s" "$_SE/systemd-run.log" 2>/dev/null; then
  pass "…no wait when nothing is stopping; the stack unit gets TimeoutStopSec=30s (not systemd's 90 s, the outer unit's whole budget)"
else
  fail "stack unit stop timeout / no-wait control: $(cat "$_SE/systemd-run.log" 2>/dev/null) :: $(tail -n 3 <<< "$_SO" | tr '\n' ' ')"
fi
printf '#!/bin/bash\nexit 1\n' > "$_SE/bin/systemctl"

echo ""
echo "start.sh's missing-deps hint (UX-14):"
_DEPS_DIR="$_T/deps"; _sandbox "$_DEPS_DIR"; mkdir -p "$_DEPS_DIR/nodeps" "$_DEPS_DIR/deps"
# Whatever this box has installed, PYTHONPATH decides: one shim makes the
# import fail, the other makes it succeed.
echo 'raise ImportError("not installed (test shim)")' > "$_DEPS_DIR/nodeps/fastapi.py"
: > "$_DEPS_DIR/deps/fastapi.py"; : > "$_DEPS_DIR/deps/uvicorn.py"
_dp_env() { RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=http://$_LO:9" OPENBEAST_LLAMA_LOAD_GRACE=1 "$@"); }
_dp_env "PYTHONPATH=$_DEPS_DIR/nodeps"; _start_rc "$_DEPS_DIR" 40
if [[ $_SRC -eq 1 && "$_SO" == *"./scripts/pydeps.sh install"* && "$_SO" != *"pip install --user"* ]]; then
  pass "missing fastapi/uvicorn points at ./scripts/pydeps.sh install (not a bare pip --user)"
else
  fail "missing-deps hint (rc=$_SRC): $(tail -n 3 <<< "$_SO" | tr '\n' ' ')"
fi
_dp_env "PYTHONPATH=$_DEPS_DIR/deps"; _start_rc "$_DEPS_DIR" 40
RUN_ENV=()
if [[ "$_SO" != *"pydeps.sh install"* && "$_SO" == *"tool server exited during startup"* ]]; then
  pass "…and only when they are missing (control: with them, the start reaches the tool server)"
else
  fail "the deps hint fired with the packages importable (rc=$_SRC): $(tail -n 3 <<< "$_SO" | tr '\n' ' ')"
fi

echo ""
echo "The foreground banner after a compose failure (UX-16):"
# A foreground start taken all the way to its banner: unmanaged backend, a
# stub tool server that answers /health on this run's address, real curl
# (every URL start.sh probes is on $_LO), and a docker stub whose `compose`
# either fails or succeeds.
_BN="$_T/banner"; _sandbox "$_BN"; mkdir -p "$_BN/agents"; rm -f "$_BN/bin/curl"
cat > "$_BN/agents/openapi_tools.py" <<'PY'
import http.server, os, threading, time
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = b'{"status":"ok"}'
        self.send_response(200); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
srv = http.server.HTTPServer((os.environ["STUB_HOST"], 3001), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(60); os._exit(0)
PY
printf '#!/bin/bash\nexit 0\n' > "$_BN/scripts/configure-webui.sh"; chmod +x "$_BN/scripts/configure-webui.sh"
_banner_case() { # _banner_case <compose-rc> -> prints start.sh's output up to the banner
  local p i tool
  rm -rf "$_BN/.run"; mkdir -p "$_BN/.run"
  printf '#!/bin/bash\n[[ "$1" == compose ]] && exit %s\n[[ "$1" == info ]] && exit 0\nexit 1\n' "$1" > "$_BN/bin/docker"
  env -i HOME="$_BN/home" PATH="$_BN/bin:/usr/bin:/bin" OPENBEAST_SEARXNG_SECRET=x \
    OPENBEAST_BIND="$_LO" STUB_HOST="$_LO" OPENBEAST_LOGROTATE_AUTOINSTALL=false "PYTHONPATH=$_DEPS_DIR/deps" \
    OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=http://$_LO:9" OPENBEAST_LLAMA_LOAD_GRACE=1 \
    bash "$_BN/start.sh" > "$_BN/out" 2>&1 & p=$!; _PIDS="$_PIDS $p"
  for i in $(seq 1 300); do
    grep -q "Press Ctrl+C" "$_BN/out" 2>/dev/null && break
    kill -0 "$p" 2>/dev/null || break
    sleep 0.1
  done
  tool="$(cat "$_BN/.run/mcpo.pid" 2>/dev/null || true)"; [[ "$tool" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $tool"
  # The banner ends the start: healthcheck --restart may repair from here on.
  [[ -e "$_BN/.run/starting" ]] && echo "TEST: .run/starting still present at the banner"
  kill -TERM "$p" 2>/dev/null || true; wait "$p" 2>/dev/null || true
  cat "$_BN/out"
}
_O="$(_banner_case 1)"
if grep -q "Stack is running" <<< "$_O" && grep -q "Open WebUI:    NOT UP — docker compose failed" <<< "$_O" \
   && ! grep -qE '^  Open WebUI: +http://localhost:3000' <<< "$_O"; then
  pass "compose failed: the banner says Open WebUI is NOT UP and does not advertise its URL"
else
  fail "foreground banner after a compose failure: $(grep -E 'Stack is running|Open WebUI|Warning' <<< "$_O" | tr '\n' ' ') :: $(tail -n 3 <<< "$_O" | tr '\n' ' ')"
fi
grep -q "healthcheck.sh --restart" <<< "$_O" && pass "…and names the command that brings the frontend up" \
  || fail "no recovery command after the compose failure"
_O="$(_banner_case 0)"
if grep -qE '^  Open WebUI: +http://localhost:3000 \(container still starting' <<< "$_O" && ! grep -q "NOT UP" <<< "$_O"; then
  pass "compose succeeded: the URL is shown, as still starting (control)"
else
  fail "foreground banner after a good compose: $(grep -E 'Stack is running|Open WebUI|Warning' <<< "$_O" | tr '\n' ' ') :: $(tail -n 3 <<< "$_O" | tr '\n' ' ')"
fi
if grep -q "Stack is running" <<< "$_O" && ! grep -q "TEST: .run/starting still present" <<< "$_O"; then
  pass "the start-in-progress marker is gone by the banner (the watchdog may repair from there)"
else
  fail "start.sh still marks itself as starting at its banner"
fi
if [[ "$(grep -c '_webui_line' "$REPO_DIR/start.sh")" -ge 3 ]]; then
  pass "the -d launcher and the foreground banner share one Open WebUI row"
else
  fail "the two banners no longer share _webui_line"
fi

echo ""
echo "No KV warm-up request at boot (perf F5):"
if grep -qE 'v1/chat/completions|warm_kv_cache|KV cache warmed' "$REPO_DIR/start.sh"; then
  fail "start.sh still sends (or announces) a warm-up completion: $(grep -nE 'v1/chat/completions|warm_kv_cache|KV cache warmed' "$REPO_DIR/start.sh" | head -n 3 | tr '\n' ' ')"
else
  pass "start.sh sends no completion of its own at boot and prints no 'KV cache warmed'"
fi
grep -q 'generate-skill-index.py' "$REPO_DIR/start.sh" && pass "…the skill menu is still regenerated at start (control)" \
  || fail "the skill-menu regeneration went out with the warm-up"

echo ""
echo "Readiness is polled at 0.2 s against the same deadlines (perf F13):"
# The tool-server wait, lifted verbatim. `sleep` and `curl` are functions
# here: sleep records its argument (and can move the clock), curl fails a set
# number of times before it answers. Nothing is timed for real.
_PL="$_T/poll"; mkdir -p "$_PL"
python3 - "$REPO_DIR/start.sh" "$_PL/loop.sh" <<'PY'
import sys
src = open(sys.argv[1]).read()
a = src.index("MCPO_UP=0\n")
b = src.index('echo "Tool server ready on http://localhost:3001"', a)
open(sys.argv[2], "w").write(
    'set -euo pipefail\nHEALTH_HOST=127.0.0.1; MCPO_PID=$$; : > "$SLEEP_LOG"; echo 0 > "$SLEEP_LOG.n"\n'
    'sleep() { echo "$1" >> "$SLEEP_LOG"; SECONDS=$((SECONDS + ${CLOCK_STEP:-0})); }\n'
    # The probe count lives in a file: the loop reads curl's body through $(…).
    'curl() { local n; n=$(( $(cat "$SLEEP_LOG.n") + 1 )); echo "$n" > "$SLEEP_LOG.n"\n'
    '         [[ $n -gt ${CURL_FAILS:-0} ]] && echo \'{"status":"ok"}\'; }\n'
    '_ready_ours() { return 0; }\n_lost_bind() { echo "lost: $1" >&2; }\n'
    + src[a:b] + 'echo "UP after $(cat "$SLEEP_LOG.n") probes"\n')
PY
_O="$(SLEEP_LOG="$_PL/sleeps" CURL_FAILS=3 bash "$_PL/loop.sh" 2>&1)" || true
if [[ "$_O" == *"UP after 4 probes"* && "$(sort -u "$_PL/sleeps" | tr '\n' ' ')" == "0.2 " && "$(wc -l < "$_PL/sleeps")" -eq 3 ]]; then
  pass "the tool-server wait sleeps 0.2 s between probes (was 1 s after every miss)"
else
  fail "tool-server polling: '$_O', sleeps: $(tr '\n' ' ' < "$_PL/sleeps")"
fi
_O="$(SLEEP_LOG="$_PL/sleeps" CURL_FAILS=999 CLOCK_STEP=10 bash "$_PL/loop.sh" 2>&1)" && _PRC=0 || _PRC=$?
if [[ $_PRC -eq 1 && "$_O" == *"tool server not serving after 30s"* && "$(wc -l < "$_PL/sleeps")" -le 4 ]]; then
  pass "…and still gives up at the 30 s deadline, by the clock, not by a probe count (control)"
else
  fail "tool-server deadline (rc=$_PRC): '$_O', $(wc -l < "$_PL/sleeps") sleeps"
fi
# The same shape for every other readiness loop on the start path.
_slow="$(awk '/^(_spawn_ready|wait_llama_health|wait_hydra_routable)\(\) \{/,/^}/' "$REPO_DIR/start.sh" | grep -cE '^[[:space:]]*sleep 1$' || true)"
_iter="$(grep -cE 'for _i in \$\(seq 1 (20|30|60)\); do$' "$REPO_DIR/start.sh" || true)"
# (hydra's own 20 x 0.5 s launch wait and the docker-daemon wait are not
# readiness polls of ours to speed up: one `seq 1 20` and one `seq 1 30` stay.)
if [[ "$_slow" -eq 1 && "$_iter" -le 2 ]]; then
  pass "the spawn, model, hydra, router and gate waits poll at 0.2 s too"
else
  fail "a readiness loop still probes then sleeps 1 s (sleep-1 lines in the wait functions: $_slow, fixed-count loops: $_iter)"
fi

echo ""
echo "stop.sh parses its arguments before it stops anything (UX-01):"
_SA="$_T/stopargs"; _sandbox "$_SA"
printf '#!/bin/bash\necho "$*" >> "%s/docker.log"\nexit 0\n' "$_SA" > "$_SA/bin/docker"
_stop_rc() { # _stop_rc <args...> -> sets _SO (output) and _SRC (exit code)
  _SRC=0
  _SO="$(env -i HOME="$_SA/home" PATH="$_SA/bin:/usr/bin:/bin" timeout 60 bash "$_SA/stop.sh" "$@" 2>&1)" || _SRC=$?
}
for _a in --help -h; do
  rm -f "$_SA/.run/stopped" "$_SA/docker.log"
  _stop_rc "$_a"
  if [[ $_SRC -eq 0 && "$_SO" == *"Usage:"* && ! -e "$_SA/.run/stopped" && ! -e "$_SA/docker.log" ]]; then
    pass "stop.sh $_a prints usage, exits 0 and stops nothing (no marker, no compose down)"
  else
    fail "stop.sh $_a (rc=$_SRC) acted: marker=$([[ -e "$_SA/.run/stopped" ]] && echo yes || echo no) docker=$(cat "$_SA/docker.log" 2>/dev/null | tr '\n' ' ')"
  fi
done
rm -f "$_SA/.run/stopped" "$_SA/docker.log"
_stop_rc --stauts
if [[ $_SRC -eq 2 && "$_SO" == *"Unknown option: --stauts"* && ! -e "$_SA/.run/stopped" && ! -e "$_SA/docker.log" ]]; then
  pass "an unknown option exits 2, names it, and stops nothing"
else
  fail "stop.sh --stauts (rc=$_SRC): $(tr '\n' ' ' <<< "$_SO")"
fi
_stop_rc
if [[ $_SRC -eq 0 && -s "$_SA/.run/stopped" ]] && grep -q -- "down" "$_SA/docker.log"; then
  pass "…and a bare ./stop.sh still stops the stack and writes the marker (control)"
else
  fail "bare stop.sh (rc=$_SRC) no longer stops: $(tr '\n' ' ' <<< "$_SO")"
fi

# ---------------------------------------------------------------------------
# UX-12 / S13 (2026-10-09): a command that only READS must not create
# openbeast.conf. conf.sh minted SEARXNG_SECRET for whoever sourced it first —
# doctor.sh, a report-only healthcheck.sh and the --check-default-admin probe
# included. OB_CONF_READONLY=1 is the caller's way to say "read only".
# ---------------------------------------------------------------------------
echo ""
echo "read-only commands leave openbeast.conf alone (OB_CONF_READONLY):"
_RO="$_T/ro"; _sandbox "$_RO"
cp "$REPO_DIR/scripts/configure-webui.sh" "$_RO/scripts/"
_ro_fresh() { rm -f "$_RO/openbeast.conf"; }
_ro_fresh
_run "$_RO" "$_RO/scripts/doctor.sh" >/dev/null
[[ ! -e "$_RO/openbeast.conf" ]] && pass "doctor.sh on a fresh checkout creates no openbeast.conf" \
  || fail "doctor.sh created openbeast.conf: $(tr '\n' ' ' < "$_RO/openbeast.conf")"
_ro_fresh
_run "$_RO" "$_RO/scripts/healthcheck.sh" >/dev/null
[[ ! -e "$_RO/openbeast.conf" ]] && pass "a report-only healthcheck.sh creates no openbeast.conf" \
  || fail "healthcheck.sh (no --restart) created openbeast.conf"
_ro_fresh
_run "$_RO" "$_RO/scripts/configure-webui.sh" --check-default-admin >/dev/null
[[ ! -e "$_RO/openbeast.conf" ]] && pass "configure-webui.sh --check-default-admin creates no openbeast.conf" \
  || fail "the read-only admin probe created openbeast.conf"
_ro_src() { # _ro_src [VAR=val] — source the sandbox conf.sh, print the secret it resolved
  env -i HOME="$_RO/home" PATH="$_RO/bin:/usr/bin:/bin" REPO_DIR="$_RO" "$@" \
    bash -c 'source "$REPO_DIR/scripts/lib/conf.sh" 2>/dev/null; printf "%s" "$OPENBEAST_SEARXNG_SECRET"'
}
_ro_fresh
_S="$(_ro_src OB_CONF_READONLY=1)"
if [[ -z "$_S" && ! -e "$_RO/openbeast.conf" ]]; then
  pass "OB_CONF_READONLY=1: no file, and no throwaway secret a compose call could run with"
else
  fail "OB_CONF_READONLY=1 still minted a secret ('${_S:0:8}…') or wrote the file"
fi
# Negative controls: without the flag (and with any other value) the secret
# is still minted and persisted 0600 — daemon mode depends on that.
for _v in "" "OB_CONF_READONLY=0" "OB_CONF_READONLY=true"; do
  _ro_fresh
  # shellcheck disable=SC2086  # an empty $_v must vanish, not become an argument
  _S="$(_ro_src $_v)"
  if [[ ${#_S} -eq 64 && "$(_mode "$_RO/openbeast.conf" 2>/dev/null)" == "600" ]] \
     && grep -q "^SEARXNG_SECRET=$_S\$" "$_RO/openbeast.conf"; then
    pass "'${_v:-flag unset}': the secret is minted and saved 0600 (control)"
  else
    fail "'${_v:-flag unset}': conf.sh no longer persists SEARXNG_SECRET"
  fi
done
# An existing secret is READ under the flag — read-only is not "blank".
_S2="$(_ro_src OB_CONF_READONLY=1)"
[[ -n "$_S" && "$_S2" == "$_S" ]] && pass "OB_CONF_READONLY=1 still reads a secret that is already there" \
  || fail "OB_CONF_READONLY=1 dropped an existing SEARXNG_SECRET"
# --restart may `docker compose up`, which needs the secret: not read-only.
_ro_fresh
_run "$_RO" "$_RO/scripts/healthcheck.sh" --restart >/dev/null
grep -q '^SEARXNG_SECRET=' "$_RO/openbeast.conf" 2>/dev/null \
  && pass "healthcheck.sh --restart keeps the writable behaviour (compose needs the secret)" \
  || fail "healthcheck.sh --restart ran without a SearXNG secret"

# ---------------------------------------------------------------------------
# UX-17 (2026-10-09): on a stack that is simply not running, doctor printed a
# "not responding" row per service, each with a different fix, and never the
# one sentence that was true; healthcheck ended on a count and no next step.
# ---------------------------------------------------------------------------
echo ""
echo "a stack that is not running is said once, with the one fix:"
_N="$_T/down"; _sandbox "$_N"
# Its own hardware: doctor's GPU rows must not depend on the card (or the lack
# of one) in the box running this test.
printf 'ob_detect_gpu() { OB_GPU_VENDOR=nvidia; OB_GPU_NAME="Stub 32G"; OB_VRAM_MB=32000; }\n' > "$_N/scripts/lib/hardware.sh"
# _rc <dir> <script> [args] — like _run, but stdout+stderr in $_O and the
# script's OWN exit code in $_RC (never `cmd | grep` on it under pipefail).
_rc() {
  local d="$1"; shift
  _RC=0
  _O="$(env -i HOME="$d/home" PATH="$d/bin:/usr/bin:/bin" ${RUN_ENV[@]+"${RUN_ENV[@]}"} bash "$@" 2>&1)" || _RC=$?
}
_per_service='llama.cpp server not responding|identity tool server not responding|Open WebUI not responding|beast-chat enabled but not responding|beast-gate not responding|beast-artifact not responding'
printf '%s\n' BEAST_CHAT=true BEAST_ARTIFACT=true EDGE_GATE=true > "$_N/openbeast.conf"
_rc "$_N" "$_N/scripts/doctor.sh"
if [[ "$(grep -c 'Stack is not running' <<< "$_O")" == "1" ]] \
   && grep -qxF "  ! Stack is not running — start it: ./start.sh -d" <<< "$_O" \
   && ! grep -qE "$_per_service" <<< "$_O"; then
  pass "doctor: one 'Stack is not running — start it: ./start.sh -d' line replaces six per-service rows"
else
  fail "doctor on a stopped stack: $(grep -E "Stack is not|$_per_service" <<< "$_O" | tr '\n' ' ')"
fi
if [[ "$(tail -n1 <<< "$_O")" == "Next: ./start.sh -d" && $_RC -eq 0 ]]; then
  pass "…it ends on 'Next: ./start.sh -d', and a stopped stack is still exit 0 (warnings only)"
else
  fail "doctor's last line / exit on a stopped stack: '$(tail -n1 <<< "$_O")' rc=$_RC"
fi
echo "2026-10-09T08:00:00 ./stop.sh" > "$_N/.run/stopped"
_rc "$_N" "$_N/scripts/doctor.sh"
grep -qxF "  ! Stack is not running (stopped on purpose 2026-10-09T08:00:00) — start it: ./start.sh -d" <<< "$_O" \
  && pass "…with ./stop.sh's marker it says when it was stopped on purpose" \
  || fail "stopped-on-purpose line: $(grep 'Stack is' <<< "$_O")"
echo "2026-10-09T08:05:00 supervisor gave up: llama-server exited 4 times (status 1)" > "$_N/.run/stopped"
_rc "$_N" "$_N/scripts/doctor.sh"
grep -qF "Stack is not running (it gave up 2026-10-09T08:05:00: supervisor gave up: llama-server exited 4 times (status 1) — see .run/stack.log) — start it: ./start.sh -d" <<< "$_O" \
  && pass "…and a supervisor that GAVE UP is not called 'on purpose' (reason + .run/stack.log named)" \
  || fail "gave-up line: $(grep 'Stack is' <<< "$_O")"
rm -f "$_N/.run/stopped"
# "Next:" names something to RUN. A failure whose second line only explains
# (an 8 GB card: "OpenBeast targets 3090 / 4090 class and up") must not take
# the line from the one command that applies.
cp "$_N/scripts/lib/hardware.sh" "$_N/hardware.keep"
printf 'ob_detect_gpu() { OB_GPU_VENDOR=nvidia; OB_GPU_NAME="Stub 8G"; OB_VRAM_MB=8000; }\n' > "$_N/scripts/lib/hardware.sh"
_rc "$_N" "$_N/scripts/doctor.sh"
if grep -q "below the 24 GB floor" <<< "$_O" && [[ $_RC -eq 1 && "$(tail -n1 <<< "$_O")" == "Next: ./start.sh -d" ]]; then
  pass "a failure that only explains does not hijack 'Next:' (still ./start.sh -d; exit 1 for the failure)"
else
  fail "Next with an explanatory failure: rc=$_RC last='$(tail -n1 <<< "$_O")'"
fi
cp "$_N/hardware.keep" "$_N/scripts/lib/hardware.sh"
# Negative control 1: a live supervisor whose services do not answer yet
# (starting, or broken) is NOT "not running" — every row is shown.
bash -c 'sleep 60; :' start.sh &   # `; :` keeps bash (and "start.sh") on the command line
_SUP=$!; _PIDS="$_PIDS $_SUP"
echo "$_SUP" > "$_N/.run/supervisor.pid"
_rc "$_N" "$_N/scripts/doctor.sh"
if ! grep -q "Stack is not running" <<< "$_O" && [[ "$(grep -cE "$_per_service" <<< "$_O")" == "6" ]]; then
  pass "with a live supervisor the per-service rows are all shown (control)"
else
  fail "live supervisor: $(grep -cE "$_per_service" <<< "$_O") rows, headline: $(grep 'Stack is' <<< "$_O")"
fi
kill "$_SUP" 2>/dev/null || true
rm -f "$_N/.run/supervisor.pid"
# Negative control 2: no supervisor, but the core answers (the watchdog
# relaunched it) — a row that is down is a real row.
cat > "$_N/bin/curl" <<'SH'
#!/bin/bash
url=""; w=0
for a in "$@"; do [[ "$a" == http* ]] && url="$a"; [[ "$a" == "%{http_code}" ]] && w=1; done
case "$url" in
  *:8080/*|*:3001/*) [[ $w -eq 1 ]] && { printf '200'; exit 0; }; printf '{"status":"ok"}'; exit 0 ;;
esac
[[ $w -eq 1 ]] && printf '000'
exit 7
SH
_rc "$_N" "$_N/scripts/doctor.sh"
if ! grep -q "Stack is not running" <<< "$_O" && grep -q "Open WebUI not responding (:3000)" <<< "$_O" \
   && grep -q "beast-gate not responding" <<< "$_O"; then
  pass "with the core answering, a dead WebUI / gate is still its own warning (control)"
else
  fail "core up: $(grep -E "Stack is not|$_per_service" <<< "$_O" | tr '\n' ' ')"
fi
if [[ "$(tail -n1 <<< "$_O")" == "Next: "* && "$(tail -n1 <<< "$_O")" != "Next: ./start.sh -d" ]]; then
  pass "…and 'Next:' then names a warning's fix, not ./start.sh"
else
  fail "Next line with the core up: '$(tail -n1 <<< "$_O")'"
fi
# A published surface over a dead server stays a FAILURE on a stopped stack
# (the mount is live and 502s; exit 1 is kept) — with the same one fix.
printf '#!/bin/bash\nexit 1\n' > "$_N/bin/curl"
cat > "$_N/bin/tailscale" <<'SH'
#!/bin/bash
if [[ "$1 $2" == "serve status" ]]; then
  printf 'https://beast.example.ts.net:8446 (tailnet only)\n|-- / proxy http://127.0.0.1:3004\n'; exit 0
fi
exit 1
SH
_rc "$_N" "$_N/scripts/doctor.sh"
if grep -qF "✗ :8446 is published but beast-artifact is NOT responding" <<< "$_O" && [[ $_RC -eq 1 ]] \
   && grep -A1 -F ":8446 is published" <<< "$_O" | grep -qF "fix: ./start.sh -d (the stack is not running" \
   && [[ "$(tail -n1 <<< "$_O")" == "Next: ./start.sh -d (the stack is not running"* ]]; then
  pass "a published :8446 over a stopped stack still FAILs (exit 1), and its fix is ./start.sh -d too"
else
  fail "published surface on a stopped stack: rc=$_RC $(grep -A1 -F ':8446' <<< "$_O" | tr '\n' ' ') last='$(tail -n1 <<< "$_O")'"
fi
printf '#!/bin/bash\nexit 1\n' > "$_N/bin/tailscale"

# The shipped default has no leaderboard row on a fresh install (results are
# not checked in): that was a permanent warning nobody could clear.
echo ""
echo "doctor.sh: 'no leaderboard row' is information, not a warning:"
mkdir -p "$_N/evals"
: > "$_N/openbeast.conf"
printf '#!/bin/bash\nexec true\n' > "$_N/scripts/serve-here.sh"
cat > "$_N/evals/benchmark_all.py" <<'PY'
MODELS = [
    {"slug": "here-q5", "name": "Here 27B Q5", "serve": "scripts/serve-here.sh"},
]
PY
echo '{"entries": []}' > "$_N/evals/leaderboard.json"
RUN_ENV=(OPENBEAST_SERVE_SCRIPT=serve-here.sh)
_rc "$_N" "$_N/scripts/doctor.sh"; _A="$_O"
_rc "$_N" "$_N/scripts/doctor.sh" --quiet; _Q="$_O"
if grep -qF "  - default model 'Here 27B Q5' has no leaderboard row on this host" <<< "$_A" \
   && grep -qF "benchmark_all.py --models here-q5" <<< "$_A" \
   && ! grep -qE '^  ! .*leaderboard' <<< "$_A" && ! grep -q "leaderboard" <<< "$_Q"; then
  pass "an unbenchmarked default is an info row with the optional command (and silent under --quiet)"
else
  fail "leaderboard row: $(grep -i leaderboard <<< "$_A" | tr '\n' ' ') quiet=$(grep -ci leaderboard <<< "$_Q")"
fi
RUN_ENV=(OPENBEAST_SERVE_SCRIPT=serve-elsewhere.sh)
_rc "$_N" "$_N/scripts/doctor.sh"
RUN_ENV=()
grep -qE "^  ! default serve script 'serve-elsewhere.sh' is not registered" <<< "$_O" \
  && pass "…a serve script the eval registry does not know is still a warning (control)" \
  || fail "unregistered serve script: $(grep -i 'registered' <<< "$_O")"
# U065-1: a serve script kept out of the v4 sweep ON PURPOSE (BENCH_EXCLUDED;
# the RTX 5090 default is measured on the v5 board) is an info row naming
# its v5 default row, not the "unevaluated model" warning.
cat >> "$_N/evals/benchmark_all.py" <<'PY'
BENCH_EXCLUDED = {
    "scripts/serve-v5only.sh":
        "Measured on the v5 board through its campaign arm. Not this sweep.",
    "scripts/serve-later.sh":
        "A one-day job that starves the queue. Register it when scheduled.",
}
PY
mkdir -p "$_N/evals/boards/v5"
cat > "$_N/evals/boards/v5/board.json" <<'JSON'
{"defaults": [{"platform": "rtx5090", "label": "1x RTX 5090", "run": "V5-ROW",
  "since": "2026-12-14", "note": "the default (scripts/serve-v5only.sh; scripts/engine.sh use default)"}]}
JSON
RUN_ENV=(OPENBEAST_SERVE_SCRIPT=serve-v5only.sh)
_rc "$_N" "$_N/scripts/doctor.sh"
if grep -qF "  - default 'serve-v5only.sh' is measured on the v5 board, not the v4 sweep (row V5-ROW, the 1x RTX 5090 default since 2026-12-14" <<< "$_O" \
   && ! grep -q "not registered in evals/benchmark_all.py" <<< "$_O"; then
  pass "a BENCH_EXCLUDED default on the v5 board is an info row quoting its v5 row"
else
  fail "excluded v5 default: $(grep -iE 'v5 board|registered' <<< "$_O" | tr '\n' ' ')"
fi
RUN_ENV=(OPENBEAST_SERVE_SCRIPT=serve-later.sh)
_rc "$_N" "$_N/scripts/doctor.sh"
RUN_ENV=()
if grep -qF "  - default 'serve-later.sh' is kept out of the v4 sweep on purpose (evals/benchmark_all.py BENCH_EXCLUDED: A one-day job that starves the queue)" <<< "$_O" \
   && ! grep -q "not registered in evals/benchmark_all.py" <<< "$_O"; then
  pass "…an excluded script with no v5 default row quotes the exclusion reason"
else
  fail "excluded script: $(grep -iE 'v4 sweep|registered' <<< "$_O" | tr '\n' ' ')"
fi
# X01-9: the RTX 5090 default is now an opt-in MODELS entry ("sweep": False,
# so profile.py --model can run it) instead of a BENCH_EXCLUDED one; doctor
# still names its v5 default row, not "no leaderboard row".
cat > "$_N/evals/benchmark_all.py" <<'PY'
MODELS = [
    {"slug": "here-q5", "name": "Here 27B Q5", "serve": "scripts/serve-here.sh"},
    {"slug": "v5only", "name": "V5 Only", "serve": "scripts/serve-v5only.sh",
     "sweep": False},
]
PY
RUN_ENV=(OPENBEAST_SERVE_SCRIPT=serve-v5only.sh)
_rc "$_N" "$_N/scripts/doctor.sh"
RUN_ENV=()
if grep -qF "  - default 'serve-v5only.sh' is measured on the v5 board, not the v4 sweep (row V5-ROW, the 1x RTX 5090 default since 2026-12-14" <<< "$_O" \
   && ! grep -q "has no leaderboard row" <<< "$_O" \
   && ! grep -q "not registered in evals/benchmark_all.py" <<< "$_O"; then
  pass "an opt-in MODELS default (sweep False) on the v5 board is an info row quoting its v5 row"
else
  fail "opt-in v5 default: $(grep -iE 'v5 board|registered|leaderboard' <<< "$_O" | tr '\n' ' ')"
fi
rm -rf "$_N/evals/boards"

echo ""
echo "healthcheck.sh ends on a next step:"
_K="$_T/hcnext"; _sandbox "$_K"
_rc "$_K" "$_K/scripts/healthcheck.sh"
if [[ "$(tail -n1 <<< "$_O")" == "Stack is not running — start it: ./start.sh -d" && $_RC -eq 1 ]] \
   && grep -q "DOWN llama.cpp server" <<< "$_O" && grep -qE '^[0-9]+ of [0-9]+ services unhealthy\.$' <<< "$_O"; then
  pass "nothing answering: the count is followed by 'Stack is not running — start it: ./start.sh -d' (exit 1 kept)"
else
  fail "healthcheck on a stopped stack: rc=$_RC last='$(tail -n1 <<< "$_O")'"
fi
echo "2026-10-09T08:00:00 ./stop.sh" > "$_K/.run/stopped"
_rc "$_K" "$_K/scripts/healthcheck.sh"
[[ "$(tail -n1 <<< "$_O")" == "Stack is not running (stopped on purpose 2026-10-09T08:00:00) — start it: ./start.sh -d" ]] \
  && pass "…naming ./stop.sh's marker when there is one" || fail "healthcheck with a marker: '$(tail -n1 <<< "$_O")'"
# The watchdog (--restart) has already acted: its output gets no extra line.
_rc "$_K" "$_K/scripts/healthcheck.sh" --restart
if ! grep -qE '^(Next:|Stack is not running)' <<< "$_O" && grep -qE 'services unhealthy\.$' <<< "$_O"; then
  pass "--restart output is unchanged: no next-step line after the count"
else
  fail "--restart grew a next-step line: $(grep -E '^(Next:|Stack is not)' <<< "$_O" | tr '\n' ' ')"
fi
rm -f "$_K/.run/stopped"
# The tool server answers, llama does not: not "stopped" — restart what is down.
printf '#!/bin/bash\nfor a in "$@"; do [[ "$a" == http*:3001/* ]] && { printf "{\\"status\\":\\"ok\\"}"; exit 0; }; done\nexit 7\n' > "$_K/bin/curl"
_rc "$_K" "$_K/scripts/healthcheck.sh"
if [[ "$(tail -n1 <<< "$_O")" == "Next: ./scripts/healthcheck.sh --restart"* ]] && ! grep -q "Stack is not running" <<< "$_O"; then
  pass "partly down (tool server up): 'Next: ./scripts/healthcheck.sh --restart' instead (control)"
else
  fail "partly-down next step: '$(tail -n1 <<< "$_O")'"
fi
# Everything answers: no next step at all.
printf '#!/bin/bash\n[[ "$1" == status ]] && { echo "{\\"Self\\":{\\"Online\\":true}}"; exit 0; }\nexit 1\n' > "$_K/bin/tailscale"
printf '#!/bin/bash\nprintf "{\\"status\\":\\"ok\\",\\"version\\":\\"x\\"} searx"\nexit 0\n' > "$_K/bin/curl"
_rc "$_K" "$_K/scripts/healthcheck.sh"
if [[ $_RC -eq 0 ]] && grep -qE '^All [0-9]+ services healthy\.$' <<< "$_O" && ! grep -qE '^(Next:|Stack is not)' <<< "$_O"; then
  pass "all healthy: exit 0 and no next-step line (control)"
else
  fail "healthy stack: rc=$_RC $(tail -n2 <<< "$_O" | tr '\n' ' ')"
fi

# U066-4: current llama-server reports is_processing (no state); the count
# read 0 while a campaign generated. Both shapes count (the dashboard's rule).
echo ""
echo "healthcheck.sh's slot count, both llama-server shapes:"
_K="$_T/hcslots"; _sandbox "$_K"
for _shape in '[{"id":0,"is_processing":true},{"id":1,"is_processing":false}]|current (is_processing)' \
              '[{"id":0,"state":1},{"id":1,"state":0}]|older (state)'; do
  printf '#!/bin/bash\nfor a in "$@"; do [[ "$a" == */slots ]] && { printf %%s %q; exit 0; }; done\nexit 1\n' \
    "${_shape%%|*}" > "$_K/bin/curl"
  _rc "$_K" "$_K/scripts/healthcheck.sh"
  grep -qxF "  Slots: 1/2 active" <<< "$_O" \
    && pass "one busy slot of two reads 'Slots: 1/2 active' — ${_shape#*|}" \
    || fail "slot count, ${_shape#*|}: $(grep 'Slots:' <<< "$_O")"
done
printf '#!/bin/bash\nexit 1\n' > "$_K/bin/curl"

# U066-5 + U066-3: a failing tailscaled restart under set -e ended the pass
# before the report and the summary; and every watchdog relaunch must be
# moved into the memory-capped openbeast-stack scope (the watchdog unit runs
# with KillMode=process, so a relaunch stays in ITS cgroup otherwise).
echo ""
echo "healthcheck.sh --restart: tailscaled failure survives, relaunches join the stack scope:"
printf '#!/bin/bash\n[[ "$1 $2" == "-n true" ]] && exit 0\nexit 1\n' > "$_K/bin/sudo"
printf '#!/bin/bash\n[[ "$*" == *"is-active"*"openbeast-stack.service"* ]] && exit 0\nexit 1\n' > "$_K/bin/systemctl"
printf '#!/bin/bash\nprintf "%%s\\n" "$*" >> "%s/busctl.log"\nexit 0\n' "$_K" > "$_K/bin/busctl"
chmod +x "$_K/bin/sudo" "$_K/bin/systemctl" "$_K/bin/busctl"
rm -f "$_K/busctl.log"
_rc "$_K" "$_K/scripts/healthcheck.sh" --restart
if grep -qF "→ restart FAILED (systemctl restart tailscaled)" <<< "$_O" \
   && grep -qE 'services unhealthy\.$' <<< "$_O"; then
  pass "a failed tailscaled restart prints FAILED and the pass still reaches its summary"
else
  fail "tailscaled restart failure: rc=$_RC $(grep -iE 'tailscale|unhealthy' <<< "$_O" | tr '\n' ' ')"
fi
# The tool server's relaunch fails in the sandbox (no agents/), so its pidfile
# is gone again; the attach call happened right after the launch.
if grep -qE "AttachProcessesToUnit ssau openbeast-stack.service / 1 [0-9]+$" "$_K/busctl.log" 2>/dev/null \
   && grep -qF "restarting tool server" <<< "$_O"; then
  pass "a watchdog relaunch is attached to the active openbeast-stack scope"
else
  fail "relaunch attach: busctl: $(tr '\n' ' ' < "$_K/busctl.log" 2>/dev/null) out: $(grep -i 'tool server' <<< "$_O" | tr '\n' ' ')"
fi
for _c in sudo systemctl; do printf '#!/bin/bash\nexit 1\n' > "$_K/bin/$_c"; done
rm -f "$_K/bin/busctl"

# ---------------------------------------------------------------------------
# UX-14 (2026-10-09): doctor's fix for a missing pinned package was a bare
# `pip install --user -r agents/requirements.txt` — refused by PEP 668 on
# Arch / Debian 12+ / Ubuntu 24.04, and outside the hash-pinned lock.
# ---------------------------------------------------------------------------
echo ""
echo "doctor.sh's missing-dependency hint:"
_PYDEPS_DIR="$_T/pydeps"; _sandbox "$_PYDEPS_DIR"
mkdir -p "$_PYDEPS_DIR/agents"
printf 'obnotapackage==1.2.3\nobnotpackage2==4.5\n' > "$_PYDEPS_DIR/agents/requirements.txt"
# python3 -m pip show: "not installed" for everything; any other python3 call
# goes to the real interpreter. Every call is logged: doctor reads all pins in
# ONE interpreter now (lib/pyversions.sh), never a pip startup per pin.
printf '#!/bin/bash\necho "$1 $2 $3" >> "%s/py.log"\n[[ "$1 $2 $3" == "-m pip show" ]] && exit 1\nexec /usr/bin/python3 "$@"\n' "$_PYDEPS_DIR" > "$_PYDEPS_DIR/bin/python3"
chmod +x "$_PYDEPS_DIR/bin/python3"
_O="$(_run "$_PYDEPS_DIR" "$_PYDEPS_DIR/scripts/doctor.sh")"
if ! grep -q -- '-m pip show' "$_PYDEPS_DIR/py.log" && grep -qF "✗ obnotpackage2 not installed (pinned 4.5)" <<< "$_O"; then
  pass "doctor reads every pin's version without a pip startup per pin (review 2026-11-16)"
else
  fail "doctor pin versions: $(grep -c -- '-m pip show' "$_PYDEPS_DIR/py.log") pip show calls; $(grep -F 'obnotpackage2' <<< "$_O")"
fi
if grep -qF "✗ obnotapackage not installed (pinned 1.2.3)" <<< "$_O" \
   && grep -A1 -F "obnotapackage not installed" <<< "$_O" | grep -qF "fix: ./scripts/pydeps.sh install"; then
  pass "a missing pinned package points at ./scripts/pydeps.sh install"
else
  fail "missing-dep hint: $(grep -A1 -F 'obnotapackage' <<< "$_O" | tr '\n' ' ')"
fi
if grep -q 'pip install --user -r' <<< "$_O"; then
  fail "doctor still recommends a bare 'pip install --user -r' (PEP 668 refuses it)"
else
  pass "…and no longer recommends a bare 'pip install --user -r'"
fi

# ---------------------------------------------------------------------------
# UX-13 (2026-10-09): doctor shows conf.sh's lint findings as rows. The
# parsing itself is pinned in tests/test_conf_secrets.sh §7; this is the
# "surfaced in doctor, as a warning, once" half.
# ---------------------------------------------------------------------------
echo ""
echo "doctor.sh surfaces openbeast.conf typos and bad values:"
_LINT_DIR="$_T/lint"; _sandbox "$_LINT_DIR"
cp "$REPO_DIR/openbeast.conf.example" "$_LINT_DIR/"
printf 'SEARXNG_SECRET=s\nEDGE_GTAE=true\nREASONING_BUDGET=lots\nSERVE_SCRIPT=serve-nope.sh\n' > "$_LINT_DIR/openbeast.conf"
chmod 600 "$_LINT_DIR/openbeast.conf"
_O="$(_run "$_LINT_DIR" "$_LINT_DIR/scripts/doctor.sh")"
if grep -qF "! openbeast.conf: unknown key 'EDGE_GTAE' — did you mean EDGE_GATE?" <<< "$_O" \
   && grep -qF "! REASONING_BUDGET='lots' is not an integer" <<< "$_O" \
   && grep -qF "! openbeast.conf: SERVE_SCRIPT='serve-nope.sh' names no file in scripts/" <<< "$_O"; then
  pass "doctor rows: the typo'd key (with its suggestion), the non-integer budget, the missing serve script"
else
  fail "doctor did not surface the conf problems: $(grep -iE 'unknown|REASONING|SERVE_SCRIPT' <<< "$_O" | tr '\n' ' ')"
fi
if [[ "$(grep -c "EDGE_GTAE" <<< "$_O")" == "1" ]] && ! grep -q "^WARNING: openbeast.conf" <<< "$_O"; then
  pass "…each said once, as a row (conf.sh's own stderr copy is switched off under doctor)"
else
  fail "doctor repeated the lint: $(grep -c EDGE_GTAE <<< "$_O") line(s) mention the typo"
fi
_verdict() { sed -n 's/^doctor: [0-9]* ok, \([0-9]*\) warning(s), \([0-9]*\) failure(s).*/\1 \2/p' <<< "$1"; }
read -r _LW _LF <<< "$(_verdict "$_O")"
printf 'SEARXNG_SECRET=s\nEDGE_GATE=false\n' > "$_LINT_DIR/openbeast.conf"
_O="$(_run "$_LINT_DIR" "$_LINT_DIR/scripts/doctor.sh")"
read -r _CW _CF <<< "$(_verdict "$_O")"
if grep -qF "✓ openbeast.conf: no unknown keys" <<< "$_O" && ! grep -q "unknown key '" <<< "$_O"; then
  pass "a clean conf gets one green row and no warning (control)"
else
  fail "clean conf: $(grep -iE 'unknown' <<< "$_O" | tr '\n' ' ')"
fi
# Same sandbox, same everything else: the three findings add exactly three
# warnings and not one failure.
if [[ -n "${_CW:-}" && "${_LW:-}" == "$((_CW + 3))" && "${_LF:-x}" == "$_CF" ]]; then
  pass "…and they are WARNINGS: +3 warnings, the failure count does not move"
else
  fail "conf findings changed doctor's verdict wrongly: ${_LW:-?}w/${_LF:-?}f with them, ${_CW:-?}w/${_CF:-?}f without"
fi

# ---------------------------------------------------------------------------
# stack-lifecycle review (2026-11): the watchdog against a start in progress
# and a stop in the middle of its tick, relaunches and readiness that must be
# OUR process, the legacy mcpo sweep, and an inline comment on BIND_HOST.
# ---------------------------------------------------------------------------
echo ""
echo "stack-lifecycle review (2026-11):"
_SL="$_T/sl"; _sandbox "$_SL"; mkdir -p "$_SL/agents" "$_SL/pydeps"
: > "$_SL/pydeps/fastapi.py"; : > "$_SL/pydeps/uvicorn.py"
printf '#!/bin/bash\necho "$*" >> "$DOCKER_LOG"\nexit 0\n' > "$_SL/bin/docker"; chmod +x "$_SL/bin/docker"
# curl: everything answers, except the ports in $CURL_DOWN (and those in
# $CURL_DOWN_ONCE, for their first probe only). A probe of a port in
# $CURL_STOP_ON first writes .run/stopped: ./stop.sh landing mid-tick.
cat > "$_SL/bin/curl" <<'SH'
#!/bin/bash
url=""; for a in "$@"; do [[ "$a" == http* ]] && url="$a"; done
port="${url#http://*:}"; port="${port%%/*}"
for p in ${CURL_STOP_ON:-}; do [[ "$port" == "$p" ]] && echo "2026-11-15T00:00:00 test ./stop.sh" > "$SL_RUN/stopped"; done
for p in ${CURL_DOWN:-}; do [[ "$port" == "$p" ]] && exit 7; done
for p in ${CURL_DOWN_ONCE:-}; do
  [[ "$port" == "$p" && ! -e "$SL_RUN/.down-once-$p" ]] && { : > "$SL_RUN/.down-once-$p"; exit 7; }
done
case "$url" in
  *:3000/*)      printf '{"version":"x"}' ;;
  *:8888*)       printf '<title>searxng</title>' ;;
  */gate/health) printf '{"status":"ok","service":"beast-gate"}' ;;
  *)             printf '{"status":"ok"}' ;;
esac
SH
chmod +x "$_SL/bin/curl"
# The tool server, by $TOOL_MODE: exit (dies at once), linger (alive 3 s,
# never binds), serve (binds $STUB_HOST:3001), race (a DETACHED child takes
# :3001 and answers, while this process dies 2 s later — the bind race).
# Every run notes whether .run/starting existed when it was spawned.
cat > "$_SL/agents/openapi_tools.py" <<'PY'
import http.server, os, sys, threading, time
open(os.environ["SL_MARK"], "a").write(
    "ran starting=%s\n" % os.path.exists(os.path.join(os.environ["SL_RUN"], "starting")))
mode = os.environ.get("TOOL_MODE", "exit")
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = b'{"status":"ok"}'
        self.send_response(200); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
def serve():
    srv = http.server.HTTPServer((os.environ["STUB_HOST"], 3001), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
if mode == "linger":
    time.sleep(3)
elif mode == "serve":
    serve(); time.sleep(20); os._exit(0)
elif mode == "race":
    if os.fork() == 0:
        os.setsid()
        fd = os.open(os.devnull, os.O_RDWR)
        for i in (0, 1, 2): os.dup2(fd, i)
        serve()
        open(os.environ["SL_SQUAT"], "w").write(str(os.getpid()))
        time.sleep(20); os._exit(0)
    time.sleep(2)
sys.exit(1)
PY
printf 'import sys\nsys.exit(1)\n' > "$_SL/agents/edge.py"
_sl_hc() { # _sl_hc [VAR=value...] — one healthcheck --restart tick; prints its output
  : > "$_SL/docker.log"; : > "$_SL/mark"; rm -f "$_SL/.run"/.down-once-*
  RUN_ENV=(DOCKER_LOG="$_SL/docker.log" SL_RUN="$_SL/.run" SL_MARK="$_SL/mark" SL_SQUAT="$_SL/squat"
           STUB_HOST="$_LO" OPENBEAST_BIND="$_LO" "$@")
  _run "$_SL" "$_SL/scripts/healthcheck.sh" --restart
  RUN_ENV=()
}
_sl_reap() { # stop whatever the last tick relaunched (by its record)
  local f p
  for f in mcpo edge; do
    p="$(cat "$_SL/.run/$f.pid" 2>/dev/null || true)"
    [[ "$p" =~ ^[0-9]+$ ]] && kill "$p" 2>/dev/null || true
  done
}

# 1. A live supervisor that has not reached its banner: report only. It
#    starts the tool server itself after the model load, and a copy started
#    here raced it for the port.
sleep 120 & _SUP=$!; _PIDS="$_PIDS $_SUP"
bash -c 'source "$1"; ob_pid_record "$2" "$3"' _ "$REPO_DIR/scripts/lib/proc.sh" "$_SL/.run/supervisor.pid" "$_SUP"
echo "$_SUP" > "$_SL/.run/starting"
_O="$(_sl_hc CURL_DOWN=3001)"
if [[ ! -s "$_SL/mark" && "$_O" == *"Stack is starting (supervisor pid $_SUP)"* ]]; then
  pass "a start in progress (live supervisor + .run/starting): the watchdog relaunches nothing"
else
  fail "the watchdog raced a starting supervisor: tool server ran $(wc -l < "$_SL/mark")x: $(grep -F '→' <<< "$_O" | tr '\n' ' ')"
fi
rm -f "$_SL/.run/starting"
_O="$(_sl_hc CURL_DOWN=3001 TOOL_MODE=exit)"
if [[ -s "$_SL/mark" && "$_O" == *"restart FAILED: the relaunched tool server exited"* ]]; then
  pass "…past the banner a DOWN tool server is relaunched, and one that dies is named at once (control)"
else
  fail "no relaunch without the marker: $(grep -F '→' <<< "$_O" | tr '\n' ' ')"
fi
echo "999999" > "$_SL/.run/starting"
_O="$(_sl_hc CURL_DOWN=3001 TOOL_MODE=exit)"
if [[ -s "$_SL/mark" && "$_O" != *"Stack is starting"* ]]; then
  pass "…and a marker that names no live supervisor is ignored (a crashed start)"
else
  fail "a stale .run/starting blocked the watchdog"
fi
rm -f "$_SL/.run/starting"

# 2. ./stop.sh while the tick is running: the marker is read again before
#    every restart, not once at the top.
_O="$(_sl_hc CURL_DOWN="3001 3000 8888" CURL_STOP_ON=3001 TOOL_MODE=exit)"
# A read-only `docker inspect` is not an undo: the WebUI connection check asks
# whether the container runs before it looks (where OPENBEAST_MODEL_URL is
# set, as on a Spark). Anything else docker was asked to do is.
if [[ ! -s "$_SL/mark" ]] && ! grep -qv '^inspect ' "$_SL/docker.log" && [[ "$_O" == *"stopped on purpose during this pass"* ]]; then
  pass "a stop that lands mid-tick: no tool server, WebUI or SearXNG is brought back"
else
  fail "the tick undid a ./stop.sh made while it ran: tool server $(wc -l < "$_SL/mark")x, docker: $(tr '\n' ' ' < "$_SL/docker.log")"
fi
rm -f "$_SL/.run/stopped"

# 3. A relaunch is ours only if OUR process holds the port.
_O="$(_sl_hc CURL_DOWN_ONCE=3001 TOOL_MODE=linger)"
if [[ "$_O" == *"restart FAILED: the relaunched tool server exited"* && "$_O" != *"→ restarted (pid"* ]]; then
  pass "a relaunched tool server that never binds is FAILED, though something answers :3001"
else
  fail "something else answering :3001 counted as our relaunch: $(grep -F '→' <<< "$_O" | tr '\n' ' ')"
fi
_O="$(_sl_hc CURL_DOWN_ONCE=3001 TOOL_MODE=serve)"
if [[ "$_O" == *"→ restarted (pid $(cat "$_SL/.run/mcpo.pid" 2>/dev/null))"* ]]; then
  pass "…and one that does hold :3001 is restarted (control)"
else
  fail "a relaunched tool server holding :3001 was not accepted: $(grep -F '→' <<< "$_O" | tr '\n' ' ')"
fi
_sl_reap
printf 'EDGE_GATE=true\n' > "$_SL/openbeast.conf"
_O="$(_sl_hc CURL_DOWN=8090)"
if [[ "$_O" == *"restart FAILED: the relaunched beast-gate exited"* && "$_O" != *"→ restarted"* ]]; then
  pass "a relaunched beast-gate that dies is FAILED (was: 'restarted' after a bare sleep 3)"
else
  fail "the gate relaunch: $(grep -A1 'beast-gate' <<< "$_O" | tr '\n' ' ')"
fi
: > "$_SL/openbeast.conf"
# Green, but from a process this stack did not start: flagged, like chat.
(exec python3 -c 'import socket, sys, time
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind((sys.argv[1], 3001)); s.listen(4); time.sleep(60)' "$_LO" >/dev/null 2>&1) & _SQ=$!; _PIDS="$_PIDS $_SQ"
for _ in 1 2 3 4 5 6 7 8 9 10; do (exec 3<>"/dev/tcp/$_LO/3001") 2>/dev/null && break; sleep 0.2; done
rm -f "$_SL/.run/mcpo.pid"
_O="$(_sl_hc)"
if grep -q "FOREIGN Tool server answers, but from pid .*$_SQ" <<< "$_O"; then
  pass "a green :3001 held by a process the stack did not start is FOREIGN, not OK"
else
  fail "a foreign :3001 holder read as healthy: $(grep -i 'tool server' <<< "$_O" | tr '\n' ' ')"
fi
echo "$_SQ" > "$_SL/.run/mcpo.pid"
_O="$(_sl_hc)"
if ! grep -q "FOREIGN Tool server" <<< "$_O" && grep -q "OK   Tool server" <<< "$_O"; then
  pass "…and the recorded holder is OK (control)"
else
  fail "the recorded tool server was flagged: $(grep -i 'tool server' <<< "$_O" | tr '\n' ' ')"
fi
kill "$_SQ" 2>/dev/null || true; wait "$_SQ" 2>/dev/null || true
rm -f "$_SL/.run/mcpo.pid"

# 4. start.sh: the tool server is ready only when OURS holds :3001. Unmanaged
#    backend, real curl; the stub loses the bind race to a squatter.
_SR="$_T/slr"; _sandbox "$_SR"; rm -f "$_SR/bin/curl"; mkdir -p "$_SR/agents"
cp "$_SL/agents/openapi_tools.py" "$_SR/agents/"
: > "$_SR/mark"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=http://$_LO:9" OPENBEAST_LLAMA_LOAD_GRACE=1
         "PYTHONPATH=$_SL/pydeps" TOOL_MODE=race STUB_HOST="$_LO" SL_RUN="$_SR/.run" SL_MARK="$_SR/mark" SL_SQUAT="$_SR/squat")
_start_rc "$_SR" 40
RUN_ENV=()
_sq="$(cat "$_SR/squat" 2>/dev/null || true)"; [[ "$_sq" =~ ^[0-9]+$ ]] && { kill "$_sq" 2>/dev/null || true; }
if [[ $_SRC -eq 1 && "$_SO" == *"tool server exited during startup"* && "$_SO" == *"DIFFERENT process answers on port 3001"* \
      && "$_SO" != *"Tool server ready"* ]]; then
  pass "start.sh: a squatter answering :3001 while ours loses the bind is not 'ready' (it is named)"
else
  fail "start.sh accepted another process's :3001 as its tool server (rc=$_SRC): $(grep -iE 'tool server|DIFFERENT' <<< "$_SO" | tr '\n' ' ')"
fi
if grep -q "starting=True" "$_SR/mark" && [[ ! -e "$_SR/.run/starting" ]]; then
  pass "…the supervisor marks itself starting while it spawns, and the marker goes with it on exit"
else
  fail ".run/starting: at spawn '$(tr '\n' ' ' < "$_SR/mark")', after exit $(ls "$_SR/.run" | tr '\n' ' ')"
fi

# 5. stop.sh never pkills by a pattern outside this checkout (the legacy
#    `mcpo --port` sweep reached any project's mcpo).
_SP="$_T/slp"; _sandbox "$_SP"
for _c in pkill pgrep; do
  printf '#!/bin/bash\necho "%s $*" >> "%s/pk.log"\nexit 1\n' "$_c" "$_SP" > "$_SP/bin/$_c"; chmod +x "$_SP/bin/$_c"
done
_run "$_SP" "$_SP/stop.sh" >/dev/null
if [[ -s "$_SP/pk.log" ]] && ! grep -v "$_SP" "$_SP/pk.log" >/dev/null; then
  pass "every pkill/pgrep pattern stop.sh uses is anchored to this checkout"
else
  fail "stop.sh kills by an unanchored pattern: $(grep -v "$_SP" "$_SP/pk.log" | tr '\n' ' ')"
fi
if ! grep -vE '^[[:space:]]*#' "$REPO_DIR/scripts/healthcheck.sh" | grep -q 'mcpo --port'; then
  pass "…and neither does healthcheck.sh (no 'mcpo --port' sweep)"
else
  fail "healthcheck.sh still pkills 'mcpo --port' — any project's mcpo"
fi

# ---------------------------------------------------------------------------
# BIND_HOST with an inline comment is the address, not the comment
# (stack-lifecycle review).
# ---------------------------------------------------------------------------
echo ""
echo "BIND_HOST with an inline comment:"
_BHS="$_T/bindhost"; _sandbox "$_BHS"
_bh() { # _bh <conf line> — BIND_HOST|INFERENCE_URL as conf.sh resolves them
  printf '%s\n' "$1" > "$_BHS/openbeast.conf"
  env -i HOME="$_BHS/home" PATH="$_BHS/bin:/usr/bin:/bin" OB_CONF_READONLY=1 \
    bash -c 'REPO_DIR="$1"; source "$1/scripts/lib/conf.sh" 2>/dev/null; printf "%s|%s" "$BIND_HOST" "$INFERENCE_URL"' _ "$_BHS"
}
_BH="$(_bh 'BIND_HOST=127.0.0.1   # loopback only')"
if [[ "$_BH" == "127.0.0.1|http://127.0.0.1:8080" ]]; then
  pass "BIND_HOST=127.0.0.1 # comment -> 127.0.0.1 (was the whole line, in every bind and URL)"
else
  fail "BIND_HOST with an inline comment gave: '$_BH'"
fi
_BH="$(_bh 'BIND_HOST=192.0.2.9')"
[[ "$_BH" == "192.0.2.9|http://192.0.2.9:8080" ]] && pass "…a plain BIND_HOST is unchanged (control)" \
  || fail "plain BIND_HOST gave '$_BH'"
# review 2026-11-16: a QUOTED value with a comment kept its closing quote
# (`127.0.0.1"`), which still read as loopback and reached --host.
_BH="$(_bh 'BIND_HOST="127.0.0.1"   # loopback only')"
[[ "$_BH" == "127.0.0.1|http://127.0.0.1:8080" ]] \
  && pass "BIND_HOST=\"127.0.0.1\" # comment -> 127.0.0.1 (was 127.0.0.1\", passing as loopback)" \
  || fail "quoted BIND_HOST with an inline comment gave: '$_BH'"
_BH="$(_bh "BIND_HOST='192.0.2.9' # LAN")"
[[ "$_BH" == "192.0.2.9|http://192.0.2.9:8080" ]] && pass "…single quotes too" \
  || fail "single-quoted BIND_HOST with a comment gave '$_BH'"
_BH="$(_bh 'BIND_HOST="[::1]"')"
[[ "$_BH" == "[::1]|"* ]] && pass "…a bracketed IPv6 address is an address" \
  || fail "BIND_HOST=[::1] gave '$_BH'"
# Junk that survives every strip is refused, not bound: loopback + one lint row.
printf '%s\n' 'BIND_HOST=127.0.0.1,10.0.0.1' > "$_BHS/openbeast.conf"
_BH="$(env -i HOME="$_BHS/home" PATH="$_BHS/bin:/usr/bin:/bin" OB_CONF_READONLY=1 \
  bash -c 'REPO_DIR="$1"; source "$1/scripts/lib/conf.sh" 2>/dev/null; printf "%s|" "$BIND_HOST"; ob_conf_lint' _ "$_BHS")"
if [[ "$_BH" == "127.0.0.1|"*"BIND_HOST='127.0.0.1,10.0.0.1' is not an address or hostname"* ]]; then
  pass "BIND_HOST=127.0.0.1,10.0.0.1 -> 127.0.0.1, and lint names it"
else
  fail "malformed BIND_HOST gave: '$_BH'"
fi
# _ob_conf_value itself: the quoted-plus-comment form, and the forms it must
# NOT change (a quote inside a value; a bare value containing ' #').
_qv() { printf '%s\n' "$1" > "$_BHS/openbeast.conf"
  env -i PATH=/usr/bin:/bin OB_CONF_READONLY=1 OB_CONF_LINTED=1 \
    bash -c 'REPO_DIR="$1"; source "$1/scripts/lib/conf.sh" 2>/dev/null; _ob_conf_value K' _ "$_BHS"; }
_q1="$(_qv 'K="a b" # note')"; _q2="$(_qv 'K="a"b"')"; _q3="$(_qv 'K=pa #ss')"; _q4="$(_qv 'K="x #y"')"
if [[ "$_q1" == "a b" && "$_q2" == 'a"b' && "$_q3" == "pa #ss" && "$_q4" == "x #y" ]]; then
  pass "_ob_conf_value: \"v\" # c -> v; inner quotes and a bare ' #' are kept as before"
else
  fail "_ob_conf_value quoting: [$_q1] [$_q2] [$_q3] [$_q4]"
fi

# ---------------------------------------------------------------------------
# extensions-ntfy review: DASHBOARD_PORT was honoured by run.sh only;
# healthcheck and --publish-slot dialled :3002 regardless.
# ---------------------------------------------------------------------------
echo ""
echo "DASHBOARD_PORT reaches every caller of the dashboard:"
_DPORT_DIR="$_T/dport"; _sandbox "$_DPORT_DIR"
printf '#!/bin/bash\nfor a in "$@"; do [[ "$a" == http* ]] && echo "$a" >> "$CURL_LOG"; done\nexit 7\n' > "$_DPORT_DIR/bin/curl"
chmod +x "$_DPORT_DIR/bin/curl"
_dport_urls() { # _dport_urls <conf-text> [VAR=value ...] -> the slot URLs healthcheck asked for
  local text="$1"; shift
  printf 'SEARXNG_SECRET=s\nEXTENSIONS="dashboard"\n%s\n' "$text" > "$_DPORT_DIR/openbeast.conf"
  : > "$_DPORT_DIR/curl.log"
  RUN_ENV=(CURL_LOG="$_DPORT_DIR/curl.log" "$@")
  _run "$_DPORT_DIR" "$_DPORT_DIR/scripts/healthcheck.sh" >/dev/null
  RUN_ENV=()
  grep '/api/slot' "$_DPORT_DIR/curl.log" || true
}
_U="$(_dport_urls "DASHBOARD_PORT=3999")"
if [[ "$_U" == *":3999/api/slot"* && "$_U" != *":3002/"* ]]; then
  pass "conf DASHBOARD_PORT=3999: healthcheck probes :3999/api/slot"
else
  fail "healthcheck with DASHBOARD_PORT=3999 asked for: $(tr '\n' ' ' <<< "$_U")"
fi
_U="$(_dport_urls "" OPENBEAST_DASHBOARD_PORT=3998)"
[[ "$_U" == *":3998/api/slot"* ]] && pass "…and the OPENBEAST_DASHBOARD_PORT env override (what start.sh -d forwards)" \
  || fail "OPENBEAST_DASHBOARD_PORT ignored: $(tr '\n' ' ' <<< "$_U")"
_U="$(_dport_urls "")"
[[ "$_U" == *":3002/api/slot"* ]] && pass "…unset is :3002, as before (control)" \
  || fail "default dashboard port moved: $(tr '\n' ' ' <<< "$_U")"
if ! grep -nE '(UP_HOST|\$1):3002' "$REPO_DIR/scripts/setup-tailscale.sh" >/dev/null \
   && grep -q 'http://$1:${DASHBOARD_PORT:-3002}/api/slot' "$REPO_DIR/scripts/setup-tailscale.sh" \
   && grep -q '_publish_slot_mount "$UP_HOST"' "$REPO_DIR/scripts/setup-tailscale.sh"; then
  pass "setup-tailscale.sh --publish-slot mounts :8444 at DASHBOARD_PORT"
else
  fail "setup-tailscale.sh still mounts a hard-coded :3002: $(grep -nE '(UP_HOST|\$1):3002' "$REPO_DIR/scripts/setup-tailscale.sh" | tr '\n' ' ')"
fi

# ---------------------------------------------------------------------------
# extensions-ntfy review: a dead dashboard was reported by healthcheck but
# never relaunched by --restart, so :8444/api/slot stayed 502 until a full
# stack restart.
# ---------------------------------------------------------------------------
echo ""
echo "healthcheck.sh --restart relaunches a dead dashboard extension:"
_DR="$_T/dashre"; _sandbox "$_DR"
_DPORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
mkdir -p "$_DR/extensions/dashboard"
printf 'NAME=dashboard\nKIND=process\n' > "$_DR/extensions/dashboard/manifest"
cat > "$_DR/extensions/dashboard/server.py" <<'PY'
import http.server, os
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = b'{"beast_slot": 2}'
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(os.environ["DASHBOARD_PORT"])), H).serve_forever()
PY
printf '#!/bin/bash\nexec python3 "$(cd "$(dirname "$0")" && pwd)/server.py"\n' > "$_DR/extensions/dashboard/run.sh"
chmod +x "$_DR/extensions/dashboard/run.sh"
# Only the dashboard's own URL reaches a real curl; every other probe is down.
printf '#!/bin/bash\nfor a in "$@"; do [[ "$a" == *":%s/api/slot" ]] && exec /usr/bin/curl "$@"; done\nexit 7\n' "$_DPORT" > "$_DR/bin/curl"
chmod +x "$_DR/bin/curl"
printf 'SEARXNG_SECRET=s\nEXTENSIONS="dashboard"\nDASHBOARD_PORT=%s\n' "$_DPORT" > "$_DR/openbeast.conf"
_O="$(timeout 300 bash -c "$(declare -f _run); RUN_ENV=(); _run '$_DR' '$_DR/scripts/healthcheck.sh' --restart")"
_DPID="$(cat "$_DR/.run/ext-dashboard.pid" 2>/dev/null || true)"
[[ "$_DPID" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_DPID"
if [[ "$_O" == *"restarting the dashboard extension"* && "$_O" == *"→ restarted (pid $_DPID)"* ]] \
   && kill -0 "$_DPID" 2>/dev/null && [[ -s "$_DR/.run/ext-dashboard.start" ]] \
   && /usr/bin/curl -fsS -m 2 "http://127.0.0.1:$_DPORT/api/slot" | grep -q beast_slot; then
  pass "a dead dashboard is relaunched, recorded (pid + start time) and serving"
else
  fail "dashboard not relaunched: $(grep -iE 'dashboard|→' <<< "$_O" | tr '\n' ' ')"
fi
_O="$(timeout 300 bash -c "$(declare -f _run); RUN_ENV=(); _run '$_DR' '$_DR/scripts/healthcheck.sh' --restart")"
if [[ "$_O" != *"restarting the dashboard"* && "$(cat "$_DR/.run/ext-dashboard.pid")" == "$_DPID" ]]; then
  pass "…and a serving dashboard is left alone (control)"
else
  fail "healthcheck relaunched a live dashboard: $(grep -iE 'dashboard' <<< "$_O" | tr '\n' ' ')"
fi
[[ "$_DPID" =~ ^[0-9]+$ ]] && kill "$_DPID" 2>/dev/null || true
# review 2026-11-16: the dashboard relaunch was gated on the raw $RESTART, so
# a ./stop.sh landing mid-pass (after the services rows, before this one)
# got an unsupervised dashboard back. The stub "lands" stop.sh the moment the
# pass asks for /api/slot.
_DS="$_T/dashstop"; _sandbox "$_DS"
mkdir -p "$_DS/extensions/dashboard"
cp "$_DR/extensions/dashboard/"{manifest,server.py,run.sh} "$_DS/extensions/dashboard/"
printf '#!/bin/bash\nfor a in "$@"; do [[ "$a" == *":%s/api/slot" ]] && { mkdir -p "%s/.run"; : > "%s/.run/stopped"; exit 7; }; done\nexit 7\n' \
  "$_DPORT" "$_DS" "$_DS" > "$_DS/bin/curl"
chmod +x "$_DS/bin/curl"
printf 'SEARXNG_SECRET=s\nEXTENSIONS="dashboard"\nDASHBOARD_PORT=%s\n' "$_DPORT" > "$_DS/openbeast.conf"
_O="$(timeout 300 bash -c "$(declare -f _run); RUN_ENV=(); _run '$_DS' '$_DS/scripts/healthcheck.sh' --restart")"
_SPID="$(cat "$_DS/.run/ext-dashboard.pid" 2>/dev/null || true)"
[[ "$_SPID" =~ ^[0-9]+$ ]] && kill "$_SPID" 2>/dev/null
if [[ "$_O" != *"restarting the dashboard"* && -z "$_SPID" \
      && "$_O" == *"not restarting: the stack was stopped on purpose"* ]]; then
  pass "…but not after a ./stop.sh that landed during the pass (_may_restart)"
else
  fail "dashboard relaunched after a mid-pass stop: $(grep -iE 'dashboard|→' <<< "$_O" | tr '\n' ' ')"
fi

# ---------------------------------------------------------------------------
# review 2026-11-22: `ext.sh restart <name>` waits for the old process (the
# dashboard saves its power history on SIGTERM) and reports the health route.
# A fake process extension whose server takes a second to exit on SIGTERM,
# and a curl stub that answers only while a server says it is healthy.
# ---------------------------------------------------------------------------
echo ""
echo "ext.sh restart waits for the old process and checks the health route:"
_RESTART_DIR="$_T/restart"; _sandbox "$_RESTART_DIR"
for _e in fake quiet; do
  mkdir -p "$_RESTART_DIR/extensions/$_e"
  printf 'NAME=%s\nKIND=process\nHEALTH_PORT_VAR=DASHBOARD_PORT\nHEALTH_PATH=/api/slot\n' "$_e" > "$_RESTART_DIR/extensions/$_e/manifest"
  printf '#!/bin/bash\nexec python3 "$(cd "$(dirname "$0")" && pwd)/server.py"\n' > "$_RESTART_DIR/extensions/$_e/run.sh"
  chmod +x "$_RESTART_DIR/extensions/$_e/run.sh"
done
cat > "$_RESTART_DIR/extensions/fake/server.py" <<PY
import os, signal, sys, time
ev, ok = "$_RESTART_DIR/events", "$_RESTART_DIR/healthy"
def log(m):
    with open(ev, "a") as fh: fh.write(m + " %d\n" % os.getpid())
def term(*_):
    time.sleep(1.0)                 # flushing state, as the dashboard does
    log("flushed")
    try: os.unlink(ok)
    except OSError: pass
    os._exit(0)
signal.signal(signal.SIGTERM, term)
log("start")
open(ok, "w").close()
time.sleep(300)
PY
printf 'import time\ntime.sleep(300)\n' > "$_RESTART_DIR/extensions/quiet/server.py"
printf '#!/bin/bash\nfor a in "$@"; do [[ "$a" == *":39417/api/slot" ]] && [[ -e "%s/healthy" ]] && exit 0; done\nexit 7\n' \
  "$_RESTART_DIR" > "$_RESTART_DIR/bin/curl"
chmod +x "$_RESTART_DIR/bin/curl"
printf 'EXTENSIONS="fake quiet"\nDASHBOARD_PORT=39417\n' > "$_RESTART_DIR/openbeast.conf"
_rx() { _run "$_RESTART_DIR" "$_RESTART_DIR/scripts/ext.sh" "$@"; }
_O="$(_rx restart fake)"
_P1="$(cat "$_RESTART_DIR/.run/ext-fake.pid" 2>/dev/null || true)"; [[ "$_P1" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_P1"
if [[ "$_O" == *"Restarted 'fake' (pid $_P1), answering /api/slot"* ]]; then
  pass "restart with no process running launches it and reports the health route answering"
else
  fail "ext.sh restart fake (first) -> $(tr '\n' ' ' <<< "$_O")"
fi
_O="$(_rx restart fake)"
_P2="$(cat "$_RESTART_DIR/.run/ext-fake.pid" 2>/dev/null || true)"; [[ "$_P2" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_P2"
# `|| true`: under set -euo pipefail a missing line (or events file) must be a
# FAIL below, not the end of the whole suite.
_FL="$(grep -n "^flushed $_P1\$" "$_RESTART_DIR/events" 2>/dev/null | cut -d: -f1 || true)"
_ST="$(grep -n "^start $_P2\$" "$_RESTART_DIR/events" 2>/dev/null | cut -d: -f1 || true)"
if [[ "$_O" == *"Restarted 'fake' (pid $_P2), answering /api/slot"* && "$_P2" != "$_P1" \
      && -n "$_FL" && -n "$_ST" && "$_FL" -lt "$_ST" ]] && ! kill -0 "$_P1" 2>/dev/null; then
  pass "…a second restart waits for the old process to flush and exit before the new one starts"
else
  fail "ext.sh restart fake (second) -> $(tr '\n' ' ' <<< "$_O") events: $(tr '\n' ' ' < "$_RESTART_DIR/events")"
fi
[[ "$_P2" =~ ^[0-9]+$ ]] && kill "$_P2" 2>/dev/null || true
for _ in $(seq 1 30); do [[ -e "$_RESTART_DIR/healthy" ]] || break; sleep 0.1; done
rm -f "$_RESTART_DIR/healthy"
_RC=0; _O="$(env -i HOME="$_RESTART_DIR/home" PATH="$_RESTART_DIR/bin:/usr/bin:/bin" bash "$_RESTART_DIR/scripts/ext.sh" restart quiet 2>&1)" || _RC=$?
_P3="$(cat "$_RESTART_DIR/.run/ext-quiet.pid" 2>/dev/null || true)"; [[ "$_P3" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_P3"
if [[ $_RC -eq 1 && "$_O" == *"is running (pid $_P3) but /api/slot did not answer within 10 s"* ]]; then
  pass "a process whose health route never answers: exit 1 with the log tail"
else
  fail "ext.sh restart quiet (rc=$_RC) -> $(tr '\n' ' ' <<< "$_O")"
fi
[[ "$_P3" =~ ^[0-9]+$ ]] && kill "$_P3" 2>/dev/null || true
# The memory-capped stack scope is active: the new process is attached to it
# (a restart over ssh would otherwise leave it in the ssh session's scope).
printf '#!/bin/bash\n[[ "$*" == *"is-active"*"openbeast-stack.service"* ]] && exit 0\nexit 1\n' > "$_RESTART_DIR/bin/systemctl"
printf '#!/bin/bash\nprintf "%%s\\n" "$*" >> "%s/busctl.log"\nexit 0\n' "$_RESTART_DIR" > "$_RESTART_DIR/bin/busctl"
chmod +x "$_RESTART_DIR/bin/systemctl" "$_RESTART_DIR/bin/busctl"
_O="$(_rx restart fake)"
_P4="$(cat "$_RESTART_DIR/.run/ext-fake.pid" 2>/dev/null || true)"; [[ "$_P4" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_P4"
if [[ "$_P4" =~ ^[0-9]+$ ]] && grep -q "AttachProcessesToUnit ssau openbeast-stack.service / 1 $_P4\$" "$_RESTART_DIR/busctl.log" 2>/dev/null; then
  pass "restart attaches the new process to the active openbeast-stack scope"
else
  fail "ext.sh restart fake (stack scope) -> busctl: $(tr '\n' ' ' < "$_RESTART_DIR/busctl.log" 2>/dev/null) out: $(tr '\n' ' ' <<< "$_O")"
fi
[[ "$_P4" =~ ^[0-9]+$ ]] && kill "$_P4" 2>/dev/null || true
for _ in $(seq 1 30); do [[ -e "$_RESTART_DIR/healthy" ]] || break; sleep 0.1; done
printf '#!/bin/bash\nexit 1\n' > "$_RESTART_DIR/bin/systemctl"; rm -f "$_RESTART_DIR/bin/busctl"

# ---------------------------------------------------------------------------
echo ""
echo "================================"
echo "Lifecycle: $PASS passed, $FAIL failed"
echo "================================"
[[ $FAIL -eq 0 ]]
