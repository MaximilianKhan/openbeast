#!/bin/bash
# Uninstall the RIG. (A client removes itself with `openbeast-client uninstall`.)
#
#   ./scripts/uninstall.sh                 # DRY RUN: prints every step, touches nothing
#   ./scripts/uninstall.sh --go            # stop, unpublish, remove build/venv/runtime ephemera
#   ./scripts/uninstall.sh --go --purge-weights   # ...and the registry-listed model weights in WEIGHTS_DIR
#   ./scripts/uninstall.sh --go --purge-data      # ...and Open WebUI's volume + the workspace
#                                                 #    (chats, accounts, artifacts) + the session ledger
#   ./scripts/uninstall.sh --go --purge-state     # ...and all of .run/ (device registry, audit logs,
#                                                 #    artifact URL key, SSD wear history)
#   ./scripts/uninstall.sh --go --purge-conf      # ...and openbeast.conf (the per-install secrets)
#   ./scripts/uninstall.sh --go --purge-all       # every --purge-* above: a genuinely clean slate
#   ./scripts/uninstall.sh --go --purge-build     # remove llama.cpp/ even if it holds local work
#
# WHAT IS ALWAYS KEPT, unless its --purge flag says otherwise: the weights (the
# expensive part to re-download), openbeast.conf (a reinstall then picks up
# where you left off), Open WebUI's data volume (your chats and accounts), the
# workspace in FILES_DIR (what the model wrote for you, every published
# artifact), and the durable state in .run/ (enrolled devices, audit trails,
# the session ledger, the artifact raw-URL key). llama.cpp/ is also kept when
# it has local-only branches, stashes or uncommitted changes. The repo checkout
# itself is never deleted — `rm -rf` the directory yourself when you are done.
#
# The footprint this undoes: the running processes and containers,
# beast-diffusion (scripts/video.sh: its page and engine are stopped, its
# autostart unit removed, its :8448 mount taken down), OpenBeast's own
# tailscale serve mounts (its ports only — other mounts on the machine are
# left published; changed as tailscaled's operator without sudo when this
# user is one, as setup-tailscale.sh does), the user systemd units, and
# llama.cpp/ venv/ .run/. --purge-weights deletes only the files scripts/weights.registry names
# (and unfinished fetch-weight.sh downloads); anything else in WEIGHTS_DIR is
# listed and kept.
#
# NOT removed, because they live outside the checkout and may be shared with
# other software — the last step lists the ones present, with the command to
# remove each: pip --user packages in ~/.local, sandlock and its profile, the
# skill scanner's venv, a client-mode install, beast-diffusion's home and its
# clips, the engine installs in ~/.local/opt (Basalt, Maya, TensorFold), the
# engines' model dir, scripts/weights-download.sh's root (~/Documents/weights)
# when it is not WEIGHTS_DIR, container images, and
# tailscale itself.
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
GO=0; PW=0; PD=0; PC=0; PS=0; PB=0
for a in "$@"; do
  case "$a" in
    --go) GO=1 ;;
    --purge-weights) PW=1 ;; --purge-data) PD=1 ;; --purge-conf) PC=1 ;;
    --purge-state) PS=1 ;; --purge-build) PB=1 ;;
    --purge-all) PW=1; PD=1; PC=1; PS=1 ;;
    -h|--help) awk 'NR > 1 && !/^#/ {exit} NR > 1 {sub(/^# ?/, ""); print}' "$0"; exit 0 ;;
    *) echo "unknown option: $a (see --help)" >&2; exit 2 ;;
  esac
done

# ---- Where the data lives: resolved EXACTLY as the stack resolves it ---------
# lib/conf.sh is NOT sourced: it has a side effect (it generates and appends a
# SearXNG secret to openbeast.conf), which is the last thing an uninstall
# should do. lib/weights.sh has no such side effect, so WEIGHTS_DIR comes from
# it — env, then conf, then repo/weights if present, else ../weights, with ~
# expanded and relative paths anchored to the repo. It `exit 1`s when the dir
# is missing, so it runs in a subshell whose EXIT trap reports the resolved
# path either way (it is assigned before that check).
_weights_dir() {
  ( trap 'printf "%s" "${WEIGHTS_DIR:-}"' EXIT
    # shellcheck source=scripts/lib/weights.sh
    OPENBEAST_WEIGHTS_MKDIR=0 source "$SCRIPT_DIR/lib/weights.sh" ) 2>/dev/null
}
# The same parse as conf.sh's _ob_conf_value (trim + one pair of quotes; no
# inline comments), so a value means here what it means to the stack.
_conf_value() {
  local key="$1" conf="$REPO_DIR/openbeast.conf" line
  [[ -f "$conf" ]] || return 1
  line="$(grep -E "^[[:space:]]*${key}[[:space:]]*=" "$conf" 2>/dev/null | tail -n1)" || return 1
  [[ -n "$line" ]] || return 1
  line="${line#*=}"
  line="${line#"${line%%[![:space:]]*}"}"   # ltrim
  line="${line%"${line##*[![:space:]]}"}"   # rtrim
  line="${line#\"}"; line="${line%\"}"
  line="${line#\'}"; line="${line%\'}"
  [[ -n "$line" ]] && printf '%s\n' "$line"
}
# ~ expanded (the agents expanduser() FILES_DIR) and a relative path anchored
# to the repo — never to whatever directory this script was launched from.
_abs_path() {
  local p="$1"
  # shellcheck disable=SC2088  # matching a literal ~, not expanding one
  case "$p" in "~") p="$HOME" ;; "~/"*) p="$HOME/${p#\~/}" ;; esac
  case "$p" in /*) ;; *) p="$REPO_DIR/$p" ;; esac
  # Lexical normalisation only (-s): `..` and a trailing / go, but a symlinked
  # weights dir stays the link — rm -rf removes the link, not the NAS behind it.
  realpath -m -s -- "$p" 2>/dev/null || printf '%s\n' "$p"
}
WEIGHTS_DIR="$(_weights_dir)"
[[ -n "$WEIGHTS_DIR" ]] || WEIGHTS_DIR="$REPO_DIR/../weights"
WEIGHTS_DIR="$(_abs_path "$WEIGHTS_DIR")"
FILES_DIR="$(_abs_path "${OPENBEAST_FILES_DIR:-$(_conf_value FILES_DIR || echo "$HOME/openbeast-files")}")"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

# ts_admin (lib/net.sh, shared with setup-tailscale.sh): a serve change runs
# without sudo when this user is tailscaled's operator — which is how a Spark
# is set up, and what lets this run over ssh with no tty — else through sudo.
# net.sh only defines functions; the fallback is for a stripped copy.
if [[ -f "$SCRIPT_DIR/lib/net.sh" ]]; then
  # shellcheck source=scripts/lib/net.sh
  source "$SCRIPT_DIR/lib/net.sh"
fi
declare -F ts_admin >/dev/null || ts_admin() { sudo tailscale "$@"; }

# beast-diffusion (scripts/video.sh): its own home, page unit and tailnet
# port, all outside the stack's. Resolved as video.sh resolves them: the env,
# then (the clip folder) openbeast.conf's BEAST_VIDEO_DIR, then the unit
# `autostart on` wrote — the record of which home, port and folder the
# running page uses — then video.sh's defaults.
BV_UNIT="beast-diffusion-page.service"
_bv_unit_env() {   # _bv_unit_env KEY — that Environment= value in the unit file
  [[ -f "$UNIT_DIR/$BV_UNIT" ]] || return 1
  sed -n "s/^Environment=$1=//p" "$UNIT_DIR/$BV_UNIT" 2>/dev/null | tail -n1 | grep .
}
BV_HOME="${BEAST_VIDEO_HOME:-$(_bv_unit_env BEAST_VIDEO_HOME || echo "$HOME/beast-video")}"
BV_PORT="${BEAST_VIDEO_PORT:-$(_bv_unit_env BEAST_VIDEO_PORT || echo 3010)}"
BV_DIR="${BEAST_VIDEO_DIR:-$(_conf_value BEAST_VIDEO_DIR || _bv_unit_env BEAST_VIDEO_DIR || echo "$BV_HOME/data")}"
BV_HOME="$(_abs_path "$BV_HOME")"; BV_DIR="$(_abs_path "$BV_DIR")"
BV_TS="${BEAST_VIDEO_TS_PORT:-8448}"
[[ "$BV_TS" =~ ^[0-9]+$ ]] || BV_TS=8448
_bv_present() { [[ -d "$BV_HOME" || -f "$UNIT_DIR/$BV_UNIT" ]]; }

say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
do_() {                              # do_ <description> -- <command...>
  local desc="$1"; shift; [[ "${1:-}" == "--" ]] && shift
  if [[ $GO -eq 1 ]]; then
    printf '  %-6s %s\n' "do" "$desc"
    "$@" || printf '  %-6s %s (rc=%s — continuing)\n' "!" "$desc" "$?"
  else
    printf '  %-6s %s\n' "would" "$desc"
  fi
  return 0
}
keep() { printf '  %-6s %s\n' "keep" "$*"; }

# Refuse an rm -rf whose target is not plainly a data directory: not absolute
# after resolution, the filesystem root, a system tree, $HOME, the checkout, or
# anything that CONTAINS $HOME or the checkout. A mistyped conf value
# (WEIGHTS_DIR=~ , =.. , =/usr) must cost a refusal, never a home directory.
_rm_target_ok() {
  local p real home repo
  real="$(realpath -m -- "$1" 2>/dev/null)" || return 1
  home="$(realpath -m -- "$HOME" 2>/dev/null)"; repo="$(realpath -m -- "$REPO_DIR" 2>/dev/null)"
  [[ "$real" == /?* ]] || return 1
  for p in "$home" "$repo"; do
    [[ -n "$p" && "$p/" == "$real/"* ]] && return 1   # equal to, or an ancestor of
  done
  case "$real" in
    /*/*) ;;                                           # at least two levels deep
    *) return 1 ;;
  esac
  case "$real/" in
    /bin/*|/boot/*|/dev/*|/etc/*|/lib/*|/lib32/*|/lib64/*|/proc/*|/run/*|/sbin/*|/sys/*|/usr/*) return 1 ;;
  esac
  return 0
}
# purge_dir <path> <description>: rm -rf behind the guard, and say so when the
# target is missing — a purge that silently does nothing reads as a success.
purge_dir() {
  local p="$1" desc="$2"
  if [[ ! -e "$p" && ! -L "$p" ]]; then
    say "  not found at $p — nothing to purge"
  elif ! _rm_target_ok "$p"; then
    say "  REFUSE rm -rf $p — resolves to $(realpath -m -- "$p" 2>/dev/null), which is not a"
    say "         data directory this script may delete (root, a system tree, \$HOME, the"
    say "         checkout, or a parent of one). Nothing removed; remove it by hand."
  else
    do_ "rm -rf $p  ($desc)" -- rm -rf -- "$p"
  fi
}

[[ $GO -eq 1 ]] || say "DRY RUN — nothing below is executed. Re-run with --go."

step "1. Stop everything (services, containers, the daemon scope)"
if [[ -x "$REPO_DIR/stop.sh" ]]; then
  do_ "./stop.sh" -- "$REPO_DIR/stop.sh"
else
  say "  stop.sh missing — skipping"
fi
# ./stop.sh never stops beast-diffusion (its page outlives the stack on
# purpose, and its engine is started by hand), so it is stopped here, through
# video.sh, with the home and port its unit names.
if _bv_present && [[ -x "$REPO_DIR/scripts/video.sh" ]]; then
  do_ "scripts/video.sh down  (beast-diffusion: the page and the engine)" -- \
    env BEAST_VIDEO_HOME="$BV_HOME" BEAST_VIDEO_PORT="$BV_PORT" BEAST_VIDEO_DIR="$BV_DIR" \
    "$REPO_DIR/scripts/video.sh" down
  if [[ -f "$UNIT_DIR/$BV_UNIT" ]]; then
    do_ "scripts/video.sh autostart off  (its unit file goes in step 3)" -- \
      env BEAST_VIDEO_HOME="$BV_HOME" BEAST_VIDEO_PORT="$BV_PORT" BEAST_VIDEO_DIR="$BV_DIR" \
      "$REPO_DIR/scripts/video.sh" autostart off
  fi
elif _bv_present; then
  say "  beast-diffusion is installed ($BV_HOME) but scripts/video.sh is missing — its unit is removed in step 3"
fi

step "2. Unpublish from the tailnet"
if command -v tailscale >/dev/null 2>&1; then
  # ONLY the ports setup-tailscale.sh mounts, one `--https=<port> off` each.
  # This used to be `tailscale serve reset`, which drops EVERY serve mount on
  # the machine — including ones that have nothing to do with OpenBeast.
  _serve="$(tailscale serve status 2>/dev/null || true)"
  _ours=0
  # ntfy may sit on NTFY_TS_PORT instead of :8447 (spark-1 and the rig keep
  # the status dashboard on :8447; extensions/ntfy/README.md § Port clash).
  _nts="${OPENBEAST_NTFY_TS_PORT:-$(_conf_value NTFY_TS_PORT || echo 8447)}"
  [[ "$_nts" =~ ^[0-9]+$ ]] || _nts=8447
  _rows=("443|Open WebUI" "8443|inference" "8444|beast-slot" "8445|beast-chat"
         "8446|beast-artifact" "8447|ntfy" "8889|SearXNG")
  [[ "$_nts" == 8447 ]] || _rows+=("$_nts|ntfy")
  # beast-diffusion's page (scripts/video.sh publish, BEAST_VIDEO_TS_PORT) —
  # one row per port: ntfy moved onto the same port is already listed.
  [[ "$BV_TS" == "$_nts" || "$BV_TS" == 8447 ]] || _rows+=("$BV_TS|beast-diffusion")
  for _row in "${_rows[@]}"; do
    _port="${_row%%|*}"
    # The default :443 entry prints WITHOUT a port token (as in
    # setup-tailscale.sh's mount table).
    if [[ "$_port" == 443 ]]; then _re='^https://[^ :]+(:443)?( |$)'; else _re="^https://[^ ]+:$_port( |\$)"; fi
    if grep -qE "$_re" <<< "$_serve"; then
      _ours=1
      do_ "tailscale serve --https=$_port off  (${_row#*|})" -- ts_admin serve --https="$_port" off
    fi
  done
  [[ $_ours -eq 1 ]] || say "  nothing of OpenBeast's is published — skipping"
  while IFS= read -r _m; do
    [[ -n "$_m" ]] || continue
    keep "serve mount ${_m%% *} — not one of OpenBeast's ports; left published"
  done < <(grep -E '^[a-z+]+://' <<< "$_serve" \
             | grep -vE "^https://[^ :]+(:(443|8443|8444|8445|8446|8447|8889|$_nts|$BV_TS))?( |\$)" || true)
else
  say "  tailscale not installed — skipping"
fi

step "3. User systemd units"
for u in openbeast.service openbeast-watchdog.timer openbeast-watchdog.service \
         openbeast-logrotate.timer openbeast-logrotate.service "$BV_UNIT"; do
  if [[ -e "$UNIT_DIR/$u" ]]; then
    do_ "systemctl --user disable --now $u" -- systemctl --user disable --now "$u"
    do_ "rm $UNIT_DIR/$u" -- rm -f "$UNIT_DIR/$u"
  fi
done
do_ "systemctl --user stop openbeast-stack (transient daemon scope, if any)" -- bash -c 'systemctl --user stop openbeast-stack 2>/dev/null; systemctl --user reset-failed openbeast-stack 2>/dev/null; true'
[[ $GO -eq 1 ]] && systemctl --user daemon-reload 2>/dev/null

step "4. Build, venv, runtime state"
# llama.cpp/ is a build tree — and, in this project's own workflow, where
# llama.cpp patches are developed on local branches. Local-only commits,
# stashes and uncommitted edits exist nowhere else, so they keep the tree
# unless --purge-build says otherwise. A tree git cannot inspect is kept too.
_llama_local_work() {               # prints what would be lost; rc 0 = there is some
  local d="$REPO_DIR/llama.cpp" out
  [[ -e "$d/.git" ]] || return 1    # not a clone (e.g. a bundle's source tarball)
  if ! out="$(git -C "$d" log --branches --not --remotes --oneline 2>/dev/null)"; then
    echo "git cannot read the clone, so local work cannot be ruled out"; return 0
  fi
  [[ -n "$out" ]] && echo "$(wc -l <<< "$out") commit(s) on local branches that no remote has"
  local st; st="$(git -C "$d" status --porcelain 2>/dev/null)" || st="?"
  [[ -n "$st" ]] && echo "uncommitted changes or untracked files"
  local sl; sl="$(git -C "$d" stash list 2>/dev/null)" || sl=""
  [[ -n "$sl" ]] && echo "$(wc -l <<< "$sl") stash entr(y/ies)"
  [[ -n "$out$st$sl" ]]
}
if [[ -e "$REPO_DIR/llama.cpp" ]]; then
  if _lw="$(_llama_local_work)" && [[ $PB -eq 0 ]]; then
    keep "llama.cpp/ — it holds local work that exists nowhere else:"
    while IFS= read -r _l; do say "           - $_l"; done <<< "$_lw"
    say "         (git -C llama.cpp log --branches --not --remotes shows it; push or"
    say "          export it, or add --purge-build to remove the tree anyway)"
  else
    do_ "rm -rf llama.cpp/" -- rm -rf -- "$REPO_DIR/llama.cpp"
  fi
fi
[[ -e "$REPO_DIR/venv" ]] && do_ "rm -rf venv/" -- rm -rf -- "$REPO_DIR/venv"
# .run/ mixes process ephemera with DURABLE state: clients.json (beast-gate's
# device registry — a key is shown once and cannot be recovered), the
# *-audit.jsonl trails, artifact-raw.key (every kept artifact's /raw URL is
# signed with it), sessions/ (the job/chat ledger), ssd-wear.json. Without
# --purge-state only the ephemera go — pidfiles, locks, per-process tokens,
# sockets, logs — and everything else is listed as kept.
RUN="$REPO_DIR/.run"
if [[ -d "$RUN" ]]; then
  if [[ $PS -eq 1 ]]; then
    do_ "rm -rf .run/  (--purge-state: device registry, audit logs, keys, ledger, everything)" -- rm -rf -- "$RUN"
  else
    _eph=(); _kept=()
    shopt -s nullglob dotglob
    for _f in "$RUN"/*; do
      _b="${_f##*/}"
      if [[ -f "$_f" || -S "$_f" ]]; then
        case "$_b" in
          *.pid|*.lock|*.token|*.sock|*.log|*.log.[0-9]*|serve-script) _eph+=("$_f"); continue ;;
        esac
      fi
      _kept+=("$_b")
    done
    shopt -u nullglob dotglob
    if [[ ${#_eph[@]} -gt 0 ]]; then
      do_ "rm .run/ ephemera: ${#_eph[@]} pidfile/lock/token/log file(s)" -- rm -f -- "${_eph[@]}"
    fi
    if [[ $PD -eq 1 && -d "$RUN/sessions" ]]; then
      do_ "rm -rf .run/sessions/  (the session ledger — --purge-data)" -- rm -rf -- "$RUN/sessions"
      _k2=(); for _b in "${_kept[@]}"; do [[ "$_b" == sessions ]] || _k2+=("$_b"); done
      _kept=("${_k2[@]}")
    fi
    if [[ ${#_kept[@]} -gt 0 ]]; then
      _named=()
      for _b in "${_kept[@]}"; do
        case "$_b" in
          clients.json|clients-lastseen.json|*-audit.jsonl*|artifact-raw.key|ssd-wear.json|sessions|chat-operators) _named+=("$_b") ;;
        esac
      done
      keep ".run/ durable state — ${#_kept[@]} entr(y/ies)${_named[*]:+, including: ${_named[*]}} — --purge-state removes it"
    fi
  fi
fi

step "5. Containers' images and data"
if command -v docker >/dev/null 2>&1; then
  # Only THIS compose project's volume: selected by the labels compose stamps
  # on it (the project is pinned to `openbeast` in docker-compose.yml), never
  # by a name pattern — another Open WebUI install's `<project>_open-webui-data`
  # is someone else's chats. Look-alikes are listed and kept.
  _ours="$(docker volume ls -q --filter label=com.docker.compose.project=openbeast \
             --filter label=com.docker.compose.volume=open-webui-data 2>/dev/null || true)"
  _alike="$(docker volume ls -q 2>/dev/null | grep -E 'open-webui-data$' || true)"
  if [[ $PD -eq 1 ]]; then
    for v in $_ours; do
      do_ "docker volume rm $v  (Open WebUI: chats, accounts, settings)" -- docker volume rm "$v"
    done
    [[ -n "$_ours" ]] || say "  no volume labelled com.docker.compose.project=openbeast — nothing to purge"
  else
    keep "Open WebUI's data volume (chats, accounts) — --purge-data removes it"
  fi
  for v in $_alike; do
    grep -qxF -- "$v" <<< "$_ours" && continue
    keep "docker volume $v — not labelled as this compose project's; never removed here"
    [[ "$v" == models_open-webui-data ]] && say "         (the pre-rename OpenBeast project was \`models\` — if this is yours: docker volume rm $v)"
  done
  say "  (container images are kept — step 9 names them and the command that removes only them)"
else
  say "  docker not installed — skipping"
fi

step "6. The workspace — $FILES_DIR"
if [[ $PD -eq 1 ]]; then
  purge_dir "$FILES_DIR" "per-user shards, artifacts"
else
  keep "$FILES_DIR (what the model wrote for you, every published page) — --purge-data removes it"
fi

step "7. Model weights — $WEIGHTS_DIR"
# --purge-weights removes what OpenBeast put there and nothing else: the files
# scripts/weights.registry names, plus fetch-weight.sh's .fetch.* staging
# dirs. The default WEIGHTS_DIR is the SIBLING ../weights — clone into
# ~/models/ and that is ~/models/weights, which may well hold GGUFs from
# other tools. `rm -rf` on the directory took those too.
purge_weights() {
  local dir="$1" reg="$SCRIPT_DIR/weights.registry" name f n_listed=0 kept=()
  if [[ ! -e "$dir" && ! -L "$dir" ]]; then
    say "  not found at $dir — nothing to purge"; return 0
  fi
  if ! _rm_target_ok "$dir"; then
    say "  REFUSE rm -rf $dir — resolves to $(realpath -m -- "$dir" 2>/dev/null), which is not a"
    say "         data directory this script may delete (root, a system tree, \$HOME, the"
    say "         checkout, or a parent of one). Nothing removed; remove it by hand."
    return 0
  fi
  if [[ ! -f "$reg" ]]; then
    say "  $reg is missing, so there is no list of the weights OpenBeast"
    say "  downloaded — nothing removed. Delete what you no longer want by hand: ls \"$dir\""
    return 0
  fi
  local -A listed=()
  while IFS=$'\t' read -r _ _ name _; do
    case "$name" in ""|.|..|*/*) continue ;; esac
    listed["$name"]=1
  done < <(grep -v '^[[:space:]]*#' "$reg")
  shopt -s nullglob dotglob
  for f in "$dir"/*; do
    name="${f##*/}"
    if [[ -n "${listed[$name]:-}" && ( -f "$f" || -L "$f" ) ]]; then
      n_listed=$((n_listed + 1))
      do_ "rm $name  ($(du -sh "$f" 2>/dev/null | cut -f1 || echo '?'))" -- rm -f -- "$f"
    elif [[ "$name" == .fetch.* ]]; then
      do_ "rm -rf $name  (an unfinished fetch-weight.sh download)" -- rm -rf -- "$f"
    else
      kept+=("$name")
    fi
  done
  shopt -u nullglob dotglob
  [[ $n_listed -gt 0 ]] || say "  none of the weights in scripts/weights.registry are here"
  if [[ ${#kept[@]} -gt 0 ]]; then
    for name in "${kept[@]}"; do
      keep "$name — not in scripts/weights.registry (OpenBeast did not download it)"
    done
    say "  ${#kept[@]} entr(y/ies) kept, so $dir stays. Remove them yourself if they are yours to remove."
  elif [[ -L "$dir" ]]; then
    do_ "rm $dir  (the now-empty weights dir was a symlink — the link goes, its target stays)" -- rm -f -- "$dir"
  else
    do_ "rmdir $dir  (empty)" -- rmdir -- "$dir"
  fi
}
if [[ $PW -eq 1 ]]; then
  purge_weights "$WEIGHTS_DIR"
else
  keep "$WEIGHTS_DIR ($(du -sh "$WEIGHTS_DIR" 2>/dev/null | cut -f1 || echo '?') — the expensive part to re-download) — --purge-weights removes it"
fi

step "8. openbeast.conf"
if [[ $PC -eq 1 ]]; then
  if [[ -f "$REPO_DIR/openbeast.conf" ]]; then
    do_ "rm openbeast.conf  (per-install secrets: SearXNG, JWT, API keys)" -- rm -f "$REPO_DIR/openbeast.conf"
  else
    say "  not found at $REPO_DIR/openbeast.conf — nothing to purge"
  fi
else
  keep "openbeast.conf (a reinstall picks up where you left off) — --purge-conf removes it"
fi

step "9. Left on this machine, outside the checkout (never removed by this script)"
# Honest accounting: these were put there by bootstrap.sh / setup-*.sh, are
# shared with whatever else the user runs, and are theirs to remove. Only the
# ones actually present are listed, each with the command that removes it.
_left_any=0
_left() { _left_any=1; printf '  %-6s %s\n' "left" "$1"; shift; for _l in "$@"; do say "           $_l"; done; }
_usite="$(python3 -c 'import site; print(site.getusersitepackages())' 2>/dev/null || true)"
if [[ -n "$_usite" && -d "$_usite" ]]; then
  _left "python packages in $_usite (bootstrap.sh installs with pip --user)" \
        "remove OpenBeast's: python3 -m pip uninstall -y -r \"$REPO_DIR/agents/requirements.txt\""
fi
if [[ -e "$HOME/.local/bin/sandlock" || -d "$HOME/.config/sandlock" ]]; then
  _left "sandlock (scripts/setup-sandlock.sh): ~/.local/bin/sandlock, ~/.config/sandlock/" \
        "remove: rm -f ~/.local/bin/sandlock ~/.local/bin/.sandlock-commit; rm -rf ~/.config/sandlock"
fi
_xdg_data="${XDG_DATA_HOME:-$HOME/.local/share}"
if [[ -d "$_xdg_data/openbeast" ]]; then
  _left "$_xdg_data/openbeast (the skill scanner's venv)" "remove: rm -rf \"$_xdg_data/openbeast\""
fi
if [[ -d "$_xdg_data/local-llm-skills" ]]; then
  _left "$_xdg_data/local-llm-skills (your global skills — not OpenBeast's to delete)"
fi
if [[ -d "$HOME/.openbeast-client" || -f "$HOME/.openbeast-client.env" ]]; then
  _left "client mode on this machine (~/.openbeast-client)" \
        "remove: \"$REPO_DIR/scripts/setup-client.sh\" --uninstall"
fi
# OpenBeast's OWN images, as its compose files pin them. This used to say
# `docker image prune -a`, which deletes every image on the machine that no
# container uses — other projects' included — under a header promising that
# shared things are only listed.
if command -v docker >/dev/null 2>&1; then
  _imgs="$(cat "$REPO_DIR/docker-compose.yml" "$REPO_DIR"/extensions/*/compose.yaml 2>/dev/null \
            | sed -nE "s/^[[:space:]]*image:[[:space:]]*[\"']?([^\"' #]+).*/\1/p" | sort -u | tr '\n' ' ' || true)"
  _imgs="${_imgs% }"
  if [[ -n "$_imgs" ]]; then
    _repos="$(tr ' ' '\n' <<< "$_imgs" | sed -E 's/@.*//; s/:[^/]*$//' | sort -u | tr '\n' ' ')"
    _left "container images (Open WebUI, SearXNG, extensions)" \
          "remove: docker image rm $_imgs" \
          "older versions of the same images: docker images <name> for each of: ${_repos% }"
  fi
fi
_du() { du -sh -- "$1" 2>/dev/null | cut -f1 | grep . || echo '?'; }
_same_dir() { [[ "$(realpath -m -- "$1" 2>/dev/null)" == "$(realpath -m -- "$2" 2>/dev/null)" ]]; }
# beast-diffusion: its engine (ComfyUI), venvs, logs — and the clips, presets
# and settings people made with it, which cannot be made again.
if [[ -d "$BV_HOME" ]]; then
  _left "beast-diffusion's home $BV_HOME ($(_du "$BV_HOME"): ComfyUI, its venvs, logs)" \
        "remove: rm -rf \"$BV_HOME\"   (check $BV_HOME/data first if the clips live there)"
fi
if [[ -d "$BV_DIR" ]] && [[ "$(realpath -m -- "$BV_DIR")/" != "$(realpath -m -- "$BV_HOME")/"* ]]; then
  _left "beast-diffusion's clips, presets and settings in $BV_DIR ($(_du "$BV_DIR"))" \
        "yours to keep or remove: rm -rf \"$BV_DIR\""
fi
# The engines scripts/engine.sh installs (scripts/engines/*.sh), side by side
# per version, plus the link to the active one.
shopt -s nullglob
_eng=()
for _o in "${OB_ENGINE_BASALT_OPT:-$HOME/.local/opt}"/basalt* \
          "${OB_ENGINE_MAYA_OPT:-$HOME/.local/opt}"/maya* \
          "$HOME/.local/opt"/tensorfold*; do
  _eng+=("$_o")
done
shopt -u nullglob
if [[ ${#_eng[@]} -gt 0 ]]; then
  _engl=(); for _o in "${_eng[@]}"; do
    if [[ -L "$_o" ]]; then _engl+=("$_o -> $(readlink -- "$_o")")
    else _engl+=("$_o ($(_du "$_o"))"); fi
  done
  _left "engine installs (scripts/engine.sh: Basalt, Maya, TensorFold)" "${_engl[@]}" \
        "remove one: rm -rf <path>  (scripts/engine.sh list shows which is active)"
fi
# Verified engine checkpoints (TensorFold / vLLM packs: hundreds of GB on a
# Spark), resolved as lib/engine.sh's ob_engine_models_dir resolves them.
_emd="${OPENBEAST_ENGINE_MODELS_DIR:-$(_conf_value ENGINE_MODELS_DIR || true)}"
_emd="$(_abs_path "${_emd:-${MODELS_DIR:-$HOME/openbeast-models}}")"
if [[ -d "$_emd" ]] && ! _same_dir "$_emd" "$WEIGHTS_DIR"; then
  _left "the engines' model dir $_emd ($(_du "$_emd"): verified checkpoints)" \
        "remove: rm -rf \"$_emd\""
fi
# scripts/weights-download.sh's own root, apart from WEIGHTS_DIR unless the
# two were pointed at one folder.
_wdr="$(_abs_path "${WEIGHTS_DOWNLOAD_ROOT:-$HOME/Documents/weights}")"
if [[ -d "$_wdr" ]] && ! _same_dir "$_wdr" "$WEIGHTS_DIR" && ! _same_dir "$_wdr" "$_emd"; then
  _left "Hugging Face downloads in $_wdr ($(_du "$_wdr"): scripts/weights-download.sh)" \
        "remove: rm -rf \"$_wdr\"   (or one model: rm -rf \"$_wdr/ORG/REPO\")"
fi
if command -v tailscale >/dev/null 2>&1; then
  _left "tailscale itself, and this machine's place in your tailnet" \
        "remove: sudo tailscale logout, then uninstall the package"
fi
[[ $_left_any -eq 1 ]] || say "  nothing found"

say ""
if [[ $GO -eq 1 ]]; then
  say "Done. The checkout at $REPO_DIR is yours to delete: rm -rf \"$REPO_DIR\""
else
  say "Nothing was removed. Add --go to execute, and --purge-weights / --purge-data / --purge-state / --purge-conf (or --purge-all) for the parts kept by default."
fi
