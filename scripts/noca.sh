#!/usr/bin/env bash
# beast-noca — NVIDIA NOCA (computer-use agent) on OpenBeast's own models.
#
# NOCA (https://github.com/NVIDIA/NOCA, Apache-2.0) runs a planner and
# executor agents in an NVIDIA OpenShell sandbox on this machine (the
# "operator"); they drive a desktop, a browser and a terminal on a separate
# target VM. Its model router (:8090, fixed) forwards the agent's model calls.
# This wrapper points that router at OpenBeast's beast-gate with a device key
# of its own, so every model call runs on our hardware, is audited per device,
# and the key never enters the sandbox or the VM. docs/BEAST_NOCA.md.
#
#   scripts/noca.sh doctor                   what is missing, what the gate serves, whether it takes images
#   scripts/noca.sh install [--run]          pinned NOCA CLI (sha256 from scripts/noca/pins.json); cosign + multipass
#   scripts/noca.sh key --api-key-stdin      store the beast-gate device key for NOCA (0600)
#   scripts/noca.sh routes [--run] [--planning M] [--general M]
#                                            router provider "openbeast" → the active rig's gate; noca/planning, noca/general
#   scripts/noca.sh up [--run]               Docker engine, gateway, router, target VM, sandbox "openbeast", link, probe
#   scripts/noca.sh run "<task>" [--task-id ID] [--no-wait]
#                                            exit 3: waiting for you; 4: paused, nothing open;
#                                            5: state unreadable NOCA_UNKNOWN_LIMIT polls in a row (12)
#   scripts/noca.sh status [--task-id ID]    gateway, router, VM, sandbox (and one task)
#   scripts/noca.sh result|events|feedback|stop|resume --task-id ID
#   scripts/noca.sh respond --task-id ID --request-id R (--approve | --deny | --message TEXT)
#   scripts/noca.sh view                     the target VM's desktop (noVNC) details
#   scripts/noca.sh down [--run]             stop router, gateway, VM (and Docker Desktop if this started it)
#   scripts/noca.sh uninstall [--run]        down, then destroy the sandbox and the VM, remove the CLI
#   scripts/noca.sh exec -- <noca args>      the pinned noca with this wrapper's environment
#
# Changing commands (install, routes, up, down, uninstall) print their plan
# and change nothing unless --run is given.
#
# Environment (all optional):
#   OB_NOCA_HOME          state + pinned CLI       (~/.openbeast-client/noca)
#   NOCA_KEY_FILE         beast-gate device key    (~/.config/openbeast/noca-gate.key)
#   NOCA_GATE_URL         gate origin              (from ~/.openbeast-client.env: the active rig)
#   NOCA_PLANNING_MODEL   noca/planning model      (the rig's served model)
#   NOCA_GENERAL_MODEL    noca/general model       (same; must accept images)
#   NOCA_SANDBOX          sandbox name             (openbeast)
#   NOCA_BIN              a noca binary to use instead of the pinned one
#   NOCA_RELEASE_BASE     release download base    (pins.json)
#   DOCKER_HOST           Docker socket            (Docker Desktop's, else Colima's, else /var/run)
#
# Bash 3.2-compatible (stock macOS): no associative arrays, no ${x,,}.
set -euo pipefail

_self="$0"
while [ -L "$_self" ]; do
  _t="$(readlink "$_self")"
  case "$_t" in /*) _self="$_t" ;; *) _self="$(dirname "$_self")/$_t" ;; esac
done
REPO="$(cd "$(dirname "$_self")/.." && pwd)"
PINS="$REPO/scripts/noca/pins.json"
# shellcheck source=lib/curl_auth.sh
. "$REPO/scripts/lib/curl_auth.sh"

OB_NOCA_HOME="${OB_NOCA_HOME:-$HOME/.openbeast-client/noca}"
NOCA_KEY_FILE="${NOCA_KEY_FILE:-$HOME/.config/openbeast/noca-gate.key}"
NOCA_SANDBOX="${NOCA_SANDBOX:-openbeast}"
CLIENT_ENV="${OB_CLIENT_ENV:-$HOME/.openbeast-client.env}"
STATE="$OB_NOCA_HOME/state"
KEY_ENV=OPENBEAST_NOCA_GATE_KEY      # the router reads the gate key from this variable
PROVIDER=openbeast
PY="$(command -v python3 || echo python3)"

say()  { printf '%s\n' "$*"; }
ok()   { printf '  \342\234\223 %s\n' "$*"; }
bad()  { printf '  \342\234\227 %s\n' "$*"; }
warn() { printf '  ! %s\n' "$*"; }
die()  { printf 'beast-noca: %s\n' "$*" >&2; exit 1; }

pin() { "$PY" -c 'import json,sys
d=json.load(open(sys.argv[1]))["noca"]
for k in sys.argv[2].split("."):
    d=d[k]
print(d)' "$PINS" "$1"; }

NOCA_VERSION="$(pin version)"
NOCA_TAG="$(pin tag)"
NOCA_RELEASE_BASE="${NOCA_RELEASE_BASE:-$(pin release_base)}"
NOCA_BIN="${NOCA_BIN:-$OB_NOCA_HOME/bin/noca}"

# ---- state file: KEY=value lines, ours only ----
state_get() { [ -f "$STATE" ] && sed -n "s/^$1=//p" "$STATE" | tail -1 || true; }
state_set() {
  mkdir -p "$OB_NOCA_HOME"
  { [ -f "$STATE" ] && grep -v "^$1=" "$STATE" || true; printf '%s=%s\n' "$1" "$2"; } > "$STATE.tmp"
  mv "$STATE.tmp" "$STATE"
}
state_del() { [ -f "$STATE" ] || return 0; grep -v "^$1=" "$STATE" > "$STATE.tmp" || true; mv "$STATE.tmp" "$STATE"; }

# ---- platform ----
platform() {
  local os arch
  os="$(uname -s)"; arch="$(uname -m)"
  case "$os" in Darwin) os=darwin ;; Linux) os=linux ;; *) os=unsupported ;; esac
  case "$arch" in arm64|aarch64) arch=arm64 ;; x86_64|amd64) arch=amd64 ;; esac
  printf '%s_%s\n' "$os" "$arch"
}

# Colima first: it is what NOCA's macOS quickstart uses, and an old Docker
# Desktop engine (20.10, seen 2026-12-20) fails OpenShell's sandbox staging
# with "getent unable to find entry 10002:10002" (BoundaryConfigWriteFailed).
COLIMA_SOCK="$HOME/.colima/default/docker.sock"
DESKTOP_SOCK="$HOME/.docker/run/docker.sock"
docker_host() {
  if [ -n "${DOCKER_HOST:-}" ]; then printf '%s\n' "$DOCKER_HOST"; return; fi
  if [ -S "$COLIMA_SOCK" ] || command -v colima >/dev/null 2>&1; then printf 'unix://%s\n' "$COLIMA_SOCK"; return; fi
  if [ -S "$DESKTOP_SOCK" ]; then printf 'unix://%s\n' "$DESKTOP_SOCK"; return; fi
  printf 'unix:///var/run/docker.sock\n'
}
# OpenShell needs a current engine; 20.10 broke sandbox staging (above).
docker_engine_major() { DOCKER_HOST="$(docker_host)" docker version --format '{{.Server.Version}}' 2>/dev/null | cut -d. -f1; }

cosign_bin() {
  local c
  if [ -n "${NOCA_COSIGN_BIN:-}" ]; then printf '%s\n' "$NOCA_COSIGN_BIN"; return; fi
  for c in /usr/bin/cosign /usr/local/bin/cosign /opt/homebrew/bin/cosign; do
    [ -x "$c" ] && { printf '%s\n' "$c"; return; }
  done
  return 1
}

# The pinned noca, with the Docker socket and cosign it needs.
_noca() {
  [ -x "$NOCA_BIN" ] || die "no noca at $NOCA_BIN — scripts/noca.sh install --run"
  local cb; cb="$(cosign_bin || true)"
  DOCKER_HOST="$(docker_host)" NOCA_COSIGN_BIN="${cb:-}" "$NOCA_BIN" "$@"
}

RUN=0
# do_or_say <description> -- <command…>: run it under --run, else print it.
do_or_say() {
  local what="$1"; shift; [ "$1" = "--" ] && shift
  if [ "$RUN" -eq 1 ]; then
    say "  → $what"
    "$@"
  else
    say "  would: $what"
  fi
}

# ---- the gate ----
gate_url() {
  local u="${NOCA_GATE_URL:-}"
  if [ -z "$u" ] && [ -f "$CLIENT_ENV" ]; then
    u="$(sed -n "s/^OPENBEAST_AGENT_INFERENCE_URL=//p" "$CLIENT_ENV" | tail -1 | tr -d "'\"")"
  fi
  u="${u%/}"; u="${u%/v1}"; u="${u%/}"
  printf '%s\n' "$u"
}

read_key() {
  [ -f "$NOCA_KEY_FILE" ] || return 1
  local k; k="$(head -n1 "$NOCA_KEY_FILE" | tr -d '[:space:]')"
  [ -n "$k" ] || return 1
  printf '%s' "$k"
}

key_mode_ok() {
  local m
  m="$(stat -c '%a' "$NOCA_KEY_FILE" 2>/dev/null || stat -f '%Lp' "$NOCA_KEY_FILE" 2>/dev/null || echo '?')"
  [ "$m" = 600 ] || [ "$m" = 400 ]
}

served_models() {   # one id per line, or nothing
  local g k; g="$(gate_url)"; k="$(read_key || true)"
  [ -n "$g" ] || return 0
  ob_curl_bearer "$k" -s -m 10 "$g/v1/models" 2>/dev/null | "$PY" -c '
import json,sys
try:
    for m in json.load(sys.stdin).get("data", []):
        if isinstance(m, dict) and m.get("id"): print(m["id"])
except Exception:
    pass' || true
}

# A 64x32 PNG (black block left, red block right) the model must describe.
probe_png_b64() { "$PY" - <<'EOF'
import base64, struct, zlib
W, H = 64, 32
raw = b""
for y in range(H):
    raw += b"\x00"
    for x in range(W):
        if 4 <= x < 28 and 8 <= y < 24: raw += b"\x00\x00\x00"
        elif 36 <= x < 60 and 8 <= y < 24: raw += b"\xdc\x14\x14"
        else: raw += b"\xff\xff\xff"
def c(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
png = b"\x89PNG\r\n\x1a\n" + c(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) + c(b"IDAT", zlib.compress(raw)) + c(b"IEND", b"")
print(base64.b64encode(png).decode())
EOF
}

# vision_probe <model>: prints "yes", "no: <reason>" or "unknown: <reason>"
vision_probe() {
  local m="$1" g k body out
  g="$(gate_url)"; k="$(read_key || true)"
  body="$("$PY" -c 'import json,sys
print(json.dumps({"model": sys.argv[1], "max_tokens": 200,
  "chat_template_kwargs": {"enable_thinking": False},
  "messages": [{"role": "user", "content": [
    {"type": "text", "text": "What colour is the shape on the right? One word."},
    {"type": "image_url", "image_url": {"url": "data:image/png;base64," + sys.argv[2]}}]}]}))' "$m" "$(probe_png_b64)")"
  out="$(printf '%s' "$body" | ob_curl_bearer "$k" -s -m 120 -H 'Content-Type: application/json' -d @- "$g/v1/chat/completions" 2>/dev/null || true)"
  printf '%s' "$out" | "$PY" -c '
import json,sys
raw = sys.stdin.read()
try:
    d = json.loads(raw)
except Exception:
    print("unknown: no JSON answer from the gate"); raise SystemExit
if "choices" in d:
    msg = d["choices"][0].get("message") or {}
    text = (msg.get("content") or "") + " " + (msg.get("reasoning_content") or "")
    print("yes" if "red" in text.lower() else "unknown: answered without naming the colour")
else:
    e = (d.get("error") or {}).get("message") or str(d)[:160]
    print("no: " + e[:160])'
}

# agent_image_check: the local agent image's RepoDigests against the pins
# (the index digest, or the arm64/amd64 one: which of them docker records
# depends on how the image was pulled). A WARN, never a failure: NOCA
# verifies the image signature itself; this catches a validly signed re-tag
# or a stale cached image under the same tag.
agent_image_check() {
  local repo ref digests d want_i want_a want_x
  repo="$(pin agent_image.repository)"; ref="$repo:$NOCA_TAG"
  want_i="$(pin agent_image.digest)"; want_a="$(pin agent_image.arm64)"; want_x="$(pin agent_image.amd64)"
  digests="$(DOCKER_HOST="$(docker_host)" docker image inspect --format '{{join .RepoDigests " "}}' "$ref" 2>/dev/null || true)"
  if [ -z "$digests" ]; then
    say "  · agent image $ref not in the local engine yet (up pulls it; the pin is ${want_i#sha256:})"
    return 0
  fi
  for d in $digests; do
    case "${d##*@}" in "$want_i"|"$want_a"|"$want_x") ok "agent image $ref matches the pinned digest (${d##*@})"; return 0 ;; esac
  done
  warn "agent image $ref is $(printf '%s' "$digests" | sed 's/[^ ]*@//g'), not the digest pinned in scripts/noca/pins.json — remove it (docker image rm $ref) and let up pull it again, or update the pins on purpose"
}

# openshell_check: the OpenShell version, when NOCA or an openshell binary
# reports one, against pins.json. A WARN on a mismatch; unknown is a note.
openshell_check() {
  local want v=""
  want="$(pin openshell)"
  if [ -x "$NOCA_BIN" ]; then
    v="$("$NOCA_BIN" version 2>/dev/null | grep -i openshell | grep -Eo 'v?[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)"
  fi
  if [ -z "$v" ] && command -v openshell >/dev/null 2>&1; then
    v="$(openshell --version 2>/dev/null | grep -Eo 'v?[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)"
  fi
  if [ -z "$v" ]; then say "  · OpenShell version not reported here (the pin is $want)"; return 0; fi
  if [ "v${v#v}" = "v${want#v}" ]; then ok "OpenShell v${v#v} (pinned)"
  else warn "OpenShell v${v#v} is not the pinned $want (scripts/noca/pins.json): the CLI, the controllers and the agent image must come from one release"; fi
}

# ---- commands ----
cmd_doctor() {
  local fails=0 p v k g ids m vp
  say "beast-noca doctor (NOCA $NOCA_TAG)"
  p="$(platform)"
  case "$p" in
    darwin_arm64|linux_arm64|linux_amd64) ok "operator platform: $p" ;;
    *) bad "operator platform $p is not supported (macOS arm64, Linux amd64/arm64)"; fails=$((fails+1)) ;;
  esac
  if [ "${p%%_*}" = linux ]; then
    warn "a Linux operator cannot deploy NOCA's controllers to a Linux target yet (NOCA v0.0.1); use a Mac operator for managed VMs"
  fi
  if [ -x "$NOCA_BIN" ]; then
    v="$("$NOCA_BIN" version 2>/dev/null | head -1 || true)"
    case "$v" in *"$NOCA_VERSION"*) ok "noca: $v ($NOCA_BIN)" ;;
      *) bad "noca at $NOCA_BIN says '${v:-nothing}', the pin is $NOCA_VERSION — scripts/noca.sh install --run"; fails=$((fails+1)) ;; esac
  else
    bad "noca not installed — scripts/noca.sh install --run"; fails=$((fails+1))
  fi
  if command -v docker >/dev/null 2>&1 && [ "$(DOCKER_HOST="$(docker_host)" docker info --format '{{.OSType}}' 2>/dev/null || true)" = linux ]; then
    local maj; maj="$(docker_engine_major || true)"
    if [ -n "$maj" ] && [ "$maj" -lt 23 ] 2>/dev/null; then
      bad "Docker engine $maj.x at $(docker_host) is too old for OpenShell (sandbox staging fails): use Colima (brew install colima) or update Docker"; fails=$((fails+1))
    else ok "Docker engine${maj:+ $maj.x}: $(docker_host)"; fi
    agent_image_check
  else
    bad "no Linux Docker engine at $(docker_host) — scripts/noca.sh up --run starts Docker Desktop on a Mac"; fails=$((fails+1))
  fi
  openshell_check
  if cosign_bin >/dev/null; then ok "cosign: $(cosign_bin)"; else bad "cosign not found (NOCA checks /usr/bin, /usr/local/bin, /opt/homebrew/bin) — install --run"; fails=$((fails+1)); fi
  if command -v multipass >/dev/null 2>&1 && multipass version >/dev/null 2>&1; then ok "multipass: $(multipass version 2>/dev/null | head -1)"; else bad "multipass missing or its daemon is down — install --run"; fails=$((fails+1)); fi
  if command -v lsof >/dev/null 2>&1; then
    # lsof exits 1 when nothing listens: that is the good case, not an error
    local who; who="$( (lsof -nP -iTCP:8090 -sTCP:LISTEN 2>/dev/null || true) | awk 'NR==2{print $1}')"
    if [ -z "$who" ]; then ok "port 8090 free for NOCA's router"
    elif [ "$who" = noca ]; then ok "port 8090: NOCA's router is running"
    else bad "port 8090 is held by '$who' (NOCA's router needs it; on spark-1 that is beast-gate: run NOCA from the Mac)"; fails=$((fails+1)); fi
  fi
  if k="$(read_key)"; then
    if ! printf '%s' "$k" | grep -Eq '^[0-9a-f]{64}$'; then bad "$NOCA_KEY_FILE does not hold a 64-hex device key"; fails=$((fails+1))
    elif ! key_mode_ok; then bad "$NOCA_KEY_FILE must be mode 0600 (chmod 600 it)"; fails=$((fails+1))
    else ok "gate device key: $NOCA_KEY_FILE"; fi
  else
    bad "no gate device key at $NOCA_KEY_FILE — scripts/noca.sh key --enroll-help"; fails=$((fails+1))
  fi
  g="$(gate_url)"
  if [ -z "$g" ]; then bad "no gate URL (set NOCA_GATE_URL or install the OpenBeast client)"; fails=$((fails+1)); return 1; fi
  ids="$(served_models)"
  if [ -n "$ids" ]; then
    ok "gate $g serves: $(printf '%s' "$ids" | tr '\n' ' ')"
    m="${NOCA_GENERAL_MODEL:-$(printf '%s\n' "$ids" | head -1)}"
    if [ "${NOCA_SKIP_VISION_PROBE:-0}" = 1 ]; then warn "vision probe skipped"
    else
      vp="$(vision_probe "$m")"
      case "$vp" in
        yes) ok "noca/general model $m accepts screenshots" ;;
        no:*) bad "noca/general model $m refuses images (${vp#no: }) — NOCA's executors need vision (docs/BEAST_NOCA.md, \"Vision\")"; fails=$((fails+1)) ;;
        *) warn "vision on $m: ${vp#unknown: }" ;;
      esac
    fi
  else
    bad "gate $g answered no models with this key (enrolled? reachable over the tailnet?)"; fails=$((fails+1))
  fi
  [ "$fails" -eq 0 ] && say "ready" || say "$fails problem(s)"
  [ "$fails" -eq 0 ]
}

cmd_install() {
  local p sha url tmp got
  p="$(platform)"
  say "beast-noca install (NOCA $NOCA_TAG, $p)"
  sha="$(pin "cli_sha256.$p" 2>/dev/null || true)"
  [ -n "$sha" ] || die "no pinned NOCA CLI for $p in $PINS"
  url="$NOCA_RELEASE_BASE/noca_${NOCA_VERSION}_${p}.tar.gz"
  if [ -x "$NOCA_BIN" ] && "$NOCA_BIN" version 2>/dev/null | grep -q "$NOCA_VERSION"; then
    ok "noca $NOCA_VERSION already at $NOCA_BIN"
  elif [ "$RUN" -eq 1 ]; then
    tmp="$(mktemp -d)"
    say "  → download $url"
    curl -fsSL -o "$tmp/noca.tgz" "$url" || { rm -rf "$tmp"; die "download failed: $url"; }
    got="$(shasum -a 256 "$tmp/noca.tgz" 2>/dev/null || sha256sum "$tmp/noca.tgz")"; got="${got%% *}"
    [ "$got" = "$sha" ] || { rm -rf "$tmp"; die "sha256 mismatch for $url: got $got, pinned $sha"; }
    ok "sha256 matches the pin"
    mkdir -p "$(dirname "$NOCA_BIN")" "$tmp/x"
    tar -xzf "$tmp/noca.tgz" -C "$tmp/x" noca
    install -m 0755 "$tmp/x/noca" "$NOCA_BIN"
    rm -rf "$tmp"
    ok "installed $NOCA_BIN"
  else
    say "  would: download $url, check sha256 $sha, install to $NOCA_BIN"
  fi
  # `noca` on PATH for NOCA's own docs and skill: link ~/.local/bin/noca to ours,
  # never over a file that is not ours.
  local link="$HOME/.local/bin/noca"
  if [ -L "$link" ] && [ "$(readlink "$link")" = "$NOCA_BIN" ]; then ok "$link → pinned noca"
  elif [ -e "$link" ]; then warn "$link exists and is not ours: left alone (this wrapper uses $NOCA_BIN)"
  else do_or_say "link $link → $NOCA_BIN" -- sh -c 'mkdir -p "$1" && ln -s "$2" "$3"' _ "$HOME/.local/bin" "$NOCA_BIN" "$link"; fi
  # The prerequisites last, and never fatal: Multipass's installer needs an
  # admin password (sudo), which a non-interactive run cannot give.
  if [ "${p%%_*}" = darwin ] && command -v brew >/dev/null 2>&1; then
    cosign_bin >/dev/null || do_or_say "brew install cosign" -- brew_quiet install cosign \
      || warn "brew install cosign failed: run it yourself"
    command -v multipass >/dev/null 2>&1 || do_or_say "brew install --cask multipass (asks for your admin password)" -- brew_quiet install --cask multipass \
      || warn "brew install --cask multipass failed (it needs your admin password): run it yourself in a terminal"
  else
    cosign_bin >/dev/null || warn "install cosign (https://docs.sigstore.dev/cosign/system_config/installation/)"
    command -v multipass >/dev/null 2>&1 || warn "install multipass for managed target VMs"
  fi
  [ "$RUN" -eq 1 ] || say "(dry run: add --run to do it)"
}

brew_quiet() { HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_ENV_HINTS=1 brew "$@" 2>&1 | tail -3; return "${PIPESTATUS[0]}"; }

cmd_key() {
  case "${1:-}" in
    --api-key-stdin)
      local k
      IFS= read -r k || true
      k="$(printf '%s' "$k" | tr -d '[:space:]')"
      printf '%s' "$k" | grep -Eq '^[0-9a-f]{64}$' || die "expected one 64-hex device key on stdin"
      mkdir -p "$(dirname "$NOCA_KEY_FILE")"
      (umask 077; printf '%s\n' "$k" > "$NOCA_KEY_FILE.tmp")
      chmod 600 "$NOCA_KEY_FILE.tmp"; mv "$NOCA_KEY_FILE.tmp" "$NOCA_KEY_FILE"
      ok "stored $NOCA_KEY_FILE (0600)"
      ;;
    --enroll-help|"")
      cat <<EOF
NOCA gets a beast-gate device key of its own (audited, rate-limited and
revocable apart from your OpenCode key). On the rig's command center:

  cd ~/openbeast && ./scripts/clients.sh enroll mac-noca \\
      --label "NOCA router on $(hostname -s 2>/dev/null || echo this-mac)" --max-inflight 4

Then, on this machine, paste the printed key:

  scripts/noca.sh key --api-key-stdin
EOF
      ;;
    *) die "usage: noca.sh key --api-key-stdin | --enroll-help" ;;
  esac
}

# routes: provider "openbeast" (type local) at the gate, key from $KEY_ENV.
cmd_routes() {
  local planning="${NOCA_PLANNING_MODEL:-}" general="${NOCA_GENERAL_MODEL:-}" g ids
  while [ $# -gt 0 ]; do
    case "$1" in
      --planning) planning="${2:?--planning needs a model}"; shift 2 ;;
      --general) general="${2:?--general needs a model}"; shift 2 ;;
      --run) RUN=1; shift ;;
      *) die "routes: unknown option $1" ;;
    esac
  done
  g="$(gate_url)"; [ -n "$g" ] || die "no gate URL (NOCA_GATE_URL or ~/.openbeast-client.env)"
  read_key >/dev/null || die "no gate device key at $NOCA_KEY_FILE — scripts/noca.sh key --enroll-help"
  ids="$(served_models)"
  [ -n "$planning" ] || planning="$(printf '%s\n' "$ids" | head -1)"
  [ -n "$general" ] || general="$planning"
  [ -n "$planning" ] || die "the gate at $g lists no model (and no --planning given)"
  say "beast-noca routes: provider $PROVIDER → $g"
  say "  noca/planning → $planning"
  say "  noca/general  → $general (must accept screenshots)"
  local have_provider=0
  if [ -x "$NOCA_BIN" ] && _noca router provider list -o json 2>/dev/null | "$PY" -c '
import json,sys; d=json.load(sys.stdin)
raise SystemExit(0 if any(p.get("name")==sys.argv[1] for p in d.get("providers",[])) else 1)' "$PROVIDER"; then
    have_provider=1
  fi
  if [ "$have_provider" -eq 1 ]; then
    do_or_say "update provider $PROVIDER" -- _noca router provider update "$PROVIDER" --type local --base-url "$g" --api-key-env "$KEY_ENV"
  else
    do_or_say "create provider $PROVIDER" -- _noca router provider create --name "$PROVIDER" --type local --base-url "$g" --api-key-env "$KEY_ENV"
  fi
  local alias model
  for alias in noca/planning noca/general; do
    if [ "$alias" = noca/planning ]; then model="$planning"; else model="$general"; fi
    if [ -x "$NOCA_BIN" ] && _noca router route list -o json 2>/dev/null | "$PY" -c '
import json,sys; d=json.load(sys.stdin)
raise SystemExit(0 if any(r.get("alias")==sys.argv[1] for r in d.get("routes",[])) else 1)' "$alias"; then
      do_or_say "replace route $alias" -- _noca router route remove "$alias"
    fi
    do_or_say "route $alias → $model" -- _noca router route add --alias "$alias" --provider "$PROVIDER" --model "$model" --timeout 600
  done
  router_restart
  [ "$RUN" -eq 1 ] || say "(dry run: add --run to do it)"
}

# The router reads the key from $KEY_ENV in its own environment: never argv,
# never ~/.noca/router.yaml (which stores only the variable's name).
router_restart() {
  if [ "$RUN" -eq 1 ]; then
    say "  → restart NOCA's router with the gate key in its environment"
    _noca router stop >/dev/null 2>&1 || true
    local k; k="$(read_key)" || die "no gate device key at $NOCA_KEY_FILE"
    # exported in a subshell, never `env NAME=key cmd` (that is argv, visible in ps)
    ( export OPENBEAST_NOCA_GATE_KEY="$k"; _noca router start >/dev/null </dev/null ) \
      || die "noca router start failed (see ~/.noca/router.log)"
  else
    say "  would: restart NOCA's router with the gate key in its environment"
  fi
}

ensure_docker() {
  local dh; dh="$(docker_host)"
  if DOCKER_HOST="$dh" docker info >/dev/null 2>&1; then ok "Docker engine up ($dh)"; return 0; fi
  if [ "$(uname -s)" = Darwin ] && command -v colima >/dev/null 2>&1; then
    if [ "$RUN" -eq 1 ]; then
      say "  → start Colima (4 CPU, 8 GiB, 60 GiB; stopped again by: scripts/noca.sh down --run)"
      colima start --cpu "${NOCA_COLIMA_CPU:-4}" --memory "${NOCA_COLIMA_MEM:-8}" --disk "${NOCA_COLIMA_DISK:-60}" >/dev/null 2>&1 \
        || die "colima start failed (run it yourself to see why)"
      state_set STARTED_COLIMA 1
      DOCKER_HOST="unix://$COLIMA_SOCK" docker info >/dev/null 2>&1 || die "Colima started but its Docker socket does not answer"
      ok "Docker engine up (Colima)"
    else
      say "  would: start Colima and wait for its engine"
    fi
  elif [ "$(uname -s)" = Darwin ] && [ -d /Applications/Docker.app ]; then
    if [ "$RUN" -eq 1 ]; then
      say "  → start Docker Desktop (stopped again by: scripts/noca.sh down --run)"
      open -g -a Docker
      state_set STARTED_DOCKER 1
      local i=0
      while [ $i -lt 90 ]; do
        [ -S "$HOME/.docker/run/docker.sock" ] && DOCKER_HOST="unix://$HOME/.docker/run/docker.sock" docker info >/dev/null 2>&1 && { ok "Docker engine up"; return 0; }
        sleep 2; i=$((i+1))
      done
      die "Docker Desktop did not come up within 180 s"
    else
      say "  would: start Docker Desktop and wait for its engine"
    fi
  else
    die "no Docker engine at $dh (start Docker or Colima, or set DOCKER_HOST)"
  fi
}

vm_name() {   # the target VM this wrapper made, if NOCA still lists it
  local v; v="$(state_get VM)"
  [ -n "$v" ] || return 1
  [ -x "$NOCA_BIN" ] || { printf '%s\n' "$v"; return 0; }
  _noca vm list -o json 2>/dev/null | "$PY" -c '
import json,sys; d=json.load(sys.stdin)
raise SystemExit(0 if any(sys.argv[1] in (v.get("id"), v.get("display_name")) for v in d.get("vms",[])) else 1)' "$v" || return 1
  printf '%s\n' "$v"
}

sandbox_exists() {
  [ -x "$NOCA_BIN" ] || return 1
  _noca sandbox list -o json 2>/dev/null | "$PY" -c '
import json,sys
d=json.load(sys.stdin)
items = d.get("sandboxes", d if isinstance(d, list) else [])
raise SystemExit(0 if any(sys.argv[1] in (s.get("name"), s.get("id")) for s in items if isinstance(s, dict)) else 1)' "$NOCA_SANDBOX"
}

cmd_up() {
  [ "${1:-}" = --run ] && RUN=1
  say "beast-noca up (sandbox $NOCA_SANDBOX)"
  ensure_docker
  do_or_say "start NOCA's OpenShell gateway" -- _noca gateway start
  if [ "$RUN" -eq 1 ]; then cmd_routes --run; else cmd_routes; fi | sed 's/^/  /'
  local v
  if v="$(vm_name)"; then ok "target VM $v"
  elif [ "$RUN" -eq 1 ]; then
    say "  → create the target VM (Ubuntu 24.04 desktop, NOCA controllers $NOCA_TAG; takes several minutes)"
    v="$(_noca vm create --service-tag "$NOCA_TAG" -o json | "$PY" -c '
import json,sys; d=json.load(sys.stdin); vm=d.get("vm",d)
print(vm.get("display_name") or vm.get("id"))')"
    [ -n "$v" ] || die "vm create returned no VM"
    state_set VM "$v"; ok "target VM $v"
  else
    say "  would: create the target VM (noca vm create --service-tag $NOCA_TAG)"; v="<new VM>"
  fi
  if sandbox_exists; then ok "sandbox $NOCA_SANDBOX"
  else do_or_say "create sandbox $NOCA_SANDBOX (signed image $(pin agent_image.repository):$NOCA_TAG)" -- _noca sandbox create --name "$NOCA_SANDBOX" --base-tag "$NOCA_TAG" --pull-policy missing; fi
  do_or_say "link sandbox $NOCA_SANDBOX → $v" -- _noca sandbox link "$NOCA_SANDBOX" "$v"
  do_or_say "probe sandbox → router" -- _noca router probe "$NOCA_SANDBOX"
  [ "$RUN" -eq 1 ] && say "up. Try: scripts/noca.sh run \"Take a screenshot and describe the desktop. Do not change anything.\"" || say "(dry run: add --run to do it)"
}

task_state() {   # the task's state word, lower case
  _noca task status "$NOCA_SANDBOX" --task-id "$1" -o json 2>/dev/null | "$PY" -c '
import json,sys
try: print((json.load(sys.stdin).get("state") or "").lower())
except Exception: print("")'
}

pending_requests() {   # how many feedback requests await an answer; "?" when it cannot tell
  _noca task feedback list "$NOCA_SANDBOX" --task-id "$1" -o json 2>/dev/null | "$PY" -c '
import json, sys
DONE = {"answered", "responded", "resolved", "closed", "cancelled", "canceled",
        "expired", "approved", "denied", "rejected", "done", "completed"}
try:
    d = json.load(sys.stdin)
except Exception:
    print("?"); sys.exit()
if isinstance(d, dict):
    lists = [v for v in d.values() if isinstance(v, list)]
    d = lists[0] if len(lists) == 1 else (None if lists else [])
if not isinstance(d, list) or not all(isinstance(r, dict) for r in d):
    print("?"); sys.exit()
open_ = [r for r in d
         if str(r.get("status") or r.get("state") or "pending").lower() not in DONE
         and not r.get("response") and not r.get("answer")]
print(len(open_))'
}

cmd_run() {
  local q="" id="" wait=1
  while [ $# -gt 0 ]; do
    case "$1" in
      --task-id) id="${2:?--task-id needs a value}"; shift 2 ;;
      --no-wait) wait=0; shift ;;
      -*) die "run: unknown option $1" ;;
      *) q="$1"; shift ;;
    esac
  done
  [ -n "$q" ] || die 'usage: noca.sh run "<task>" [--task-id ID] [--no-wait]'
  [ -n "$id" ] || id="ob-$(date +%Y%m%d-%H%M%S)"
  _noca task start "$NOCA_SANDBOX" --task-id "$id" --query "$q"
  say "task $id started on $NOCA_SANDBOX"
  [ "$wait" -eq 1 ] || { say "follow: scripts/noca.sh status --task-id $id"; return 0; }
  # An unreadable state (gateway stopped, router down, sandbox gone) used to
  # poll forever: stop after NOCA_UNKNOWN_LIMIT such polls in a row.
  local s last="" unknown=0 limit="${NOCA_UNKNOWN_LIMIT:-12}"
  case "$limit" in ''|*[!0-9]*) limit=12 ;; esac
  while :; do
    s="$(task_state "$id")"
    [ "$s" != "$last" ] && { say "  state: ${s:-unknown}"; last="$s"; }
    if [ -z "$s" ]; then
      unknown=$((unknown+1))
      if [ "$unknown" -ge "$limit" ]; then
        say "the task's state could not be read $unknown times in a row (gateway, router or sandbox down?)."
        say "  check: scripts/noca.sh status --task-id $id"
        say "  the task may still be running; follow it with: scripts/noca.sh status --task-id $id"
        return 5
      fi
    else
      unknown=0
    fi
    case "$s" in
      completed|succeeded|done) _noca task result "$NOCA_SANDBOX" --task-id "$id"; return 0 ;;
      failed|stopped|cancelled|canceled|interrupted|error) _noca task result "$NOCA_SANDBOX" --task-id "$id" || true; return 1 ;;
      *input*|*approval*|*feedback*|*waiting*|*paused*)
        if [ "$(pending_requests "$id")" = 0 ]; then
          # Paused with no question open: the agent stopped itself (a step or
          # time limit, or a cooperative pause), it is not waiting for you.
          say "the task is paused and nothing is waiting for an answer."
          say "  resume: scripts/noca.sh resume --task-id $id"
          say "  or end: scripts/noca.sh stop --task-id $id   (events: scripts/noca.sh events --task-id $id)"
          return 4
        fi
        _noca task feedback list "$NOCA_SANDBOX" --task-id "$id" || true
        say "the agent is waiting for you. Answer, then resume:"
        say "  scripts/noca.sh respond --task-id $id --request-id <id> --approve   (or --deny, or --message \"…\")"
        return 3 ;;
    esac
    sleep "${NOCA_POLL_S:-5}"
  done
}

cmd_respond() {
  local id="" rid="" args=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --task-id) id="${2:?}"; shift 2 ;;
      --request-id) rid="${2:?}"; shift 2 ;;
      --approve) args=(--decision approve); shift ;;
      --deny) args=(--decision deny); shift ;;
      --message) args=(--message "${2:?--message needs text}"); shift 2 ;;
      *) die "respond: unknown option $1" ;;
    esac
  done
  [ -n "$id" ] && [ -n "$rid" ] && [ ${#args[@]} -gt 0 ] || die "usage: noca.sh respond --task-id ID --request-id R (--approve|--deny|--message TEXT)"
  _noca task respond "$NOCA_SANDBOX" --task-id "$id" --request-id "$rid" "${args[@]}"
  _noca task start "$NOCA_SANDBOX" --task-id "$id"
  say "resumed $id: scripts/noca.sh status --task-id $id"
}

need_task_id() { [ "${1:-}" = --task-id ] && [ -n "${2:-}" ] || die "usage: noca.sh $3 --task-id ID"; }

cmd_status() {
  _noca gateway status || true
  _noca router status || true
  _noca vm list || true
  _noca sandbox list || true
  if [ "${1:-}" = --task-id ] && [ -n "${2:-}" ]; then _noca task status "$NOCA_SANDBOX" --task-id "$2"; fi
}

cmd_view() {
  local v; v="$(vm_name)" || die "no target VM yet — scripts/noca.sh up --run"
  _noca vm list
  say "watch target VM $v in a browser:"
  say "  scripts/noca.sh exec -- vm tunnel $v --local-port 6080    then open http://127.0.0.1:6080"
  say "  scripts/noca.sh exec -- vm dashboard                       every registered VM desktop"
  say "(\`exec -- vm credentials $v\` prints its VNC and SSH passwords: keep that off shared screens)"
}

cmd_down() {
  [ "${1:-}" = --run ] && RUN=1
  say "beast-noca down"
  do_or_say "stop NOCA's router" -- router_stop_quiet
  do_or_say "stop NOCA's gateway (sandboxes kept)" -- _noca gateway stop
  local v inst
  if v="$(vm_name)" && command -v multipass >/dev/null 2>&1; then
    inst="$(_noca vm list -o json 2>/dev/null | "$PY" -c '
import json,sys; d=json.load(sys.stdin)
for x in d.get("vms",[]):
    if sys.argv[1] in (x.get("id"), x.get("display_name")): print(x.get("display_name") or x.get("id"))' "$v" | head -1)"
    do_or_say "stop the target VM ${inst:-$v} (multipass stop)" -- multipass stop "${inst:-$v}"
  fi
  if [ "$(state_get STARTED_COLIMA)" = 1 ]; then
    do_or_say "stop Colima (this wrapper started it)" -- colima stop
    [ "$RUN" -eq 1 ] && state_del STARTED_COLIMA
  fi
  if [ "$(state_get STARTED_DOCKER)" = 1 ] && [ "$(uname -s)" = Darwin ]; then
    do_or_say "quit Docker Desktop (this wrapper started it)" -- sh -c 'osascript -e "quit app \"Docker\"" && true'
    [ "$RUN" -eq 1 ] && state_del STARTED_DOCKER
  fi
  [ "$RUN" -eq 1 ] || say "(dry run: add --run to do it)"
}
router_stop_quiet() { _noca router stop >/dev/null 2>&1 || true; }
gateway_stop_quiet() { _noca gateway stop >/dev/null 2>&1 || true; }

cmd_uninstall() {
  [ "${1:-}" = --run ] && RUN=1
  say "beast-noca uninstall"
  local v
  if sandbox_exists; then do_or_say "destroy sandbox $NOCA_SANDBOX" -- _noca sandbox destroy "$NOCA_SANDBOX"; fi
  if v="$(vm_name)"; then do_or_say "destroy target VM $v" -- _noca vm destroy "$v"; fi
  do_or_say "stop NOCA's router" -- router_stop_quiet
  do_or_say "stop NOCA's gateway" -- gateway_stop_quiet
  local link="$HOME/.local/bin/noca"
  if [ -L "$link" ] && [ "$(readlink "$link")" = "$NOCA_BIN" ]; then do_or_say "remove $link" -- rm -f "$link"; fi
  do_or_say "remove $OB_NOCA_HOME (pinned CLI and state)" -- rm -rf "$OB_NOCA_HOME"
  say "kept: $NOCA_KEY_FILE (revoke it on the rig: ./scripts/clients.sh remove mac-noca), ~/.noca (NOCA's own config)"
  [ "$RUN" -eq 1 ] || say "(dry run: add --run to do it)"
}

CMD="${1:-help}"; [ $# -gt 0 ] && shift
case "$CMD" in
  doctor) cmd_doctor ;;
  install) [ "${1:-}" = --run ] && RUN=1; cmd_install ;;
  key) cmd_key "$@" ;;
  routes) cmd_routes "$@" ;;
  up) cmd_up "$@" ;;
  run) cmd_run "$@" ;;
  status) cmd_status "$@" ;;
  result|events|feedback|stop|resume)
    need_task_id "${1:-}" "${2:-}" "$CMD"
    case "$CMD" in
      resume) _noca task start "$NOCA_SANDBOX" --task-id "$2"; say "resumed $2: scripts/noca.sh status --task-id $2" ;;
      feedback) _noca task feedback list "$NOCA_SANDBOX" --task-id "$2" ;;
      events) _noca task events "$NOCA_SANDBOX" --task-id "$2" --limit "${NOCA_EVENTS:-100}" ;;
      *) _noca task "$CMD" "$NOCA_SANDBOX" --task-id "$2" ;;
    esac ;;
  respond) cmd_respond "$@" ;;
  view) cmd_view ;;
  down) cmd_down "$@" ;;
  uninstall) cmd_uninstall "$@" ;;
  exec) [ "${1:-}" = -- ] && shift; _noca "$@" ;;
  pins) cat "$PINS" ;;
  -h|--help|help) sed -n '2,38p' "$_self" | sed 's/^# \{0,1\}//' ;;
  *) die "unknown command: $CMD (doctor|install|key|routes|up|run|status|result|events|feedback|stop|respond|view|down|uninstall|exec|pins)" ;;
esac
