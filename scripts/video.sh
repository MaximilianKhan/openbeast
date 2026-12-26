#!/usr/bin/env bash
# beast-diffusion on the rig: the ComfyUI engine and the beast-diffusion service.
# (docs/BEAST_DIFFUSION.md)
#
#   scripts/video.sh install     the engine (ComfyUI at a pinned commit, its own
#                                venv with PyTorch) and the service's venv
#   scripts/video.sh up [--ignore-lease]
#                                start both; refuses while something else holds the GPU,
#                                a gpu-lease.sh lease is someone else's, or an eval arm
#                                holds the eval-arm lock (--ignore-lease: you looked)
#   scripts/video.sh page        start only the page: results, presets and settings stay
#                                viewable with the engine off (an LLM may hold the card)
#   scripts/video.sh engine-down stop the engine and free the card; the page stays up
#   scripts/video.sh down        stop both and free the card
#   scripts/video.sh autostart on|off|status
#                                start the page at login/boot (a systemd user unit,
#                                beast-diffusion-page.service). `install` turns it on
#   scripts/video.sh install-page  only the page's small Python environment (no engine)
#   scripts/video.sh status      what is running, the card, where clips are kept
#   scripts/video.sh publish     tailnet-only HTTPS on :$BEAST_VIDEO_TS_PORT (tailscale serve)
#   scripts/video.sh unpublish   take that mount away
#   scripts/video.sh logs        follow both logs
#
# Run it ON the rig. The video model and an LLM do not fit the card together:
# stop the stack first (./stop.sh), and `engine-down` here before ./start.sh.
# The page is separate from both: it needs no card, so it runs all the time
# and shows "engine stopped" while generation is off. ./stop.sh never stops it.
#
# Environment (all optional):
#   BEAST_VIDEO_HOME     engine, venvs, pid files, logs   (default ~/beast-video)
#   BEAST_VIDEO_WEIGHTS  the folder holding the model repos (default /mnt/9100s4tb/weights)
#   BEAST_VIDEO_DIR      jobs and clips   (default /mnt/9100s4tb/beast-video if that
#                        drive is mounted, else $BEAST_VIDEO_HOME/data)
#   BEAST_VIDEO_PORT     the service's port               (default 3010)
#   BEAST_VIDEO_BIND     where the service listens: 127.0.0.1 (default, then
#                        `publish` it), or `tailnet` to listen on this rig's
#                        Tailscale address itself: plain HTTP inside the
#                        tailnet's own encryption, no `tailscale serve` (and so
#                        no sudo) needed
#   BEAST_VIDEO_ENGINE_PORT  ComfyUI's loopback port      (default 8188)
#   BEAST_VIDEO_TS_PORT  the tailnet HTTPS port           (default 8448)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BV_HOME="${BEAST_VIDEO_HOME:-$HOME/beast-video}"
WEIGHTS="${BEAST_VIDEO_WEIGHTS:-/mnt/9100s4tb/weights}"
if [[ -z "${BEAST_VIDEO_DIR:-}" ]]; then
  if [[ -d /mnt/9100s4tb && -w /mnt/9100s4tb ]]; then BEAST_VIDEO_DIR=/mnt/9100s4tb/beast-video
  else BEAST_VIDEO_DIR="$BV_HOME/data"; fi
fi
PORT="${BEAST_VIDEO_PORT:-3010}"
ENGINE_PORT="${BEAST_VIDEO_ENGINE_PORT:-8188}"
TS_PORT="${BEAST_VIDEO_TS_PORT:-8448}"
BIND="${BEAST_VIDEO_BIND:-127.0.0.1}"
BIND_SETTING="$BIND"      # as asked for (`tailnet` stays `tailnet`): what autostart records
if [[ "$BIND" == "tailnet" ]]; then
  BIND="$(tailscale ip -4 2>/dev/null | head -1)"
  [[ -n "$BIND" ]] || { echo "video.sh: BEAST_VIDEO_BIND=tailnet, but tailscale has no address here" >&2; exit 1; }
fi
# ComfyUI v0.46.0 (2026-11-27): the first release line with MiniMax H3 and the
# int8 / w4a8 / NVFP4 weight formats the Sulphur-3 files use. Pinned: the
# engine runs model code, so it moves only when someone moves this line.
COMFY_URL="https://github.com/comfyanonymous/ComfyUI"
COMFY_REF="a14e815c1f72dff6fe57646c615d217f63da7c61"
RUN="$BV_HOME/run"

say()  { printf '%s\n' "$*"; }
die()  { printf 'video.sh: %s\n' "$*" >&2; exit 1; }
alive() { [[ -f "$1" ]] && kill -0 "$(cat "$1" 2>/dev/null)" 2>/dev/null; }
py312() {
  for c in "${OPENBEAST_PYTHON:-}" python3.12 "$HOME/.local/bin/python3.12" python3.13 python3.11; do
    [[ -n "$c" ]] && command -v "$c" >/dev/null 2>&1 && { command -v "$c"; return 0; }
  done
  return 1
}

# ---- the page's own unit -----------------------------------------------------
# The page is a core surface: what was made must stay viewable while the card
# is busy with an LLM or the engine is off. So it has its own systemd user
# unit, apart from the engine and apart from the stack's supervisor (whose
# ./stop.sh would otherwise take it down with the LLM).
UNIT="beast-diffusion-page.service"
unit_file() { printf '%s/systemd/user/%s\n' "${XDG_CONFIG_HOME:-$HOME/.config}" "$UNIT"; }
have_user_systemd() { command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; }
# The unit has one fixed name per user, but it serves ONE home and port: the
# ones `autostart on` wrote into it. Another BEAST_VIDEO_HOME (a second copy,
# a test's throwaway home) must never start, stop or report that unit: its
# pid and bind files live in the unit's home, not this one, so `page` would
# wait on a bind file that never appears and `down` would stop the real page.
unit_ours() {
  local env; env=" $(systemctl --user show -p Environment --value "$UNIT" 2>/dev/null) "
  [[ "$env" == *" BEAST_VIDEO_HOME=$BV_HOME "* && "$env" == *" BEAST_VIDEO_PORT=$PORT "* ]]
}
unit_enabled() { have_user_systemd && systemctl --user is-enabled --quiet "$UNIT" 2>/dev/null && unit_ours; }
unit_active() { have_user_systemd && systemctl --user is-active --quiet "$UNIT" 2>/dev/null && unit_ours; }

# The Python that runs the page: its own venv when installed, else any python3
# that already has the four packages (an OpenBeast host has them from the lock).
page_python() {
  if [[ -x "$BV_HOME/app-venv/bin/python" ]]; then printf '%s\n' "$BV_HOME/app-venv/bin/python"; return 0; fi
  local c
  for c in "${OPENBEAST_PYTHON:-}" python3; do
    [[ -n "$c" ]] && command -v "$c" >/dev/null 2>&1 \
      && "$c" -c 'import fastapi, uvicorn, httpx, multipart' >/dev/null 2>&1 && { command -v "$c"; return 0; }
  done
  return 1
}

# With BEAST_VIDEO_REQUIRE_DATA=1 (the unit sets it) a missing data folder is
# an error, never a reason to make an empty one: the data drive is mounted
# `nofail`, and a page started before it unlocks would show an empty catalog.
prepare_dirs() {
  if [[ "${BEAST_VIDEO_REQUIRE_DATA:-0}" == 1 && ! -d "$BEAST_VIDEO_DIR/data" ]]; then
    die "$BEAST_VIDEO_DIR/data is not there (is the data drive mounted?). Not starting on an empty folder."
  fi
  mkdir -p "$RUN" "$BEAST_VIDEO_DIR/engine-output" "$BEAST_VIDEO_DIR/engine-input" "$BEAST_VIDEO_DIR/data"
}

write_model_paths() {
  mkdir -p "$BV_HOME"
  cat > "$BV_HOME/extra_model_paths.yaml" <<EOF
# Written by scripts/video.sh. ComfyUI reads the weights where they already are.
beast:
  base_path: $WEIGHTS
  diffusion_models: |
    SulphurAI-Sulphur-3
    SulphurAI-Sulphur-3/quantized
    chatrlabs-Qwen-Image-2.1-Uncensored-Omni-Quantized
    ChrisColeTech-LTX-2.5-uncensored-v1.1-FP8/split/diffusion_models
    Lightricks-LTX-2.5/diffusion_models
  text_encoders: |
    Comfy-Org-MiniMax-H3/text_encoders
    Comfy-Org-Qwen-Image-2.1/text_encoders
    ChrisColeTech-LTX-2.5-uncensored-v1.1-FP8/split/text_encoders
    Lightricks-LTX-2.5/text_encoders
  vae: |
    unsloth-MiniMax-H3-GGUF/vae
    Comfy-Org-Qwen-Image-2.1/vae
    ChrisColeTech-LTX-2.5-uncensored-v1.1-FP8/split/vae
    Lightricks-LTX-2.5/vae
  loras: |
    chatrlabs-Qwen-Image-2.1-Uncensored-Omni-LoRA-v0.1
    Lightricks-LTX-2.5/loras
    CQdesign-LTX-2.5-CQ-Video-and-Image-Enhancer-LoRAs
EOF
}

# The service needs four packages, at the versions agents/requirements.txt pins.
install_page_env() {  # python
  mkdir -p "$BV_HOME" "$RUN"
  [[ -x "$BV_HOME/app-venv/bin/python" ]] || "$1" -m venv "$BV_HOME/app-venv"
  local pins; pins="$(grep -E '^(fastapi|uvicorn|httpx)==' "$REPO/agents/requirements.txt" | tr '\n' ' ')"
  # shellcheck disable=SC2086
  "$BV_HOME/app-venv/bin/pip" install -q $pins python-multipart
}

cmd_install_page() {
  local py; py="$(py312)" || py="$(command -v python3)" || die "no python3 found"
  install_page_env "$py"
  say "the page's environment is in $BV_HOME/app-venv"
  cmd_autostart on || true
}

cmd_install() {
  command -v git >/dev/null || die "git is not installed"
  local py; py="$(py312)" || die "no python 3.11-3.13 found (PyTorch has no wheels for newer ones yet)"
  mkdir -p "$BV_HOME" "$RUN"
  if [[ ! -d "$BV_HOME/ComfyUI/.git" ]]; then
    say "cloning ComfyUI…"; git clone -q "$COMFY_URL" "$BV_HOME/ComfyUI"
  fi
  git -C "$BV_HOME/ComfyUI" cat-file -e "$COMFY_REF^{commit}" 2>/dev/null \
    || git -C "$BV_HOME/ComfyUI" fetch -q origin
  git -C "$BV_HOME/ComfyUI" checkout -q "$COMFY_REF"
  say "engine at $(git -C "$BV_HOME/ComfyUI" rev-parse --short HEAD)"
  [[ -x "$BV_HOME/venv/bin/python" ]] || "$py" -m venv "$BV_HOME/venv"
  say "installing PyTorch (CUDA 12.8) and the engine's requirements…"
  "$BV_HOME/venv/bin/pip" install -q --upgrade pip
  "$BV_HOME/venv/bin/pip" install -q torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128
  "$BV_HOME/venv/bin/pip" install -q -r "$BV_HOME/ComfyUI/requirements.txt"
  "$BV_HOME/venv/bin/python" -c 'import torch; assert torch.cuda.is_available(), "PyTorch sees no CUDA device"; print("torch", torch.__version__, torch.cuda.get_device_name(0))'
  install_page_env "$py"
  write_model_paths
  say "installed in $BV_HOME"
  cmd_autostart on || true       # the page comes back by itself from here on
  local missing=0 f
  for f in "SulphurAI-Sulphur-3/quantized/s3_w4a8.safetensors" \
           "Comfy-Org-MiniMax-H3/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors" \
           "unsloth-MiniMax-H3-GGUF/vae/minimax_h3_video_vae_fp16.safetensors" \
           "unsloth-MiniMax-H3-GGUF/vae/minimax_h3_audio_vae_fp32.safetensors"; do
    [[ -f "$WEIGHTS/$f" ]] || { say "  ! missing: $WEIGHTS/$f"; missing=1; }
  done
  if (( missing )); then
    say "  get the text encoder with:"
    say "    scripts/weights-download.sh --include 'text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors' \\"
    say "      https://huggingface.co/Comfy-Org/MiniMax-H3 $WEIGHTS/Comfy-Org-MiniMax-H3"
  fi
}

# Anything else computing on the card: the video model needs nearly all of it.
gpu_holders() {
  command -v nvidia-smi >/dev/null || return 0
  local mine=""; alive "$RUN/engine.pid" && mine="$(cat "$RUN/engine.pid")"
  nvidia-smi --query-compute-apps=pid,used_memory,process_name --format=csv,noheader,nounits 2>/dev/null \
    | awk -F', *' -v mine="$mine" '$1 != mine && $2 + 0 >= 2000 { printf "pid %s, %s MiB, %s\n", $1, $2, $3 }'
}

wait_http() {  # url seconds
  local i; for (( i = 0; i < $2; i++ )); do curl -fsS -m 2 -o /dev/null "$1" 2>/dev/null && return 0; sleep 1; done; return 1
}

# The page server, in this shell (exec): what the unit runs, and what the
# detached start runs under setsid. The pid file is ours before the exec.
serve_page() {
  local py; py="$(page_python)" || die "the page's Python packages are missing: scripts/video.sh install-page"
  prepare_dirs
  cd "$REPO" || exit 1
  echo $$ > "$RUN/server.pid"
  printf '%s\n' "$BIND" > "$RUN/server.bind"
  # The engine folders first: these assignments run left to right, and
  # BEAST_VIDEO_DIR means the data folder from the next line on.
  BEAST_VIDEO_ENGINE_INPUT="$BEAST_VIDEO_DIR/engine-input" \
    BEAST_VIDEO_ENGINE_OUTPUT="$BEAST_VIDEO_DIR/engine-output" \
    BEAST_VIDEO_DIR="$BEAST_VIDEO_DIR/data" BEAST_VIDEO_PORT="$PORT" \
    BEAST_VIDEO_COMFY="http://127.0.0.1:$ENGINE_PORT" OPENBEAST_BIND="$BIND" \
    exec "$py" "$REPO/agents/video_server.py"
}

# Start the page if it is not running: through its unit when autostart is on
# (one owner, and it restarts by itself), detached otherwise.
start_server() {
  if ! alive "$RUN/server.pid"; then
    page_python >/dev/null || die "the page's Python packages are missing: scripts/video.sh install-page"
    prepare_dirs
    rm -f "$RUN/server.bind"
    if unit_enabled; then
      systemctl --user start "$UNIT" || die "the page's unit did not start: journalctl --user -u $UNIT -n 30"
    else
      # setsid: its own session, so it outlives this shell and `down` can
      # signal the group. (macOS has none; nohup alone is enough there.)
      if command -v setsid >/dev/null 2>&1; then
        setsid nohup "$0" page --foreground > "$RUN/server.log" 2>&1 < /dev/null &
      else
        nohup "$0" page --foreground > "$RUN/server.log" 2>&1 < /dev/null &
      fi
    fi
    local i bound=""
    for (( i = 0; i < 30; i++ )); do
      bound="$(cat "$RUN/server.bind" 2>/dev/null || true)"
      [[ -n "$bound" ]] && curl -fsS -m 2 -o /dev/null "http://$bound:$PORT/healthz" 2>/dev/null && return 0
      sleep 1
    done
    die "beast-diffusion did not start: tail $RUN/server.log (or journalctl --user -u $UNIT -n 30)"
  fi
}

cmd_page() {
  if [[ "${1:-}" == "--foreground" ]]; then serve_page; fi
  start_server
  local eng="engine stopped: results, presets and settings only"
  alive "$RUN/engine.pid" && eng="engine up"
  say "beast-diffusion page up on $(cat "$RUN/server.bind" 2>/dev/null || echo "$BIND"):$PORT ($eng; clips in $BEAST_VIDEO_DIR/data)"
  ts_url
}

cmd_engine_down() {
  stop_one "$RUN/engine.pid" "the engine (the card is free; the page stays up)"
}

cmd_autostart() {
  case "${1:-status}" in
    on)
      have_user_systemd || die "no systemd user session here: start the page with scripts/video.sh page"
      page_python >/dev/null || die "the page's Python packages are missing: scripts/video.sh install-page"
      local f; f="$(unit_file)"; mkdir -p "$(dirname "$f")"
      cat > "$f" <<UNITEOF
# Written by scripts/video.sh autostart on. The beast-diffusion page only: it
# needs no GPU. The engine is started by hand (scripts/video.sh up).
[Unit]
Description=beast-diffusion page (results stay viewable while the engine is off)

[Service]
Type=simple
Environment=BEAST_VIDEO_HOME=$BV_HOME
Environment=BEAST_VIDEO_WEIGHTS=$WEIGHTS
Environment=BEAST_VIDEO_DIR=$BEAST_VIDEO_DIR
Environment=BEAST_VIDEO_PORT=$PORT
Environment=BEAST_VIDEO_ENGINE_PORT=$ENGINE_PORT
Environment=BEAST_VIDEO_BIND=$BIND_SETTING
Environment=BEAST_VIDEO_REQUIRE_DATA=1
ExecStart=$REPO/scripts/video.sh page --foreground
# Not there yet at boot (the data drive still locked, tailscale without an
# address): try again until it is.
Restart=always
RestartSec=20

[Install]
WantedBy=default.target
UNITEOF
      systemctl --user daemon-reload
      systemctl --user enable "$UNIT" >/dev/null 2>&1 || die "could not enable $UNIT"
      if alive "$RUN/server.pid" && ! unit_active; then
        say "autostart on. The page running now was started by hand; the unit takes over at the next start."
      else
        systemctl --user start "$UNIT" || die "the page's unit did not start: journalctl --user -u $UNIT -n 30"
        say "autostart on: $UNIT (listening as BEAST_VIDEO_BIND=$BIND_SETTING, data in $BEAST_VIDEO_DIR)"
      fi
      if command -v loginctl >/dev/null 2>&1 && [[ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" != yes ]]; then
        say "  note: it starts when $(id -un) logs in. To start at boot with nobody logged in: sudo loginctl enable-linger $(id -un)"
      fi ;;
    off)
      have_user_systemd || die "no systemd user session here"
      systemctl --user disable "$UNIT" >/dev/null 2>&1 || true
      say "autostart off (the page keeps running until: scripts/video.sh down)" ;;
    status)
      if unit_enabled; then say "autostart   on  ($UNIT, $(systemctl --user is-active "$UNIT" 2>/dev/null || true))"
      else say "autostart   off (scripts/video.sh autostart on)"; fi ;;
    *) die "usage: video.sh autostart on|off|status" ;;
  esac
}

# measured_run_guard — refuse to load the video model while a measured run
# owns the card. gpu_holders below sees only processes ALREADY on the card;
# a campaign between two cells (or with a cell's server still loading)
# shows none, yet holds scripts/gpu-lease.sh's lease, and ComfyUI would take
# nearly all of the card from its next cell. start.sh and update.sh refuse
# under that lease; so does this. An eval arm on this host holds the
# eval-arm lock (agents/eval_lock.py, host-wide whatever checkout it runs
# from) whether or not it took the lease. The lease is only CHECKED, never
# held for the engine's lifetime: a lease that outlives the command would
# make every later ./start.sh refuse until `engine-down`.
measured_run_guard() {
  [[ "${1:-}" == --ignore-lease ]] && return 0
  local out rc=0
  if [[ -x "$REPO/scripts/gpu-lease.sh" ]]; then
    out="$("$REPO/scripts/gpu-lease.sh" check 2>/dev/null)" || rc=$?
    [[ $rc -ne 4 ]] || die "the GPU lease is $out — a measured job owns the card. Wait for it (scripts/gpu-lease.sh status), or: scripts/video.sh up --ignore-lease"
  fi
  if [[ -f "$REPO/agents/eval_lock.py" ]] && command -v python3 >/dev/null; then
    rc=0; out="$(python3 "$REPO/agents/eval_lock.py" --check 2>&1)" || rc=$?
    case "$rc" in
      0) ;;
      4) die "an eval arm is running on this host — ${out#live: }. Wait for it (python3 agents/eval_lock.py), or: scripts/video.sh up --ignore-lease" ;;
      *) die "could not read the eval-arm lock (agents/eval_lock.py --check: rc=$rc) — unknown is not free; scripts/video.sh up --ignore-lease if you are sure" ;;
    esac
  fi
}

cmd_up() {
  case "${1:-}" in ""|--ignore-lease) ;; *) die "usage: video.sh up [--ignore-lease]" ;; esac
  [[ -x "$BV_HOME/venv/bin/python" && -d "$BV_HOME/ComfyUI" ]] \
    || die "the engine is not installed yet: scripts/video.sh install   (the page alone: scripts/video.sh page)"
  prepare_dirs
  write_model_paths      # every time: the file is ours, and the folder list grows
  if ! alive "$RUN/engine.pid"; then
    measured_run_guard "${1:-}"
    local held; held="$(gpu_holders)"
    if [[ -n "$held" ]]; then
      say "the GPU is in use:"; say "$held" | sed 's/^/  /'
      die "stop that first (an LLM: ./stop.sh). The video model needs the whole card. The page alone, to see results meanwhile: scripts/video.sh page"
    fi
    # `cd; cmd &`, never `cd && cmd &`: the second backgrounds a subshell, so
    # $! is that shell (not the engine) and it keeps our stdout open.
    ( cd "$BV_HOME/ComfyUI" || exit 1
      setsid nohup "$BV_HOME/venv/bin/python" main.py \
        --listen 127.0.0.1 --port "$ENGINE_PORT" --disable-auto-launch \
        --extra-model-paths-config "$BV_HOME/extra_model_paths.yaml" \
        --output-directory "$BEAST_VIDEO_DIR/engine-output" \
        --input-directory "$BEAST_VIDEO_DIR/engine-input" \
        > "$RUN/engine.log" 2>&1 < /dev/null & echo $! > "$RUN/engine.pid" )
    say "engine starting (pid $(cat "$RUN/engine.pid"))…"
    wait_http "http://127.0.0.1:$ENGINE_PORT/system_stats" 180 \
      || die "the engine did not answer within 3 minutes: tail $RUN/engine.log"
  fi
  say "engine up on 127.0.0.1:$ENGINE_PORT"
  start_server
  say "beast-diffusion up on $(cat "$RUN/server.bind" 2>/dev/null || echo "$BIND"):$PORT (clips in $BEAST_VIDEO_DIR/data)"
  ts_url
}

stop_one() {  # pidfile name
  if alive "$1"; then
    local pid; pid="$(cat "$1")"
    kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    local i; for (( i = 0; i < 20; i++ )); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    kill -0 "$pid" 2>/dev/null && { kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true; }
    say "stopped $2"
  fi
  rm -f "$1"
}

cmd_down() {
  # Through the unit when it owns the page: a plain kill would be undone by Restart=always.
  if unit_active; then systemctl --user stop "$UNIT" || true; say "stopped beast-diffusion (its unit; autostart stays on)"; fi
  stop_one "$RUN/server.pid" "beast-diffusion"
  rm -f "$RUN/server.bind"
  stop_one "$RUN/engine.pid" "the engine (the card is free)"
}

ts_bin() { command -v tailscale 2>/dev/null || true; }
ts_url() {
  local ts; ts="$(ts_bin)"; [[ -n "$ts" ]] || return 0
  local bound; bound="$(cat "$RUN/server.bind" 2>/dev/null || true)"
  if [[ -n "$bound" && "$bound" != 127.* && "$bound" != "localhost" ]]; then
    local h; h="$("$ts" status --json 2>/dev/null | sed -n 's/.*"DNSName": *"\([^"]*\)\.".*/\1/p' | head -1)"
    say "open it from your tailnet: http://${h:-$bound}:$PORT/"
    return 0
  fi
  if "$ts" serve status 2>/dev/null | grep -q ":$TS_PORT "; then
    local host; host="$("$ts" status --json 2>/dev/null | sed -n 's/.*"DNSName": *"\([^"]*\)\.".*/\1/p' | head -1)"
    say "open it from your tailnet: https://${host:-<this-rig>}:$TS_PORT/"
  else
    say "not published yet: scripts/video.sh publish"
  fi
}

cmd_publish() {
  local ts; ts="$(ts_bin)"; [[ -n "$ts" ]] || die "tailscale is not installed"
  # Tailnet only (serve, never funnel), and only the service: ComfyUI stays on loopback.
  "$ts" serve --bg --https="$TS_PORT" "http://127.0.0.1:$PORT" >/dev/null \
    || die "tailscale serve refused (try: sudo tailscale set --operator=\$USER, then again)"
  ts_url
}

cmd_unpublish() {
  local ts; ts="$(ts_bin)"; [[ -n "$ts" ]] || die "tailscale is not installed"
  "$ts" serve --https="$TS_PORT" off >/dev/null 2>&1 || true
  say "unpublished :$TS_PORT"
}

cmd_status() {
  if alive "$RUN/engine.pid"; then say "engine      up   (pid $(cat "$RUN/engine.pid"), 127.0.0.1:$ENGINE_PORT)"; else say "engine      down"; fi
  if alive "$RUN/server.pid"; then say "beast-diffusion up   (pid $(cat "$RUN/server.pid"), $(cat "$RUN/server.bind" 2>/dev/null || echo 127.0.0.1):$PORT)"; else say "beast-diffusion down"; fi
  cmd_autostart status
  command -v nvidia-smi >/dev/null && say "card        $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader | head -1) used"
  say "clips       $BEAST_VIDEO_DIR/data/jobs ($(find "$BEAST_VIDEO_DIR/data/jobs" -name clip.mp4 2>/dev/null | wc -l | tr -d ' ') stored)"
  ts_url
}

case "${1:-status}" in
  install)   cmd_install ;;
  up)        cmd_up "${2:-}" ;;
  page)      cmd_page "${2:-}" ;;
  engine-down) cmd_engine_down ;;
  install-page) cmd_install_page ;;
  autostart) cmd_autostart "${2:-status}" ;;
  down)      cmd_down ;;
  status)    cmd_status ;;
  publish)   cmd_publish ;;
  unpublish) cmd_unpublish ;;
  logs)      exec tail -n 40 -F "$RUN/engine.log" "$RUN/server.log" ;;
  -h|--help|help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0" ;;
  *) die "unknown command: $1 (install|install-page|up|page|engine-down|down|autostart|status|publish|unpublish|logs)" ;;
esac
