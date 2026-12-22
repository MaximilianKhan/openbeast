#!/usr/bin/env bash
# OpenBeast frontends next to OpenCode: Goose, Qwen Code, omp, Aider.
# Usually called through scripts/frontends/<name>.sh; docs/FRONTENDS.md.
#
#   frontend.sh <name> install [--from FILE|DIR]   pinned version, hash-checked
#   frontend.sh <name> configure [flags]           isolated config from the rig
#                                                  (frontends.py configure --help)
#   frontend.sh <name> run [args...]               the frontend, offline switches set
#   frontend.sh <name> oneshot "prompt"            one non-interactive task
#   frontend.sh <name> verify                      binary, config, rig, tool server
#   frontend.sh <name> phone-home                  every outbound call + its switch
#
#   OB_FRONTEND_APP   install dir   (default ~/.openbeast-client/frontends/<name>/app)
#   OB_FRONTEND_HOME  config home   (default ~/.openbeast-client/frontends/<name>)
#
# Offline installs: download the pinned file on a connected machine (the URL
# and hash are in `frontends.py pins <name>`), carry it over, and pass --from.
# Nothing here asks for a key on argv; the key is read at run time by the
# config home's key.sh (frontends.py says where it comes from).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${OPENBEAST_PYTHON:-python3}"
NAME="${1:-}"; shift || true
CMD="${1:-help}"; shift || true
ARGS=("$@")
case "$NAME" in goose|qwen-code|omp|aider) ;; *)
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;; esac

BASE="${HOME}/.openbeast-client/frontends/${NAME}"
APP="${OB_FRONTEND_APP:-$BASE/app}"
FHOME="${OB_FRONTEND_HOME:-$BASE}"

pin() { "$PY" "$HERE/frontends.py" pins "$NAME" | "$PY" -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1], {}, {'d': d}))" "$1"; }
sha256() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }
say() { printf '%s\n' "$*"; }
die() { printf '  ✗ %s\n' "$*" >&2; exit 1; }

bin_path() {
  case "$NAME" in
    goose) echo "$APP/bin/goose" ;;
    qwen-code) echo "$APP/node_modules/.bin/qwen" ;;
    omp) echo "$APP/bin/omp" ;;
    aider) echo "$APP/bin/aider" ;;
  esac
}

# ── install ──────────────────────────────────────────────────────────────────
fetch_checked() {   # url dest sha256 [from]
  local url="$1" dest="$2" want="$3" from="${4:-}"
  if [ -n "$from" ]; then cp "$from" "$dest.part"
  else curl -fsSL --connect-timeout 10 --max-time 900 "$url" -o "$dest.part"; fi
  local got; got="$(sha256 "$dest.part")"
  [ "$got" = "$want" ] || { rm -f "$dest.part"; die "sha256 mismatch for $(basename "$dest"): want $want, got $got"; }
  mv -f "$dest.part" "$dest"
}

install_goose() {
  local os arch triple
  os="$(uname -s)"; arch="$(uname -m)"
  case "$arch" in arm64|aarch64) arch=aarch64 ;; x86_64|amd64) arch=x86_64 ;; *) die "unsupported arch $arch" ;; esac
  case "$os" in Darwin) triple="$arch-apple-darwin" ;; Linux) triple="$arch-unknown-linux-gnu" ;; *) die "unsupported OS $os" ;; esac
  local ver want url
  ver="$(pin "d['version']")"; want="$(pin "d['sha256']['$triple']")"
  url="https://github.com/$(pin "d['repo']")/releases/download/v$ver/goose-$triple.tar.bz2"
  mkdir -p "$APP/bin"
  fetch_checked "$url" "$APP/goose.tar.bz2" "$want" "${FROM:-}"
  tar xjf "$APP/goose.tar.bz2" -C "$APP/bin" ./goose
  rm -f "$APP/goose.tar.bz2"
}

install_qwen() {
  command -v npm >/dev/null || die "npm (Node >= 22) is required for Qwen Code"
  local spec tgz want
  spec="$(pin "d['package']")@$(pin "d['version']")"; want="$(pin "d['integrity']")"
  mkdir -p "$APP"
  if [ -n "${FROM:-}" ]; then
    # an `npm pack` tarball carried over: check its sha512 before npm sees it
    tgz="$FROM"
    local got; got="sha512-$(openssl dgst -sha512 -binary "$tgz" | openssl base64 -A)"
    [ "$got" = "$want" ] || die "integrity mismatch for $tgz"
    spec="$tgz"
  fi
  # --ignore-scripts: the package ships none today; this keeps it that way.
  npm install --prefix "$APP" --ignore-scripts --no-audit --no-fund --no-update-notifier "$spec" >/dev/null
  local lock_int
  lock_int="$("$PY" -c "import json,sys; print(json.load(open(sys.argv[1]))['packages']['node_modules/@qwen-code/qwen-code'].get('integrity',''))" "$APP/package-lock.json" 2>/dev/null || true)"
  [ -z "${FROM:-}" ] && { [ "$lock_int" = "$want" ] || die "npm installed integrity $lock_int, pinned $want"; }
  return 0
}

install_omp() {
  local os arch target want url
  os="$(uname -s)"; arch="$(uname -m)"
  case "$os" in Darwin) os=darwin ;; Linux) os=linux ;; *) die "unsupported OS $os" ;; esac
  case "$arch" in arm64|aarch64) arch=arm64 ;; x86_64|amd64) arch=x64 ;; *) die "unsupported arch $arch" ;; esac
  target="$os-$arch"
  want="$(pin "d['sha256']['$target']")"; url="$(pin "d['url']")"; url="${url/\{target\}/$target}"
  mkdir -p "$APP/bin"
  fetch_checked "$url" "$APP/bin/omp" "$want" "${FROM:-}"
  chmod +x "$APP/bin/omp"
}

install_aider() {
  command -v uv >/dev/null || die "uv is required for Aider (https://docs.astral.sh/uv/)"
  local ver py; ver="$(pin "d['version']")"; py="$(pin "d['python']")"
  local extra=()
  [ -n "${FROM:-}" ] && extra=(--offline --no-index --find-links "$FROM")
  mkdir -p "$APP"
  UV_TOOL_DIR="$APP/tools" UV_TOOL_BIN_DIR="$APP/bin" \
    uv tool install --force --python "$py" ${extra[@]+"${extra[@]}"} "aider-chat==$ver" >/dev/null
}

cmd_install() {
  FROM=""
  while [ $# -gt 0 ]; do case "$1" in --from) FROM="$2"; shift 2 ;; *) die "unknown flag $1" ;; esac; done
  case "$NAME" in goose) install_goose ;; qwen-code) install_qwen ;; omp) install_omp ;; aider) install_aider ;; esac
  say "  ✓ $NAME $(pin "d['version']") installed in $APP"
}

# ── run / oneshot ────────────────────────────────────────────────────────────
state() { "$PY" -c "import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2], {}, {'d': d}))" "$FHOME/frontend.json" "$1"; }

# A frontend starts from a SCRUBBED environment: only the variables below,
# plus what run-env.sh sets. omp (and Goose, to a lesser degree) pick up any
# provider credential they find in the environment (HF_TOKEN, OPENAI_API_KEY,
# ANTHROPIC_API_KEY, ... over 100 names in omp 19.7) and can route a prompt to
# that hosted provider. Seen on this spike: omp run without --model sent the
# prompt to Hugging Face Inference Providers with the shell's HF_TOKEN. So no
# inherited credential reaches a frontend. OB_FRONTEND_KEEP_ENV=1 opts out.
KEEP_VARS="HOME PATH USER LOGNAME SHELL TERM COLORTERM TERM_PROGRAM LANG LC_ALL LC_CTYPE TZ TMPDIR EDITOR VISUAL XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME XDG_RUNTIME_DIR NO_COLOR"
load_env() {
  [ -f "$FHOME/run-env.sh" ] || die "not configured: $0 configure"
  if [ "${OB_FRONTEND_KEEP_ENV:-0}" != 1 ]; then
    local v keep=()
    for v in $KEEP_VARS; do [ -n "${!v+x}" ] && keep+=("$v=${!v}"); done
    # re-exec this script under env -i once, with the allowlist only
    if [ -z "${OB_FRONTEND_SCRUBBED:-}" ]; then
      exec env -i "${keep[@]}" OB_FRONTEND_SCRUBBED=1 OB_FRONTEND_APP="$APP" OB_FRONTEND_HOME="$FHOME" \
        OPENBEAST_PYTHON="$PY" bash "$0" "$NAME" "$CMD" "${ARGS[@]+"${ARGS[@]}"}"
    fi
  fi
  # shellcheck disable=SC1091
  . "$FHOME/run-env.sh"
}

default_args() { state "' '.join(__import__('shlex').quote(x) for x in d['default_args'])"; }

cmd_run() {
  local bin; bin="$(bin_path)"; [ -x "$bin" ] || die "$NAME is not installed: $0 install"
  load_env
  eval "set -- $(default_args) \"\$@\""
  exec "$bin" "$@"
}

cmd_oneshot() {
  # shellcheck disable=SC2034  # used inside the eval'd command lines below
  local prompt="${1:?oneshot needs a prompt}"; shift || true
  local bin; bin="$(bin_path)"; [ -x "$bin" ] || die "$NAME is not installed: $0 install"
  load_env
  local da; da="$(default_args)"
  # A one-shot reads no stdin: omp (and Aider) read piped stdin to EOF before
  # starting, so an inherited open pipe hangs them ("phase: readPipedInput").
  exec </dev/null
  case "$NAME" in
    goose) eval "exec \"\$bin\" run --no-session --quiet --max-turns 8 -t \"\$prompt\" \"\$@\"" ;;
    qwen-code) eval "exec \"\$bin\" -p \"\$prompt\" --approval-mode yolo --max-session-turns 8 \"\$@\"" ;;
    omp) eval "exec \"\$bin\" $da -p --approval-mode yolo --no-session \"\$prompt\" \"\$@\"" ;;
    aider) eval "exec \"\$bin\" $da --yes-always --no-pretty --no-stream --message \"\$prompt\" \"\$@\"" ;;
  esac
}

# ── verify ───────────────────────────────────────────────────────────────────
cmd_verify() {
  local ok=1 bin; bin="$(bin_path)"
  if [ -x "$bin" ]; then
    local v; v="$(. "$FHOME/run-env.sh" 2>/dev/null; "$bin" --version 2>&1 </dev/null | head -1 || true)"
    case "$v" in *"$(pin "d['version']")"*) say "  ✓ $NAME binary $v" ;;
      *) say "  ! $NAME binary answers '$v', pinned $(pin "d['version']")"; ok=0 ;; esac
  else say "  ✗ $NAME not installed ($bin)"; ok=0; fi
  [ -f "$FHOME/frontend.json" ] || die "not configured: $0 configure"
  "$PY" "$HERE/verify.py" "$FHOME" || ok=0
  [ $ok -eq 1 ] && say "  ✓ $NAME ready" || { say "  ✗ $NAME not ready (above)"; return 1; }
}

case "$CMD" in
  install) cmd_install "$@" ;;
  configure) exec "$PY" "$HERE/frontends.py" configure "$NAME" --home "$FHOME" "$@" ;;
  run) cmd_run "$@" ;;
  oneshot) cmd_oneshot "$@" ;;
  verify) cmd_verify ;;
  phone-home) exec "$PY" "$HERE/frontends.py" phone-home "$NAME" "$@" ;;
  path) bin_path ;;
  *) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
