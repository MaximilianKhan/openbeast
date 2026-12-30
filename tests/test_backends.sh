#!/bin/bash
# Inference-backend tests (docs/DGX_SPARK_PLAN.md): the INFERENCE_* conf keys,
# lib/backend.sh readiness per server, the unmanaged paths of start.sh /
# healthcheck.sh / stop.sh / doctor.sh, the llama-only tool guards, and the
# Spark launch scaffolds (--print and refusals; docker is a recording stub).
#
# Same rules as tests/test_lifecycle.sh: no GPU, no docker, no real stack.
# The only network is a throwaway HTTP stub on an ephemeral 127.0.0.1 port;
# the stack's own probes are pointed at $_LO (BIND_HOST), a 127.x.y.z address
# picked at random for THIS run, where nothing of the real stack listens (and
# no second copy of this suite does either: start.sh's port preflight made two
# concurrent runs on a fixed 127.0.0.2:3001 refuse each other).
# pkill/pgrep/docker are stubs that RECORD their
# calls and never touch the host process table. Every process started here
# is reaped by the EXIT trap. Tests that touch hardware detection pin
# OPENBEAST_GPU_BACKEND=cpu.
#
# Usage: bash tests/test_backends.sh

set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=lib/skip.sh
source "$REPO_DIR/tests/lib/skip.sh"
# Linux-only: GNU sed -i, /proc/<pid>/cmdline, GNU timeout and the 127/8
# loopback aliases macOS does not route. Skip before anything is started, so
# a Mac run reports NOT RUN instead of aborting under set -e and leaking a
# detached start.sh supervisor. Run it on the rig or a Spark.
[[ "$(uname -s)" == Linux ]] || ob_skip_suite_env "needs the Linux userland (GNU sed -i, /proc, timeout, 127/8 loopback); run it on the rig"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }

_T="$(mktemp -d "${TMPDIR:-/tmp}/obbackendsXXXXXX")"
_PIDS=""
cleanup() {
  local p
  for p in $_PIDS; do kill "$p" 2>/dev/null || true; done
  rm -rf "$_T"
}
trap cleanup EXIT

_free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }

# ---------------------------------------------------------------------------
# One stub HTTP server, many personalities: GET /<mode>/<path>. Hard lifetime
# so nothing outlives the test even if the harness is killed.
# ---------------------------------------------------------------------------
cat > "$_T/stub.py" <<'PY'
import http.server, json, sys, threading, time, os
port = int(sys.argv[1])
AUTH = {}
MODELS = {"object": "list", "data": [{"id": "Qwen3.8 27B NVFP4 (vLLM TP2)",
                                      "object": "model", "max_model_len": 262144}]}
def answer(mode, path):
    if mode == "llama-ok":        return 200, json.dumps({"status": "ok"})
    if mode == "llama-loading":   return 503, json.dumps({"error": {"code": 503, "message": "Loading model"}})
    if mode == "vllm":
        if path == "health":      return 200, ""
        if path == "v1/models":   return 200, json.dumps(MODELS)
    if mode == "vllm-dead":       return 503, ""
    if mode == "tf":
        if path == "health":      return 200, json.dumps({"ok": True})
        if path == "v1/models":   return 200, json.dumps({"object": "list", "data": [{"id": "local-model"}]})
    if mode == "tf-mlx":          return 200, json.dumps({"status": "ok", "memory": {}})
    if mode == "plain200":        return 200, "hello"
    if mode == "authecho":        # the served id reports the Authorization header
        return 200, json.dumps({"data": [{"id": "AUTH:" + (AUTH.get("h") or "none")}]})
    return 404, json.dumps({"error": "not found"})
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        AUTH["h"] = self.headers.get("Authorization")
        mode, _, path = self.path.lstrip("/").partition("/")
        st, body = answer(mode, path.rstrip("/"))
        b = body.encode()
        self.send_response(st)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
# Sections minutes later still use $_S: the same 600 s as tfstub (the EXIT
# trap kills it long before that on a normal run).
time.sleep(600)
os._exit(0)
PY
_PORT="$(_free_port)"
python3 "$_T/stub.py" "$_PORT" & _PIDS="$_PIDS $!"
_S="http://127.0.0.1:$_PORT"
for _i in $(seq 1 50); do
  curl -s -o /dev/null "$_S/llama-ok/health" 2>/dev/null && break
  sleep 0.1
done
# A port with nothing on it: bound, then released.
_DEAD="http://127.0.0.1:$(_free_port)"

echo "=== Inference backend tests ==="
echo ""

# ---------------------------------------------------------------------------
echo "lib/backend.sh readiness, per server:"
_ready() { # _ready <backend> <base-url> -> prints yes/no
  bash -c "source '$REPO_DIR/scripts/lib/backend.sh'; if ob_backend_ready \"\$1\" \"\$2\"; then echo yes; else echo no; fi" _ "$2" "$1"
}
_expect_ready() { # _expect_ready <want yes|no> <backend> <mode-or-url> <label>
  local url="$3"; [[ "$url" == http* ]] || url="$_S/$3"
  local got; got="$(_ready "$2" "$url")"
  if [[ "$got" == "$1" ]]; then pass "$4"; else fail "$4 (got $got)"; fi
}
_expect_ready yes llama      llama-ok      "llama: 200 {\"status\":\"ok\"} is ready"
_expect_ready no  llama      llama-loading "llama: 503 'Loading model' is NOT ready (negative control — today's semantics kept)"
_expect_ready no  llama      vllm          "llama: an empty 200 is NOT ready under the llama rule (why the adapter exists)"
_expect_ready yes vllm       vllm          "vllm: 200 with an EMPTY body is ready"
_expect_ready no  vllm       vllm-dead     "vllm: 503 (EngineDeadError) is not ready"
_expect_ready no  vllm       "$_DEAD"      "vllm: nothing listening is not ready"
_expect_ready yes tensorfold tf            "tensorfold: 200 {\"ok\": true} (CUDA) is ready"
_expect_ready yes tensorfold tf-mlx        "tensorfold: 200 {\"status\":\"ok\"} (MLX) is ready"
_expect_ready no  tensorfold plain200      "tensorfold: a 200 that does not say ok is not ready"
_expect_ready no  tensorfold "$_DEAD"      "tensorfold: nothing listening (the port stays closed during load) is not ready"
# The backend argument defaults to INFERENCE_BACKEND, then llama.
_got="$(INFERENCE_BACKEND=vllm bash -c "source '$REPO_DIR/scripts/lib/backend.sh'; ob_backend_ready '$_S/vllm' && echo yes || echo no")"
[[ "$_got" == yes ]] && pass "ob_backend_ready follows INFERENCE_BACKEND when no backend is passed" \
  || fail "ob_backend_ready ignored INFERENCE_BACKEND ($_got)"
_got="$(env -u INFERENCE_BACKEND bash -c "source '$REPO_DIR/scripts/lib/backend.sh'; ob_backend_ready '$_S/vllm' && echo yes || echo no")"
[[ "$_got" == no ]] && pass "…and is the llama rule when nothing is set (control)" \
  || fail "unset INFERENCE_BACKEND did not mean llama ($_got)"
_got="$(bash -c "source '$REPO_DIR/scripts/lib/backend.sh'; ob_backend_models '$_S/vllm'")"
[[ "$_got" == "Qwen3.8 27B NVFP4 (vLLM TP2)" ]] && pass "ob_backend_models lists the served id" \
  || fail "ob_backend_models: '$_got'"
if bash -c "source '$REPO_DIR/scripts/lib/backend.sh'; ob_backend_models '$_DEAD'" >/dev/null 2>&1; then
  fail "ob_backend_models succeeded against a dead port"
else
  pass "ob_backend_models fails (rc!=0) when the server is unreachable"
fi
_NA="$(bash -c "set -- keep these; source '$REPO_DIR/scripts/lib/backend.sh'; echo \"\$*\"")"
_bm() { # _bm <backend> -> the id ob_backend_models reports from /authecho
  LLAMA_API_KEY=k-123 INFERENCE_BACKEND="$1" bash -c "source '$REPO_DIR/scripts/lib/curl_auth.sh'; source '$REPO_DIR/scripts/lib/backend.sh'; ob_backend_models '$_S/authecho'"
}
_got="$(_bm vllm)"; [[ "$_got" == "AUTH:Bearer k-123" ]] && pass "ob_backend_models presents LLAMA_API_KEY to vLLM" \
  || fail "vLLM models probe did not send the key: $_got"
_got="$(_bm tensorfold)"; [[ "$_got" == "AUTH:Bearer k-123" ]] && pass "…and to TensorFold (native --api-key-file guards /v1)" \
  || fail "TensorFold models probe did not send the key: $_got"
[[ "$_NA" == "keep these" ]] && pass "sourcing lib/backend.sh leaves \$@ alone" \
  || fail "sourcing lib/backend.sh clobbered \$@: '$_NA'"

# ---------------------------------------------------------------------------
echo ""
echo "lib/conf.sh INFERENCE_* resolution:"
_SB="$_T/conf"; mkdir -p "$_SB/scripts/lib"
cp "$REPO_DIR"/scripts/lib/*.sh "$_SB/scripts/lib/"
_conf() { # _conf <conf-file-body> <expr> [env...]
  printf '%s\n' "$1" > "$_SB/openbeast.conf"
  local expr="$2"; shift 2
  env -i HOME="$_SB" PATH=/usr/bin:/bin OPENBEAST_SEARXNG_SECRET=x "$@" \
    bash -c "REPO_DIR='$_SB'; source '$_SB/scripts/lib/conf.sh' 2>'$_T/conf.err'; $expr"
}
_c="$(_conf "" 'echo "$INFERENCE_BACKEND|$INFERENCE_URL|$INFERENCE_MANAGED|$MODEL_URL|${OPENBEAST_INFERENCE_URL-unset}|${OPENBEAST_AGENT_INFERENCE_URL-unset}"')"
if [[ "$_c" == "llama|http://127.0.0.1:8080|true|http://localhost:8080/v1|unset|unset" ]]; then
  pass "defaults: llama, local :8080, managed, MODEL_URL unchanged, nothing extra exported"
else
  fail "defaults drifted: $_c"
fi
_c="$(_conf "" 'echo "$INFERENCE_URL|$MODEL_URL"' OPENBEAST_BIND=192.168.1.20)"
[[ "$_c" == "http://192.168.1.20:8080|http://192.168.1.20:8080/v1" ]] \
  && pass "default INFERENCE_URL follows the probe host (== today's LLAMA_BASE)" || fail "probe-host default: $_c"
_c="$(_conf $'INFERENCE_BACKEND=vllm   # the sparks\nINFERENCE_URL=http://10.0.0.5:8000/v1/' \
  'echo "$INFERENCE_BACKEND|$INFERENCE_URL|$INFERENCE_MANAGED|$MODEL_URL|$OPENBEAST_INFERENCE_URL|$OPENBEAST_AGENT_INFERENCE_URL|$OPENBEAST_INFERENCE_BACKEND"')"
if [[ "$_c" == "vllm|http://10.0.0.5:8000|false|http://10.0.0.5:8000/v1|http://10.0.0.5:8000|http://10.0.0.5:8000/v1|vllm" ]]; then
  pass "vllm: comment + trailing /v1/ stripped, unmanaged by default, MODEL_URL and agents follow INFERENCE_URL"
else
  fail "vllm resolution: $_c"
fi
_c="$(_conf $'INFERENCE_BACKEND=vllm\nINFERENCE_URL=http://10.0.0.5:8000\nAGENT_INFERENCE_URL=http://worker:8443/v1' 'echo "$OPENBEAST_AGENT_INFERENCE_URL"')"
[[ "$_c" == "http://worker:8443/v1" ]] && pass "an explicit AGENT_INFERENCE_URL still wins" || fail "AGENT_INFERENCE_URL override: $_c"
_c="$(_conf $'INFERENCE_BACKEND=vllm\nINFERENCE_URL=http://10.0.0.5:8000\nAGENT_ROUTER=true' 'echo "$MODEL_URL"')"
[[ "$_c" == "http://localhost:8088/v1" ]] && pass "AGENT_ROUTER=true keeps WebUI on the router (its upstream follows INFERENCE_URL)" \
  || fail "router MODEL_URL: $_c"
_c="$(_conf 'INFERENCE_BACKEND=Ollama' 'echo "$INFERENCE_BACKEND|$INFERENCE_MANAGED"')"
if [[ "$_c" == "llama|true" ]] && grep -q "INFERENCE_BACKEND='Ollama' is not one of" "$_T/conf.err"; then
  pass "junk INFERENCE_BACKEND warns and falls back to llama (managed)"
else
  fail "junk backend: $_c / $(cat "$_T/conf.err")"
fi
_c="$(_conf $'INFERENCE_BACKEND=tensorfold\nINFERENCE_URL=http://10.0.0.5:8080\nINFERENCE_MANAGED=true' 'echo "$INFERENCE_MANAGED"')"
if [[ "$_c" == "false" ]] && grep -q "INFERENCE_MANAGED=true is not supported" "$_T/conf.err"; then
  pass "INFERENCE_MANAGED=true on tensorfold warns and is forced false"
else
  fail "managed tensorfold: $_c"
fi
_c="$(_conf $'INFERENCE_URL=http://10.9.9.9:8080\nINFERENCE_MANAGED=no' 'echo "$INFERENCE_BACKEND|$INFERENCE_MANAGED|$MODEL_URL"')"
[[ "$_c" == "llama|false|http://10.9.9.9:8080/v1" ]] && pass "llama on another box: INFERENCE_MANAGED=no is honoured" \
  || fail "external llama: $_c"
_c="$(_conf 'INFERENCE_URL=http://10.9.9.9:8080' 'echo "$INFERENCE_BACKEND|$INFERENCE_MANAGED"')"
if [[ "$_c" == "llama|false" ]] && grep -q "is another machine — treating its llama-server as not managed" "$_T/conf.err"; then
  pass "llama + a REMOTE INFERENCE_URL defaults to unmanaged, with a notice"
else
  fail "remote llama URL stayed managed: $_c / $(cat "$_T/conf.err")"
fi
_c="$(_conf 'INFERENCE_URL=http://[fd7a::9]:8080' 'echo "$INFERENCE_MANAGED"')"
[[ "$_c" == "false" ]] && pass "…an IPv6 remote host too" || fail "IPv6 remote: $_c"
_c="$(_conf $'INFERENCE_URL=http://10.9.9.9:8080\nINFERENCE_MANAGED=true' 'echo "$INFERENCE_MANAGED"')"
if [[ "$_c" == "true" ]] && grep -q "CONFLICTING CONFIG — INFERENCE_MANAGED=true" "$_T/conf.err"; then
  pass "explicit INFERENCE_MANAGED=true with a remote URL is kept but warned about loudly"
else
  fail "no conflict warning: $_c / $(cat "$_T/conf.err")"
fi
for _local in http://127.0.0.1:8080 http://localhost:9000 "http://[::1]:8080"; do
  _c="$(_conf "INFERENCE_URL=$_local" 'echo "$INFERENCE_MANAGED"')"
  if [[ "$_c" == "true" && ! -s "$_T/conf.err" ]]; then
    pass "a local INFERENCE_URL ($_local) stays managed, silently (control)"
  else
    fail "local URL $_local: $_c / $(cat "$_T/conf.err")"
  fi
done
_c="$(_conf 'INFERENCE_URL=http://192.168.1.20:8080' 'echo "$INFERENCE_MANAGED"' OPENBEAST_BIND=192.168.1.20)"
[[ "$_c" == "true" ]] && pass "an INFERENCE_URL on this box's own BIND_HOST stays managed" || fail "BIND_HOST URL: $_c"
_c="$(_conf 'INFERENCE_URL=10.0.0.5:8000' 'echo "$INFERENCE_URL"')"
if [[ "$_c" == "http://127.0.0.1:8080" ]] && grep -q "is not an http(s):// URL" "$_T/conf.err"; then
  pass "a scheme-less INFERENCE_URL warns and falls back to the local default"
else
  fail "bad URL: $_c"
fi
_c="$(_conf 'INFERENCE_SLOTS=eight' 'echo "[$INFERENCE_SLOTS]|${OPENBEAST_INFERENCE_SLOTS-unset}"')"
if [[ "$_c" == "[]|unset" ]] && grep -q "INFERENCE_SLOTS='eight'" "$_T/conf.err"; then
  pass "a non-integer INFERENCE_SLOTS warns and is ignored"
else
  fail "bad slots: $_c"
fi
_c="$(_conf 'INFERENCE_SLOTS=8  # max-num-seqs' 'echo "$OPENBEAST_INFERENCE_SLOTS"')"
[[ "$_c" == "8" ]] && pass "INFERENCE_SLOTS=8 (with a comment) is exported" || fail "slots: $_c"
_c="$(_conf 'INFERENCE_BACKEND=vllm' 'echo "$INFERENCE_URL"')"
grep -q "INFERENCE_URL is not set" "$_T/conf.err" && pass "vllm without INFERENCE_URL warns" \
  || fail "no warning for vllm without INFERENCE_URL ($_c)"
_c="$(_conf 'INFERENCE_BACKEND=vllm' 'echo "$INFERENCE_BACKEND"' OPENBEAST_INFERENCE_BACKEND=llama)"
[[ "$_c" == "llama" ]] && pass "env OPENBEAST_INFERENCE_BACKEND beats the conf" || fail "env precedence: $_c"
_c="$(_conf $'INFERENCE_BACKEND=vllm\nINFERENCE_URL=http://10.0.0.5:8000\nINFERENCE_MODEL="My Model (x)"   # set by use-model.sh' 'echo "$INFERENCE_MODEL|${OPENBEAST_INFERENCE_MODEL-unset}"')"
[[ "$_c" == "My Model (x)|My Model (x)" ]] && pass "INFERENCE_MODEL: quotes and a trailing comment dropped, exported for vllm" \
  || fail "INFERENCE_MODEL vllm: $_c"
_c="$(_conf 'INFERENCE_MODEL=my-model' 'echo "$INFERENCE_MODEL|${OPENBEAST_INFERENCE_MODEL-unset}"')"
[[ "$_c" == "my-model|unset" ]] && pass "…but NOT exported for llama (it ignores ids; the runner keeps its default)" \
  || fail "INFERENCE_MODEL llama: $_c"

# ---------------------------------------------------------------------------
# Sandbox rigs for the lifecycle scripts. Real curl (probes go to the stub on
# 127.0.0.1 or to $_LO, where nothing listens); every other host tool is
# a stub. pkill/pgrep/docker RECORD their argv to calls.log and fail.
# ---------------------------------------------------------------------------
_LO="127.$((20 + RANDOM % 200)).$((RANDOM % 250)).$((2 + RANDOM % 250))"
_rig() { # _rig <dir>
  local d="$1" c
  mkdir -p "$d/scripts/lib" "$d/.run" "$d/bin" "$d/home" "$d/extensions"
  cp "$REPO_DIR/start.sh" "$REPO_DIR/stop.sh" "$d/"
  cp "$REPO_DIR/scripts/healthcheck.sh" "$REPO_DIR/scripts/doctor.sh" "$d/scripts/"
  cp "$REPO_DIR"/scripts/lib/*.sh "$d/scripts/lib/"
  : > "$d/openbeast.conf"
  : > "$d/calls.log"
  for c in docker tailscale nvidia-smi sudo systemctl systemd-run smartctl pkill pgrep killall; do
    printf '#!/bin/bash\necho "%s $*" >> "%s/calls.log"\nexit 1\n' "$c" "$d" > "$d/bin/$c"
    chmod +x "$d/bin/$c"
  done
  # The serve script start.sh / healthcheck would launch: it only leaves a
  # marker. Its execution in an unmanaged run is the failure under test.
  printf '#!/bin/bash\necho "serve-marker $0" >> "%s/calls.log"\nexit 7\n' "$d" > "$d/scripts/serve-marker.sh"
  chmod +x "$d/scripts/serve-marker.sh"
}
_run() { # _run <dir> <timeout-s> <script> [args...]   (extra env via RUN_ENV)
  local d="$1" t="$2"; shift 2
  env -i HOME="$d/home" PATH="$d/bin:/usr/bin:/bin" OPENBEAST_SEARXNG_SECRET=x \
    OPENBEAST_BIND=$_LO OPENBEAST_GPU_BACKEND=cpu OPENBEAST_LOGROTATE_AUTOINSTALL=false \
    OPENBEAST_SERVE_SCRIPT=serve-marker.sh \
    ${RUN_ENV[@]+"${RUN_ENV[@]}"} timeout "$t" bash "$@" 2>&1 || true
}
_llama_kills() { grep -E '^(pkill|pgrep|killall) .*llama-server' "$1/calls.log" || true; }

echo ""
echo "start.sh with an unmanaged backend:"
_R="$_T/start-dead"; _rig "$_R"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_DEAD" OPENBEAST_LLAMA_LOAD_GRACE=3 OPENBEAST_FAST_BOOT=true)
_t0=$SECONDS
_O="$(_run "$_R" 40 "$_R/start.sh")"
if grep -q "inference backend NOT ready at $_DEAD after 3s" <<< "$_O"; then
  pass "a remote backend that never answers is reported NOT ready after the grace, naming INFERENCE_URL"
else
  fail "no NOT-ready warning: $(tail -n 5 <<< "$_O")"
fi
if grep -q "identity tool server" <<< "$_O"; then
  pass "…and start.sh brings the rest of the stack up anyway (tool server next), not exit"
else
  fail "start.sh stopped at an unready remote backend: $(tail -n 5 <<< "$_O")"
fi
(( SECONDS - _t0 < 30 )) && pass "…within the grace (OPENBEAST_LLAMA_LOAD_GRACE), not the 900 s default" \
  || fail "unmanaged wait ignored the grace ($((SECONDS - _t0)) s)"
if grep -q serve-marker "$_R/calls.log"; then
  fail "start.sh executed a serve script on an unmanaged backend"
else
  pass "no serve script is executed (nothing launched)"
fi
[[ -z "$(_llama_kills "$_R")" ]] && pass "no pkill/pgrep of llama-server" \
  || fail "unmanaged start.sh reached for llama-server: $(_llama_kills "$_R")"
grep -q "FAST_BOOT: not applicable for INFERENCE_BACKEND=vllm" <<< "$_O" \
  && pass "FAST_BOOT prints 'not applicable' instead of launching the bridge" || fail "no FAST_BOOT n/a line"
grep -q "Model rollback: not applicable" <<< "$_O" && pass "rollback prints 'not applicable'" || fail "no rollback n/a line"
[[ ! -f "$_R/.run/serve-script" ]] && pass "no .run/serve-script record for a server this stack does not run" \
  || fail ".run/serve-script written on an unmanaged stack"

_R="$_T/start-ok"; _rig "$_R"
echo "serve-stale.sh" > "$_R/.run/serve-script"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_S/vllm" OPENBEAST_LLAMA_LOAD_GRACE=3)
_O="$(_run "$_R" 40 "$_R/start.sh")"
if grep -q "vLLM ready at $_S/vllm" <<< "$_O"; then
  pass "an empty-200 vLLM passes readiness and the stack carries on (tool server next)"
else
  fail "vLLM readiness in start.sh: $(tail -n 5 <<< "$_O")"
fi
# (The KV warm-up is gone for every backend — perf F5, 2026-10-09 — and its
# "not applicable" line with it.)
grep -qi "KV.cache warm" <<< "$_O" && fail "start.sh still talks about KV-cache warming" \
  || pass "no KV warm-up is attempted or announced against a server this stack does not run"
grep -q "identity tool server" <<< "$_O" && pass "…and goes on to bring up the tool server" || fail "stopped before the tool server"
grep -q serve-marker "$_R/calls.log" && fail "serve script executed on the ready path" \
  || pass "still nothing launched on the ready path"
[[ ! -f "$_R/.run/serve-script" ]] && pass "a stale serve-script record is cleared" || fail "stale serve-script kept"

# start.sh -d against a DOWN remote backend: the launcher must report the
# stack up with inference NOT ready (exit 0), never claim readiness. The
# sandbox's "tool server" is a stub that answers /health on $_LO:3001
# (where nothing of the real stack binds); the detached supervisor is
# stopped afterwards through its own recorded pid.
_R="$_T/start-daemon"; _rig "$_R"; mkdir -p "$_R/agents"
cat > "$_R/agents/openapi_tools.py" <<'PY'
import http.server, threading, time, os
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = b'{"status":"ok"}'
        self.send_response(200); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
srv = http.server.HTTPServer(("@LO@", 3001), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(60); os._exit(0)
PY
sed -i "s/@LO@/$_LO/" "$_R/agents/openapi_tools.py"
# start.sh checks `import fastapi, uvicorn` first; HOME is the sandbox's, so
# the user site-packages are invisible — empty stand-ins satisfy the check.
mkdir -p "$_R/pylib"; : > "$_R/pylib/fastapi.py"; : > "$_R/pylib/uvicorn.py"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_DEAD" OPENBEAST_LLAMA_LOAD_GRACE=2
  "PYTHONPATH=$_R/pylib")
_rc=0
_O="$(env -i HOME="$_R/home" PATH="$_R/bin:/usr/bin:/bin" OPENBEAST_SEARXNG_SECRET=x \
  OPENBEAST_BIND=$_LO OPENBEAST_GPU_BACKEND=cpu OPENBEAST_LOGROTATE_AUTOINSTALL=false \
  "${RUN_ENV[@]}" timeout 60 bash "$_R/start.sh" -d 2>&1)" || _rc=$?
_sup="$(cat "$_R/.run/supervisor.pid" 2>/dev/null || true)"
# Reaped by the EXIT trap even if the /proc ownership check below cannot run.
[[ "$_sup" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_sup"
_tool="$(cat "$_R/.run/mcpo.pid" 2>/dev/null || true)"
[[ "$_tool" =~ ^[0-9]+$ ]] && _PIDS="$_PIDS $_tool"
if [[ $_rc -eq 0 ]] && grep -q "Stack is up — but inference is NOT ready" <<< "$_O" \
   && grep -q "NOT READY at $_DEAD" <<< "$_O"; then
  pass "start.sh -d with the Sparks down: 'stack up, inference NOT ready', exit 0"
else
  fail "-d launcher (rc=$_rc): $(tail -n 8 <<< "$_O")"
fi
grep -qE "^Stack is up:$" <<< "$_O" && fail "-d claimed a plain 'Stack is up' with inference down" \
  || pass "…and never prints the plain 'Stack is up:' claim"
# Stop the detached supervisor: it is OURS (recorded, and its command line
# names this sandbox), and its trap reaps the stub tool server.
if [[ "$_sup" =~ ^[0-9]+$ ]] && tr '\0' ' ' < "/proc/$_sup/cmdline" 2>/dev/null | grep -qF "$_R/start.sh"; then
  kill "$_sup" 2>/dev/null || true
  for _i in $(seq 1 20); do kill -0 "$_sup" 2>/dev/null || break; sleep 0.25; done
  kill -0 "$_sup" 2>/dev/null && fail "detached supervisor $_sup did not stop" || pass "the detached supervisor stops cleanly on TERM"
else
  fail "no live sandbox supervisor recorded ($_sup)"
fi

# llama on ANOTHER box (192.0.2.1 = TEST-NET-1, never routed): unmanaged by
# default, so no local llama-server is launched while waiting on it.
_R="$_T/start-remote-lm"; _rig "$_R"
RUN_ENV=(OPENBEAST_INFERENCE_URL=http://192.0.2.1:8080 OPENBEAST_LLAMA_LOAD_GRACE=2)
_O="$(_run "$_R" 40 "$_R/start.sh")"
if ! grep -q serve-marker "$_R/calls.log" && [[ -z "$(_llama_kills "$_R")" ]] \
   && grep -q "not managed here" <<< "$_O"; then
  pass "llama at a remote INFERENCE_URL: start.sh launches no local llama-server"
else
  fail "remote llama URL launched/killed locally: $(cat "$_R/calls.log") / $(tail -n 4 <<< "$_O")"
fi

_R="$_T/start-managed"; _rig "$_R"
RUN_ENV=(OPENBEAST_LLAMA_LOAD_GRACE=3)
_O="$(_run "$_R" 40 "$_R/start.sh")"
grep -q serve-marker "$_R/calls.log" && pass "control: the default (llama, managed) still executes the serve script" \
  || fail "control: managed llama did not launch its serve script: $(tail -n 5 <<< "$_O")"

# ---------------------------------------------------------------------------
echo ""
echo "healthcheck.sh --restart never touches an unmanaged backend:"
_R="$_T/hc"; _rig "$_R"
echo "serve-marker.sh" > "$_R/.run/serve-script"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_DEAD")
_O="$(_run "$_R" 60 "$_R/scripts/healthcheck.sh" --restart)"
grep -q "DOWN vLLM (vllm @ $_DEAD)" <<< "$_O" && pass "a down vLLM is reported DOWN" || fail "no DOWN line: $(head -n 8 <<< "$_O")"
grep -q "not restarting: INFERENCE_MANAGED=false" <<< "$_O" && pass "…and not restarted" || fail "no not-restarting line"
[[ -z "$(_llama_kills "$_R")" ]] && pass "no pkill/pgrep of llama-server" || fail "healthcheck reached for llama: $(_llama_kills "$_R")"
grep -q serve-marker "$_R/calls.log" && fail "healthcheck --restart launched a serve script for an unmanaged backend" \
  || pass "no serve script launched"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_S/vllm")
_O="$(_run "$_R" 60 "$_R/scripts/healthcheck.sh")"
grep -q "OK   vLLM (vllm @ $_S/vllm)" <<< "$_O" && pass "a healthy vLLM (empty 200) reads OK, not DOWN" || fail "healthy vLLM: $(head -n 8 <<< "$_O")"
grep -q "Slots:" <<< "$_O" && fail "llama /slots line printed for vLLM" || pass "no llama /slots line for vLLM"

_R="$_T/hc-remote-lm"; _rig "$_R"
echo "serve-marker.sh" > "$_R/.run/serve-script"
RUN_ENV=(OPENBEAST_INFERENCE_URL=http://192.0.2.1:8080)
_O="$(_run "$_R" 60 "$_R/scripts/healthcheck.sh" --restart)"
if grep -q "not restarting: INFERENCE_MANAGED=false" <<< "$_O" && ! grep -q serve-marker "$_R/calls.log" \
   && [[ -z "$(_llama_kills "$_R")" ]]; then
  pass "llama at a remote INFERENCE_URL that is down: --restart kills and relaunches nothing locally"
else
  fail "remote llama down → local restart: $(cat "$_R/calls.log") / $(head -n 8 <<< "$_O")"
fi

_R="$_T/hc-managed"; _rig "$_R"
echo "serve-marker.sh" > "$_R/.run/serve-script"
RUN_ENV=()
_O="$(_run "$_R" 60 "$_R/scripts/healthcheck.sh" --restart)"
grep -q serve-marker "$_R/calls.log" && pass "control: a managed llama that is down IS relaunched (the path the unmanaged case must avoid)" \
  || fail "control: managed relaunch did not happen: $(head -n 10 <<< "$_O")"

# ---------------------------------------------------------------------------
echo ""
echo "stop.sh leaves an unmanaged backend alone:"
_R="$_T/stop"; _rig "$_R"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=tensorfold "OPENBEAST_INFERENCE_URL=$_S/tf")
_O="$(_run "$_R" 60 "$_R/stop.sh")"
grep -q "Leaving the inference server alone: TensorFold at $_S/tf" <<< "$_O" && pass "stop.sh says it leaves TensorFold alone" \
  || fail "no leave-alone line: $(tail -n 5 <<< "$_O")"
[[ -z "$(_llama_kills "$_R")" ]] && pass "no llama-server pkill" || fail "stop.sh swept llama-server: $(_llama_kills "$_R")"
_R="$_T/stop-managed"; _rig "$_R"
RUN_ENV=()
_run "$_R" 60 "$_R/stop.sh" >/dev/null
[[ -n "$(_llama_kills "$_R")" ]] && pass "control: a managed stop still sweeps this repo's llama-server" \
  || fail "control: managed stop.sh did not sweep llama-server"

# ---------------------------------------------------------------------------
echo ""
echo "doctor.sh on an unmanaged backend:"
_R="$_T/doc"; _rig "$_R"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_S/vllm")
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -q "vLLM at $_S/vllm (not managed here) — serving: Qwen3.8 27B NVFP4" <<< "$_O" \
  && pass "doctor reports the remote vLLM ready and what it serves" || fail "doctor vLLM row: $(grep -i vllm <<< "$_O" || true)"
grep -q "the GGUF weight registry / WEIGHT_ENFORCE: not applicable for INFERENCE_BACKEND=vllm" <<< "$_O" \
  && pass "weight registry row says 'not applicable'" || fail "no weight-registry n/a row"
grep -q "llama.cpp server" <<< "$_O" && fail "doctor still probes llama.cpp on a vLLM stack" || pass "no llama.cpp row"
grep -q "INFERENCE_MODEL is not set" <<< "$_O" && pass "doctor warns when INFERENCE_MODEL (the id the runner sends) is unset" \
  || fail "no INFERENCE_MODEL warning: $(grep -i inference_model <<< "$_O" || true)"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_S/vllm" "OPENBEAST_INFERENCE_MODEL=Qwen3.8 27B NVFP4 (vLLM TP2)")
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -qF "INFERENCE_MODEL='Qwen3.8 27B NVFP4 (vLLM TP2)' (the id the agent runner sends)" <<< "$_O" \
  && pass "…and passes when the server lists exactly that id" || fail "doctor INFERENCE_MODEL match: $(grep -i inference_model <<< "$_O" || true)"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_S/vllm" "OPENBEAST_INFERENCE_MODEL=some-other-model")
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -qF "INFERENCE_MODEL='some-other-model' is not what" <<< "$_O" \
  && pass "…and warns when the server does not list it" || fail "doctor INFERENCE_MODEL mismatch: $(grep -i inference_model <<< "$_O" || true)"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=tensorfold "OPENBEAST_INFERENCE_URL=http://10.66.0.1:1")
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -q "is reached without a key (LLAMA_API_KEY empty)" <<< "$_O" && pass "doctor warns that a remote TensorFold is reached keyless" \
  || fail "no TensorFold no-key warning"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=http://[::1]:1")
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -q "reached without a key" <<< "$_O" && fail "doctor called http://[::1] a remote keyless backend" \
  || pass "doctor treats an http://[::1] INFERENCE_URL as loopback (no keyless warning)"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=http://10.66.0.1:1")
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -q "reached without a key" <<< "$_O" && pass "…while a remote keyless vLLM is warned about (control)" \
  || fail "no keyless warning for a remote vLLM"

# GB10 (unified memory): nvidia-smi answers memory.used/total with [N/A], so
# the VRAM-headroom rows said nothing ("unavailable") and doctor printed host
# RAM as "VRAM" (ops review). spark-1's meminfo, idle and squeezed.
echo ""
echo "doctor.sh / healthcheck.sh on a GB10 (unified memory):"
_R="$_T/gb10"; _rig "$_R"
cat > "$_R/bin/nvidia-smi" <<'SH'
#!/bin/bash
case "$*" in
  *name,memory.used*|*memory.used,memory.total*) echo "NVIDIA GB10, [N/A], [N/A]" ;;
  *memory.total*|*memory.used*) echo "[N/A]" ;;
  *name*) echo "NVIDIA GB10" ;;
esac
exit 0
SH
chmod +x "$_R/bin/nvidia-smi"
printf 'MemTotal:       127598412 kB\nMemAvailable:    6690096 kB\n' > "$_R/meminfo-ok"
printf 'MemTotal:       127598412 kB\nMemAvailable:    2097152 kB\n' > "$_R/meminfo-low"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=tensorfold "OPENBEAST_INFERENCE_URL=$_S/tf" "OB_MEMINFO=$_R/meminfo-ok")
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -q "GB10 (unified memory — 124607 MiB of host RAM" <<< "$_O" && ! grep -q "MiB VRAM)" <<< "$_O" \
  && pass "doctor labels the GB10's memory unified host RAM, not VRAM" \
  || fail "GB10 GPU row: $(grep -i gb10 <<< "$_O" || true)"
grep -q "unified memory headroom: 6533 MiB available beside the model" <<< "$_O" \
  && pass "…and shows a real headroom row from MemAvailable" || fail "no unified headroom row: $(grep -i headroom <<< "$_O" || true)"
_O="$(_run "$_R" 60 "$_R/scripts/healthcheck.sh")"
grep -q "Unified memory: 6533 MiB available of 124607 MiB" <<< "$_O" && ! grep -q "GPU VRAM: unavailable" <<< "$_O" \
  && pass "healthcheck reports unified memory, not 'GPU VRAM: unavailable'" \
  || fail "healthcheck GB10 memory line: $(grep -iE 'vram|unified' <<< "$_O" || true)"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=tensorfold "OPENBEAST_INFERENCE_URL=$_S/tf" "OB_MEMINFO=$_R/meminfo-low")
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -q "unified memory headroom: only 2048 MiB available (MEM_RESERVE_GB=3)" <<< "$_O" \
  && pass "…and warns once MemAvailable is under the MEM_RESERVE_GB reserve" \
  || fail "no low-headroom warning: $(grep -i headroom <<< "$_O" || true)"
_O="$(_run "$_R" 60 "$_R/scripts/healthcheck.sh")"
grep -q "WARNING: under the 3 GiB reserve" <<< "$_O" && pass "…healthcheck too" \
  || fail "healthcheck low unified memory: $(grep -iE 'unified|warning' <<< "$_O" || true)"

# A frozen peer rank: TensorFold rank 0 keeps answering /health ok:true
# while every request hangs (ops review). healthcheck reads iteration_s, and
# when idle sends one rate-limited 1-token completion with a short timeout.
echo ""
echo "healthcheck.sh: a stalled TensorFold pair is DOWN, not OK:"
cat > "$_T/tfstub.py" <<'PY'
import http.server, json, sys, threading, time, os
COUNT = {"n": 0}
def health(mode):
    if mode == "missing": return {"ok": True, "requests_running": 0}
    if mode == "stuck":  return {"ok": True, "requests_running": 2, "iteration_s": 400.0}
    if mode == "busy":   return {"ok": True, "requests_running": 2, "iteration_s": 0.3}
    return {"ok": True, "requests_running": 0, "iteration_s": 0.0}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, st, obj):
        b = json.dumps(obj).encode()
        self.send_response(st); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        mode, _, path = self.path.lstrip("/").partition("/")
        if path == "health":      return self._send(200, health(mode))
        if path == "v1/models":   return self._send(200, {"data": [{"id": "GLM"}]})
        if path == "count":       return self._send(200, COUNT)
        self._send(404, {})
    def do_POST(self):
        mode, _, path = self.path.lstrip("/").partition("/")
        COUNT["n"] += 1
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if mode == "hang":
            time.sleep(6)
        self._send(200, {"choices": [{"message": {"content": "I"}}]})
srv = http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(600); os._exit(0)
PY
_TFP="$(_free_port)"; python3 "$_T/tfstub.py" "$_TFP" & _PIDS="$_PIDS $!"
_TF="http://127.0.0.1:$_TFP"
for _i in $(seq 1 50); do curl -s -o /dev/null "$_TF/idle/health" 2>/dev/null && break; sleep 0.1; done
_R="$_T/hc-tf"; _rig "$_R"
_tfhc() { RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=tensorfold "OPENBEAST_INFERENCE_URL=$_TF/$1" OPENBEAST_TF_PROBE_TIMEOUT=2)
          _O="$(_run "$_R" 60 "$_R/scripts/healthcheck.sh")"; }
_tfhc stuck
grep -q "DOWN TensorFold.*rank 0's current iteration has run 400 s" <<< "$_O" \
  && pass "an iteration stuck for 400 s is DOWN although /health says ok" \
  || fail "stuck TensorFold: $(grep -i tensorfold <<< "$_O" || true)"
rm -f "$_R/.run/tf-liveness"; _tfhc busy
grep -q "OK   TensorFold" <<< "$_O" && [[ ! -f "$_R/.run/tf-liveness" ]] \
  && pass "…a busy pair making progress is OK, and is not probed" \
  || fail "busy TensorFold: $(grep -i tensorfold <<< "$_O" || true)"
rm -f "$_R/.run/tf-liveness"; _tfhc hang
grep -q "DOWN TensorFold.*a 1-token completion did not finish in 2 s" <<< "$_O" \
  && pass "an idle pair whose 1-token completion never returns is DOWN" \
  || fail "hung idle TensorFold: $(grep -i tensorfold <<< "$_O" || true)"
_tfhc missing
grep -q "OK   TensorFold" <<< "$_O" && grep -q " alive " "$_R/.run/tf-liveness" \
  && pass "an endpoint change discards a cached stall even with iteration_s absent" \
  || fail "stale verdict or shifted running count: $_O"
rm -f "$_R/.run/tf-liveness"; _tfhc idle
_n1="$(curl -s "$_TF/idle/count")"; _tfhc idle; _n2="$(curl -s "$_TF/idle/count")"
grep -q "OK   TensorFold" <<< "$_O" && [[ -n "$_n1" && "$_n1" == "$_n2" ]] \
  && pass "…an idle pair that answers is OK, and a second pass within the interval sends no probe" \
  || fail "idle TensorFold: $(grep -i tensorfold <<< "$_O" || true) probes $_n1 -> $_n2"

# A keyed rig in front of a server that does not enforce the key (the
# container TensorFold engine has no auth): doctor must ask the server.
# http://2130706433 is 127.0.0.1 spelled so doctor treats it as remote.
echo ""
echo "doctor.sh asks the server whether it enforces a key:"
_R="$_T/doc-open"; _rig "$_R"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=tensorfold "OPENBEAST_INFERENCE_URL=http://2130706433:$_TFP/idle" OPENBEAST_API_KEY=k-rig)
printf 'LLAMA_API_KEY=k-rig\n' > "$_R/openbeast.conf"
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -q "serves /v1 WITHOUT a key (keyless /v1/models → 200) — LLAMA_API_KEY is set here, but the server does not enforce it" <<< "$_O" \
  && grep -q "container TensorFold has NO auth" <<< "$_O" \
  && pass "a keyed rig + an open TensorFold /v1 is warned, with the container-engine fix" \
  || fail "open /v1 behind a rig key: $(grep -iE 'key|/v1' <<< "$_O" | head -5)"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=tensorfold "OPENBEAST_INFERENCE_URL=http://2130706433:$(_free_port)" OPENBEAST_API_KEY=k-rig)
_O="$(_run "$_R" 120 "$_R/scripts/doctor.sh")"
grep -qE "WITHOUT a key|reached without a key" <<< "$_O" \
  && fail "control: a keyed rig whose server does not answer keyless was warned" \
  || pass "…control: no keyless 200, key set → no key warning"

# One restarter at a time: the watchdog timer and the unmanaged supervisor
# both run --restart. A live pass holds .run/healthcheck-restart.pid.
echo ""
echo "healthcheck.sh --restart: one pass at a time:"
_R="$_T/hc-lock"; _rig "$_R"
echo "serve-marker.sh" > "$_R/.run/serve-script"
printf '#!/bin/bash\nsleep 30\n' > "$_R/healthcheck.sh"; chmod +x "$_R/healthcheck.sh"
"$_R/healthcheck.sh" & _HOLD=$!
echo "$_HOLD" > "$_R/.run/healthcheck-restart.pid"
RUN_ENV=()
_O="$(_run "$_R" 60 "$_R/scripts/healthcheck.sh" --restart)"
kill "$_HOLD" 2>/dev/null || true; wait "$_HOLD" 2>/dev/null || true
grep -q "Another healthcheck --restart is running (pid $_HOLD)" <<< "$_O" && ! grep -q serve-marker "$_R/calls.log" \
  && pass "a second --restart while one runs reports only (restarts nothing)" \
  || fail "concurrent --restart: $(head -n 4 <<< "$_O") :: $(cat "$_R/calls.log")"
[[ "$(cat "$_R/.run/healthcheck-restart.pid")" == "$_HOLD" ]] \
  && pass "…and leaves the running pass's lock alone" || fail "the holder's lock was taken"
_O="$(_run "$_R" 60 "$_R/scripts/healthcheck.sh" --restart)"
grep -q serve-marker "$_R/calls.log" && [[ ! -f "$_R/.run/healthcheck-restart.pid" ]] \
  && pass "…a dead pass's leftover lock is taken over, and released on exit (control: it restarts)" \
  || fail "stale lock: $(head -n 4 <<< "$_O") :: lock=$(cat "$_R/.run/healthcheck-restart.pid" 2>/dev/null)"

echo ""
echo "start.sh --status on an unmanaged stack:"
_R="$_T/status"; _rig "$_R"
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_S/vllm")
_O="$(_run "$_R" 30 "$_R/start.sh" --status)"
if grep -q "inference: vLLM at $_S/vllm — ready (not managed here)" <<< "$_O" && ! grep -q "llama: not running" <<< "$_O"; then
  pass "--status shows the backend and its readiness, not 'llama: not running'"
else
  fail "--status unmanaged: $_O"
fi
RUN_ENV=(OPENBEAST_INFERENCE_BACKEND=vllm "OPENBEAST_INFERENCE_URL=$_DEAD")
_O="$(_run "$_R" 30 "$_R/start.sh" --status)"
grep -q "inference: vLLM at $_DEAD — NOT ready" <<< "$_O" && pass "…and NOT ready when it is down" || fail "--status down: $_O"
RUN_ENV=()
_O="$(_run "$_R" 30 "$_R/start.sh" --status)"
grep -q "llama: not running" <<< "$_O" && pass "control: a managed stack still reports its llama pid line" || fail "--status managed: $_O"

# ---------------------------------------------------------------------------
echo ""
echo "llama-only tools say 'not applicable':"
_R="$_T/tools"; mkdir -p "$_R/scripts/lib"
cp "$REPO_DIR/scripts/measure-vram.sh" "$REPO_DIR"/scripts/profile-*.sh "$_R/scripts/"
cp "$REPO_DIR"/scripts/lib/*.sh "$_R/scripts/lib/"
printf 'INFERENCE_BACKEND=vllm\n' > "$_R/openbeast.conf"
for _tool in measure-vram.sh profile-mtp.sh profile-qwen38-uncensored-mtp.sh profile-heretic-v2-mtp.sh profile-fable-fusion-mtp.sh; do
  _rc=0
  _O="$(env -i HOME="$_R" PATH=/usr/bin:/bin bash "$_R/scripts/$_tool" serve-x.sh 2>&1)" || _rc=$?
  if [[ $_rc -eq 0 && "$_O" == "$_tool: not applicable for INFERENCE_BACKEND=vllm"* ]]; then
    pass "$_tool: one 'not applicable' line, exit 0"
  else
    fail "$_tool (rc=$_rc): $(head -n 2 <<< "$_O")"
  fi
done
_O="$(env -i HOME="$_R" PATH=/usr/bin:/bin INFERENCE_BACKEND=llama bash "$_R/scripts/measure-vram.sh" 2>&1 || true)"
grep -q "Usage: scripts/measure-vram.sh" <<< "$_O" && pass "INFERENCE_BACKEND=llama in the env still runs the tool (control)" \
  || fail "env override did not reach the tool: $(head -n 2 <<< "$_O")"

# gpu-lease on a unified-memory GPU (GB10): nvidia-smi answers [N/A] for
# memory.used. The busy check used to error into /dev/null (fail-open, silent).
mkdir -p "$_R/bin" "$_R/run"
printf '#!/bin/bash\necho "[N/A]"\n' > "$_R/bin/nvidia-smi"; chmod +x "$_R/bin/nvidia-smi"
cp "$REPO_DIR/scripts/gpu-lease.sh" "$_R/scripts/"
_O="$(env -i HOME="$_R" PATH="$_R/bin:/usr/bin:/bin" OPENBEAST_RUN_DIR="$_R/run" bash "$_R/scripts/gpu-lease.sh" status 2>&1 || true)"
if grep -q "GPU memory is not reported (unified-memory GPU" <<< "$_O" && ! grep -q "integer expression" <<< "$_O"; then
  pass "gpu-lease status on a GB10-style [N/A] GPU says the busy check is not applicable"
else
  fail "gpu-lease [N/A]: $_O"
fi
printf '#!/bin/bash\necho "123"\n' > "$_R/bin/nvidia-smi"
_O="$(env -i HOME="$_R" PATH="$_R/bin:/usr/bin:/bin" OPENBEAST_RUN_DIR="$_R/run" bash "$_R/scripts/gpu-lease.sh" status 2>&1 || true)"
if grep -q "GPU: 123 MiB in use" <<< "$_O" && ! grep -q "not reported" <<< "$_O"; then
  pass "…while a card that reports memory is unchanged (control)"
else
  fail "gpu-lease numeric: $_O"
fi
printf '#!/bin/bash\nexit 9\n' > "$_R/bin/nvidia-smi"
_O="$(env -i HOME="$_R" PATH="$_R/bin:/usr/bin:/bin" OPENBEAST_RUN_DIR="$_R/run" bash "$_R/scripts/gpu-lease.sh" status 2>&1 || true)"
if grep -q "nvidia-smi returned no data" <<< "$_O" && ! grep -q "unified-memory" <<< "$_O"; then
  pass "…an nvidia-smi that answers nothing says 'returned no data', not the GB10 note"
else
  fail "gpu-lease no-data: $_O"
fi
# No nvidia-smi at all: a PATH of just the tools the lease uses (the host
# may well have a real nvidia-smi in /usr/bin).
mkdir -p "$_R/bin-nogpu"
for _c in bash head tr awk cat date mkdir mv rm sed grep id flock sleep printf env; do
  _p="$(command -v "$_c" 2>/dev/null || true)"
  [[ -n "$_p" && "$_p" == /* ]] && ln -sf "$_p" "$_R/bin-nogpu/$_c"
done
_O="$(env -i HOME="$_R" PATH="$_R/bin-nogpu" OPENBEAST_RUN_DIR="$_R/run" "$_R/bin-nogpu/bash" "$_R/scripts/gpu-lease.sh" status 2>&1 || true)"
if grep -q "GPU: ? MiB in use" <<< "$_O" && ! grep -qE "not reported|no data" <<< "$_O"; then
  pass "…and with no nvidia-smi at all: 'GPU: ? MiB', no note"
else
  fail "gpu-lease without nvidia-smi: $_O"
fi

# ---------------------------------------------------------------------------
echo ""
echo "Spark launch scaffolds with model profiles (docker stubbed):"
_K="$_T/spark"; mkdir -p "$_K/bin" "$_K/home" "$_K/profiles" "$_K/models"
# docker records argv AND whether VLLM_API_KEY reached its ENVIRONMENT.
# A container "exists" for `container inspect` only while $_K/running/NAME does;
# `image inspect` answers $_K/images/<ref> (its image id) or fails.
mkdir -p "$_K/running" "$_K/images"
cat > "$_K/bin/docker" <<EOF
#!/bin/bash
echo "ARGV \$*" >> "$_K/docker.log"
echo "ENVKEY \${VLLM_API_KEY:-<unset>}" >> "$_K/docker.log"
case "\$1 \${2:-}" in
  "container inspect") [[ -e "$_K/running/\${@: -1}" ]]; exit ;;
  "image inspect") f="$_K/images/\$(printf '%s' "\${@: -1}" | tr '/:@' '___')"; [[ -f "\$f" ]] && cat "\$f"; [[ -f "\$f" ]]; exit ;;
esac
exit 0
EOF
chmod +x "$_K/bin/docker"
# systemctl --user: a unit is loaded only while $_K/units/NAME exists.
mkdir -p "$_K/units"
cat > "$_K/bin/systemctl" <<EOF
#!/bin/bash
echo "SYSTEMCTL \$*" >> "$_K/docker.log"
u="\${@: -1}"; u="\${u%.service}"
case " \$* " in
  *" list-units "*) [[ -e "$_K/units/\$u" ]] && echo "\$u.service loaded active running x"; exit 0 ;;
  *" stop "*) [[ -e "$_K/units/\$u" ]] || { echo "Unit \$u.service not loaded." >&2; exit 5; }; rm -f "$_K/units/\$u"; exit 0 ;;
  *" is-active "*) [[ -e "$_K/units/\$u" ]]; exit ;;
esac
exit 0
EOF
chmod +x "$_K/bin/systemctl"
(umask 077; printf 'sk-test-SECRET-4242\n' > "$_K/key")
# The container engine's dependencies, hash-locked (TENSORFOLD_PIP_LOCK).
printf 'safetensors==0.4.5 \\\n    --hash=sha256:%064d\n' 0 > "$_K/tf-requirements.txt"
sed -e "s|^SPARK_SERVE_HOST=.*|SPARK_SERVE_HOST=100.64.1.2|" \
    -e "s|^TENSORFOLD_PIP_LOCK=.*|TENSORFOLD_PIP_LOCK=$_K/tf-requirements.txt|" \
    -e "s|^VLLM_API_KEY_FILE=.*|VLLM_API_KEY_FILE=$_K/key|" \
    -e "s|^MODELS_DIR=.*|MODELS_DIR=$_K/models|" \
    -e "s|^TENSORFOLD_ENGINE=.*|TENSORFOLD_ENGINE=container|" \
    -e "s|^TENSORFOLD_VERSION=.*|TENSORFOLD_VERSION=1.2.7|" \
    -e "s|^SPARK_ALLOW_KEYLESS_BIND=.*|SPARK_ALLOW_KEYLESS_BIND=true   # the keyless container serves 100.64.1.2 here|" \
    "$REPO_DIR/scripts/backends/spark.env.example" > "$_K/spark.env"
# The native engine's settings: a stub binary that reports its release, a key.
sed -e "s|^TENSORFOLD_ENGINE=.*|TENSORFOLD_ENGINE=native|" \
    -e "s|^TENSORFOLD_BIN=.*|TENSORFOLD_BIN=$_K/bin/tensorfold|" \
    -e "s|^TENSORFOLD_API_KEY_FILE=.*|TENSORFOLD_API_KEY_FILE=$_K/key|" \
    "$_K/spark.env" > "$_K/spark-native.env"
printf '#!/bin/sh\necho "tensorfold-native ${TF_STUB_VERSION:-1.2.7}"\n' > "$_K/bin/tensorfold"
chmod +x "$_K/bin/tensorfold"
_REV=0123456789abcdef0123456789abcdef01234567
_DREV=89abcdef0123456789abcdef0123456789abcdef
# Profiles: data files, by path. The names are NOT any real model.
cat > "$_K/profiles/vtest.env" <<EOF
BACKEND=vllm
SOURCE=acme/Brand-New-Model-FP8
REVISION=$_REV
SERVED_MODEL_NAME=My Model (test)
TENSOR_PARALLEL_SIZE=2
MAX_MODEL_LEN=131072
GPU_MEMORY_UTILIZATION=0.80
MAX_NUM_SEQS=8
REASONING_PARSER=qwen3
TOOL_CALL_PARSER=hermes
SPECULATIVE_CONFIG={"method":"mtp","num_speculative_tokens":3}
EXTRA_ARGS=["--kv-cache-dtype","fp8","--enable-prefix-caching"]
EOF
sed -e 's/^TENSOR_PARALLEL_SIZE=2/TENSOR_PARALLEL_SIZE=1/' "$_K/profiles/vtest.env" > "$_K/profiles/vtp1.env"
sed -e 's/^SOURCE=.*/SOURCE=acme\/Unfetched-Model/' "$_K/profiles/vtest.env" > "$_K/profiles/vnofetch.env"
{ cat "$_K/profiles/vnofetch.env"; echo "TRUST_REMOTE_CODE=true"; echo "TRUST_REMOTE_CODE_ACK=$_REV"; } > "$_K/profiles/vtrc.env"
sed -e 's/^REVISION=.*/REVISION=main/' "$_K/profiles/vtest.env" > "$_K/profiles/vbranch.env"
cat > "$_K/profiles/tftest.env" <<EOF
BACKEND=tensorfold
SOURCE=acme/Brand-New-Model-MLX-4bit
REVISION=$_REV
SERVED_MODEL_NAME=local-model
TENSOR_PARALLEL_SIZE=2
TENSORFOLD_PARALLEL=auto
EOF
{ cat "$_K/profiles/tftest.env"; echo "DRAFTER_SOURCE=acme/Brand-New-Drafter"; echo "DRAFTER_REVISION=$_DREV"; } > "$_K/profiles/tfd.env"
sed -e 's/^SOURCE=.*/SOURCE=acme\/Unfetched-MLX/' "$_K/profiles/tftest.env" > "$_K/profiles/tfnofetch.env"
# _mkfetched <profile> <artifact:dir:repo:rev>... — a directory + lock exactly
# as model-fetch.sh leaves them (content hashed, marker written).
_mkfetched() {
  python3 - "$_K/models" "$@" <<'PY'
import hashlib, json, os, sys
from pathlib import Path
mdir, prof = Path(sys.argv[1]), Path(sys.argv[2])
arts = {}
for spec in sys.argv[3:]:
    key, d, repo, rev = spec.split(":")
    root = mdir / d
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.json").write_text(json.dumps({"model_type": os.environ.get("MKF_MODEL_TYPE", "brand_new")}))
    (root / "model.safetensors").write_bytes(b"\0" * 64)
    (root / ".openbeast-model.json").write_text(json.dumps({"source": repo, "revision": rev}))
    files = {}
    for f in ("config.json", "model.safetensors"):
        b = (root / f).read_bytes()
        files[f] = {"size": len(b), "sha256": hashlib.sha256(b).hexdigest(), "hub_oid": None, "lfs": False}
    arts[key] = {"source": repo, "revision": rev, "dir": d, "files": files}
prof.with_suffix(".lock").write_text(json.dumps({"schema": 1, "artifacts": arts}))
PY
}
# _model_type <profile> <dir> <model_type> — rewrite a fetched config.json and
# re-record it in the profile's lock: --locate hashes every non-weight file,
# so a same-size edit no longer slips past the lock.
_model_type() {
  python3 - "$@" <<'PY'
import hashlib, json, sys
from pathlib import Path
prof, d, mt = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
(d / "config.json").write_text(json.dumps({"model_type": mt}))
lock = prof.with_suffix(".lock")
data = json.loads(lock.read_text())
b = (d / "config.json").read_bytes()
for art in data["artifacts"].values():
    if art.get("dir") == d.name:
        art["files"]["config.json"].update(size=len(b), sha256=hashlib.sha256(b).hexdigest())
lock.write_text(json.dumps(data))
PY
}
_mkfetched "$_K/profiles/vtest.env" "model:vtest:acme/Brand-New-Model-FP8:$_REV"
cp "$_K/profiles/vtest.lock" "$_K/profiles/vtp1.lock"
mkdir -p "$_K/models/vtp1"; cp -r "$_K/models/vtest/." "$_K/models/vtp1/"
_mkfetched "$_K/profiles/tftest.env" "model:tftest:acme/Brand-New-Model-MLX-4bit:$_REV"
_mkfetched "$_K/profiles/tfd.env" "model:tfd:acme/Brand-New-Model-MLX-4bit:$_REV" "drafter:tfd.drafter:acme/Brand-New-Drafter:$_DREV"
_DIGEST="sha256:$(printf 'a%.0s' $(seq 1 64))"
_VN="$REPO_DIR/scripts/backends/vllm/spark-node.sh"
_TN="$REPO_DIR/scripts/backends/tensorfold/spark-node.sh"
_P="$_K/profiles"
_sp() { # _sp <script> [env...] -- [args...]  -> sets _O (output) and SPRC (rc)
  local s="$1"; shift
  local envs=()
  while [[ $# -gt 0 && "$1" != "--" ]]; do envs+=("$1"); shift; done
  shift || true
  SPRC=0
  env -i HOME="$_K/home" PATH="$_K/bin:/usr/bin:/bin" ${envs[@]+"${envs[@]}"} \
    bash "$s" "$@" > "$_K/out" 2>&1 || SPRC=$?
  _O="$(cat "$_K/out")"
}
_has() { grep -qF -- "$2" <<< "$1"; }

: > "$_K/docker.log"
_sp "$_VN" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--nnodes 2 --node-rank 0 --master-addr 192.168.100.10 --master-port 29501" \
   && _has "$_O" "--tensor-parallel-size 2 --gpu-memory-utilization 0.80" \
   && _has "$_O" "--max-model-len 131072" && _has "$_O" "--max-num-seqs 8" \
   && _has "$_O" "--reasoning-parser qwen3" \
   && _has "$_O" "--enable-auto-tool-choice --tool-call-parser hermes" \
   && _has "$_O" "--served-model-name My\\ Model\\ \\(test\\)" \
   && _has "$_O" "--host 100.64.1.2 --port 8000" \
   && _has "$_O" "--kv-cache-dtype fp8 --enable-prefix-caching"; then
  pass "vllm rank 0 --print: every model setting comes from the PROFILE (parsers, context, seqs, extra args, served name)"
else
  fail "vllm rank 0 --print flags (rc=$SPRC): $_O"
fi
if _has "$_O" "-v $_K/models/vtest:/models/vtest:ro" && _has "$_O" "serve /models/vtest " \
   && ! _has "$_O" "--revision" && ! _has "$_O" "acme/Brand-New-Model-FP8 --"; then
  pass "…serves the fetched, lock-matching copy from MODELS_DIR, mounted READ-ONLY"
else
  fail "fetched model not mounted/served: $_O"
fi
_has "$_O" "-e HF_HUB_OFFLINE=1" && pass "…with HF_HUB_OFFLINE=1: a verified local copy fetches nothing from the Hub" \
  || fail "no HF_HUB_OFFLINE for a local copy: $_O"
if _has "$_O" "-e NCCL_SOCKET_IFNAME=enp1s0f1np1" && _has "$_O" "-e GLOO_SOCKET_IFNAME=enp1s0f1np1" \
   && _has "$_O" "-e TP_SOCKET_IFNAME=enp1s0f1np1" && _has "$_O" "-e UCX_NET_DEVICES=enp1s0f1np1" \
   && _has "$_O" "-e NCCL_IB_HCA=rocep1s0f1" && _has "$_O" "-e VLLM_SKIP_MODEL_NAME_VALIDATION=1"; then
  pass "…pins every NCCL/Gloo/TP/UCX interface to the ConnectX link, and skips model-name validation"
else
  fail "vllm env flags: $_O"
fi
_has "$_O" '--speculative-config \{\"method\":\"mtp\"\,\"num_speculative_tokens\":3\}' \
  && pass "…passes SPECULATIVE_CONFIG JSON through intact" || fail "speculative config mangled: $_O"
if _has "$_O" "-e VLLM_API_KEY " && ! _has "$_O" "sk-test-SECRET" && ! _has "$_O" "--api-key"; then
  pass "…forwards VLLM_API_KEY by NAME only: the key is not on argv, and --api-key is never used"
else
  fail "API key handling in --print: $_O"
fi
_has "$_O" "--trust-remote-code" && fail "--trust-remote-code passed by default" || pass "…no --trust-remote-code by default"
[[ ! -s "$_K/docker.log" ]] && pass "--print runs nothing (docker never called)" || fail "--print called docker: $(cat "$_K/docker.log")"

_sp "$_VN" -- --profile "$_P/vtest.env" --rank 1 --head-addr 10.0.0.9 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--node-rank 1 --master-addr 10.0.0.9" && _has "$_O" "--headless" \
   && ! _has "$_O" "--host " && ! _has "$_O" "VLLM_API_KEY" && ! _has "$_O" "--served-model-name" \
   && ! _has "$_O" "--tool-call-parser" && _has "$_O" "--max-model-len 131072"; then
  pass "vllm rank 1: --headless worker, --head-addr overrides, no HTTP/parser flags, no key, same engine settings"
else
  fail "vllm rank 1 --print (rc=$SPRC): $_O"
fi
_sp "$_VN" -- --profile "$_P/vnofetch.env" --rank 0 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "serve acme/Unfetched-Model --revision $_REV --tokenizer-revision $_REV" \
   && _has "$_O" "UNVERIFIED" && ! _has "$_O" "--code-revision" && ! _has "$_O" "HF_HUB_OFFLINE"; then
  pass "an unfetched Hub profile is served AT ITS PINNED REVISION, with a loud 'unverified — run model-fetch' warning"
else
  fail "unfetched hub profile (rc=$SPRC): $_O"
fi
_sp "$_VN" -- --profile "$_P/vtrc.env" --rank 0 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--trust-remote-code" && _has "$_O" "--code-revision $_REV"; then
  pass "TRUST_REMOTE_CODE with an ACK equal to REVISION passes --trust-remote-code, code pinned by --code-revision"
else
  fail "trust_remote_code profile (rc=$SPRC): $_O"
fi
sed -e '/^TRUST_REMOTE_CODE_ACK/d' "$_P/vtrc.env" > "$_P/vtrcnoack.env"
_sp "$_VN" -- --profile "$_P/vtrcnoack.env" --rank 0 --env "$_K/spark.env" --print
if [[ $SPRC -eq 1 ]] && _has "$_O" "executes Python shipped in the model repo" && _has "$_O" "Refusing to start"; then
  pass "…and without the ACK the launcher refuses, saying why"
else
  fail "trust_remote_code without ack (rc=$SPRC): $_O"
fi
_sp "$_VN" -- --profile "$_P/vbranch.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "is not a full 40-hex commit SHA" && pass "a profile pinned to a BRANCH is refused" \
  || fail "branch revision accepted (rc=$SPRC): $_O"
_sp "$_VN" -- --profile "$_P/tftest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "the vllm launcher cannot serve it" && pass "the vLLM launcher refuses a tensorfold profile" \
  || fail "cross-backend profile (rc=$SPRC): $_O"
# A lock that no longer matches the disk: refuse, never serve it.
printf 'x' >> "$_K/models/vtest/model.safetensors"
_sp "$_VN" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
if [[ $SPRC -eq 1 ]] && _has "$_O" "does not match its lock" && _has "$_O" "MISMATCH"; then
  pass "a fetched copy that no longer matches its lock is refused (not silently served)"
else
  fail "lock mismatch served (rc=$SPRC): $_O"
fi
truncate -s 64 "$_K/models/vtest/model.safetensors"
_sp "$_VN" -- --profile "$_P/vtp1.env" --rank 0 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--tensor-parallel-size 1" && ! _has "$_O" "--nnodes" \
   && ! _has "$_O" "NCCL_SOCKET_IFNAME" && _has "$_O" "--host 100.64.1.2"; then
  pass "a TP 1 profile runs on one Spark: no multi-node flags, no ConnectX env"
else
  fail "TP1 (rc=$SPRC): $_O"
fi
_sp "$_VN" -- --profile "$_P/vtp1.env" --rank 1 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "runs on ONE Spark" && pass "…and refuses a rank 1 for it" || fail "TP1 rank 1 (rc=$SPRC): $_O"
_sp "$_VN" "SPARK_PROFILE=$_P/vtest.env" -- --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "serve /models/vtest" && pass "SPARK_PROFILE supplies the default --profile" \
  || fail "SPARK_PROFILE (rc=$SPRC): $_O"
_sp "$_VN" -- --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 2 ]] && _has "$_O" "--profile NAME is required" && pass "no profile: refused (the launcher knows no model)" \
  || fail "no profile (rc=$SPRC): $_O"
_sp "$_VN" -- --profile "$_P/vtest.env" --rank 0 --model org/Other --env "$_K/spark.env" --print
[[ $SPRC -eq 2 ]] && _has "$_O" "--model is gone" && pass "--model is refused with a pointer to profiles" || fail "--model (rc=$SPRC): $_O"
{ cat "$_K/spark.env"; echo "MODEL=org/Old-Default"; echo "TOOL_CALL_PARSER=qwen3_xml"; } > "$_K/legacy.env"
_sp "$_VN" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/legacy.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "still sets MODEL TOOL_CALL_PARSER" && _has "$_O" "IGNORED" \
   && ! _has "$_O" "org/Old-Default" && _has "$_O" "--tool-call-parser hermes"; then
  pass "an old spark.env with model keys warns they are IGNORED; the profile wins"
else
  fail "legacy spark.env (rc=$SPRC): $_O"
fi

_sp "$_VN" SPARK_SERVE_HOST=0.0.0.0 -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "SPARK_SERVE_HOST='0.0.0.0'" && pass "refuses a wildcard bind (env beats the file)" \
  || fail "wildcard bind not refused (rc=$SPRC): $_O"
_sp "$_VN" SPARK_SERVE_HOST=0.0.0.0 SPARK_ALLOW_WILDCARD_BIND=true -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 0 ]] && pass "…unless SPARK_ALLOW_WILDCARD_BIND=true acknowledges it (control)" || fail "ack not honoured: $_O"
# Every spelling the socket layer reads as "every interface" (review 2026-11-16).
for _h in 0 ::0 '[::0]' 0:0:0:0:0:0:0:0 '[::]' 0x0 '::ffff:0.0.0.0'; do
  _sp "$_VN" "SPARK_SERVE_HOST=$_h" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
  [[ $SPRC -eq 1 ]] && _has "$_O" "binds every interface" && pass "refuses the wildcard spelled '$_h'" \
    || fail "wildcard '$_h' not refused (rc=$SPRC): $_O"
done
_sp "$_VN" "SPARK_SERVE_HOST=0.0.0.0 " -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "contains whitespace" && pass "refuses a bind host with whitespace" || fail "whitespace host (rc=$SPRC): $_O"
# Keyless servers bind loopback only unless acknowledged.
_sp "$_VN" SPARK_NO_API_KEY=true SPARK_ALLOW_KEYLESS_BIND=false -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "is not loopback, and this server has NO API key" && _has "$_O" "127.0.0.1 behind beast-gate" \
  && pass "vLLM with SPARK_NO_API_KEY=true refuses a tailnet bind (keyless: loopback only)" || fail "keyless vllm tailnet (rc=$SPRC): $_O"
_sp "$_VN" SPARK_NO_API_KEY=true SPARK_ALLOW_KEYLESS_BIND=false SPARK_SERVE_HOST=127.0.0.1 -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 0 ]] && pass "…and serves it on 127.0.0.1 (behind beast-gate)" || fail "keyless vllm loopback (rc=$SPRC): $_O"
_sp "$_VN" SPARK_NO_API_KEY=true SPARK_ALLOW_KEYLESS_BIND=true -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 0 ]] && pass "…or anywhere with SPARK_ALLOW_KEYLESS_BIND=true (control)" || fail "keyless ack (rc=$SPRC): $_O"
chmod 644 "$_K/key"
_sp "$_VN" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "is mode 644" && pass "refuses a group/world-readable API key file" \
  || fail "0644 key accepted (rc=$SPRC): $_O"
chmod 600 "$_K/key"
_sp "$_VN" VLLM_API_KEY_FILE="$_K/nope" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "does not exist" && pass "refuses a missing API key file" || fail "missing key file: $_O"
_sp "$_VN" -- --profile "$_P/vnofetch.env" --rank 0 --env "$_K/absent.env" --print
if [[ $SPRC -eq 1 ]] && _has "$_O" "VLLM_IMAGE is not set" && _has "$_O" "SPARK_IFACE is not set" && _has "$_O" "Refusing to start"; then
  pass "refuses to start without required host settings, naming each"
else
  fail "no settings file not refused (rc=$SPRC): $_O"
fi
_sp "$_VN" -- --profile "$_P/vtest.env" --env "$_K/spark.env" --print
[[ $SPRC -eq 2 ]] && pass "--rank is required" || fail "missing --rank (rc=$SPRC)"

: > "$_K/docker.log"
_sp "$_VN" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env"
if [[ $SPRC -eq 1 ]] && _has "$_O" "image digest is not pinned" && [[ ! -s "$_K/docker.log" ]]; then
  pass "a real run refuses the placeholder image digest (docker not called)"
else
  fail "unpinned image ran (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
fi
_sp "$_VN" VLLM_IMAGE_DIGEST="$_DIGEST" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env"
if [[ $SPRC -eq 0 ]] && grep -q "^ARGV run -d --rm --name openbeast-vllm-rank0 " "$_K/docker.log" \
   && grep -qF "nvcr.io/nvidia/vllm:26.05-py3@$_DIGEST serve /models/vtest " "$_K/docker.log" \
   && grep -q "^ENVKEY sk-test-SECRET-4242$" "$_K/docker.log" \
   && ! grep "^ARGV" "$_K/docker.log" | grep -q "sk-test-SECRET"; then
  pass "a pinned run hands docker the key through its ENVIRONMENT, never argv"
else
  fail "pinned run (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
fi

# Pinned by IMAGE ID (what survives docker save | load; sync-image prints it):
# the run is by ID, never IMAGE@DIGEST, and only if that ID is on this node.
_IMGID="sha256:$(printf 'b%.0s' $(seq 1 64))"
: > "$_K/docker.log"
_sp "$_VN" VLLM_IMAGE_ID="$_IMGID" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env"
if [[ $SPRC -eq 1 ]] && _has "$_O" "image $_IMGID (nvcr.io/nvidia/vllm:26.05-py3) is not on this node" && ! grep -q "^ARGV run" "$_K/docker.log"; then
  pass "an *_IMAGE_ID pin whose image is not on this node is refused before docker run (no pull)"
else
  fail "absent image id (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
fi
echo "$_IMGID" > "$_K/images/$(printf '%s' "$_IMGID" | tr '/:@' '___')"
: > "$_K/docker.log"
_sp "$_VN" VLLM_IMAGE_ID="$_IMGID" VLLM_IMAGE_DIGEST="$_DIGEST" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env"
if [[ $SPRC -eq 0 ]] && grep -qF -- "--entrypoint vllm $_IMGID serve /models/vtest " "$_K/docker.log" && ! grep -qF "@$_DIGEST" "$_K/docker.log"; then
  pass "vllm pinned by image ID runs that ID (the ID wins over a digest), never IMAGE@DIGEST"
else
  fail "vllm image id run (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
fi
: > "$_K/docker.log"
_sp "$_TN" TENSORFOLD_IMAGE_ID="$_IMGID" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark.env"
[[ $SPRC -eq 0 ]] && grep -qF -- "--entrypoint bash $_IMGID -c" "$_K/docker.log" \
  && pass "tensorfold container pinned by image ID runs that ID" || fail "tensorfold image id (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
# beast-den M4: every rank drains its OWN host's den terminals before it starts (sp_den_drain), so a
# worker Spark is drained too; --print drains nothing; a failing drain never fails the launch.
cat > "$_K/den-spark.sh" <<EOF
#!/bin/bash
echo "ARGV den \$* key=\${VLLM_API_KEY:-<unset>}" >> "$_K/docker.log"
[[ -f "$_K/den-fail" ]] && exit 7
exit 0
EOF
: > "$_K/docker.log"
_sp "$_TN" TENSORFOLD_IMAGE_ID="$_IMGID" SP_DEN_SPARK="$_K/den-spark.sh" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark.env"
if [[ $SPRC -eq 0 ]] && [[ "$(grep '^ARGV' "$_K/docker.log" | grep -n 'den drain --hook --reason tensorfold rank 1 start' | cut -d: -f1)" -lt "$(grep '^ARGV' "$_K/docker.log" | grep -n '^ARGV run' | cut -d: -f1)" ]]; then
  pass "tensorfold rank 1 (a worker): its own den drain runs before docker run"
else fail "tensorfold rank drain (rc=$SPRC): $(cat "$_K/docker.log")"; fi
: > "$_K/docker.log"; touch "$_K/den-fail"
_sp "$_VN" VLLM_IMAGE_ID="$_IMGID" SP_DEN_SPARK="$_K/den-spark.sh" -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env"
if [[ $SPRC -eq 0 ]] && grep -q "^ARGV den drain --hook --reason vllm rank 0 start key=<unset>" "$_K/docker.log" && grep -q "^ARGV run" "$_K/docker.log"; then
  pass "vllm rank: a failing drain never fails the launch, and the drain never sees VLLM_API_KEY"
else fail "vllm rank drain (rc=$SPRC): $(cat "$_K/docker.log")"; fi
rm -f "$_K/den-fail"; : > "$_K/docker.log"
_sp "$_TN" TENSORFOLD_IMAGE_ID="$_IMGID" SP_DEN_SPARK="$_K/den-spark.sh" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark.env" --print
[[ $SPRC -eq 0 ]] && ! grep -q "^ARGV den" "$_K/docker.log" && pass "--print drains nothing" || fail "print drained: $(cat "$_K/docker.log")"
_sp "$_VN" VLLM_IMAGE_ID=sha256:abc -- --profile "$_P/vtest.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "is not sha256:<64 hex>" && pass "a malformed *_IMAGE_ID is refused" || fail "bad image id (rc=$SPRC): $_O"

: > "$_K/docker.log"
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 0 --master 192.168.100.10 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "serve /models/tftest --tp 2 --rank 0 --no-update-check --drafter none --master 192.168.100.10 --master-port 29551" \
   && _has "$_O" "--parallel auto --name local-model --host 100.64.1.2 --port 8000" \
   && _has "$_O" "-v $_K/models/tftest:/models/tftest:ro" && _has "$_O" "-e HF_HUB_OFFLINE=1" \
   && _has "$_O" "git+https://github.com/ashhart/TensorFold.git@9cd52ab4daba68ddd09be89be8f23ad43175e821" \
   && _has "$_O" "start rank 1 FIRST" && _has "$_O" "NO API key" \
   && _has "$_O" "-e NCCL_SOCKET_IFNAME=enp1s0f1np1" && _has "$_O" "-e NCCL_IB_HCA=rocep1s0f1"; then
  pass "tensorfold rank 0 --print: the verified local copy (ro), --drafter none, commit-pinned, offline hub, notes"
else
  fail "tensorfold rank 0 --print (rc=$SPRC): $_O"
fi
[[ ! -s "$_K/docker.log" ]] && pass "tensorfold --print runs nothing" || fail "tensorfold --print called docker"
# The container engine has no key at all: loopback only unless acknowledged.
_sp "$_TN" SPARK_ALLOW_KEYLESS_BIND=false -- --profile "$_P/tftest.env" --rank 0 --master 192.168.100.10 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "is not loopback, and this server has NO API key" \
  && pass "the keyless container engine refuses a tailnet bind" || fail "keyless container tailnet (rc=$SPRC): $_O"
_sp "$_TN" SPARK_ALLOW_KEYLESS_BIND=false SPARK_SERVE_HOST=127.0.0.1 -- --profile "$_P/tftest.env" --rank 0 --master 192.168.100.10 --env "$_K/spark.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "--host 127.0.0.1" && pass "…and binds 127.0.0.1 (beast-gate in front)" || fail "keyless container loopback (rc=$SPRC): $_O"
_sp "$_TN" SPARK_ALLOW_KEYLESS_BIND=false -- --profile "$_P/tftest.env" --rank 0 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "--host 100.64.1.2" && pass "native TensorFold with its key file may bind the tailnet address" || fail "native keyed tailnet (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/tfd.env" --rank 0 --master 192.168.100.10 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--drafter /models/tfd.drafter" && _has "$_O" "-v $_K/models/tfd.drafter:/models/tfd.drafter:ro"; then
  pass "a profile's pinned DRAFTER is fetched-and-mounted like the model"
else
  fail "drafter (rc=$SPRC): $_O"
fi
_sp "$_TN" -- --profile "$_P/tfnofetch.env" --rank 0 --master 192.168.100.10 --env "$_K/spark.env" --print
if [[ $SPRC -eq 1 ]] && _has "$_O" "is not fetched" && _has "$_O" "cannot pin a revision"; then
  pass "tensorfold refuses an unfetched profile (it cannot pin a Hub revision itself)"
else
  fail "tensorfold unfetched (rc=$SPRC): $_O"
fi
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--rank 1 --no-update-check --drafter none --master 192.168.100.10" \
   && ! _has "$_O" "--host " && ! _has "$_O" "--name local-model"; then
  pass "tensorfold rank 1: master from SPARK_HEAD_IP, no HTTP flags"
else
  fail "tensorfold rank 1 (rc=$SPRC): $_O"
fi
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/absent.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "--master is required" && pass "tensorfold refuses to start without --master" \
  || fail "tensorfold without master (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/vtest.env" --rank 0 --master 1.2.3.4 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "the tensorfold launcher cannot serve it" && pass "the TensorFold launcher refuses a vllm profile" \
  || fail "tensorfold took a vllm profile (rc=$SPRC): $_O"
for _ref in main v0.5.0 9cd52ab 9CD52AB4DABA68DDD09BE89BE8F23AD43175E821; do
  _sp "$_TN" "TENSORFOLD_REF=$_ref" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark.env" --print
  if [[ $SPRC -eq 1 ]] && _has "$_O" "is not a commit SHA"; then
    pass "tensorfold refuses TENSORFOLD_REF=$_ref (only a full 40-hex commit SHA)"
  else
    fail "tensorfold accepted TENSORFOLD_REF=$_ref (rc=$SPRC): $_O"
  fi
done
_sp "$_TN" TENSORFOLD_ENGINE=container TENSORFOLD_REF= -- --profile "$_P/tftest.env" --rank 1 --master 1.2.3.4 --env "$_K/absent.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "TENSORFOLD_REF is not set" && pass "tensorfold refuses a missing TENSORFOLD_REF" \
  || fail "missing TENSORFOLD_REF accepted (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 0 --ckpt Vontra/Other --env "$_K/spark.env" --print
[[ $SPRC -eq 2 ]] && _has "$_O" "--ckpt is gone" && pass "--ckpt is refused with a pointer to profiles" || fail "--ckpt (rc=$SPRC): $_O"
_sp "$_TN" TENSORFOLD_IMAGE_DIGEST="$_DIGEST" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark.env"
if [[ $SPRC -eq 0 ]] && grep -qF "nvcr.io/nvidia/pytorch:26.07-py3@$_DIGEST -c" "$_K/docker.log"; then
  pass "a pinned tensorfold run starts the digest-pinned container"
else
  fail "tensorfold pinned run (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
fi
# Its dependencies are pinned too (review 2026-11-16): TENSORFOLD_REF pins only
# TensorFold, and the --rm container re-resolved everything else from PyPI at
# every start, as root with host networking.
if grep -qF -- "-v $_K/tf-requirements.txt:/openbeast/tensorfold-requirements.txt:ro" "$_K/docker.log" \
   && grep -qF -- "--require-hashes --no-deps -r /openbeast/tensorfold-requirements.txt" "$_K/docker.log" \
   && grep -qF -- 'pip install --quiet --no-deps "$1"' "$_K/docker.log"; then
  pass "TENSORFOLD_PIP_LOCK: hash-locked deps (--require-hashes --no-deps), then TensorFold --no-deps"
else
  fail "pip lock run: $(cat "$_K/docker.log")"
fi
: > "$_K/docker.log"
_sp "$_TN" TENSORFOLD_IMAGE_DIGEST="$_DIGEST" TENSORFOLD_PIP_LOCK=" " -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark.env"
[[ $SPRC -eq 1 ]] && _has "$_O" "is not a file" && ! grep -q "^ARGV run" "$_K/docker.log" \
  && pass "a TENSORFOLD_PIP_LOCK that is not a file is refused" || fail "bad lock (rc=$SPRC): $_O"
printf 'safetensors==0.4.5\n' > "$_K/tf-nohash.txt"
_sp "$_TN" TENSORFOLD_IMAGE_DIGEST="$_DIGEST" TENSORFOLD_PIP_LOCK="$_K/tf-nohash.txt" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark.env"
[[ $SPRC -eq 1 ]] && _has "$_O" "has no --hash=sha256: pins" && pass "…and so is one without hashes" || fail "lock without hashes (rc=$SPRC): $_O"
grep -v '^TENSORFOLD_PIP_LOCK=' "$_K/spark.env" > "$_K/spark-nolock.env"
: > "$_K/docker.log"
_sp "$_TN" TENSORFOLD_IMAGE_DIGEST="$_DIGEST" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark-nolock.env"
[[ $SPRC -eq 1 ]] && _has "$_O" "only TensorFold itself is pinned" && ! grep -q "^ARGV run" "$_K/docker.log" \
  && pass "no dependency pin at all: a real container run is refused (docker not called)" || fail "unpinned deps ran (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark-nolock.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "dependencies are not pinned" && pass "…--print shows it with a warning" || fail "unpinned print (rc=$SPRC): $_O"
: > "$_K/docker.log"
_sp "$_TN" TENSORFOLD_IMAGE_DIGEST="$_DIGEST" TENSORFOLD_ALLOW_UNPINNED_DEPS=true -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark-nolock.env"
[[ $SPRC -eq 0 ]] && _has "$_O" "unpinned, at every start" && grep -qF 'pip install --quiet "$1"' "$_K/docker.log" \
  && pass "TENSORFOLD_ALLOW_UNPINNED_DEPS=true acknowledges the old behaviour, loudly" || fail "unpinned ack (rc=$SPRC): $_O"
: > "$_K/docker.log"
_sp "$_TN" TENSORFOLD_IMAGE_ID="$_IMGID" TENSORFOLD_IMAGE_PREBUILT=true -- --profile "$_P/tftest.env" --rank 1 --env "$_K/spark-nolock.env"
[[ $SPRC -eq 0 ]] && grep -qF -- "--entrypoint bash $_IMGID -c" "$_K/docker.log" && ! grep -q "pip install" "$_K/docker.log" \
  && pass "TENSORFOLD_IMAGE_PREBUILT=true: the ID-pinned image runs TensorFold, nothing installed at start (offline)" \
  || fail "prebuilt (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
# Native engine (TensorFold >= 1.0 on the host, systemd --user, keyed).
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 0 --master 192.168.100.10 --env "$_K/spark-native.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "systemd-run --user --unit openbeast-tensorfold-rank0" \
   && _has "$_O" "$_K/bin/tensorfold serve $_K/models/tftest --no-update-check --parallel auto" \
   && _has "$_O" "--tp 2 --rank 0 --master 192.168.100.10 --master-port 29583" \
   && _has "$_O" "--api-key-file $_K/key" && _has "$_O" "--host 100.64.1.2 --port 8000" \
   && _has "$_O" "--setenv=HF_HUB_OFFLINE=1" && _has "$_O" "--setenv=NCCL_IB_HCA=rocep1s0f1" \
   && ! _has "$_O" "docker"; then
  pass "native rank 0 --print: host binary under systemd, keyed, --tp flags, offline hub"
else
  fail "native rank 0 --print (rc=$SPRC): $_O"
fi
_model_type "$_P/tftest.env" "$_K/models/tftest" glm5_next
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--setenv=TF_GLM_RANK=1" && _has "$_O" "--setenv=TF_GLM_WORLD=2" \
   && _has "$_O" "--setenv=NCCL_COMM_ID=192.168.100.10:29583" && ! _has "$_O" "--tp 2" \
   && ! _has "$_O" "--api-key-file" && ! _has "$_O" "--host "; then
  pass "native GLM rank 1: placed by TF_GLM_RANK/WORLD + NCCL_COMM_ID, no HTTP, no key"
else
  fail "native GLM rank 1 (rc=$SPRC): $_O"
fi
printf '#!/bin/sh\nexit 3\n' > "$_K/bin/tensorfold-broken"; chmod +x "$_K/bin/tensorfold-broken"
_sp "$_TN" TENSORFOLD_BIN="$_K/bin/tensorfold-broken" -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "is TensorFold '?', spark.env pins 1.2.7" && _has "$_O" "Refusing to start" \
  && pass "native: a binary whose --version fails is refused with a reason (not a silent exit)" || fail "native broken binary (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "systemd-run --user --unit openbeast-tensorfold-rank1 --collect --property=Restart=no --expand-environment=no" \
  && pass "native: systemd-run --expand-environment=no, so the unit runs the argv --print shows (no \${VAR} rewriting)" \
  || fail "native expand-environment (rc=$SPRC): $_O"
# Native without a profile drafter: no --drafter flag at all (see the header:
# tensorfold-native 1.2.7 rejects `--drafter none` itself, for every family).
! _has "$_O" "--drafter" && pass "native: a profile without a drafter passes no --drafter" || fail "native drafter flag: $_O"
_sp "$_TN" TF_STUB_VERSION=1.2.6 -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "spark.env pins 1.2.7" && pass "native refuses a binary that is not the pinned release" \
  || fail "native version pin (rc=$SPRC): $_O"
# Native-only profile keys (beast-recipe renders them): --kv-cache, the reserve on
# every rank, and the release the profile was planned for.
{ cat "$_P/tftest.env"; echo "TENSORFOLD_KV_CACHE=fp8"; echo "TENSORFOLD_MEMORY_RESERVE_GIB=17.5"; echo "TENSORFOLD_REQUIRES=1.2.7"; } > "$_P/tfnat.env"
_mkfetched "$_P/tfnat.env" "model:tfnat:acme/Brand-New-Model-MLX-4bit:$_REV"
_sp "$_TN" -- --profile "$_P/tfnat.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "--kv-cache fp8" && _has "$_O" "--setenv=TENSORFOLD_MEMORY_RESERVE_GIB=17.5" && ! _has "$_O" "--kv-dtype" \
  && pass "native: TENSORFOLD_KV_CACHE is --kv-cache, TENSORFOLD_MEMORY_RESERVE_GIB is set on the rank" || fail "native kv-cache/reserve (rc=$SPRC): $_O"
# TENSORFOLD_RANK_ENV (beast-recipe's DENSE_BITS): set on every rank, for its own family only.
{ cat "$_P/tfnat.env"; echo 'TENSORFOLD_RANK_ENV={"TF_GLM_DENSE_BITS":"4"}'; } > "$_P/tfdense.env"
MKF_MODEL_TYPE=glm5_next _mkfetched "$_P/tfdense.env" "model:tfdense:acme/Brand-New-Model-MLX-4bit:$_REV"
_sp "$_TN" -- --profile "$_P/tfdense.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "--setenv=TF_GLM_DENSE_BITS=4" && _has "$_O" "--setenv=TF_GLM_RANK=1" \
  && _has "$_O" "--setenv=TENSORFOLD_MEMORY_RESERVE_GIB=17.5" \
  && pass "native GLM: TENSORFOLD_RANK_ENV TF_GLM_DENSE_BITS=4 is set on the rank" || fail "native rank env (rc=$SPRC): $_O"
cp "$_P/tfdense.env" "$_P/tfdense2.env"; _mkfetched "$_P/tfdense2.env" "model:tfdense2:acme/Brand-New-Model-MLX-4bit:$_REV"
_sp "$_TN" -- --profile "$_P/tfdense2.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "only native TensorFold's glm5_next family reads" && _has "$_O" "model_type brand_new" \
  && ! _has "$_O" "--setenv=TF_GLM_DENSE_BITS" \
  && pass "native refuses a GLM rank variable for another family's checkpoint" || fail "native rank env family (rc=$SPRC): $_O"
{ cat "$_P/tftest.env"; echo 'TENSORFOLD_RANK_ENV={"TF_GLM_DENSE_BITS":"4"}'; } > "$_P/tfdensec.env"
_mkfetched "$_P/tfdensec.env" "model:tfdensec:acme/Brand-New-Model-MLX-4bit:$_REV"
sed -e 's/^TENSORFOLD_REQUIRES=.*/TENSORFOLD_REQUIRES=1.3.3/' "$_P/tfnat.env" > "$_P/tfnat133.env"; _mkfetched "$_P/tfnat133.env" "model:tfnat133:acme/Brand-New-Model-MLX-4bit:$_REV"
_sp "$_TN" -- --profile "$_P/tfnat133.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "needs native TensorFold 1.3.3" && _has "$_O" "engine.sh install tensorfold --version 1.3.3" \
  && pass "native refuses a profile planned for another release (TENSORFOLD_REQUIRES)" || fail "native TENSORFOLD_REQUIRES (rc=$SPRC): $_O"
{ cat "$_P/tftest.env"; echo 'EXTRA_ARGS=["--kv-dtype","fp8"]'; } > "$_P/tfkvd.env"; _mkfetched "$_P/tfkvd.env" "model:tfkvd:acme/Brand-New-Model-MLX-4bit:$_REV"
_sp "$_TN" -- --profile "$_P/tfkvd.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "native TensorFold refuses" && _has "$_O" "TENSORFOLD_KV_CACHE" \
  && pass "native refuses --kv-dtype in EXTRA_ARGS (the 0.x flag), pointing at TENSORFOLD_KV_CACHE" || fail "native kv-dtype (rc=$SPRC): $_O"
_sp "$_TN" TENSORFOLD_ENGINE=container TENSORFOLD_REF= -- --profile "$_P/tfnat.env" --rank 1 --master 1.2.3.4 --env "$_K/absent.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "sets TENSORFOLD_KV_CACHE, a native TensorFold setting" \
  && pass "the container engine refuses a profile with native-only keys" || fail "container native keys (rc=$SPRC): $_O"
_sp "$_TN" TENSORFOLD_ENGINE=container TENSORFOLD_REF= -- --profile "$_P/tfdensec.env" --rank 1 --master 1.2.3.4 --env "$_K/absent.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "sets TENSORFOLD_RANK_ENV, a native TensorFold setting" \
  && pass "the container engine refuses TENSORFOLD_RANK_ENV" || fail "container rank env (rc=$SPRC): $_O"
_sp "$_TN" TENSORFOLD_API_KEY_FILE="$_K/no-such-key" -- --profile "$_P/tftest.env" --rank 0 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "does not exist" && pass "native rank 0 refuses to serve without its key file" \
  || fail "native rank 0 keyless (rc=$SPRC): $_O"
# spark-guard reads master ports only from spark.env; a port moved through the
# environment must not slip past an installed guard (review 2026-11-16).
printf '#!/usr/sbin/nft -f\n# Generated by spark-guard.sh\n# Loaded by x\n# fabric: e0   fabric IPv4: 10.0.0.1   guarded TCP: 29501-29502 29551-29552 29583-29584\n' > "$_K/guard.nft"
_sp "$_TN" SPARK_GUARD_RULES="$_K/guard.nft" -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 0 ]] && pass "an installed guard that covers the master port (29583/+1) lets the rank start" \
  || fail "guarded port refused (rc=$SPRC): $_O"
_sp "$_TN" SPARK_GUARD_RULES="$_K/guard.nft" TENSORFOLD_MASTER_PORT=30010 -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "rendezvous port(s) 30010 30011 not guarded by spark-guard" && _has "$_O" "set the port there" \
  && pass "a master port moved through the environment, past the installed guard, is refused" \
  || fail "unguarded env master port (rc=$SPRC): $_O"
_sp "$_TN" SPARK_GUARD_RULES="$_K/guard.nft" TENSORFOLD_MASTER_PORT=29552 -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "rendezvous port(s) 29553 not guarded" \
  && pass "…including when only its +1 falls outside the guarded ranges" || fail "guard +1 (rc=$SPRC): $_O"
_sp "$_VN" SPARK_GUARD_RULES="$_K/guard.nft" VLLM_MASTER_PORT=30500 -- --profile "$_P/vtest.env" --rank 1 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "rendezvous port(s) 30500 30501 not guarded" \
  && pass "the vLLM launcher refuses an unguarded VLLM_MASTER_PORT the same way" || fail "vllm unguarded port (rc=$SPRC): $_O"
# A --peer install appends "LAN peers: ..." to the header: still parsed, and
# the peers never show up as guarded ports in the message.
printf '#!/usr/sbin/nft -f\n# Generated by spark-guard.sh\n# Loaded by x\n# fabric: e0   fabric IPv4: 10.0.0.1   guarded TCP: 29501-29502 29551-29552 29583-29584   LAN peers: 192.0.2.3 192.0.2.4\n' > "$_K/guard-peer.nft"
_sp "$_TN" SPARK_GUARD_RULES="$_K/guard-peer.nft" -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
_ok1=$SPRC
_sp "$_TN" SPARK_GUARD_RULES="$_K/guard-peer.nft" TENSORFOLD_MASTER_PORT=30010 -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $_ok1 -eq 0 && $SPRC -eq 1 ]] && _has "$_O" "guards: 29501-29502 29551-29552 29583-29584)" && ! _has "$_O" "LAN peers" \
  && pass "a guard installed with --peer is parsed the same (the LAN peers are not ports)" || fail "guard with peers (rc=$_ok1/$SPRC): $_O"
_model_type "$_P/tftest.env" "$_K/models/tftest" brand_new

# Clusters of 1..8 Sparks: TENSOR_PARALLEL_SIZE N = N ranks, 0..N-1.
sed -e 's/^TENSOR_PARALLEL_SIZE=2/TENSOR_PARALLEL_SIZE=4/' "$_P/tftest.env" > "$_P/tf4.env"
sed -e 's/^TENSOR_PARALLEL_SIZE=2/TENSOR_PARALLEL_SIZE=3/' "$_P/tftest.env" > "$_P/tf3.env"
sed -e 's/^TENSOR_PARALLEL_SIZE=2/TENSOR_PARALLEL_SIZE=8/' "$_P/vtest.env" > "$_P/vt8.env"
sed -e 's/^TENSOR_PARALLEL_SIZE=2/TENSOR_PARALLEL_SIZE=9/' "$_P/vtest.env" > "$_P/vt9.env"
_mkfetched "$_P/tf4.env" "model:tf4:acme/Brand-New-Model-MLX-4bit:$_REV"
_mkfetched "$_P/tf3.env" "model:tf3:acme/Brand-New-Model-MLX-4bit:$_REV"
_mkfetched "$_P/vt8.env" "model:vt8:acme/Brand-New-Model-FP8:$_REV"
_sp "$_TN" -- --profile "$_P/tf4.env" --rank 3 --master 192.168.100.10 --env "$_K/spark-native.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--tp 4 --rank 3 --master 192.168.100.10 --master-port 29583" \
   && _has "$_O" "--unit openbeast-tensorfold-rank3" && _has "$_O" "--setenv=NCCL_CROSS_NIC=1" \
   && ! _has "$_O" "--host " && ! _has "$_O" "--api-key-file"; then
  pass "native TP 4 rank 3 (brand_new): --tp 4 --rank 3, headless, no key, NCCL_CROSS_NIC=1"
else
  fail "native TP 4 rank 3 (rc=$SPRC): $_O"
fi
_model_type "$_P/tf4.env" "$_K/models/tf4" glm5_next
_sp "$_TN" -- --profile "$_P/tf4.env" --rank 3 --master 192.168.100.10 --env "$_K/spark-native.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--setenv=TF_GLM_RANK=3" && _has "$_O" "--setenv=TF_GLM_WORLD=4" \
   && _has "$_O" "--setenv=NCCL_COMM_ID=192.168.100.10:29583" && _has "$_O" "--setenv=NCCL_CROSS_NIC=1" \
   && ! _has "$_O" "--tp 4" && ! _has "$_O" "--host "; then
  pass "native GLM TP 4 rank 3: TF_GLM_RANK=3 TF_GLM_WORLD=4 + NCCL_COMM_ID, no HTTP"
else
  fail "native GLM TP 4 rank 3 (rc=$SPRC): $_O"
fi
_sp "$_TN" -- --profile "$_P/tf4.env" --rank 0 --master 192.168.100.10 --env "$_K/spark-native.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--setenv=TF_GLM_RANK=0" && _has "$_O" "--setenv=TF_GLM_WORLD=4" \
   && _has "$_O" "--host 100.64.1.2 --port 8000" && _has "$_O" "--api-key-file $_K/key"; then
  pass "…and its rank 0 alone serves HTTP, keyed"
else
  fail "native GLM TP 4 rank 0 (rc=$SPRC): $_O"
fi
_sp "$_TN" -- --profile "$_P/tf4.env" --rank 4 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "ranks are 0..3" && _has "$_O" "no --rank 4" \
  && pass "native refuses --rank 4 for a TP 4 profile (rank >= N)" || fail "rank >= N accepted (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/tf3.env" --rank 2 --master 192.168.100.10 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "serve /models/tf3 --tp 3 --rank 2 --no-update-check --drafter none --master 192.168.100.10 --master-port 29551" \
   && _has "$_O" "--name openbeast-tensorfold-rank2" && _has "$_O" "-e NCCL_CROSS_NIC=1" \
   && ! _has "$_O" "--host "; then
  pass "container TP 3 rank 2: --tp 3 --rank 2 --master, headless, NCCL_CROSS_NIC=1"
else
  fail "container TP 3 rank 2 (rc=$SPRC): $_O"
fi
_sp "$_TN" -- --profile "$_P/tf3.env" --rank 0 --master 192.168.100.10 --env "$_K/spark.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "start ranks 1..2 FIRST" && _has "$_O" "--host 100.64.1.2 --port 8000" \
  && pass "…its rank 0 serves HTTP and says to start ranks 1..2 FIRST" || fail "container TP 3 rank 0 (rc=$SPRC): $_O"
_sp "$_VN" -- --profile "$_P/vt8.env" --rank 7 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--tensor-parallel-size 8" \
   && _has "$_O" "--nnodes 8 --node-rank 7 --master-addr 192.168.100.10 --master-port 29501" \
   && _has "$_O" "--headless" && _has "$_O" "-e NCCL_CROSS_NIC=1" && _has "$_O" "--name openbeast-vllm-rank7" \
   && ! _has "$_O" "--host " && ! _has "$_O" "VLLM_API_KEY"; then
  pass "vllm TP 8 rank 7: --nnodes 8 --node-rank 7 --headless, no HTTP, no key, NCCL_CROSS_NIC=1"
else
  fail "vllm TP 8 rank 7 (rc=$SPRC): $_O"
fi
_sp "$_VN" -- --profile "$_P/vt8.env" --rank 0 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--nnodes 8 --node-rank 0" && ! _has "$_O" "--headless" \
   && _has "$_O" "--host 100.64.1.2 --port 8000" && _has "$_O" "-e VLLM_API_KEY "; then
  pass "vllm TP 8 rank 0: not headless, serves HTTP, keyed"
else
  fail "vllm TP 8 rank 0 (rc=$SPRC): $_O"
fi
_sp "$_VN" -- --profile "$_P/vt8.env" --rank 8 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "ranks are 0..7" && pass "vllm refuses --rank 8 for a TP 8 profile" \
  || fail "vllm rank 8 of 8 (rc=$SPRC): $_O"
_sp "$_VN" -- --profile "$_P/vt9.env" --rank 0 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "1..8 (one rank per Spark)" && pass "a TENSOR_PARALLEL_SIZE=9 profile is refused (1..8)" \
  || fail "TP 9 (rc=$SPRC): $_O"
for _r in -1 1.5 x 01 ""; do
  _sp "$_VN" -- --profile "$_P/vt8.env" --rank "$_r" --env "$_K/spark.env" --print
  [[ $SPRC -eq 2 ]] && _has "$_O" "--rank R is required" && pass "vllm refuses --rank '$_r' (not a rank number)" \
    || fail "vllm took --rank '$_r' (rc=$SPRC): $_O"
done
_sp "$_TN" -- --profile "$_P/tf3.env" --rank two --master 1.2.3.4 --env "$_K/spark.env" --print
[[ $SPRC -eq 2 ]] && _has "$_O" "start ranks 1..N-1 first" && pass "tensorfold refuses --rank two" \
  || fail "tensorfold took --rank two (rc=$SPRC): $_O"
# Rank sizes the ENGINE takes, by the checkpoint's model_type. Native 1.2.7:
# --tp is 1/2/4/8 (capabilities --json); GLM is placed by TF_GLM_* (up to 16),
# MiniMax by TF_MINIMAX_* at exactly 2, Nemotron by TF_NEMOTRON_* (not wired),
# Flash Next (qwen4_exp) at 1 or 2. Container: data/tensorfold.json's list.
_tfmk() { # _tfmk <name> <tp> <model_type> — a fetched tensorfold profile
  sed -e "s/^TENSOR_PARALLEL_SIZE=2/TENSOR_PARALLEL_SIZE=$2/" "$_P/tftest.env" > "$_P/$1.env"
  MKF_MODEL_TYPE="$3" _mkfetched "$_P/$1.env" "model:$1:acme/Brand-New-Model-MLX-4bit:$_REV"
}
_tfmk n3new 3 brand_new; _tfmk n3glm 3 glm5_next; _tfmk n4fn 4 qwen4_exp; _tfmk n2mm 2 minimax_m3_vl
_tfmk n2nem 2 nemotron_h; _tfmk c3q 3 qwen3_5; _tfmk c2moe 2 qwen3_5_moe
_sp "$_TN" -- --profile "$_P/n3new.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "native TensorFold's --tp takes 1, 2, 4 or 8" \
  && pass "native refuses --tp 3 for a family it places by flags (the binary takes 1/2/4/8)" || fail "native tp 3 flags (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/n3glm.env" --rank 2 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "--setenv=TF_GLM_WORLD=3" && pass "native GLM at TP 3 is placed by TF_GLM_* (up to 16 ranks)" || fail "native glm tp3 (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/n4fn.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "Flash Next" && _has "$_O" "1 or 2 ranks" && pass "native refuses Flash Next (qwen4_exp) at TP 4" || fail "native flash next tp4 (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/n2mm.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "--setenv=TF_MINIMAX_RANK=1" && _has "$_O" "--setenv=TF_MINIMAX_WORLD=2" \
   && _has "$_O" "--setenv=NCCL_COMM_ID=192.168.100.10:29583" && ! _has "$_O" "--tp 2"; then
  pass "native MiniMax at TP 2: placed by TF_MINIMAX_RANK/WORLD + NCCL_COMM_ID, not --tp"
else
  fail "native minimax (rc=$SPRC): $_O"
fi
_sp "$_TN" -- --profile "$_P/n2nem.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "TF_NEMOTRON_RANK" && pass "native refuses Nemotron at TP > 1 (its env placement is not wired)" || fail "native nemotron (rc=$SPRC): $_O"
# The native rules are data read from one release (spark-families.json launcher_rules.read_from, 1.2.7):
# on another release a size they reject only warns, as the container branch does; the unwired
# Nemotron placement is the launcher's own limit and refuses on every release.
_sp "$_TN" TENSORFOLD_VERSION=1.3.4 TF_STUB_VERSION=1.3.4 -- --profile "$_P/n3new.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "Warning: TENSORFOLD_VERSION is 1.3.4, not 1.2.7" && _has "$_O" "--tp 3" \
  && pass "native at another release (1.3.4): a size the 1.2.7 rules reject warns, and the command is printed" || fail "native 1.3.4 tp 3 (rc=$SPRC): $_O"
_sp "$_TN" TENSORFOLD_VERSION=1.3.4 TF_STUB_VERSION=1.3.4 -- --profile "$_P/n2nem.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "TF_NEMOTRON_RANK" && pass "native at 1.3.4 still refuses Nemotron at TP > 1 (not wired: a launcher fact)" || fail "native 1.3.4 nemotron (rc=$SPRC): $_O"
_sp "$_TN" -- --help
[[ $SPRC -eq 0 ]] && _has "$_O" "SECURITY. The CONTAINER engine has no API key" && _has "$_O" "29583 for native" \
  && _has "$_O" "phoning GitHub" && pass "tensorfold spark-node --help prints the whole header, SECURITY included" || fail "tf --help (rc=$SPRC): $_O"
# A value flag given last used to make `shift 2` fail under set -e: exit 1, no message.
for _flag in "$_VN --head-addr" "$_TN --master"; do
  _sp "${_flag% *}" -- --profile "$_P/vtest.env" --rank 0 "${_flag#* }"
  [[ $SPRC -eq 2 ]] && _has "$_O" "${_flag#* } needs a value" \
    && pass "$(basename "$(dirname "${_flag% *}")") spark-node: ${_flag#* } given last is a usage error with a message" \
    || fail "${_flag#* } last (rc=$SPRC): $_O"
done
_sp "$_VN" -- --rank
[[ $SPRC -eq 2 ]] && _has "$_O" "--rank needs a value" && pass "vllm spark-node: --rank alone says it needs a value" || fail "--rank alone (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/c3q.env" --rank 1 --master 192.168.100.10 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "runs family qwen3_5 on 1 or 2 rank(s)" \
  && pass "container refuses TP 3 for a family its pinned engine runs on 1 or 2 ranks" || fail "container qwen3_5 tp3 (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/c2moe.env" --rank 1 --master 192.168.100.10 --env "$_K/spark.env" --print
[[ $SPRC -eq 1 ]] && _has "$_O" "runs family qwen3_5_moe on 1 rank(s)" && pass "container refuses TP 2 for a one-GPU family" || fail "container moe tp2 (rc=$SPRC): $_O"
_sp "$_TN" TENSORFOLD_REF=0123456789abcdef0123456789abcdef01234567 -- --profile "$_P/c3q.env" --rank 1 --master 192.168.100.10 --env "$_K/spark.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "Warning: TENSORFOLD_REF is not 9cd52ab" \
  && pass "…another TENSORFOLD_REF only warns (the vendored list is for 9cd52ab)" || fail "container other ref (rc=$SPRC): $_O"

_IFL="enp1s0f0np0,enp1s0f1np1" _HCL="rocep1s0f0,roceP2p1s0f1"
# --print shell-quotes (printf %q), which escapes each comma.
_QIFL="${_IFL//,/\\,}" _QHCL="${_HCL//,/\\,}"
_sp "$_VN" SPARK_IFACE="$_IFL" SPARK_IB_HCA="$_HCL" -- --profile "$_P/vtest.env" --rank 1 --env "$_K/spark.env" --print
if [[ $SPRC -eq 0 ]] && _has "$_O" "-e NCCL_SOCKET_IFNAME=$_QIFL" && _has "$_O" "-e NCCL_IB_HCA=$_QHCL" \
   && ! _has "$_O" "NCCL_CROSS_NIC"; then
  pass "vllm TP 2: comma-separated SPARK_IFACE / SPARK_IB_HCA pass through unchanged; no NCCL_CROSS_NIC at N=2"
else
  fail "vllm iface list / N=2 cross-nic (rc=$SPRC): $_O"
fi
_sp "$_TN" SPARK_IFACE="$_IFL" SPARK_IB_HCA="$_HCL" -- --profile "$_P/tf4.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 0 ]] && _has "$_O" "--setenv=NCCL_SOCKET_IFNAME=$_QIFL" && _has "$_O" "--setenv=NCCL_IB_HCA=$_QHCL" \
  && pass "native: comma-separated iface/HCA lists pass through unchanged" || fail "native iface list (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark-native.env" --print
[[ $SPRC -eq 0 ]] && ! _has "$_O" "NCCL_CROSS_NIC" && pass "native TP 2: no NCCL_CROSS_NIC" || fail "native N=2 cross-nic (rc=$SPRC): $_O"
_sp "$_TN" -- --profile "$_P/tftest.env" --rank 1 --master 192.168.100.10 --env "$_K/spark.env" --print
[[ $SPRC -eq 0 ]] && ! _has "$_O" "NCCL_CROSS_NIC" && pass "container TP 2: no NCCL_CROSS_NIC" || fail "container N=2 cross-nic (rc=$SPRC): $_O"

# --stop is idempotent: a rank that is already gone (a --rm container that
# exited, a --collect unit) is "not running", exit 0 — so spark-cluster.sh stop
# can walk every rank. TensorFold's --stop covers both its engines.
: > "$_K/docker.log"
_sp "$_VN" -- --rank 3 --stop
[[ $SPRC -eq 0 ]] && _has "$_O" "openbeast-vllm-rank3 is not running" && ! grep -q "^ARGV stop" "$_K/docker.log" \
  && pass "vllm --stop of a rank that is already gone: 'not running', exit 0" || fail "vllm --stop absent (rc=$SPRC): $_O"
touch "$_K/running/openbeast-vllm-rank3"
_sp "$_VN" -- --rank 3 --stop
[[ $SPRC -eq 0 ]] && grep -q "^ARGV stop openbeast-vllm-rank3" "$_K/docker.log" \
  && pass "vllm --stop of a running rank: docker stop" || fail "vllm --stop running (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
rm -f "$_K/running/openbeast-vllm-rank3"; : > "$_K/docker.log"
_sp "$_TN" -- --rank 2 --stop --env "$_K/spark-native.env"
[[ $SPRC -eq 0 ]] && _has "$_O" "openbeast-tensorfold-rank2 is not running" && ! grep -qE "^(ARGV stop|SYSTEMCTL --user stop)" "$_K/docker.log" \
  && pass "tensorfold --stop of a rank that is already gone: 'not running', exit 0" || fail "tensorfold --stop absent (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
touch "$_K/units/openbeast-tensorfold-rank2" "$_K/running/openbeast-tensorfold-rank2"
_sp "$_TN" -- --rank 2 --stop --env "$_K/spark-native.env"
if [[ $SPRC -eq 0 ]] && grep -q "^SYSTEMCTL --user stop openbeast-tensorfold-rank2" "$_K/docker.log" \
   && grep -q "^ARGV stop openbeast-tensorfold-rank2" "$_K/docker.log"; then
  pass "tensorfold --stop stops the native unit AND a container of that rank, whatever TENSORFOLD_ENGINE says"
else
  fail "tensorfold --stop both (rc=$SPRC): $_O / $(cat "$_K/docker.log")"
fi
rm -f "$_K/running/openbeast-tensorfold-rank2" "$_K/units/openbeast-tensorfold-rank2"

# Injection: a profile value is data — it reaches argv as ONE element, never a shell.
cat > "$_P/vinject.env" <<EOF
BACKEND=vllm
SOURCE=acme/Brand-New-Model-FP8
REVISION=$_REV
SERVED_MODEL_NAME=\$(touch PWNED); \`touch PWNED2\`
TOOL_CALL_PARSER=hermes
EOF
cp "$_P/vtest.lock" "$_P/vinject.lock"
mkdir -p "$_K/models/vinject"; cp -r "$_K/models/vtest/." "$_K/models/vinject/"
# RELATIVE canaries, and run from $_K: a value is capped at 200 characters, so
# an absolute path under a long TMPDIR made the profile invalid instead.
cd "$_K"
_sp "$_VN" -- --profile "$_P/vinject.env" --rank 0 --env "$_K/spark.env" --print
cd "$REPO_DIR"
if [[ $SPRC -eq 0 ]] && [[ ! -e "$_K/PWNED" && ! -e "$_K/PWNED2" ]] && _has "$_O" "--served-model-name \\\$\\(touch"; then
  pass "shell syntax in a profile value is carried as data (one argv element), never executed"
else
  fail "profile value injection (rc=$SPRC, pwned=$(ls "$_K"/PWNED* 2>/dev/null)): $_O"
fi

echo ""
echo "=== $PASS passed, $FAIL failed ==="
[[ $FAIL -eq 0 ]]
