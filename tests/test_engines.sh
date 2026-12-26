#!/bin/bash
# Engine-plane tests (docs/ENGINES.md): scripts/engine.sh, scripts/lib/engine.sh,
# the adapters in scripts/engines/, scripts/engine-serve.sh and the hooks in
# start.sh / stop.sh / healthcheck.sh / conf.sh / backend.sh.
#
# Hermetic: no GPU, no network, no real docker. docker, curl's GitHub
# downloads, the llama.cpp build, nvidia-smi and pkill/pgrep are stubs; the
# GitHub API and every "engine" are throwaway HTTP stubs on 127.0.0.1 /
# a random 127.x address; llama.cpp "upstream" is a local git repo; the
# TensorFold releases are real signed archives made with a key generated
# for this run and checked by the REAL install-native.sh (its vendored key
# swapped for ours in a sandbox copy). Everything runs in a sandbox copy of
# the repo, so the real openbeast.conf and scripts/llama.cpp.ref are never
# touched. Runs on Linux and on macOS (bash 3.2, BSD sed/stat, no
# `timeout`): the few GNU-only tools get a shim or a portable form below.
# The TensorFold part needs OpenSSL >= 3 (ed25519) and is skipped without it.
#
# Usage: bash tests/test_engines.sh
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "$REPO_DIR/tests/lib/skip.sh"   # ob_skip / ob_skip_env / ob_skip_suite (CI=true, --strict)
PASS=0; FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
check() { if eval "$2"; then pass "$1"; else fail "$1${3:+ — $3}"; fi; }

# cd + pwd: macOS's TMPDIR ends in "/", and the doubled slash in $T never
# matched the paths the scripts print (they cd + pwd their own REPO_DIR).
T="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/obenginesXXXXXX")" && pwd)"
_PIDS=""
cleanup() {
  local p
  for p in $_PIDS; do kill "$p" 2>/dev/null || true; done
  # anything a docker-stub "container" left running
  for p in "$T"/dstate*/run-*.pid; do [[ -f "$p" ]] && kill "$(cat "$p")" 2>/dev/null || true; done
  rm -rf "$T"
}
trap cleanup EXIT
PY="$(command -v python3)"
_free_port() { "$PY" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
_LO="127.$((20 + RANDOM % 200)).$((RANDOM % 250)).$((2 + RANDOM % 250))"
# Linux answers on all of 127/8; macOS only on 127.0.0.1 unless aliased.
"$PY" -c 'import socket,sys; socket.socket().bind((sys.argv[1], 0))' "$_LO" 2>/dev/null || _LO=127.0.0.1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export GIT_CONFIG_NOSYSTEM=1

# ── HTTP stubs ─────────────────────────────────────────────────────────────
cat > "$T/httpstub.py" <<'PY'
import http.server, json, sys, threading, os
host, port, mode = sys.argv[1], int(sys.argv[2]), sys.argv[3]
REL = {"/repos/vllm-project/vllm/releases/latest": {"name": "v0.33.0", "tag_name": "v0.33.0rc3"},
       "/repos/ashhart/TensorFold/releases/latest": {"name": "TensorFold 1.2.9", "tag_name": "v1.2.9"}}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        code, body = 404, ""
        if mode == "github" and self.path in REL: code, body = 200, json.dumps(REL[self.path])
        elif mode == "vllm" and self.path == "/health": code, body = 200, ""
        elif mode == "tf" and self.path == "/health": code, body = 200, json.dumps({"ok": True})
        elif self.path == "/v1/models": code, body = 200, json.dumps({"data": [{"id": "rig-model"}]})
        self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body.encode())
# A leak guard only: cleanup() kills every stub. It must outlive the whole
# suite — the GitHub stub starts first and `update tensorfold` asks it
# minutes later on a slow runner (90 s here failed with curl: (7)).
threading.Timer(1800, lambda: os._exit(0)).start()
http.server.ThreadingHTTPServer((host, port), H).serve_forever()
PY
GH_PORT="$(_free_port)"
"$PY" "$T/httpstub.py" 127.0.0.1 "$GH_PORT" github & _PIDS="$_PIDS $!"
for _ in $(seq 1 50); do (exec 3<>"/dev/tcp/127.0.0.1/$GH_PORT") 2>/dev/null && break; sleep 0.1; done

# ── portability (macOS has BSD sed/stat and no timeout) ────────────────────
# sedi <sed args> <file>: in-place edit; `-i.bak` is the one spelling GNU
# and BSD sed both take.
sedi() { local f="${*: -1}"; sed -i.bak "$@" && rm -f "$f.bak"; }
_mode() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }

# ── stubs on PATH ──────────────────────────────────────────────────────────
mkdir -p "$T/bin" "$T/home"
# BASE_ENV's PATH is $T/bin:/usr/bin:/bin, so tools that live elsewhere on
# macOS (sha256sum in /sbin, or only shasum) and `timeout` (GNU coreutils)
# are shimmed here when this box lacks them.
if [[ ! -x /usr/bin/sha256sum && ! -x /bin/sha256sum ]]; then
  if [[ -x /sbin/sha256sum ]]; then ln -s /sbin/sha256sum "$T/bin/sha256sum"
  else printf '#!/bin/bash\nexec shasum -a 256 "$@"\n' > "$T/bin/sha256sum"; chmod +x "$T/bin/sha256sum"; fi
fi
if ! command -v timeout >/dev/null 2>&1; then
  cat > "$T/bin/timeout" <<'PL'
#!/usr/bin/perl
# timeout SECS CMD... — the part of GNU timeout this suite uses.
my $t = shift; $t =~ s/s$//;
my $pid = fork(); die "fork: $!" unless defined $pid;
if ($pid == 0) { exec { $ARGV[0] } @ARGV; exit 127; }
$SIG{ALRM} = sub { kill 'TERM', $pid; sleep 2; kill 'KILL', $pid; exit 124; };
alarm $t; waitpid($pid, 0);
exit($? & 127 ? 128 + ($? & 127) : $? >> 8);
PL
  chmod +x "$T/bin/timeout"
fi
for c in nvidia-smi pkill pgrep killall systemctl systemd-run sudo tailscale; do
  printf '#!/bin/bash\necho "%s $*" >> "%s/calls.log"\nexit 1\n' "$c" "$T" > "$T/bin/$c"; chmod +x "$T/bin/$c"
done
: > "$T/calls.log"
# docker: images are lines "repo tag digest id" in $DOCKER_STUB_STATE/images;
# `run` serves an engine stub on --host/--port in the foreground.
cat > "$T/bin/docker" <<EOF
#!/bin/bash
S="\${DOCKER_STUB_STATE:?}"; mkdir -p "\$S"; touch "\$S/images"
echo "docker \$*" >> "\$S/calls.log"
H="$T/httpstub.py"; PY="$PY"
EOF
cat >> "$T/bin/docker" <<'EOF'
_h() { printf '%s' "$1" | sha256sum | cut -c1-64; }
lookup() { # lookup <ref> → "repo tag digest id" (last match)
  local r="$1"
  awk -v r="$r" '{ if (r == $1":"$2 || r == $1"@"$3 || r == $4) line = $0 } END { if (line != "") print line; else exit 1 }' "$S/images"
}
cmd="$1"; shift
case "$cmd" in
  pull)
    [[ -n "${DOCKER_STUB_FAIL_PULL:-}" ]] && { echo "pull refused" >&2; exit 1; }
    ref="$1"
    # the "registry" serves sha256(repo:tag) digests; anything else is unknown
    if [[ "$ref" == *@sha256:0000* ]]; then echo "manifest unknown" >&2; exit 1; fi
    if [[ "$ref" == *@* ]]; then repo="${ref%@*}"; tag="-"; dig="${ref#*@}"
    else repo="${ref%:*}"; tag="${ref##*:}"; dig="sha256:$(_h "$ref")"; fi
    echo "$repo $tag $dig sha256:$(_h "id-$dig")" >> "$S/images" ;;
  tag)
    l="$(lookup "$1")" || exit 1; read -r _ _ dig id <<< "$l"
    echo "${2%:*} ${2##*:} $dig $id" >> "$S/images" ;;
  image)
    [[ "$1" == inspect ]] || exit 1; shift; fmt=""
    [[ "${1:-}" == --format ]] && { fmt="$2"; shift 2; }
    l="$(lookup "$1")" || exit 1; read -r repo tag dig id <<< "$l"
    case "$fmt" in
      *RepoDigests*) [[ "$dig" != - ]] && echo "$repo@$dig" ;;
      *.Id*) echo "$id" ;;
      *) echo '[{}]' ;;
    esac ;;
  save)
    [[ "$1" == -o ]] || exit 1; out="$2"; l="$(lookup "$3")" || exit 1; echo "IMAGE $l" > "$out" ;;
  load)
    [[ "$1" == -i ]] || exit 1; read -r _ repo tag dig id < "$2"
    [[ -n "${DOCKER_STUB_LOAD_DROP_DIGEST:-}" ]] && dig=-
    echo "$repo $tag $dig $id" >> "$S/images"; echo "Loaded image: $repo:$tag" ;;
  run)
    name="" host=127.0.0.1 port=""
    while [[ $# -gt 0 ]]; do
      case "$1" in --name) name="$2"; shift ;; --host) host="$2"; shift ;; --port) port="$2"; shift ;; esac; shift
    done
    "$PY" "$H" "$host" "$port" vllm & c=$!
    echo "$c" > "$S/run-$name.pid"
    trap 'kill $c 2>/dev/null; rm -f "$S/run-$name.pid"; exit 143' TERM INT
    wait "$c"; rm -f "$S/run-$name.pid" ;;
  inspect)
    if [[ "$1" == -f ]]; then n="$3"; else n="$1"; fi
    [[ -f "$S/run-$n.pid" ]] && kill -0 "$(cat "$S/run-$n.pid")" 2>/dev/null || exit 1
    [[ "$1" == -f ]] && echo true; exit 0 ;;
  stop|rm)
    while [[ "${1:-}" == -* ]]; do [[ "$1" == -t ]] && shift; shift; done
    n="$1"; [[ -f "$S/run-$n.pid" ]] || { [[ "$cmd" == rm ]] && exit 0; exit 1; }
    kill "$(cat "$S/run-$n.pid")" 2>/dev/null; rm -f "$S/run-$n.pid"; echo "$n" ;;
  *) exit 1 ;;
esac
EOF
chmod +x "$T/bin/docker"
# curl: TensorFold release downloads come from a local folder; the rest is real curl.
REAL_CURL="$(command -v curl)"
cat > "$T/bin/curl" <<EOF
#!/bin/bash
for a in "\$@"; do
  case "\$a" in
    https://github.com/ashhart/TensorFold/releases/download/*)
      echo "curl-github \$a" >> "$T/calls.log"
      f="\${a#https://github.com/ashhart/TensorFold/releases/download/}"
      out=""; prev=""; for b in "\$@"; do [[ "\$prev" == -o ]] && out="\$b"; prev="\$b"; done
      [[ -f "$T/tfrel/\$f" ]] || exit 22
      cp "$T/tfrel/\$f" "\$out"; exit 0 ;;
  esac
done
exec "$REAL_CURL" "\$@"
EOF
chmod +x "$T/bin/curl"

# ── the sandbox repo ───────────────────────────────────────────────────────
mksandbox() { # mksandbox <dir>
  local d="$1"
  mkdir -p "$d/.run" "$d/extensions"
  cp -R "$REPO_DIR/scripts" "$d/scripts"
  rm -f "$d/scripts/backends/spark.env"
  cp "$REPO_DIR/start.sh" "$REPO_DIR/stop.sh" "$REPO_DIR/openbeast.conf.example" "$d/"
  : > "$d/openbeast.conf"; chmod 600 "$d/openbeast.conf"
  printf '#!/bin/bash\necho "serve-marker $0" >> "%s/calls.log"\nexit 7\n' "$T" > "$d/scripts/serve-marker.sh"
  chmod +x "$d/scripts/serve-marker.sh"
}
SB="$T/repo"; mksandbox "$SB"
DST="$T/dstate"
BASE_ENV=(HOME="$T/home" PATH="$T/bin:$(dirname "$PY"):/usr/bin:/bin" OPENBEAST_SEARXNG_SECRET=x
  OPENBEAST_BIND="$_LO" OPENBEAST_GPU_BACKEND=cpu OPENBEAST_LOGROTATE_AUTOINSTALL=false
  OB_ENGINE_HOST_CLASS=rig OB_ENGINE_UNAME=Linux OB_ENGINE_ARCH=x86_64 OB_ENGINE_TF_PLATFORM=linux-x86_64
  OB_ENGINE_GITHUB_API="http://127.0.0.1:$GH_PORT" OB_ENGINE_LLAMA_URL="file://$T/up"
  OB_ENGINE_LLAMA_BUILD="$T/bin/fake-build" OB_ENGINE_TF_INSTALLER="$T/tfinst/install-native.sh"
  GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t)
eng() { # eng [VAR=val ...] -- args   (runs the sandbox's engine.sh)
  local extra=()
  while [[ $# -gt 0 && "$1" != -- ]]; do extra+=("$1"); shift; done
  [[ "${1:-}" == -- ]] && shift
  env -i "${BASE_ENV[@]}" DOCKER_STUB_STATE="$DST" ${extra[@]+"${extra[@]}"} timeout 60 bash "$SB/scripts/engine.sh" "$@" 2>&1 || true
}
confv() { grep -E "^$1=" "$SB/openbeast.conf" | tail -n1 | cut -d= -f2-; }

# ── fixtures: checkpoints + profiles ───────────────────────────────────────
mkdir -p "$T/ckpt" "$T/ckpt-tf" "$T/prof"
echo '{"model_type": "qwen3"}' > "$T/ckpt/config.json"
echo '{"model_type": "qwen3"}' > "$T/ckpt-tf/config.json"
printf 'BACKEND=vllm\nSOURCE=%s\nSERVED_MODEL_NAME=rig-model\nTENSOR_PARALLEL_SIZE=1\nMAX_NUM_SEQS=4\nGPU_MEMORY_UTILIZATION=0.90\nREASONING_PARSER=qwen3\nTOOL_CALL_PARSER=qwen3_xml\n' "$T/ckpt" > "$T/prof/rigvllm.env"
printf 'BACKEND=vllm\nSOURCE=%s\nSERVED_MODEL_NAME=two\nTENSOR_PARALLEL_SIZE=2\n' "$T/ckpt" > "$T/prof/tp2.env"
printf 'BACKEND=tensorfold\nSOURCE=%s\nSERVED_MODEL_NAME=rig-model\nTENSOR_PARALLEL_SIZE=1\nTENSORFOLD_PARALLEL=2\n' "$T/ckpt-tf" > "$T/prof/rigtf.env"
printf 'BACKEND=tensorfold\nSOURCE=%s\nSERVED_MODEL_NAME=pair-model\nTENSOR_PARALLEL_SIZE=2\nTENSORFOLD_PARALLEL=4\n' "$T/ckpt-tf" > "$T/prof/tftp2.env"
# A local SOURCE is only "fetched + verified" once it has a lock (model-fetch
# refuses an unlocked local copy since the supply-chain review): record each
# one the way an operator would, with a plain fetch of the profile.
for _p in rigvllm tp2 rigtf; do
  python3 "$REPO_DIR/scripts/backends/pylib/model_fetch.py" --profile "$T/prof/$_p.env" >/dev/null 2>&1 \
    || { echo "fixture: could not lock $_p"; exit 1; }
done

# ════════════════════════════════════════════════════════════════════════════
echo "Library: engines, host class, defaults, conf writes"
_lib() { env -i "${BASE_ENV[@]}" REPO_DIR="$SB" "$@"; }
_o="$(_lib bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; ob_engines')"
check "the five shipped adapters are discovered, in order (maya: opt-in, gated; basalt: the RTX 5090 rollback and speed profile)" '[[ "$_o" == "llama vllm tensorfold maya basalt" ]]' "$_o"
_o="$(_lib bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; [[ -f "$OB_ENGINE_ADAPTER_DIR/basalt-apply-pr632.sh" ]] && echo present; ob_engine_valid basalt-apply-pr632 && echo valid; ob_engine_valid basalt && echo basalt-ok')"
check "a helper script beside the adapters (basalt-apply-pr632.sh, no eng_* functions) is not an engine" '[[ "$_o" == $'"'"'present\nbasalt-ok'"'"' ]]' "$_o"
cp "$SB/scripts/engines/vllm.sh" "$T/sglang.sh"; sedi 's/eng_vllm_/eng_sglang_/g' "$T/sglang.sh"
cp "$T/sglang.sh" "$SB/scripts/engines/sglang.sh"
_o="$(_lib bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; ob_engines; source "$REPO_DIR/scripts/lib/backend.sh"; ob_backend_normalize sglang; ob_backend_normalize nonsense 2>&1')"
check "another engine is one new adapter file: listed, and a valid INFERENCE_BACKEND" \
  '[[ "$_o" == *"llama vllm tensorfold maya basalt sglang"* && "$_o" == *$'"'"'\nsglang\n'"'"'* && "$_o" == *"not one of"*llama ]]' "$_o"
rm -f "$SB/scripts/engines/sglang.sh"
_o="$(_lib bash -c 'source "$REPO_DIR/scripts/lib/backend.sh"; ob_backend_normalize basalt-apply-pr632 2>&1; ob_backend_normalize basalt')"
check "…and not a backend either: INFERENCE_BACKEND=basalt-apply-pr632 warns and falls back to llama, basalt stays a backend" \
  '[[ "$_o" == *"not one of"* && "$_o" == *$'"'"'\nllama\n'"'"'* && "$_o" == *$'"'"'\nbasalt'"'"' ]]' "$_o"
_o="$(_lib OB_ENGINE_HOST_CLASS= bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; ob_engine_host_class')"
check "no GPU (nvidia-smi fails) → host class rig" '[[ "$_o" == rig ]]' "$_o"
mkdir -p "$T/gb10bin"; printf '#!/bin/bash\ncase "$*" in *name*) echo "NVIDIA GB10";; *memory.total*) echo "[N/A]";; esac\nexit 0\n' > "$T/gb10bin/nvidia-smi"; chmod +x "$T/gb10bin/nvidia-smi"
printf 'MemTotal:       127598416 kB\n' > "$T/meminfo"
_o="$(env -i "${BASE_ENV[@]}" PATH="$T/gb10bin:$T/bin:/usr/bin:/bin" OB_MEMINFO="$T/meminfo" OB_ENGINE_HOST_CLASS= REPO_DIR="$SB" bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; c=$(ob_engine_host_class); echo "$c $(ob_engine_default "$c")"')"
check "GB10 (memory.total [N/A], OB_GPU_UNIFIED) → host class spark, default tensorfold" '[[ "$_o" == "spark tensorfold" ]]' "$_o"
# GPU detection (three nvidia-smi runs on a GB10) once per command, however
# many times the command asks for the host class (status asks twice).
: > "$T/calls.log"
_o="$(eng OB_ENGINE_HOST_CLASS= -- status)"
check "engine.sh status detects the host class once (OB_ENGINE_HOST_CLASS pinned for the command)" \
  '[[ "$(grep -c "^nvidia-smi" "$T/calls.log")" == 1 && "$_o" == *"host:      rig"* ]]' "$(grep -c "^nvidia-smi" "$T/calls.log") detections: $_o"
_o="$(_lib OPENBEAST_ENGINE_DEFAULT=vllm bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; ob_engine_default rig')"
check "ENGINE_DEFAULT overrides the host-class default" '[[ "$_o" == vllm ]]' "$_o"
# The RTX 5090 default since 2026-12-14: llama.cpp with one shipped serve script (Qwen4 Mix-33G).
_o="$(_lib OB_ENGINE_GPU_NAME="NVIDIA GeForce RTX 5090" bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; echo "$(ob_engine_default rig)|$(ob_engine_default_serve_script rig)|$(ob_engine_default_serve_script spark)|$(ob_engine_default_serve_script mac)"')"
check "an RTX 5090 rig defaults to llama with the Qwen4 Mix-33G serve script; no script for a spark or a mac" \
  '[[ "$_o" == "llama|serve-qwen4-35b-a3b-abl-mix33g.sh||" ]]' "$_o"
_o="$(_lib OB_ENGINE_GPU_NAME="NVIDIA GeForce RTX 4090" bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; echo "$(ob_engine_default rig)|$(ob_engine_default_serve_script rig)"; ob_engine_default_serve_script rig >/dev/null || echo rc1')"
check "any other rig GPU defaults to llama and names no serve script (exit 1)" '[[ "$_o" == $'"'"'llama|\nrc1'"'"' ]]' "$_o"
check "the 5090 default serve script ships, executable" '[[ -x "$REPO_DIR/scripts/serve-qwen4-35b-a3b-abl-mix33g.sh" ]]'
_o="$(_lib OPENBEAST_ENGINE_DEFAULT=nope bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; ob_engine_default spark' 2>&1)"
check "…and a bogus one warns and keeps the host-class default" '[[ "$_o" == *"names no engine adapter"*tensorfold ]]' "$_o"
printf '# keep me\nFOO=1\nINFERENCE_BACKEND=llama\nINFERENCE_BACKEND=vllm  # dup\nBAR=2\n' > "$T/c.conf"; chmod 600 "$T/c.conf"
_lib OB_ENGINE_CONF="$T/c.conf" OPENBEAST_ENGINE_STATE_DIR="$T/st0" bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; ob_engine_conf_set INFERENCE_BACKEND tensorfold; ob_engine_conf_unset BAR; ob_engine_conf_set NEW "x y"'
check "conf_set replaces every assignment once, in place; unset drops; comments stay" \
  '[[ "$(cat "$T/c.conf")" == $'"'"'# keep me\nFOO=1\nINFERENCE_BACKEND=tensorfold\nNEW=x y'"'"' ]]' "$(cat "$T/c.conf")"
check "…the conf keeps mode 600, and one backup was taken first" \
  '[[ "$(_mode "$T/c.conf")" == 600 && $(( $(ls "$T/st0/conf-backups" | wc -l) )) == 1 ]]'
# A value is one line: a literal backslash-n stays literal (awk -v used to
# expand it into a real newline), a real line break is refused, and so is a
# key that is not a name. Nothing else gets written either way.
printf 'BIND_HOST=127.0.0.1\n' > "$T/inj.conf"; chmod 600 "$T/inj.conf"
_o="$(_lib OB_ENGINE_CONF="$T/inj.conf" OPENBEAST_ENGINE_STATE_DIR="$T/st0" bash -c '
  source "$REPO_DIR/scripts/lib/engine.sh"
  ob_engine_conf_set ENGINE_PIN_MAYA "v9\nBIND_HOST=0.0.0.0@x"; echo "rc1=$?"
  ob_engine_conf_set ENGINE_PIN_MAYA "$(printf "v9\nBIND_HOST=0.0.0.0")"; echo "rc2=$?"
  ob_engine_conf_set "BAD KEY" x; echo "rc3=$?"' 2>&1)"
check "file_set: a literal \\n stays one line, a real line break or a bad key is refused" \
  '[[ "$_o" == *rc1=0*rc2=2*rc3=2* && "$(grep -c . "$T/inj.conf")" == 2 && "$(grep ^BIND_HOST= "$T/inj.conf")" == BIND_HOST=127.0.0.1 ]] && grep -qxF "ENGINE_PIN_MAYA=v9\nBIND_HOST=0.0.0.0@x" "$T/inj.conf"' "$_o / $(cat "$T/inj.conf")"
# Review U072-3: an awk that fails partway (disk full) left a truncated file
# that mv put in place of the conf. A stub awk writes half a line and fails:
# set and unset both return 2, the conf is byte-identical, no temp file stays.
# And unset refuses a key that is not a name (it went into grep -E / awk).
mkdir -p "$T/badawk"; printf '#!/bin/sh\nprintf "FOO"\nexit 1\n' > "$T/badawk/awk"; chmod +x "$T/badawk/awk"
printf '# keep\nFOO=1\nLLAMA_API_KEY=k\n' > "$T/trunc.conf"; chmod 600 "$T/trunc.conf"; cp "$T/trunc.conf" "$T/trunc.orig"
_o="$(_lib OB_ENGINE_CONF="$T/trunc.conf" OPENBEAST_ENGINE_STATE_DIR="$T/st1" bash -c '
  source "$REPO_DIR/scripts/lib/engine.sh"; PATH="$1:$PATH"
  ob_engine_conf_set FOO 2; echo "rc1=$?"
  ob_engine_conf_unset FOO; echo "rc2=$?"
  PATH="${PATH#*:}"; ob_engine_conf_unset "FOO|.*"; echo "rc3=$?"' _ "$T/badawk" 2>&1)"
check "file_set / conf_unset: a failed awk leaves the conf as it was (rc 2), a bad unset key is refused" \
  '[[ "$_o" == *rc1=2*rc2=2*rc3=2* ]] && cmp -s "$T/trunc.conf" "$T/trunc.orig" && ! ls "$T"/trunc.conf.eng* >/dev/null 2>&1' "$_o / $(cat "$T/trunc.conf")"
# ...while unsetting the ONLY line of a conf (an empty result) still works.
printf 'ONLY=1\n' > "$T/only.conf"; chmod 600 "$T/only.conf"
_lib OB_ENGINE_CONF="$T/only.conf" OPENBEAST_ENGINE_STATE_DIR="$T/st1" bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; ob_engine_conf_unset ONLY'
check "conf_unset of a conf's only line leaves an empty conf" '[[ -f "$T/only.conf" && ! -s "$T/only.conf" ]]'
_o="$(_lib OB_ENGINE_CONF="$T/inj.conf" OPENBEAST_ENGINE_STATE_DIR="$T/st0" bash -c '
  source "$REPO_DIR/scripts/lib/engine.sh"
  ob_engine_pin_set vllm "v1/../x" sha256:0000000000000000000000000000000000000000000000000000000000000000 install; echo "rc1=$?"
  ob_engine_pin_set vllm v0.33.0 "sha256:00 BIND_HOST" install; echo "rc2=$?"
  ob_engine_pin_set vllm v0.33.0 sha256:0000000000000000000000000000000000000000000000000000000000000000 install; echo "rc3=$?"' 2>&1)"
check "pin_set refuses a version or ref that is not a pin's shape, and records a good one" \
  '[[ "$_o" == *rc1=2*rc2=2*rc3=0* && "$(grep -c ^ENGINE_PIN_VLLM= "$T/inj.conf")" == 1 ]]' "$_o"

# ════════════════════════════════════════════════════════════════════════════
echo ""
echo "conf.sh hook: managed means ONE host"
_conf() { printf '%s\n' "$1" > "$T/cc/openbeast.conf"; env -i "${BASE_ENV[@]}" REPO_DIR="$T/cc" bash -c 'source "$REPO_DIR/scripts/lib/conf.sh" 2>"$REPO_DIR/err"; echo "$INFERENCE_BACKEND|$INFERENCE_MANAGED|$INFERENCE_URL"'; }
mkdir -p "$T/cc"; cp -R "$REPO_DIR/scripts" "$T/cc/scripts"; cp "$REPO_DIR/openbeast.conf.example" "$T/cc/"
_o="$(_conf $'INFERENCE_BACKEND=vllm\nINFERENCE_URL=http://127.0.0.1:8080\nINFERENCE_MANAGED=true')"
check "vllm + a local INFERENCE_URL + MANAGED=true stays managed, silently" '[[ "$_o" == "vllm|true|http://127.0.0.1:8080" && ! -s "$T/cc/err" ]]' "$_o / $(cat "$T/cc/err")"
_o="$(_conf $'INFERENCE_BACKEND=tensorfold\nINFERENCE_URL=http://10.0.0.5:8000\nINFERENCE_MANAGED=true')"
check "…a remote URL is forced unmanaged with the old warning (the Sparks are untouched)" \
  '[[ "$_o" == "tensorfold|false|"* ]] && grep -q "INFERENCE_MANAGED=true is not supported" "$T/cc/err"' "$_o"
_o="$(_conf $'INFERENCE_BACKEND=vllm\nINFERENCE_URL=http://10.0.0.5:8000')"
check "vllm at a remote URL defaults to unmanaged (unchanged)" '[[ "$_o" == "vllm|false|http://10.0.0.5:8000" ]]' "$_o"
_o="$(_conf '')"
check "empty conf: llama, managed, :8080 on the probe host (unchanged)" '[[ "$_o" == "llama|true|http://$_LO:8080" ]]' "$_o"

# ════════════════════════════════════════════════════════════════════════════
echo ""
echo "engine.sh list / status / use (dry run and real)"
_o="$(eng -- list)"
check "list: host class + default, every shipped engine, llama active+default" \
  '[[ "$_o" == *"Host class: rig (x86_64) — OpenBeast default here: llama"* && "$_o" == *$'"'"'\nvllm '"'"'* && "$_o" == *$'"'"'\ntensorfold '"'"'* && "$_o" == *$'"'"'\nmaya '"'"'* && "$_o" == *$'"'"'\nbasalt '"'"'* ]] && grep -E "^llama .*managed,default" <<< "$_o" >/dev/null' "$_o"
_o="$(eng -- status)"
check "status: names the engine, the pin, and says NOT ready when nothing answers" \
  '[[ "$_o" == *"engine:    llama"* && "$_o" == *"pin:       "*@* && "$_o" == *"NOT ready"* ]]' "$_o"
_o="$(eng -- use vllm --profile "$T/prof/rigvllm.env")"
check "use vllm refuses while vLLM is not installed (and says how)" '[[ "$_o" == *"engine.sh install vllm"* && ! -s "$SB/openbeast.conf" ]]' "$_o"
_o="$(eng -- install vllm --version v0.32.0)"
check "install vllm --version v0.32.0 pulls and pins tag@digest" \
  '[[ "$(confv ENGINE_PIN_VLLM)" =~ ^v0\.32\.0@sha256:[0-9a-f]{64}$ ]] && grep -q "docker pull vllm/vllm-openai:v0.32.0" "$DST/calls.log"' "$_o"
_sum="$(sha256sum "$SB/openbeast.conf")"
_o="$(eng -- use vllm --profile "$T/prof/rigvllm.env" --dry-run)"
check "use --dry-run prints the conf plan and the exact launch, changes nothing" \
  '[[ "$_o" == *"set   INFERENCE_BACKEND=vllm"* && "$_o" == *"set   INFERENCE_MANAGED=true"* && "$_o" == *"--served-model-name rig-model"* && "$_o" == *"--name openbeast-engine-vllm-"* && "$_o" == *"dry run"* && "$(sha256sum "$SB/openbeast.conf")" == "$_sum" ]]' "$_o"
check "…the launch mounts the verified checkpoint read-only and keeps CUDA graphs on a rig" \
  '[[ "$_o" == *"$T/ckpt:/models/rigvllm:ro"* && "$_o" != *enforce-eager* && "$_o" == *"--tool-call-parser qwen3_xml"* ]]' "$_o"
_o="$(eng -- use vllm --profile "$T/prof/tp2.env")"
check "a TP 2 profile is refused for managed mode (that is spark-cluster.sh)" '[[ "$_o" == *"TENSOR_PARALLEL_SIZE=2"*"one host"* ]]' "$_o"

# A "running stack": a recorded supervisor whose cmdline says start.sh.
printf '#!/bin/bash\nsleep 60\n' > "$T/start.sh"; bash "$T/start.sh" & _SUP=$!; _PIDS="$_PIDS $_SUP"
echo "$_SUP" > "$SB/.run/supervisor.pid"
printf '#!/bin/bash\necho "STOP backend=$(grep ^INFERENCE_BACKEND= %s/openbeast.conf || echo none)" >> %s/order.log\n' "$SB" "$T" > "$T/bin/stopstub"
printf '#!/bin/bash\necho "START $* backend=$(grep ^INFERENCE_BACKEND= %s/openbeast.conf)" >> %s/order.log\n' "$SB" "$T" > "$T/bin/startstub"
chmod +x "$T/bin/stopstub" "$T/bin/startstub"
STUBS=(OB_ENGINE_STOP_CMD="$T/bin/stopstub" OB_ENGINE_START_CMD="$T/bin/startstub -d")
_o="$(eng "${STUBS[@]}" -- use vllm --profile "$T/prof/rigvllm.env")"
check "use vllm on a running stack: stop (old conf) → write conf → start (new conf)" \
  '[[ "$(cat "$T/order.log")" == $'"'"'STOP backend=none\nSTART -d backend=INFERENCE_BACKEND=vllm'"'"' ]]' "$(cat "$T/order.log" 2>/dev/null) / $_o"
check "…conf: vllm, managed, local URL, profile, served id, slots from MAX_NUM_SEQS" \
  '[[ "$(confv INFERENCE_BACKEND)|$(confv INFERENCE_MANAGED)|$(confv INFERENCE_URL)|$(confv ENGINE_PROFILE)|$(confv INFERENCE_MODEL)|$(confv INFERENCE_SLOTS)" == "vllm|true|http://127.0.0.1:8080|$T/prof/rigvllm.env|\"rig-model\"|4" ]]' "$(cat "$SB/openbeast.conf")"
check "…a conf backup exists and the history says use" \
  '[[ -n "$(ls "$SB/.engines/conf-backups")" ]] && grep -q "$(printf "\tvllm\tuse\tmanaged\t")" "$SB/.engines/history.tsv"'
: > "$T/order.log"
_o="$(eng "${STUBS[@]}" -- use llama)"
_empty="$(_conf '')"
cp "$SB/openbeast.conf" "$T/cc/openbeast.conf"
_back="$(env -i "${BASE_ENV[@]}" REPO_DIR="$T/cc" bash -c 'source "$REPO_DIR/scripts/lib/conf.sh" 2>/dev/null; echo "$INFERENCE_BACKEND|$INFERENCE_MANAGED|$INFERENCE_URL"')"
check "use llama restores the default rig: conf.sh resolves exactly what an empty conf does" \
  '[[ "$_back" == "$_empty" ]] && ! grep -qE "^(INFERENCE_URL|INFERENCE_MANAGED|ENGINE_PROFILE|INFERENCE_MODEL|INFERENCE_SLOTS)=" "$SB/openbeast.conf"' "$_back vs $_empty: $(cat "$SB/openbeast.conf")"
# beast-den M4: the den drain runs before the stack stops, and a failing one never stops the switch
printf '#!/bin/bash\necho "DRAIN $*" >> %s/order.log\nexit 5\n' "$T" > "$T/bin/denstub"
: > "$T/order.log"
_o="$(eng "${STUBS[@]}" OB_ENGINE_DEN_SPARK="$T/bin/denstub" -- use vllm --profile "$T/prof/rigvllm.env")"
check "use on a running stack: den drain (--hook) → stop → start, a failing drain ignored" \
  '[[ "$(sed -n 1p "$T/order.log")" == "DRAIN drain --hook --reason engine.sh use vllm" && "$(sed -n 2p "$T/order.log")" == STOP* && "$(sed -n 3p "$T/order.log")" == START* ]]' "$(cat "$T/order.log") / $_o"
: > "$T/order.log"
_o="$(eng "${STUBS[@]}" OB_ENGINE_DEN_SPARK="$T/bin/denstub" -- use llama --no-restart)"
check "…--no-restart stops nothing, so it drains nothing" '[[ ! -s "$T/order.log" ]]' "$(cat "$T/order.log")"
eng -- use llama >/dev/null
kill "$_SUP" 2>/dev/null || true; rm -f "$SB/.run/supervisor.pid"
_o="$(eng -- use vllm --url http://10.0.0.5:8000 --profile "$T/prof/tp2.env")"
check "use vllm --url <a Spark>: unmanaged, no install needed, TP 2 fine, served id recorded" \
  '[[ "$(confv INFERENCE_MANAGED)|$(confv INFERENCE_URL)|$(confv INFERENCE_MODEL)" == "false|http://10.0.0.5:8000|\"two\"" ]] && ! grep -q "^ENGINE_PROFILE=" "$SB/openbeast.conf"' "$_o"
eng -- use llama >/dev/null
# The live spark-1 topology: rank 0 of a TP 2 pair on the head's own loopback,
# launched by spark-cluster.sh, not by this stack. A loopback URL alone reads
# as "managed" (which needs a TP 1 profile), so the CLI could not write the
# state the docs describe; the refusal pointed at the very command that failed.
_o="$(eng -- use tensorfold --url http://127.0.0.1:8000 --profile "$T/prof/tftp2.env" --dry-run --force)"
check "use tensorfold --url <loopback> with a TP 2 profile: refused, and the message names --unmanaged" \
  '[[ "$_o" == *"TENSOR_PARALLEL_SIZE=2"* && "$_o" == *"--unmanaged --url"* ]]' "$_o"
_o="$(eng -- use tensorfold --unmanaged --dry-run)"
check "--unmanaged needs --url" '[[ "$_o" == *"--unmanaged needs --url"* ]]' "$_o"
_o="$(eng -- use tensorfold --unmanaged --url http://127.0.0.1:8000 --profile "$T/prof/tftp2.env")"
check "use tensorfold --unmanaged --url http://127.0.0.1:8000: not managed, loopback URL, served id + slots from the TP 2 profile" \
  '[[ "$(confv INFERENCE_BACKEND)|$(confv INFERENCE_MANAGED)|$(confv INFERENCE_URL)|$(confv INFERENCE_MODEL)|$(confv INFERENCE_SLOTS)" == "tensorfold|false|http://127.0.0.1:8000|\"pair-model\"|4" ]] && ! grep -q "^ENGINE_PROFILE=" "$SB/openbeast.conf"' "$_o / $(cat "$SB/openbeast.conf")"
eng -- use llama >/dev/null
# An unmanaged switch with no profile: the served id and the slot cap of the
# server the conf pointed at before must not follow it to another engine.
printf 'INFERENCE_BACKEND=tensorfold\nINFERENCE_URL=http://127.0.0.1:8000\nINFERENCE_MANAGED=false\nINFERENCE_MODEL="deepseek-v4.1-flash"\nINFERENCE_SLOTS=4\n' > "$SB/openbeast.conf"
_o="$(eng -- use vllm --unmanaged --url http://127.0.0.1:9000 --no-restart)"
check "use vllm --unmanaged --url with no profile: the previous engine's INFERENCE_MODEL and INFERENCE_SLOTS are unset, and the plan says to set the id" \
  '[[ "$(confv INFERENCE_BACKEND)|$(confv INFERENCE_URL)" == "vllm|http://127.0.0.1:9000" && "$_o" == *"set INFERENCE_MODEL"* ]] && ! grep -qE "^(INFERENCE_MODEL|INFERENCE_SLOTS)=" "$SB/openbeast.conf"' "$_o / $(cat "$SB/openbeast.conf")"
printf 'INFERENCE_MODEL="by-hand"\nINFERENCE_SLOTS=2\n' >> "$SB/openbeast.conf"
_o="$(eng -- use vllm --unmanaged --url http://127.0.0.1:9000 --no-restart)"
check "…and the same command again keeps an id and slots set by hand (same engine, same URL)" \
  '[[ "$(confv INFERENCE_MODEL)|$(confv INFERENCE_SLOTS)" == "\"by-hand\"|2" ]]' "$_o / $(cat "$SB/openbeast.conf")"
# The conf's ENGINE_PROFILE belongs to the engine the box ran before: the
# unmanaged branch unsets it anyway, so it must not stop the switch.
printf 'INFERENCE_BACKEND=tensorfold\nINFERENCE_URL=http://127.0.0.1:8080\nINFERENCE_MANAGED=true\nENGINE_PROFILE=%s\nINFERENCE_MODEL="rig-model"\nINFERENCE_SLOTS=2\n' "$T/prof/rigtf.env" > "$SB/openbeast.conf"
_o="$(eng -- use vllm --unmanaged --url http://127.0.0.1:8000 --no-restart)"
check "use vllm --unmanaged --url with another engine's ENGINE_PROFILE in the conf: succeeds, the profile is dropped with a note" \
  '[[ "$(confv INFERENCE_BACKEND)|$(confv INFERENCE_MANAGED)|$(confv INFERENCE_URL)" == "vllm|false|http://127.0.0.1:8000" && "$_o" == *"not a valid vllm profile"* ]] && ! grep -qE "^(ENGINE_PROFILE|INFERENCE_MODEL|INFERENCE_SLOTS)=" "$SB/openbeast.conf"' "$_o / $(cat "$SB/openbeast.conf")"
_o="$(eng -- use vllm --unmanaged --url http://127.0.0.1:8000 --profile "$T/prof/rigtf.env" --no-restart)"
check "…a profile of another engine given with --profile is still refused" '[[ "$_o" == *"is invalid for vllm"* ]]' "$_o"
: > "$SB/openbeast.conf"
eng -- use llama >/dev/null

# ════════════════════════════════════════════════════════════════════════════
echo ""
echo "rollback when the previous build is gone: --from DIR, and OFFLINE=true"
# A stub adapter whose activate always fails (the build is gone) and whose
# install logs what it was handed: rollback ignored --from and, offline,
# went on to a network install (X08-9).
_R1="$(printf '1%.0s' {1..40})"; _R2="$(printf '2%.0s' {1..40})"
cat > "$SB/scripts/engines/rbtest.sh" <<EOF
eng_rbtest_label()   { echo rbtest; }
eng_rbtest_hosts()   { echo 'rig spark mac'; }
eng_rbtest_formats() { echo none; }
eng_rbtest_activate() { return 1; }
eng_rbtest_install() {
  echo "RBINSTALL v=\$1 from=\$2" >> "$T/rb.log"
  ENG_RESULT_VERSION="\$1"; ENG_RESULT_REF="$_R1"
}
EOF
_rbreset() {
  : > "$T/rb.log"
  printf 'ENGINE_PIN_RBTEST=2.0@%s\n' "$_R2" > "$SB/openbeast.conf"
  mkdir -p "$SB/.engines"; touch "$SB/.engines/history.tsv"
  awk -F'\t' '$2 != "rbtest"' "$SB/.engines/history.tsv" > "$T/h.tsv"; cat "$T/h.tsv" > "$SB/.engines/history.tsv"
  printf '2026-12-01T00:00:00\trbtest\tinstall\t1.0\t%s\t\n2026-12-02T00:00:00\trbtest\tinstall\t2.0\t%s\t\n' "$_R1" "$_R2" >> "$SB/.engines/history.tsv"
}
_rbreset
_o="$(eng OPENBEAST_OFFLINE=true -- rollback rbtest)"
check "OFFLINE rollback with the previous build gone and no --from: refused with the stage + --from steps, no install tried" \
  '[[ "$_o" == *"OFFLINE=true"*"engine.sh rollback rbtest --from DIR"* && ! -s "$T/rb.log" && "$(confv ENGINE_PIN_RBTEST)" == "2.0@$_R2" ]]' "$_o / $(cat "$T/rb.log")"
_rbreset; mkdir -p "$T/rb-stage"
_o="$(eng OPENBEAST_OFFLINE=true -- rollback rbtest --from "$T/rb-stage")"
check "…rollback --from DIR hands the folder to the reinstall and records a rollback" \
  'grep -qx "RBINSTALL v=1.0 from=$T/rb-stage" "$T/rb.log" && [[ "$(confv ENGINE_PIN_RBTEST)" == "1.0@$_R1" ]] && [[ "$(tail -n1 "$SB/.engines/history.tsv" | cut -f2-4)" == "rbtest"$'"'"'\t'"'"'"rollback"$'"'"'\t'"'"'"1.0" ]]' "$_o / $(cat "$T/rb.log") / $(tail -n1 "$SB/.engines/history.tsv")"
_rbreset
_o="$(eng -- rollback rbtest)"
check "…online without --from: the reinstall goes ahead with no folder (the network path, as before)" \
  'grep -qx "RBINSTALL v=1.0 from=" "$T/rb.log" && [[ "$_o" == *"needs the network"* ]]' "$_o / $(cat "$T/rb.log")"
rm -f "$SB/scripts/engines/rbtest.sh"; : > "$SB/openbeast.conf"
awk -F'\t' '$2 != "rbtest"' "$SB/.engines/history.tsv" > "$T/h.tsv"; cat "$T/h.tsv" > "$SB/.engines/history.tsv"
eng -- use llama >/dev/null

# ════════════════════════════════════════════════════════════════════════════
echo ""
echo "vLLM install / update / rollback / stage → offline install"
_o="$(eng -- update vllm)"
check "update vllm resolves the latest RELEASE name (v0.33.0, not its tag v0.33.0rc3) and pins it" \
  '[[ "$(confv ENGINE_PIN_VLLM)" == v0.33.0@sha256:* ]]' "$_o"
_o="$(eng -- update vllm)"
check "…a second update is a no-op ('already pinned to the latest')" '[[ "$_o" == *"already pinned to the latest release (v0.33.0)"* ]]' "$_o"
_n0="$(grep -c "docker pull" "$DST/calls.log")"
_o="$(eng -- rollback vllm)"
check "rollback vllm → v0.32.0 from the local image, no pull" \
  '[[ "$(confv ENGINE_PIN_VLLM)" == v0.32.0@* && "$(grep -c "docker pull" "$DST/calls.log")" == "$_n0" ]]' "$_o"
_o="$(eng -- rollback vllm)"
check "…rollback again goes forward to v0.33.0 (toggle between the last two pins)" '[[ "$(confv ENGINE_PIN_VLLM)" == v0.33.0@* ]]' "$_o"
# spark.env on a Spark pinned by IMAGE ID (offline, sync-image / H4): sp_image
# runs the ID whenever one is set, so the sync must move it with the pin, or
# the ranks keep launching the old image while status names the new one.
printf 'VLLM_IMAGE=vllm/vllm-openai:v0.33.0\nVLLM_IMAGE_DIGEST=sha256:%064d\nVLLM_IMAGE_ID=sha256:%064d\n' 1 2 > "$T/vspark.env"
_o="$(eng -- rollback vllm --spark-env "$T/vspark.env")"
_vp="$(confv ENGINE_PIN_VLLM)"
_vid="$(DOCKER_STUB_STATE="$DST" "$T/bin/docker" image inspect --format '{{.Id}}' "vllm/vllm-openai@${_vp#*@}")"
check "spark.env sync (vLLM): VLLM_IMAGE, _DIGEST and _ID all follow the pin — a stale image ID no longer wins" \
  '[[ "$_vp" == v0.32.0@* && "$_vid" =~ ^sha256:[0-9a-f]{64}$ ]] && grep -qx "VLLM_IMAGE=vllm/vllm-openai:v0.32.0" "$T/vspark.env" && grep -qx "VLLM_IMAGE_DIGEST=${_vp#*@}" "$T/vspark.env" && grep -qx "VLLM_IMAGE_ID=$_vid" "$T/vspark.env"' \
  "$_o / $(cat "$T/vspark.env") / want id $_vid"
_o="$(eng -- rollback vllm --spark-env "$T/vspark.env")"
check "…and forward again: the ID is v0.33.0's" \
  '[[ "$(confv ENGINE_PIN_VLLM)" == v0.33.0@* ]] && grep -qx "VLLM_IMAGE_ID=$(DOCKER_STUB_STATE="$DST" "$T/bin/docker" image inspect --format "{{.Id}}" "vllm/vllm-openai:v0.33.0")" "$T/vspark.env"' "$_o / $(cat "$T/vspark.env")"
_pin="$(confv ENGINE_PIN_VLLM)"
_o="$(eng -- install vllm --version v0.33.0 --digest sha256:0000000000000000000000000000000000000000000000000000000000000000)"
check "install --digest that the registry does not serve: refused, pin unchanged" \
  '[[ "$_o" == *"failed"* && "$(confv ENGINE_PIN_VLLM)" == "$_pin" ]]' "$_o"
_o="$(eng -- stage vllm --version v0.33.0 "$T/stage-vllm")"
check "stage vllm writes a tarball + MANIFEST (digest, image id, sha256)" \
  '[[ -f "$T/stage-vllm/MANIFEST" ]] && grep -q "^TAR_SHA256=[0-9a-f]\{64\}$" "$T/stage-vllm/MANIFEST"' "$_o"
DST="$T/dstate2"; mkdir -p "$DST"   # a fresh, closed box: no images at all
sedi '/^ENGINE_PIN_VLLM=/d' "$SB/openbeast.conf"
_o="$(eng OPENBEAST_OFFLINE=true DOCKER_STUB_FAIL_PULL=1 -- install vllm --from "$T/stage-vllm")"
check "OFFLINE install --from DIR: sha256 checked, docker load, image id verified, pinned" \
  '[[ "$_o" == *"verified:"* && "$(confv ENGINE_PIN_VLLM)" == v0.33.0@sha256:* ]] && ! grep -q "docker pull" "$DST/calls.log"' "$_o"
_o="$(eng OPENBEAST_OFFLINE=true -- update vllm)"
check "OFFLINE update without --from says why and changes nothing" '[[ "$_o" == *"OFFLINE=true"* && "$(confv ENGINE_PIN_VLLM)" == v0.33.0@* ]]' "$_o"
cp -R "$T/stage-vllm" "$T/stage-bad"; echo tamper >> "$T/stage-bad/$(grep ^TAR= "$T/stage-bad/MANIFEST" | cut -d= -f2)"
_o="$(eng OPENBEAST_OFFLINE=true -- install vllm --from "$T/stage-bad")"
check "…a tampered staged tarball is refused" '[[ "$_o" == *"checksum mismatch"* ]]' "$_o"
_sid="$(grep ^IMAGE_ID= "$T/stage-vllm/MANIFEST" | cut -d= -f2)"; _sdig="$(grep ^DIGEST= "$T/stage-vllm/MANIFEST" | cut -d= -f2)"
check "…the offline pin is the image id this box verified, not the MANIFEST's registry digest" \
  '[[ "$(confv ENGINE_PIN_VLLM)" == "v0.33.0@$_sid" && "$_sid" != "$_sdig" ]] && grep -qF "staged-digest=$_sdig (unverified)" "$SB/.engines/history.tsv"' "$(confv ENGINE_PIN_VLLM) / $_sdig"
printf 'VLLM_IMAGE=old\nVLLM_IMAGE_DIGEST=sha256:%064d\n' 0 > "$T/spark-vllm.env"
_o="$(eng OPENBEAST_OFFLINE=true -- install vllm --from "$T/stage-vllm" --spark-env "$T/spark-vllm.env")"
check "…and spark.env gets it as VLLM_IMAGE_ID (which spark-node.sh prefers), the old digest cleared" \
  'grep -qx "VLLM_IMAGE_ID=$_sid" "$T/spark-vllm.env" && grep -qx "VLLM_IMAGE_DIGEST=" "$T/spark-vllm.env"' "$(cat "$T/spark-vllm.env") / $_o"
# --digest with --from (review 2026-11-18): it was compared with the
# MANIFEST's own DIGEST, a value the folder writes itself. Now it names the
# image id and is checked against what docker reports after the load.
_pin="$(confv ENGINE_PIN_VLLM)"
rm -rf "$T/stage-dig"; cp -R "$T/stage-vllm" "$T/stage-dig"
_fake="sha256:$(printf 'a%.0s' $(seq 1 64))"
sedi "s|^DIGEST=.*|DIGEST=$_fake|" "$T/stage-dig/MANIFEST"
_o="$(eng OPENBEAST_OFFLINE=true -- install vllm --from "$T/stage-dig" --digest "$_fake")"
check "install --from --digest <the folder's own DIGEST> is refused (a folder cannot vouch for itself), pin unchanged" \
  '[[ "$_o" == *"REGISTRY digest"*"IMAGE ID"* && "$_o" == *failed* && "$(confv ENGINE_PIN_VLLM)" == "$_pin" ]]' "$_o"
_o="$(eng OPENBEAST_OFFLINE=true -- install vllm --from "$T/stage-vllm" --digest "sha256:$(printf 'b%.0s' $(seq 1 64))")"
check "…an image id other than the one docker loaded is refused" \
  '[[ "$_o" == *"docker loaded image $_sid, not the --digest"* && "$(confv ENGINE_PIN_VLLM)" == "$_pin" ]]' "$_o"
sedi '/^ENGINE_PIN_VLLM=/d' "$SB/openbeast.conf"
_o="$(eng OPENBEAST_OFFLINE=true -- install vllm --from "$T/stage-vllm" --digest "$_sid")"
check "…and the image id docker reports after the load is accepted and pinned" \
  '[[ "$_o" == *"(= your --digest)"* && "$(confv ENGINE_PIN_VLLM)" == "v0.33.0@$_sid" ]]' "$_o"
_pin="$(confv ENGINE_PIN_VLLM)"
_bad=""
for _kv in 'TAR=../../etc/passwd' 'DIGEST=sha256:0\\nBIND_HOST=0.0.0.0' 'IMAGE_ID=latest' 'VERSION=v0.33.0\\nX=1' 'TAR_SHA256=abc'; do
  rm -rf "$T/stage-bad"; cp -R "$T/stage-vllm" "$T/stage-bad"
  sedi "s|^${_kv%%=*}=.*|$_kv|" "$T/stage-bad/MANIFEST"
  _o="$(eng OPENBEAST_OFFLINE=true -- install vllm --from "$T/stage-bad")"
  [[ "$_o" == *"failed"* && "$(confv ENGINE_PIN_VLLM)" == "$_pin" ]] || _bad+=" ${_kv%%=*}"
done
check "…a MANIFEST field of the wrong shape (path, line break, not a sha256) is refused, the pin unchanged" \
  '[[ -z "$_bad" ]] && ! grep -q "^BIND_HOST=" "$SB/openbeast.conf"' "accepted:$_bad"
DST="$T/dstate3"; mkdir -p "$DST"
_o="$(eng OPENBEAST_OFFLINE=true DOCKER_STUB_LOAD_DROP_DIGEST=1 -- install vllm --from "$T/stage-vllm")"
_o2="$(eng -- list)"
check "an image whose registry digest did not survive save/load is found by its image id" \
  '[[ "$_o2" == *$'"'"'\nvllm        v0.33.0'"'"'* ]]' "$_o / $_o2"

# ════════════════════════════════════════════════════════════════════════════
echo ""
echo "Managed vLLM on a stub rig: start.sh launches it, its trap and stop.sh stop it"
DST="$T/dstate3"
VPORT="$(_free_port)"
_vpin="$(confv ENGINE_PIN_VLLM)"
cat > "$SB/openbeast.conf" <<EOF
INFERENCE_BACKEND=vllm
INFERENCE_URL=http://$_LO:$VPORT
INFERENCE_MANAGED=true
ENGINE_PROFILE=$T/prof/rigvllm.env
ENGINE_PIN_VLLM=$_vpin
EOF
: > "$DST/calls.log"; : > "$T/calls.log"
_o="$(env -i "${BASE_ENV[@]}" DOCKER_STUB_STATE="$DST" OPENBEAST_SERVE_SCRIPT=serve-marker.sh OPENBEAST_LLAMA_LOAD_GRACE=20 \
        timeout 60 bash "$SB/start.sh" 2>&1 || true)"
check "start.sh: 'Starting vLLM (engine-serve.sh)', then 'vLLM ready on <INFERENCE_URL>'" \
  '[[ "$_o" == *"Starting vLLM (engine-serve.sh)"* && "$_o" == *"vLLM ready on http://$_LO:$VPORT"* ]]' "$(tail -n 12 <<< "$_o")"
check "…ran ONE container named for this checkout, on the configured host:port" \
  'grep -E "docker run --rm --name openbeast-engine-vllm-[0-9a-f]{8} .*--host $_LO --port $VPORT" "$DST/calls.log" >/dev/null' "$(cat "$DST/calls.log")"
check "…and the supervisor trap stopped it by name on the way out" \
  'grep -E "docker stop -t 30 openbeast-engine-vllm-" "$DST/calls.log" >/dev/null && ! ls "$DST"/run-*.pid >/dev/null 2>&1'
check "…no llama serve script, no pkill/pgrep of llama-server" \
  '! grep -qE "serve-marker|^(pkill|pgrep).*llama-server" "$T/calls.log"' "$(cat "$T/calls.log")"
# stop.sh: a container left behind (SIGKILLed supervisor) is stopped by name.
_cn="$(grep -oE 'openbeast-engine-vllm-[0-9a-f]{8}' "$DST/calls.log" | head -n1)"
( exec -a fakecontainer sleep 60 ) & _fc=$!; _PIDS="$_PIDS $_fc"; echo "$_fc" > "$DST/run-$_cn.pid"
_o="$(env -i "${BASE_ENV[@]}" DOCKER_STUB_STATE="$DST" timeout 60 bash "$SB/stop.sh" 2>&1 || true)"
check "stop.sh stops the managed vLLM container of this checkout" \
  '[[ "$_o" == *"Stopping vLLM (managed by this stack)"* && "$_o" == *"vLLM container $_cn stopped"* ]] && ! kill -0 $_fc 2>/dev/null' "$_o"
check "…and never reaches for llama-server" '! grep -qE "^(pkill|pgrep).*llama-server" "$T/calls.log"' "$(cat "$T/calls.log")"
rm -f "$SB/.run/stopped"   # stop.sh marked it; --restart reports only while it is there
_o="$(env -i "${BASE_ENV[@]}" DOCKER_STUB_STATE="$DST" timeout 60 bash "$SB/scripts/healthcheck.sh" --restart 2>&1 || true)"
check "healthcheck --restart on a DOWN managed vLLM: reports it, relaunches nothing" \
  '[[ "$_o" == *"DOWN vLLM (vllm @ http://$_LO:$VPORT, managed)"* && "$_o" == *"not restarted here"* ]] && ! grep -q "docker run" <(tail -n 3 "$DST/calls.log") && ! grep -q serve-marker "$T/calls.log"' "$_o"
# Keyless on a network bind: refused for a managed engine as serve.sh
# refuses it for llama-server (0.0.0.0 counts as "local", so it stays managed).
_cv="$(cat "$SB/openbeast.conf")"
sedi "s|^INFERENCE_URL=.*|INFERENCE_URL=http://0.0.0.0:$VPORT|" "$SB/openbeast.conf"
: > "$DST/calls.log"; _rc=0
_o="$(env -i "${BASE_ENV[@]}" DOCKER_STUB_STATE="$DST" timeout 30 bash "$SB/scripts/engine-serve.sh" 2>&1)" || _rc=$?
check "engine-serve.sh refuses a keyless managed engine on 0.0.0.0 (exit 3, nothing launched)" \
  '[[ $_rc -eq 3 && "$_o" == *"refusing to serve keyless vllm"*"ALLOW_OPEN_INFERENCE=true"* ]] && ! grep -q "docker run" "$DST/calls.log"' "rc=$_rc $_o"
sedi '/^ENGINE_PROFILE=/d' "$SB/openbeast.conf"; _rc=0
_o="$(env -i "${BASE_ENV[@]}" DOCKER_STUB_STATE="$DST" OPENBEAST_ALLOW_OPEN_INFERENCE=true timeout 30 bash "$SB/scripts/engine-serve.sh" 2>&1)" || _rc=$?
check "…ALLOW_OPEN_INFERENCE=true acknowledges it (the launch proceeds to its own checks)" \
  '[[ $_rc -ne 3 && "$_o" != *"refusing to serve keyless"* && "$_o" == *"ENGINE_PROFILE is not set"* ]]' "rc=$_rc $_o"
printf '%s\n' "$_cv" > "$SB/openbeast.conf"
_o="$(eng -- use vllm --profile "$T/prof/rigvllm.env" --url "http://0.0.0.0:$VPORT" --dry-run)"
check "…and engine.sh use says so up front" '[[ "$_o" == *"WARNING: http://0.0.0.0:$VPORT is not loopback"*"REFUSE"* ]]' "$_o"

# ════════════════════════════════════════════════════════════════════════════
echo ""
echo "llama.cpp: install / update / rollback / stage, pinned by commit"
git init -q "$T/up"
( cd "$T/up" && echo 1 > f && git add f && git commit -qm c1 && git tag b100 \
  && echo 2 > f && git commit -qam c2 && git tag b101 && git tag -a v1.0.0 -m "v1.0.0" \
  && echo 3 > f && git commit -qam c3 && git tag b102 )
C1="$(git -C "$T/up" rev-parse b100)"; C2="$(git -C "$T/up" rev-parse b101)"; C3="$(git -C "$T/up" rev-parse b102)"
git -C "$T/up" config uploadpack.allowAnySHA1InWant true
git clone -q "$T/up" "$SB/llama.cpp"; git -C "$SB/llama.cpp" checkout -q --detach "$C1"
mkdir -p "$SB/llama.cpp/build/bin"; printf '#!/bin/bash\n' > "$SB/llama.cpp/build/bin/llama-server"; chmod +x "$SB/llama.cpp/build/bin/llama-server"
printf 'LLAMA_CPP_REF=%s\n' "$C1" > "$SB/scripts/llama.cpp.ref"
# The fake build logs the commit and the build number update.sh would pass
# to cmake (lib/hardware.sh, the same function), and — like a real build —
# leaves a llama-server that reports the commit it was built from.
cat > "$T/bin/fake-build" <<EOF
#!/bin/bash
src="$SB/llama.cpp"
source "$SB/scripts/lib/hardware.sh"
echo "BUILD at \$(git -C "\$src" rev-parse HEAD) BN=\$(ob_llama_build_number "\$src")" >> "$T/build.log"
[[ -z "\${FAKE_BUILD_FAIL:-}" ]] || exit 1
printf '#!/bin/bash\necho "version: 1.0.0-dev (build 0, commit %s)"\n' "\$(git -C "\$src" rev-parse --short=9 HEAD)" > "\$src/build/bin/llama-server"
EOF
chmod +x "$T/bin/fake-build"
pin_of() { sed -nE 's/^LLAMA_CPP_REF=([0-9a-f]{40})$/\1/p' "$SB/scripts/llama.cpp.ref"; }
eng -- install llama --version b100 >/dev/null   # adopt the current one into the history
_o="$(eng -- update llama)"
check "update llama → the latest STABLE release (annotated v1.0.0, peeled to its commit), built, pinned" \
  '[[ "$(pin_of)" == "$C2" && "$(git -C "$SB/llama.cpp" rev-parse HEAD)" == "$C2" ]] && grep -q "BUILD at $C2" "$T/build.log"' "$_o"
_o="$(eng -- list)"
check "…and list names it by its release tag" 'grep -E "^llama +v1\.0\.0 \(" <<< "$_o" >/dev/null' "$_o"
_o="$(eng FAKE_BUILD_FAIL=1 -- install llama --version latest-build)"
check "a failed build: llama.cpp/ back at the old commit, the pin does not move" \
  '[[ "$(pin_of)" == "$C2" && "$(git -C "$SB/llama.cpp" rev-parse HEAD)" == "$C2" && "$_o" == *FAILED* ]]' "$_o"
_o="$(eng -- rollback llama)"
check "rollback llama → b100's commit (objects local: no fetch needed)" \
  '[[ "$(pin_of)" == "$C1" && "$(git -C "$SB/llama.cpp" rev-parse HEAD)" == "$C1" ]]' "$_o"
# Audit 2026-12-13: cmd_stage never read --dry-run, so a "dry" stage pulled,
# saved, or `rm -rf`ed DIR/llama.cpp.git and fetched.
mkdir -p "$T/stage-dry/llama.cpp.git"; echo keep > "$T/stage-dry/llama.cpp.git/marker"
_o="$(eng -- stage llama --version b102 "$T/stage-dry" --dry-run)"
check "stage --dry-run says what it would stage and changes nothing" \
  '[[ "$_o" == *"would stage llama"* && "$_o" == *"dry run"* && -f "$T/stage-dry/llama.cpp.git/marker" && ! -e "$T/stage-dry/MANIFEST" ]]' "$_o"
_o="$(eng -- stage llama --version b102 "$T/stage-dry-new" -n)"
check "…and does not create the target directory" '[[ ! -e "$T/stage-dry-new" ]]' "$_o"
_o="$(eng -- stage llama --version b102 "$T/stage-llama")"
check "stage llama b102 → a one-commit bare repo + MANIFEST" \
  '[[ -d "$T/stage-llama/llama.cpp.git" ]] && grep -q "^COMMIT=$C3$" "$T/stage-llama/MANIFEST"' "$_o"
_o="$(eng -- stage llama --version latest-build "$T/stage-llama-lb")"
check "stage llama --version latest-build names the build's tag in the MANIFEST, not the word latest-build" \
  'grep -q "^VERSION=b102$" "$T/stage-llama-lb/MANIFEST" && grep -q "^COMMIT=$C3$" "$T/stage-llama-lb/MANIFEST"' "$_o / $(cat "$T/stage-llama-lb/MANIFEST" 2>/dev/null)"
_o="$(eng OPENBEAST_OFFLINE=true OB_ENGINE_LLAMA_URL=file:///nonexistent -- install llama --from "$T/stage-llama")"
check "OFFLINE install llama --from DIR: fetched from the folder, verified commit, built, pinned" \
  '[[ "$(pin_of)" == "$C3" && "$(git -C "$SB/llama.cpp" rev-parse HEAD)" == "$C3" ]]' "$_o"
# The staged repo is one commit deep: its --depth 1 fetch wrote C3 into
# .git/shallow although this clone holds C3's parents, so the clone counted
# C3 as commit #1 (b1) and read as shallow from then on.
git init -q "$T/shal-ctl"; git -C "$T/shal-ctl" fetch -q "file://$T/up" "$C2"
git -C "$T/shal-ctl" fetch -q --depth 1 "file://$T/stage-llama/llama.cpp.git" ob-stage
check "negative control: a --depth 1 fetch of the stage marks C3 shallow even where its parent is present" \
  'grep -qx "$C3" "$T/shal-ctl/.git/shallow" && [[ "$(git -C "$T/shal-ctl" rev-list --count "$C3")" == 1 ]]'
_bn="$(env -i "${BASE_ENV[@]}" REPO_DIR="$SB" bash -c 'source "$REPO_DIR/scripts/lib/hardware.sh"; ob_llama_build_number "$REPO_DIR/llama.cpp"')"
check "…install --from undoes that cut: no .git/shallow, and the build number is the parent's count + 1" \
  '[[ ! -e "$SB/llama.cpp/.git/shallow" && "$(git -C "$SB/llama.cpp" rev-parse --is-shallow-repository)" == false && "$_bn" == "$(( $(git -C "$SB/llama.cpp" rev-list --count "$C3^") + 1 ))" && "$_bn" == 3 ]]' \
  "bn=$_bn shallow=$(cat "$SB/llama.cpp/.git/shallow" 2>/dev/null)"
check "…and an online-capable --from install says the UI fetch needs OFFLINE=true on a closed box" \
  '[[ "$(eng OB_ENGINE_LLAMA_URL=file:///nonexistent -- install llama --from "$T/stage-llama")" == *"set OFFLINE=true"* ]]'
# The adapter tells an offline box to pass --version <tag> --from DIR; with a
# tag the clone has never seen, that refused ("tag is not in llama.cpp/").
git -C "$SB/llama.cpp" tag -d b102 >/dev/null 2>&1 || true
_o="$(eng OPENBEAST_OFFLINE=true OB_ENGINE_LLAMA_URL=file:///nonexistent -- install llama --version b102 --from "$T/stage-llama")"
check "OFFLINE install llama --version <tag> --from DIR, the tag unknown to the clone: the MANIFEST's commit, built, pinned" \
  '[[ "$(pin_of)" == "$C3" && "$_o" == *"built;"* && "$_o" != *"is not in llama.cpp/"* ]]' "$_o"
_o="$(eng OPENBEAST_OFFLINE=true OB_ENGINE_LLAMA_URL=file:///nonexistent -- install llama --version b101 --from "$T/stage-llama")"
check "…a tag the folder does not stage is refused, the pin unchanged" \
  '[[ "$_o" == *"not b101"*"refusing"* && "$(pin_of)" == "$C3" ]]' "$_o"
sedi "s/^COMMIT=.*/COMMIT=$C2/" "$T/stage-llama/MANIFEST"
_o="$(eng OPENBEAST_OFFLINE=true -- install llama --version "$C3" --from "$T/stage-llama")"
check "…a MANIFEST naming another commit than asked is refused" '[[ "$_o" == *"refusing"* ]]' "$_o"
_o="$(eng -- history llama)"
check "history lists every llama install/update/rollback" '[[ $(grep -cE " llama +(install|update|rollback) " <<< "$_o") -ge 4 ]]' "$_o"

# ── the build number (rig upgrade 2026-11-17) ──────────────────────────────
# llama.cpp's cmake counts commits for its build number, and its UI target
# fetches the assets of b<number>: a depth-1 fetch made it b1.
check "stage writes the commit's BUILD_NUMBER (counted in a whole clone) into the MANIFEST" \
  'grep -q "^BUILD_NUMBER=3$" "$T/stage-llama/MANIFEST"' "$(cat "$T/stage-llama/MANIFEST")"
check "…and the offline --from build got it (the staged repo is one commit deep and cannot count)" \
  'grep -q "BUILD at $C3 BN=3$" "$T/build.log"' "$(cat "$T/build.log")"
rm -rf "$SB/llama.cpp"
git clone -q --depth 1 --branch b100 "file://$T/up" "$SB/llama.cpp" 2>/dev/null
mkdir -p "$SB/llama.cpp/build/bin"; printf '#!/bin/bash\n' > "$SB/llama.cpp/build/bin/llama-server"; chmod +x "$SB/llama.cpp/build/bin/llama-server"
git -C "$SB/llama.cpp" tag -d b100 >/dev/null 2>&1 || true
_o="$(_lib bash -c 'source "$REPO_DIR/scripts/lib/hardware.sh"; ob_llama_build_number "$REPO_DIR/llama.cpp"')"
check "a shallow clone with no bNNNN tag: no build number (its commit count, 1, would be a lie)" '[[ -z "$_o" ]]' "$_o"
_o="$(eng -- install llama --version b101)"
check "install from upstream into a shallow clone deepens it: whole history, so the build counts right (b101's commit is #2)" \
  '[[ "$(git -C "$SB/llama.cpp" rev-parse --is-shallow-repository)" == false ]] && grep -q "BUILD at $C2 BN=2$" "$T/build.log"' "$_o $(tail -n2 "$T/build.log")"
git init -q "$T/shal"; git -C "$T/shal" fetch -q --depth 1 "file://$T/up" "$C2"; git -C "$T/shal" checkout -q --detach "$C2"
check "negative control: a depth-1 fetch's own count is 1 — what llama.cpp's cmake would have used" \
  '[[ "$(git -C "$T/shal" rev-list --count HEAD)" == 1 ]]' "$(git -C "$T/shal" rev-list --count HEAD)"
git -C "$T/shal" tag b101 "$C2"
_o="$(_lib bash -c 'source "$REPO_DIR/scripts/lib/hardware.sh"; ob_llama_build_number "'"$T/shal"'"')"
check "…where a bNNNN tag on HEAD names it, the shallow clone's number is the tag's" '[[ "$_o" == 101 ]]' "$_o"

# ── rollback returns to a build engine.sh never installed ──────────────────
# The rig ran a llama-server built by hand from a branch; install moved past
# it and the history had nothing to roll back to.
git -C "$SB/llama.cpp" checkout -q -b beast-rank-kernels "$C1"
( cd "$SB/llama.cpp" && echo k > kernels && git add kernels && git commit -qm "rank kernels" )
CK="$(git -C "$SB/llama.cpp" rev-parse HEAD)"
adopted() { awk -F'\t' -v r="${1:-}" '$3 == "adopt" && (r == "" || $5 == r)' "$SB/.engines/history.tsv" | wc -l | tr -d ' '; }
printf '#!/bin/bash\necho "version: 0.4.0-dev (build 10865, commit %s)"\n' "${CK:0:9}" > "$SB/llama.cpp/build/bin/llama-server"
git -C "$SB/llama.cpp" checkout -q --detach "$C2"   # the tree moved on after the hand build; the binary did not
_o="$(eng -- install llama --version b102)"
check "install records the hand-built binary's commit (from llama-server --version, not HEAD) as an adopt entry" \
  '[[ "$_o" == *"recorded the llama build"* && "$(adopted "$CK")" == 1 ]]' "$_o"
_o="$(eng -- rollback llama)"
check "…so rollback goes back to that build (rebuilt from the branch commit), not to an older pin" \
  '[[ "$(pin_of)" == "$CK" && "$(git -C "$SB/llama.cpp" rev-parse HEAD)" == "$CK" ]]' "$_o"
_n="$(adopted)"
eng -- install llama --version b102 >/dev/null
check "negative control: a build the history already ends on is not adopted again" \
  '[[ "$(adopted)" == "$_n" ]]' "$(cat "$SB/.engines/history.tsv")"
printf '#!/bin/bash\necho "version: 9 (%s)"\n' "deadbeefdead" > "$SB/llama.cpp/build/bin/llama-server"
_o="$(eng -- install llama --version b101)"
check "a binary from a commit llama.cpp/ does not hold is reported, not recorded, and the install goes on" \
  '[[ "$_o" == *"does not hold"* && "$(pin_of)" == "$C2" && "$(adopted)" == "$_n" ]]' "$_o"

# ════════════════════════════════════════════════════════════════════════════
echo ""
echo "TensorFold: signed native releases through the real install-native.sh"
if ! openssl version 2>/dev/null | grep -qE '^OpenSSL [3-9]'; then
  ob_skip "needs OpenSSL >= 3 (ed25519)"
else
  mkdir -p "$T/tfinst" "$T/tfrel" "$T/tfkey"
  cp "$REPO_DIR/scripts/backends/tensorfold/install-native.sh" "$T/tfinst/"
  openssl genpkey -algorithm ed25519 -out "$T/tfkey/priv.pem" 2>/dev/null
  openssl pkey -in "$T/tfkey/priv.pem" -pubout -out "$T/tfinst/release-key.pem" 2>/dev/null
  mkrel() { # mkrel <version>
    local v="$1" p=linux-x86_64 d="$T/tfbuild/tensorfold-$1-linux-x86_64" a
    mkdir -p "$d/bin" "$T/tfrel/v$v"
    # Like the real tensorfold-native 1.2.7: `--drafter none|auto` is refused
    # during argument checks, whatever the model.
    printf '#!/bin/bash\nif [[ "$1" == --version ]]; then echo "tensorfold %s"; exit 0; fi\necho "tensorfold-native $*" >> %s/calls.log\nh=127.0.0.1 p=8000\nwhile [[ $# -gt 0 ]]; do case "$1" in --host) h=$2; shift;; --port) p=$2; shift;; --drafter) [[ "$2" == none || "$2" == auto ]] && { echo "tensorfold: $2 is neither a directory nor a Hugging Face repo id (owner/name)" >&2; exit 1; }; shift;; esac; shift; done\nexec %s %s "$h" "$p" tf\n' \
      "$v" "$T" "$PY" "$T/httpstub.py" > "$d/bin/tensorfold-native"
    chmod +x "$d/bin/tensorfold-native"
    (cd "$d" && sha256sum bin/tensorfold-native > SHA256SUMS)
    a="tensorfold-$v-$p.tar.gz"
    tar -czf "$T/tfrel/v$v/$a" -C "$T/tfbuild" "tensorfold-$v-$p"
    (cd "$T/tfrel/v$v" && sha256sum "$a" > "$a.sha256")
    { printf 'tensorfold-native-checksum-v1\n'; cat "$T/tfrel/v$v/$a.sha256"; } > "$T/tfbuild/signed"
    openssl pkeyutl -sign -inkey "$T/tfkey/priv.pem" -rawin -in "$T/tfbuild/signed" -out "$T/tfrel/v$v/$a.sha256.sig"
  }
  mkrel 1.2.8; mkrel 1.2.9; mkrel 1.3.0
  _o="$(eng -- install tensorfold --version 1.2.8)"
  check "install tensorfold 1.2.8: signature + sha256 verified, installed, pinned to the archive sha256" \
    '[[ "$_o" == *"verified: tensorfold-1.2.8-linux-x86_64.tar.gz"* && "$(confv ENGINE_PIN_TENSORFOLD)" =~ ^1\.2\.8@sha256:[0-9a-f]{64}$ && "$("$T/home/.local/bin/tensorfold" --version)" == "tensorfold 1.2.8" ]]' "$_o"
  _o="$(eng -- update tensorfold)"
  check "update tensorfold → 1.2.9 (GitHub latest), side by side with 1.2.8" \
    '[[ "$(confv ENGINE_PIN_TENSORFOLD)" == 1.2.9@* && -d "$T/home/.local/opt/tensorfold-1.2.8-linux-x86_64" && "$("$T/home/.local/bin/tensorfold" --version)" == "tensorfold 1.2.9" ]]' "$_o"
  _n="$(grep -c curl-github "$T/calls.log")"
  _o="$(eng OPENBEAST_OFFLINE=true -- rollback tensorfold)"
  check "rollback tensorfold → 1.2.8 by relinking (SHA256SUMS re-checked), offline, no download" \
    '[[ "$(confv ENGINE_PIN_TENSORFOLD)" == 1.2.8@* && "$("$T/home/.local/bin/tensorfold" --version)" == "tensorfold 1.2.8" && "$(grep -c curl-github "$T/calls.log")" == "$_n" ]]' "$_o"
  # Audit 2026-12-13: a reinstall `rm -rf`ed the verified offline cache BEFORE
  # the download, so a failed one left no cache (and rollback's --from nothing).
  _c="$SB/.engines/cache/tensorfold-1.2.8-linux-x86_64"
  _csum="$(cat "$_c/tensorfold-1.2.8-linux-x86_64.tar.gz.sha256" 2>/dev/null || true)"
  mv "$T/tfrel/v1.2.8" "$T/tfrel/v1.2.8.gone"
  _o="$(eng -- install tensorfold --version 1.2.8)"
  check "a failed re-download keeps the verified offline cache, and leaves no partial" \
    '[[ -n "$_csum" && "$(cat "$_c/tensorfold-1.2.8-linux-x86_64.tar.gz.sha256" 2>/dev/null)" == "$_csum" && -f "$_c/tensorfold-1.2.8-linux-x86_64.tar.gz" && -z "$(ls -d "$SB/.engines/cache/"*.partial.* 2>/dev/null)" && "$(confv ENGINE_PIN_TENSORFOLD)" == 1.2.8@* ]]' "$_o / $(ls "$SB/.engines/cache" 2>&1)"
  mv "$T/tfrel/v1.2.8.gone" "$T/tfrel/v1.2.8"
  _o="$(eng -- install tensorfold --version 1.2.8)"
  check "…and a good reinstall replaces the cache by swap (verified first)" \
    '[[ "$_o" == *"verified: tensorfold-1.2.8-linux-x86_64.tar.gz"* && -f "$_c/tensorfold-1.2.8-linux-x86_64.tar.gz" && -z "$(ls -d "$SB/.engines/cache/"*.partial.* 2>/dev/null)" ]]' "$_o"
  printf 'x' >> "$T/tfrel/v1.3.0/tensorfold-1.3.0-linux-x86_64.tar.gz.sha256.sig"
  _o="$(eng -- install tensorfold --version 1.3.0)"
  check "a bad release signature is refused; the pin and the binary stay" \
    '[[ "$_o" == *"does NOT verify"* && "$(confv ENGINE_PIN_TENSORFOLD)" == 1.2.8@* && "$("$T/home/.local/bin/tensorfold" --version)" == "tensorfold 1.2.8" ]]' "$_o"
  _o="$(eng -- stage tensorfold --version 1.2.9 "$T/stage-tf")"
  rm -rf "$T/home/.local/opt/tensorfold-1.2.9-linux-x86_64" "$SB/.engines/cache"
  _n="$(grep -c curl-github "$T/calls.log")"
  cp "$REPO_DIR/scripts/backends/spark.env.example" "$SB/scripts/backends/spark.env"
  _o="$(eng OPENBEAST_OFFLINE=true OB_ENGINE_HOST_CLASS=spark -- install tensorfold --from "$T/stage-tf")"
  check "OFFLINE install tensorfold --from a staged folder (re-verified), no download" \
    '[[ "$(confv ENGINE_PIN_TENSORFOLD)" == 1.2.9@* && "$(grep -c curl-github "$T/calls.log")" == "$_n" ]]' "$_o"
  check "…on a Spark, spark.env TENSORFOLD_VERSION follows the pin (the cluster launchers read it)" \
    'grep -qx "TENSORFOLD_VERSION=1.2.9" "$SB/scripts/backends/spark.env"' "$(grep TENSORFOLD_VERSION "$SB/scripts/backends/spark.env")"
  rm -f "$SB/scripts/backends/spark.env"

  echo ""
  echo "Managed TensorFold on a stub rig"
  TPORT="$(_free_port)"
  cat > "$SB/openbeast.conf" <<EOF
INFERENCE_BACKEND=tensorfold
INFERENCE_URL=http://$_LO:$TPORT
INFERENCE_MANAGED=true
ENGINE_PROFILE=$T/prof/rigtf.env
EOF
  : > "$T/calls.log"
  _o="$(env -i "${BASE_ENV[@]}" DOCKER_STUB_STATE="$DST" OPENBEAST_SERVE_SCRIPT=serve-marker.sh OPENBEAST_LLAMA_LOAD_GRACE=20 \
          timeout 60 bash "$SB/start.sh" 2>&1 || true)"
  check "start.sh launches the native binary in the foreground and waits for {\"ok\": true}" \
    '[[ "$_o" == *"Starting TensorFold (engine-serve.sh)"* && "$_o" == *"TensorFold ready on http://$_LO:$TPORT"* ]]' "$(tail -n 12 <<< "$_o")"
  check "…serve args: verified dir, --no-update-check, --parallel from the profile" \
    'grep -E "tensorfold-native serve $T/ckpt-tf --no-update-check --name rig-model --host $_LO --port $TPORT --parallel 2" "$T/calls.log" >/dev/null' "$(cat "$T/calls.log")"
  # tensorfold-native 1.2.7 refuses `--drafter none` for every family before
  # it loads anything (checked on spark-1): the managed launch, like the
  # cluster launcher, passes no --drafter when the profile has none.
  check "…and no --drafter at all for a profile without one (native refuses \`none\`)" \
    '! grep "tensorfold-native serve" "$T/calls.log" | grep -q -- "--drafter"' "$(cat "$T/calls.log")"
  check "…and nothing of llama's ran" '! grep -qE "serve-marker|^(pkill|pgrep).*llama-server" "$T/calls.log"'
  # The profile keys the cluster launcher honours are not dropped by the
  # managed one: --kv-cache, the memory reserve, and TENSORFOLD_REQUIRES.
  _tfv="$("$T/home/.local/bin/tensorfold" --version | awk '{print $NF}')"
  printf 'BACKEND=tensorfold\nSOURCE=%s\nSERVED_MODEL_NAME=rig-model\nTENSOR_PARALLEL_SIZE=1\nTENSORFOLD_KV_CACHE=fp8\nTENSORFOLD_MEMORY_RESERVE_GIB=6.5\nTENSORFOLD_REQUIRES=%s\n' "$T/ckpt-tf" "$_tfv" > "$T/prof/rigtfkeys.env"
  printf 'BACKEND=tensorfold\nSOURCE=%s\nSERVED_MODEL_NAME=rig-model\nTENSOR_PARALLEL_SIZE=1\nTENSORFOLD_REQUIRES=9.9.9\n' "$T/ckpt-tf" > "$T/prof/rigtfreq.env"
  for _p in rigtfkeys rigtfreq; do
    python3 "$REPO_DIR/scripts/backends/pylib/model_fetch.py" --profile "$T/prof/$_p.env" >/dev/null 2>&1 || true
  done
  _o="$(env -i "${BASE_ENV[@]}" OPENBEAST_ENGINE_PROFILE="$T/prof/rigtfkeys.env" timeout 60 bash "$SB/scripts/engine-serve.sh" --print 2>&1 || true)"
  check "engine-serve.sh --print: --kv-cache and the memory reserve from the profile are in the command" \
    '[[ "$_o" == *"env TENSORFOLD_MEMORY_RESERVE_GIB=6.5 "*" serve "*"--kv-cache fp8"* ]]' "$_o"
  : > "$T/calls.log"
  _o="$(env -i "${BASE_ENV[@]}" OPENBEAST_ENGINE_PROFILE="$T/prof/rigtfreq.env" timeout 60 bash "$SB/scripts/engine-serve.sh" 2>&1; echo "rc=$?")"
  check "a profile with TENSORFOLD_REQUIRES of another release is refused, nothing is launched" \
    '[[ "$_o" == *"needs native TensorFold 9.9.9"* && "$_o" != *"rc=0" ]] && ! grep -q "tensorfold-native serve" "$T/calls.log"' "$_o / $(cat "$T/calls.log")"
  _o="$(env -i "${BASE_ENV[@]}" OPENBEAST_ENGINE_PROFILE="$T/prof/rigtfreq.env" timeout 60 bash "$SB/scripts/engine-serve.sh" --print 2>&1 || true)"
  check "…while --print only warns and still prints the command" '[[ "$_o" == *"needs native TensorFold 9.9.9"* && "$_o" == *" serve "* ]]' "$_o"
fi

# ════════════════════════════════════════════════════════════════════════════
echo ""
echo "Project Maya: reviewed commits, llama.cpp by commit, hash-locked packages, the gate"
# Maya "upstream": a setup.py with the two facts the adapter vets. Its
# llama.cpp: a repo with the ggml/ and gguf-py/ Maya builds against.
_PYLINE="$(sed -n 's/^_ENG_MAYA_PYPKG_LINE=.\(.*\).$/\1/p' "$REPO_DIR/scripts/engines/maya.sh")"
git init -q "$T/mllama"
( cd "$T/mllama" && mkdir -p ggml gguf-py && echo 'project(ggml)' > ggml/CMakeLists.txt && echo x > gguf-py/x \
  && git add -A && git commit -qm l1 )
ML="$(git -C "$T/mllama" rev-parse HEAD)"; git -C "$T/mllama" config uploadpack.allowAnySHA1InWant true
git init -q "$T/maya-up"
_mk_maya() { # _mk_maya <tag> <py-packages line>
  ( cd "$T/maya-up" && printf 'LLAMA_CPP_COMMIT = "%s"\n%s\n' "$ML" "$2" > setup.py \
    && echo 'print("maya")' > maya.py && git add -A && git commit -qm "$1" && git tag "$1" )
}
_mk_maya v9.9.9 "$_PYLINE"
MC1="$(git -C "$T/maya-up" rev-parse v9.9.9)"
_mk_maya v9.9.10 'PY_PACKAGES = ["numpy", "something-new"]'
MC2="$(git -C "$T/maya-up" rev-parse v9.9.10)"
git -C "$T/maya-up" config uploadpack.allowAnySHA1InWant true
printf '#!/bin/bash\nmkdir -p "$1/bin"\n' > "$T/bin/fake-venv"
printf '#!/bin/bash\necho "pip $*" >> %s/pip.log\nif [[ "$1" == download ]]; then while [[ $# -gt 0 ]]; do [[ "$1" == -d ]] && { mkdir -p "$2"; : > "$2/numpy-2.5.4-x.whl"; }; shift; done; fi\n' "$T" > "$T/bin/fake-pip"
chmod +x "$T/bin/fake-venv" "$T/bin/fake-pip"
MENV=(OB_ENGINE_MAYA_URL="file://$T/maya-up" OB_ENGINE_LLAMA_URL="file://$T/mllama" OB_ENGINE_MAYA_OPT="$T/opt"
      OB_ENGINE_MAYA_MKVENV="$T/bin/fake-venv" OB_ENGINE_MAYA_PIP="$T/bin/fake-pip"
      OB_ENGINE_MAYA_REVIEWED="$(printf 'v9.9.9\t%s\t%s\nv9.9.10\t%s\t%s' "$MC1" "$ML" "$MC2" "$ML")")
: > "$SB/openbeast.conf"; : > "$T/pip.log"
_o="$(eng "${MENV[@]}" -- install maya --version v1.2.3)"
check "an unreviewed Maya version is refused, and nothing is pinned" \
  '[[ "$_o" == *"not a reviewed version"* && -z "$(confv ENGINE_PIN_MAYA)" && ! -e "$T/opt/maya" ]]' "$_o"
_o="$(eng "${MENV[@]}" -- install maya --version v9.9.9)"
check "install maya v9.9.9: the reviewed commit, pinned tag@commit, linked active" \
  '[[ "$(confv ENGINE_PIN_MAYA)" == "v9.9.9@$MC1" && "$(git -C "$T/opt/maya" rev-parse HEAD)" == "$MC1" ]]' "$_o"
check "…llama.cpp checked out at the commit its setup.py pins (no archive zip)" \
  '[[ "$(git -C "$T/opt/maya-v9.9.9/third_party/llama.cpp" rev-parse HEAD)" == "$ML" && -f "$T/opt/maya-v9.9.9/third_party/llama.cpp/ggml/CMakeLists.txt" ]]'
check "…packages through pip --require-hashes from the committed lock, and Maya's stamp written" \
  'grep -q -- "install --require-hashes --no-deps --only-binary :all:.*-r $SB/scripts/engines/maya/requirements.lock" "$T/pip.log" && grep -qF "\"jsonschema>=4.18,<5\"]" "$T/opt/maya-v9.9.9/.venv/.strata-pip.json"' "$(cat "$T/pip.log")"
_o="$(eng "${MENV[@]}" -- list)"
check "…and list shows it installed and pinned" 'grep -E "^maya +v9\.9\.9 \(" <<< "$_o" >/dev/null' "$_o"
_o="$(eng "${MENV[@]}" -- install maya --version v9.9.10)"
check "a Maya whose setup.py changed its package list is refused; the pin stays" \
  '[[ "$_o" == *"changed its Python package list"* && "$(confv ENGINE_PIN_MAYA)" == "v9.9.9@$MC1" && ! -d "$T/opt/maya-v9.9.10" ]]' "$_o"
_o="$(eng "${MENV[@]}" -- install maya --version v9.9.9 --digest "$MC2")"
check "…and a --digest that contradicts the reviewed commit is refused" '[[ "$_o" == *"names another commit"* ]]' "$_o"
_o="$(eng "${MENV[@]}" -- stage maya --version v9.9.9 "$T/stage-maya")"
check "stage maya: both commits as bare repos, the locked wheels, a MANIFEST" \
  '[[ -d "$T/stage-maya/maya.git" && -d "$T/stage-maya/llama.cpp.git" && -f "$T/stage-maya/wheels/numpy-2.5.4-x.whl" ]] && grep -q "^COMMIT=$MC1$" "$T/stage-maya/MANIFEST" && grep -q "^LLAMA_COMMIT=$ML$" "$T/stage-maya/MANIFEST" && grep -q "pip download --require-hashes" "$T/pip.log"' "$_o"
: > "$T/pip.log"
_o="$(eng "${MENV[@]}" ENG_STAGE_PLATFORM=manylinux_2_28_x86_64 MAYA_STAGE_PYTHON=3.12 -- stage maya --version v9.9.9 "$T/stage-maya-rig")"
check "stage maya with the runbook's env form (ENG_STAGE_PLATFORM) downloads the rig's wheels, not this box's" \
  'grep -q -- "pip download .*--platform manylinux_2_28_x86_64 --python-version 3.12" "$T/pip.log"' "$(cat "$T/pip.log") / $_o"
: > "$T/pip.log"
_o="$(eng "${MENV[@]}" ENG_STAGE_PLATFORM=manylinux_2_28_x86_64 -- stage maya --version v9.9.9 --platform manylinux_2_28_aarch64 "$T/stage-maya-rig")"
check "…and --platform still wins over the env" 'grep -q -- "--platform manylinux_2_28_aarch64" "$T/pip.log"' "$(cat "$T/pip.log")"
rm -rf "$T/opt"; : > "$T/pip.log"
_o="$(eng "${MENV[@]}" OPENBEAST_OFFLINE=true OB_ENGINE_MAYA_URL=file:///nonexistent OB_ENGINE_LLAMA_URL=file:///nonexistent -- install maya --from "$T/stage-maya")"
check "OFFLINE install maya --from DIR: verified commits from the folder, wheels with --no-index" \
  '[[ "$(git -C "$T/opt/maya" rev-parse HEAD)" == "$MC1" ]] && grep -q -- "--no-index --find-links $T/stage-maya/wheels" "$T/pip.log"' "$_o"
# prepare.sh (review 2026-11-18): ~/.local/opt/maya is a symlink, and
# `find <symlink> -maxdepth 1` never looked inside it, so the config Maya
# wrote was never found and every prepare failed after the build.
mkdir -p "$T/w" "$T/opt/maya-v9.9.9/.venv/bin"
for _i in 1 2 3 4; do : > "$T/w/Huihui-GLM-5.3-Flash-abliterated-UD-Q2_K_XL-0000$_i-of-00004.gguf"; done
printf '#!/bin/bash\necho "{}" > "$PWD/maya-x.json"\n' > "$T/opt/maya-v9.9.9/.venv/bin/python"
chmod +x "$T/opt/maya-v9.9.9/.venv/bin/python"
_rc=0
_o="$(env -i "${BASE_ENV[@]}" "${MENV[@]}" OPENBEAST_WEIGHTS_DIR="$T/w" timeout 60 bash "$SB/scripts/engines/maya/prepare.sh" glm53-flash-abl-q2kxl 2>&1)" || _rc=$?
_rp="$(cd "$T/opt/maya-v9.9.9" && pwd -P)/maya-x.json"
check "prepare.sh through the ~/.local/opt/maya symlink finds maya-x.json and records its resolved path" \
  '[[ $_rc -eq 0 && -L "$T/opt/maya" && "$(cat "$SB/.engines/maya/glm53-flash-abl-q2kxl.config")" == "$_rp" ]]' "rc=$_rc $_o"
check "…and its 'Next' step names the profile's own SERVE_SCRIPT (the llama.cpp run on the same weights)" \
  '[[ "$_o" == *"engine-gate.sh maya --profile glm53-flash-abl-q2kxl --serve-script serve-glm53-flash-abl-q2kxl-big.sh"* ]]' "$_o"
_o="$(env -i "${BASE_ENV[@]}" "${MENV[@]}" OPENBEAST_WEIGHTS_DIR="$T/w" timeout 60 bash "$SB/scripts/engines/maya/prepare.sh" glm53-flash-abl-q2kxl --print 2>&1 || true)"
check "prepare.sh runs Maya's setup with update check AND model management off" \
  '[[ "$_o" == *"MAYA_UPDATE_CHECK=0"* && "$_o" == *"MAYA_MODEL_MANAGEMENT=0"* ]]' "$_o"
rm -f "$T/opt/maya-v9.9.9/maya-x.json" "$SB/.engines/maya/glm53-flash-abl-q2kxl.config"
# Reinstalling the active version swapped its directory out from under a
# running server (rm -rf, then mv). Refused while one runs from it.
( exec -a "python $T/opt/maya/maya.py --config x" sleep 60 ) & _mp=$!; _PIDS="$_PIDS $_mp"
sleep 0.3
_o="$(eng "${MENV[@]}" OPENBEAST_OFFLINE=true -- install maya --from "$T/stage-maya")"
check "reinstalling the active Maya while it runs is refused; its directory is untouched" \
  '[[ "$_o" == *"is running from"* && -f "$T/opt/maya-v9.9.9/maya.py" && -x "$T/opt/maya-v9.9.9/.venv/bin/python" ]]' "$_o"
kill "$_mp" 2>/dev/null || true; wait "$_mp" 2>/dev/null || true
_o="$(eng "${MENV[@]}" OPENBEAST_OFFLINE=true -- install maya --from "$T/stage-maya")"
check "…stopped, it reinstalls by rename: the new tree in place, no .old or .partial left" \
  '[[ "$(git -C "$T/opt/maya" rev-parse HEAD)" == "$MC1" && ! -x "$T/opt/maya-v9.9.9/.venv/bin/python" ]] && ! ls -d "$T"/opt/maya-v9.9.9.* >/dev/null 2>&1' "$_o / $(ls "$T/opt")"
_o="$(eng "${MENV[@]}" OPENBEAST_OFFLINE=true -- install maya --version v9.9.9)"
check "…and OFFLINE without --from refuses to download" '[[ "$_o" == *"OFFLINE=true — no download"* ]]' "$_o"
# A staged folder is data, not a reviewer: its MANIFEST cannot name an
# unreviewed commit, a path, or extra conf lines.
_mpin="$(confv ENGINE_PIN_MAYA)"
_evil() { # _evil <VERSION value> → $T/stage-evil, a copy of the good stage
  rm -rf "$T/stage-evil"; cp -R "$T/stage-maya" "$T/stage-evil"
  sedi "s|^VERSION=.*|VERSION=$1|; s|^COMMIT=.*|COMMIT=$MC2|" "$T/stage-evil/MANIFEST"
}
_evil v9.9.11
_o="$(eng "${MENV[@]}" OPENBEAST_OFFLINE=true -- install maya --from "$T/stage-evil")"
check "install --from a MANIFEST naming an unreviewed version + commit is refused (the folder is not --digest)" \
  '[[ "$_o" == *"not a reviewed version"* && "$_o" != *"because you named it"* && "$(confv ENGINE_PIN_MAYA)" == "$_mpin" && ! -e "$T/opt/maya-v9.9.11" ]]' "$_o"
_evil ../../victim
_o="$(eng "${MENV[@]}" OPENBEAST_OFFLINE=true -- install maya --from "$T/stage-evil" --digest "$MC2")"
check "…a VERSION with ../ in it is refused before any path is built, even with --digest" \
  '[[ "$_o" == *"not a Maya version"* && ! -e "$T/victim" && ! -e "$T/opt/victim" && ! -e "$T/opt/maya-.." && "$(confv ENGINE_PIN_MAYA)" == "$_mpin" ]]' "$_o / $(ls "$T" "$T/opt")"
_evil 'v9\\nBIND_HOST=0.0.0.0\\nX='
_o="$(eng "${MENV[@]}" OPENBEAST_OFFLINE=true -- install maya --from "$T/stage-evil" --digest "$MC2")"
check "…and a VERSION carrying \\n KEY= lines never reaches openbeast.conf" \
  '[[ "$_o" == *"not a Maya version"* ]] && ! grep -q "^BIND_HOST=" "$SB/openbeast.conf" && [[ "$(confv ENGINE_PIN_MAYA)" == "$_mpin" ]]' "$_o / $(cat "$SB/openbeast.conf")"
# The gate: no verdict, no use. The profile ships in scripts/engines/maya/profiles/.
printf 'LLAMA_API_KEY=sekrit-maya\n' > "$SB/openbeast.conf"; chmod 600 "$SB/openbeast.conf"
_o="$(eng "${MENV[@]}" -- use maya --profile glm53-flash-abl-q2kxl --force)"
check "use maya without a gate verdict is refused (even with --force), the conf untouched" \
  '[[ "$_o" == *"maya is gated: no measurement on file"* && "$(cat "$SB/openbeast.conf")" == "LLAMA_API_KEY=sekrit-maya" ]]' "$_o"
mkdir -p "$SB/.engines/gate"
_GG="$(sed -n 's/^GGUF=//p' "$SB/scripts/engines/maya/profiles/glm53-flash-abl-q2kxl.env")"
_verdict() { # _verdict <profile> <commit> [host] — a passing verdict bound to them
  "$PY" - "$SB/.engines/gate/maya.json" "$1" "$_GG" "$2" "${3:-}" <<'PY'
import json, platform, sys
out, prof, gguf, commit, host = sys.argv[1:6]
json.dump({"schema": "openbeast-engine-gate/1", "engine": "maya", "pass": True, "ratio": 1.62,
           "candidate_tps": 32.4, "baseline_tps": 20.0, "time": "t", "host": host or platform.node(),
           "bound": {"profile": prof, "gguf": gguf, "commit": commit}}, open(out, "w"))
PY
}
_verdict glm53-flash-abl-q2kxl "$MC1"
cp "$SB/scripts/engines/maya/profiles/glm53-flash-abl-q2kxl.env" "$T/prof/glm-other.env"
_o="$(eng "${MENV[@]}" -- use maya --profile "$T/prof/glm-other.env" --force --dry-run)"
check "a PASS for one profile does not admit another (the verdict is bound to what it measured)" \
  '[[ "$_o" == *"measured profile glm53-flash-abl-q2kxl, this would run glm-other"* && "$_o" != *"set   INFERENCE_BACKEND=maya"* ]]' "$_o"
_verdict glm53-flash-abl-q2kxl "$MC2"
_o="$(eng "${MENV[@]}" -- use maya --profile glm53-flash-abl-q2kxl --force --dry-run)"
check "…nor another Maya commit (an update, a --digest, a rollback is unmeasured)" \
  '[[ "$_o" == *"measured commit $MC2, this would run $MC1"* && "$_o" != *"set   INFERENCE_BACKEND=maya"* ]]' "$_o"
_verdict glm53-flash-abl-q2kxl "$MC1"
printf 'LLAMA_API_KEY=sekrit-maya\nENGINE_GATE_RATIO=2\n' > "$SB/openbeast.conf"
_o="$(eng "${MENV[@]}" -- use maya --profile glm53-flash-abl-q2kxl --force --dry-run)"
check "…and ENGINE_GATE_RATIO in openbeast.conf raises the bar for use (1.62x < 2x)" \
  '[[ "$_o" == *"needs 2.0x"* && "$_o" != *"unknown key"* && "$_o" != *"set   INFERENCE_BACKEND=maya"* ]]' "$_o"
printf 'LLAMA_API_KEY=sekrit-maya\n' > "$SB/openbeast.conf"
_o="$(eng "${MENV[@]}" -- use maya --profile glm53-flash-abl-q2kxl --force --dry-run)"
check "…with a passing verdict: the plan sets maya managed and prints the launch" \
  '[[ "$_o" == *"set   INFERENCE_BACKEND=maya"* && "$_o" == *"set   ENGINE_PROFILE=glm53-flash-abl-q2kxl"* && "$_o" == *"maya.py --config"* && "$_o" == *"MAYA_GLM_RAM_HEADROOM_GB=16"* ]]' "$_o"
check "…and the launch turns Maya's default-on model management off (no /api/pull, /api/delete)" \
  '[[ "$_o" == *"MAYA_MODEL_MANAGEMENT=0"* && "$_o" == *"MAYA_UPDATE_CHECK=0"* ]]' "$_o"
check "…and the key travels by environment only: never in the printed command" \
  '[[ "$_o" == *"MAYA_API_KEY=\<from\ LLAMA_API_KEY"* && "$_o" != *sekrit-maya* ]]' "$_o"
# The real launch: /usr/bin/env must not carry the key on its argv (it sat in
# /proc/<pid>/cmdline until env exec'd python); python gets it by environment.
mkdir -p "$T/envbin" "$T/opt/maya/.venv/bin" "$SB/.engines/maya"
printf '#!/bin/bash\nprintf "%%s\\n" "$@" > %s/env-argv\nexec /usr/bin/env "$@"\n' "$T" > "$T/envbin/env"
printf '#!/bin/bash\necho "MAYA_API_KEY=${MAYA_API_KEY:-unset}" > %s/maya-env\n' "$T" > "$T/opt/maya/.venv/bin/python"
chmod +x "$T/envbin/env" "$T/opt/maya/.venv/bin/python"
echo '{"host": "x", "port": 1, "model_management": true, "vision": {"enabled": true}}' > "$T/maya-prepared.json"; echo "$T/maya-prepared.json" > "$SB/.engines/maya/glm53-flash-abl-q2kxl.config"
rm -f "$SB/.run/maya-glm53-flash-abl-q2kxl.json"
env -i "${BASE_ENV[@]}" "${MENV[@]}" PATH="$T/envbin:$T/bin:$(dirname "$PY"):/usr/bin:/bin" REPO_DIR="$SB" \
  OPENBEAST_ENGINE_PROFILE=glm53-flash-abl-q2kxl LLAMA_API_KEY=sekrit-maya \
  bash -c 'source "$REPO_DIR/scripts/lib/engine.sh"; ob_engine_load maya; eng_maya_launch' >/dev/null 2>&1 || true
check "…and the real launch hands MAYA_API_KEY to python by environment, never on env's argv" \
  '[[ -s "$T/env-argv" ]] && grep -q "maya.py" "$T/env-argv" && ! grep -q sekrit "$T/env-argv" && grep -qx "MAYA_API_KEY=sekrit-maya" "$T/maya-env"' \
  "argv: $(tr '\n' ' ' < "$T/env-argv" 2>/dev/null) / $(cat "$T/maya-env" 2>/dev/null)"
check "…and its run config has model_management false and no vision block, whatever the prepared one said" \
  '"$PY" -c "import json,sys; c=json.load(open(sys.argv[1])); sys.exit(0 if c.get(\"model_management\") is False and \"vision\" not in c and \"api_key\" not in c else 1)" "$SB/.run/maya-glm53-flash-abl-q2kxl.json"' \
  "$(cat "$SB/.run/maya-glm53-flash-abl-q2kxl.json" 2>/dev/null)"
_o="$(env -i "${BASE_ENV[@]}" REPO_DIR="$SB" bash -c 'source "$REPO_DIR/scripts/lib/memscope.sh"; source "$REPO_DIR/scripts/lib/engine.sh"; ob_engine_load maya; ob_mem_scope "$(eng_maya_scope_file glm53-flash-abl-q2kxl)" rig 127926272 75')"
check "the Maya profile asks start.sh for the same rig-only 90% / memlock scope as llama.cpp's big mode" \
  '[[ "$_o" == "90 infinity profile:glm53-flash-abl-q2kxl.env" ]]' "$_o"
check "no awk in an adapter uses a {n} interval (mawk 1.3.4-20200120 reads it literally)" \
  '! grep -nE "awk.*~ /[^/]*\{[0-9]+(,[0-9]*)?\}" "$REPO_DIR"/scripts/engines/*.sh "$REPO_DIR"/scripts/lib/engine.sh'
rm -f "$SB/.engines/gate/maya.json"; : > "$SB/openbeast.conf"

# ════════════════════════════════════════════════════════════════════════════
echo ""
echo "INFERENCE_BACKEND=llama: the launch path is unchanged"
: > "$SB/openbeast.conf"; : > "$T/calls.log"; : > "$DST/calls.log"
_o="$(env -i "${BASE_ENV[@]}" DOCKER_STUB_STATE="$DST" OPENBEAST_SERVE_SCRIPT=serve-marker.sh OPENBEAST_LLAMA_LOAD_GRACE=5 OPENBEAST_MODEL_ROLLBACK=false \
        timeout 60 bash "$SB/start.sh" 2>&1 || true)"
check "start.sh runs the serve script, prints the llama.cpp lines it always did" \
  '[[ "$_o" == *"Starting llama.cpp server (serve-marker.sh)..."* ]] && grep -q "serve-marker" "$T/calls.log"' "$(tail -n 8 <<< "$_o")"
check "…never touches engine-serve.sh or runs a container" '[[ "$_o" != *engine-serve* ]] && ! grep -qE "docker (run|stop|pull)" "$DST/calls.log"' "$(cat "$DST/calls.log")"
# A rig-only big profile is refused in EVERY launch mode, not only under
# start.sh -d's systemd scope: here a FOREGROUND start (no scope at all).
{ printf '#!/bin/bash\n# openbeast-scope: mem-limit-pct=90 memlock=infinity host-class=rig min-mem-gib=118\n'
  printf 'echo "serve-big-marker $0" >> "%s/calls.log"\nexit 7\n' "$T"; } > "$SB/scripts/serve-big-marker.sh"
chmod +x "$SB/scripts/serve-big-marker.sh"
printf 'MemTotal:       127926272 kB\n' > "$T/meminfo-rig"; printf 'MemTotal:       65000000 kB\n' > "$T/meminfo-64"
_big() { : > "$T/calls.log"; env -i "${BASE_ENV[@]}" DOCKER_STUB_STATE="$DST" OPENBEAST_SERVE_SCRIPT=serve-big-marker.sh \
  OPENBEAST_LLAMA_LOAD_GRACE=5 OPENBEAST_MODEL_ROLLBACK=false "$@" timeout 60 bash "$SB/start.sh" 2>&1 || true; }
_o="$(_big OB_ENGINE_HOST_CLASS=spark OB_MEMINFO="$T/meminfo-rig")"
check "foreground start.sh refuses a rig-only scope profile on a Spark, before any load" \
  '[[ "$_o" == *"rig-only profile"*"Nothing was started"* ]] && ! grep -q serve-big-marker "$T/calls.log"' "$(tail -n 5 <<< "$_o")"
_o="$(_big OB_MEMINFO="$T/meminfo-64")"
check "…and on a 64 GB rig (min-mem-gib=118)" \
  '[[ "$_o" == *"at least 118 GiB"*"Nothing was started"* ]] && ! grep -q serve-big-marker "$T/calls.log"' "$(tail -n 5 <<< "$_o")"
_o="$(_big OB_MEMINFO="$T/meminfo-rig")"
check "…on the rig it launches, and says a foreground start has no memory cap" \
  '[[ "$_o" == *"runs WITHOUT a memory cap"* ]] && grep -q serve-big-marker "$T/calls.log"' "$(tail -n 8 <<< "$_o")"
_hooks="$(grep -c 'engine-plane hook' "$REPO_DIR/start.sh")"
_lp="$(awk '/^wait_llama_health\(\) \{/,/^}/' "$REPO_DIR/start.sh" | grep -c '${_OB_READY_FN:-ob_llama_ready}')"
check "start.sh: the hooks are delimited, and wait_llama_health falls back to ob_llama_ready itself" \
  '[[ "$_hooks" -ge 5 && "$_lp" == 2 ]] && ! grep -n "_OB_READY_FN=" "$REPO_DIR/start.sh" | grep -v "engine-plane\|ob_backend_ready" | grep -q .' "hooks=$_hooks lp=$_lp"

echo ""
echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
