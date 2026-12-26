#!/bin/bash
# OpenBeast — update every pulled-in open source component to latest.
# It does NOT update OpenBeast itself: that is `git pull` in this checkout.
#
#   ./scripts/update.sh              # update everything (asks nothing)
#   ./scripts/update.sh --llama      # only llama.cpp (pull + rebuild)
#   ./scripts/update.sh --images     # only container images (Open WebUI, SearXNG)
#   ./scripts/update.sh --python     # only Python deps (mcp, openai, fastapi, uvicorn, PyJWT, hf)
#   ./scripts/update.sh --opencode   # only OpenCode
#   ./scripts/update.sh --check      # show current vs available, change nothing
#   --force    rebuild llama.cpp even if the revision has not moved
#             (the only way to rebuild offline, where there is no pull)
#   --ignore-lease  update even while another job holds the GPU lease or an
#             eval arm holds the eval-arm lock (every component refuses then)
#
# Flags compose: `--llama --images` updates just those two. Full docs and
# per-component notes: docs/UPDATING.md.
#
# Idempotent and safe to re-run. A running stack keeps serving throughout —
# the llama-server binary is replaced on disk while the old inode keeps
# running; restart (./stop.sh && ./start.sh) to pick everything up.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_DIR"

# Not as root (R4-06): on a checkout with no openbeast.conf, sourcing conf.sh
# as root mints a root-owned, mode-600 conf, and from then on every script
# run as the user — scripts/update.sh included — cannot read its own config.
# `id -u`, not $EUID (read-only in bash, so a test could not stub it).
if [[ "$(id -u)" -eq 0 ]]; then
  echo "Error: do not run scripts/update.sh as root (or with sudo) — OpenBeast lives in your user account." >&2
  echo "  A root run leaves a root-owned openbeast.conf that you then cannot read. Run it as your normal user." >&2
  exit 1
fi
# Resolve user config BEFORE any `docker compose up` — conf.sh exports
# OPENBEAST_BIND / OPENBEAST_WEBUI_AUTH / OPENBEAST_API_KEY so recreated
# containers keep the user's auth and bind settings instead of reverting
# to compose defaults. It also resolves GPU_BACKEND (persisted there by
# bootstrap.sh) so update_llama rebuilds with the same backend flavor;
# hardware.sh provides the shared backend → cmake-flags mapping.
source "$REPO_DIR/scripts/lib/conf.sh"
source "$REPO_DIR/scripts/lib/hardware.sh"
source "$REPO_DIR/scripts/lib/pyversions.sh"   # ob_py_versions — installed pin versions, one python3
# Enabled compose fragments, for recreating the stack the way start.sh
# composes it (update_images). Guarded: a partial checkout still updates.
# shellcheck source=/dev/null
[[ -f "$REPO_DIR/scripts/lib/extensions.sh" ]] && source "$REPO_DIR/scripts/lib/extensions.sh"

c_bold=$'\033[1m'; c_grn=$'\033[32m'; c_ylw=$'\033[33m'; c_red=$'\033[31m'; c_rst=$'\033[0m'
step() { echo; echo "${c_bold}==> $*${c_rst}"; }
ok()   { echo "  ${c_grn}✓${c_rst} $*"; }
warn() { echo "  ${c_ylw}!${c_rst} $*"; }
die()  { echo "  ${c_red}✗ $*${c_rst}" >&2; exit 1; }

DO_LLAMA=0; DO_IMAGES=0; DO_PYTHON=0; DO_OPENCODE=0; CHECK_ONLY=0; ANY=0
# --force: rebuild even when the revision has not moved. Needed because on a
# closed network there is no pull, so `before` always equals `after` and the
# "already up to date and built" gate can never open — there was no way to
# ask for a rebuild at all.
FORCE_REBUILD=0
IGNORE_LEASE=0
for arg in "$@"; do
  case "$arg" in
    --llama)    DO_LLAMA=1;    ANY=1 ;;
    --images)   DO_IMAGES=1;   ANY=1 ;;
    --python)   DO_PYTHON=1;   ANY=1 ;;
    --opencode) DO_OPENCODE=1; ANY=1 ;;
    --check)    CHECK_ONLY=1 ;;
    --force)    FORCE_REBUILD=1 ;;
    --ignore-lease) IGNORE_LEASE=1 ;;
    -h|--help)  sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $arg (see --help)" >&2; exit 2 ;;
  esac
done
# No component flags → all components.
if [[ $ANY -eq 0 ]]; then DO_LLAMA=1; DO_IMAGES=1; DO_PYTHON=1; DO_OPENCODE=1; fi

# SAY WHAT THIS IS ABOUT TO DO, before it does it. The name reads as "update
# OpenBeast", and it does not: it moves the upstream COMPONENTS to their
# newest versions (llama.cpp to upstream master, images to their moving tags)
# and never pulls this repo. Someone who wanted the first and got the second,
# unprompted, found out from a changed docker-compose.yml.
_plan=()
[[ $DO_LLAMA -eq 1 ]]    && _plan+=("llama.cpp (pull upstream master + rebuild)")
[[ $DO_IMAGES -eq 1 ]]   && _plan+=("container images (pull newest + re-pin digests)")
[[ $DO_PYTHON -eq 1 ]]   && _plan+=("Python packages (upgrade + re-pin)")
[[ $DO_OPENCODE -eq 1 ]] && _plan+=("OpenCode (upgrade)")
_plan_txt="$(printf '%s, ' "${_plan[@]}")"; _plan_txt="${_plan_txt%, }"
if [[ $CHECK_ONLY -eq 1 ]]; then
  echo "Checking, changing nothing: $_plan_txt. OpenBeast itself is not part of this: 'git pull' updates it."
else
  echo "About to move upstream components to their LATEST: $_plan_txt. This does NOT update OpenBeast itself: that is 'git pull' in $REPO_DIR."
fi

# A bump rewrites files git tracks. Who should commit that depends on who is
# running this, and the script cannot know: the old wording told everyone to
# "commit the digest bump", which is right for a maintainer and sets up a
# conflict on the next `git pull` for everybody else.
note_tracked() { # note_tracked <what changed> [<extra for whoever commits it>]
  warn "$1 changed, and git tracks ${3:-them}.
       Maintaining OpenBeast: review the diff and commit after verifying the stack${2:+ — $2}.
       Just running it: nothing to commit, this box now runs what they say. Before
       your next 'git pull', set the change aside (git stash) so the pull cannot conflict."
}

# ---- llama.cpp: git pull + CUDA rebuild ------------------------------------
update_llama() {
  step "llama.cpp"
  local src="$REPO_DIR/llama.cpp" build="$REPO_DIR/llama.cpp/build"
  # A SOURCE SNAPSHOT is not a fault. An offline bundle (scripts/bundle.sh)
  # lays llama.cpp/ down without a .git: there is nothing to pull into, but
  # the tree can still be reported and rebuilt, and dying here also kept the
  # images / python / opencode steps below from ever running on that box.
  local snapshot=0
  if [[ ! -d "$src/.git" ]]; then
    [[ -f "$src/CMakeLists.txt" ]] \
      || die "llama.cpp/ is not a git clone — run ./bootstrap.sh first"
    snapshot=1
  fi

  # scripts/llama.cpp.ref pins the commit bootstrap.sh checks out (its header
  # says why). --llama is the SANCTIONED bump, the same shape as --images:
  # follow the moving ref (upstream master), then rewrite the pin to what is
  # now built. Only ever to a commit that (a) was just pulled from upstream —
  # never a local commit, and never the revision a hand-pinned detached HEAD
  # or an unreachable remote left in place — and (b) produced a llama-server.
  local pin_file="$REPO_DIR/scripts/llama.cpp.ref" pulled=0
  _move_llama_pin() {
    [[ $pulled -eq 1 ]] || return 0
    local head tip pin
    head="$(git -C "$src" rev-parse HEAD 2>/dev/null || true)"
    tip="$(git -C "$src" rev-parse FETCH_HEAD 2>/dev/null || true)"
    if [[ ! -f "$pin_file" ]]; then
      warn "scripts/llama.cpp.ref is missing, so there is no pin to move and
       ./bootstrap.sh will clone unpinned upstream master. Restore it:
       git checkout -- scripts/llama.cpp.ref"
      return 0
    fi
    if ! [[ "$head" =~ ^[0-9a-f]{40}$ ]] || [[ "$head" != "$tip" ]]; then
      warn "llama.cpp/ is not at the commit just pulled from upstream (local
       commits?), so the pin in scripts/llama.cpp.ref was NOT moved."
      return 0
    fi
    pin="$(sed -nE 's/^LLAMA_CPP_REF=([0-9a-f]{40})[[:space:]]*$/\1/p' "$pin_file" | tail -n1 || true)"
    [[ "$pin" != "$head" ]] || return 0
    if grep -qE '^LLAMA_CPP_REF=' "$pin_file"; then
      sed -i -E "s|^LLAMA_CPP_REF=.*|LLAMA_CPP_REF=$head|" "$pin_file"
    else
      echo "LLAMA_CPP_REF=$head" >> "$pin_file"
    fi
    ok "pinned llama.cpp -> ${head:0:12} (was ${pin:0:12}${pin:+, }scripts/llama.cpp.ref)"
    note_tracked "scripts/llama.cpp.ref (the engine a fresh ./bootstrap.sh builds)" "" "it"
  }

  local before after
  if [[ $snapshot -eq 1 ]]; then
    before="snapshot"
  else
    before=$(git -C "$src" rev-parse --short HEAD)
  fi
  if [[ $CHECK_ONLY -eq 1 ]]; then
    if [[ $snapshot -eq 1 ]]; then
      ok "source snapshot, no git history (installed from an offline bundle) — nothing to compare against"
      return 0
    fi
    local pinned
    pinned="$(sed -nE 's/^LLAMA_CPP_REF=([0-9a-f]{40})[[:space:]]*$/\1/p' "$pin_file" 2>/dev/null | tail -n1 || true)"
    pinned="${pinned:0:12}"
    ok "pinned for fresh installs: ${pinned:-none — scripts/llama.cpp.ref is missing or unreadable}"
    # OFFLINE: --check compares against a remote. Report what is on disk and
    # say why there is nothing to compare to, rather than burning a connect
    # timeout to print "?" commits behind.
    if ob_offline; then
      ok "local $before (OFFLINE=true — no remote to compare against)"
      return 0
    fi
    git -C "$src" fetch -q origin
    after=$(git -C "$src" rev-parse --short origin/master 2>/dev/null || git -C "$src" rev-parse --short origin/HEAD)
    local behind
    behind=$(git -C "$src" rev-list --count HEAD..origin/master 2>/dev/null || echo "?")
    ok "local $before, upstream $after ($behind commits behind)"
    return 0
  fi

  # Not under somebody else's lease or a running eval arm: guard_measured_run,
  # checked once for every component before any of them runs.

  # A detached HEAD means the user pinned a known-good SHA (see
  # docs/UPDATING.md) — honor the pin: rebuild what's checked out, no pull.
  #
  # OFFLINE is the same shape of case and takes the same path: skip the pull,
  # rebuild what is on disk. That IS the useful work on a closed network —
  # the review's finding in one line is that an installed rig can rebuild and
  # serve offline, it just cannot FETCH. Pulling anyway would buy a connect
  # timeout and a warning that reads like a fault.
  if [[ $snapshot -eq 1 ]]; then
    # No .git: no pull and no pin move (pulled stays 0). The gate below then
    # rebuilds only when llama-server is missing or --force was given.
    if [[ -x "$build/bin/llama-server" && ${FORCE_REBUILD:-0} -eq 0 ]]; then
      warn "llama.cpp/ is a source snapshot with no git history (installed from
      an offline bundle): no pull, and llama-server is already built.
      Use ./scripts/update.sh --llama --force to rebuild it anyway."
    else
      warn "llama.cpp/ is a source snapshot with no git history (installed from
      an offline bundle): no pull; building the tree as it stands"
    fi
  elif ob_offline; then
    # HONEST ABOUT WHAT FOLLOWS. Offline there is no pull, so `before` always
    # equals `after` and the gate below ("already up to date and built")
    # SKIPS the rebuild — while this message promised one. Say what actually
    # happens: the binary is rebuilt only if it is missing, and --force is
    # how you ask for one anyway.
    if [[ -x "$build/bin/llama-server" ]]; then
      warn "OFFLINE=true → no pull, and llama-server is already built from
      the checked-out revision ($before), so there is nothing to rebuild.
      Use ./scripts/update.sh --llama --force to rebuild it anyway."
    else
      warn "OFFLINE=true → no pull; building the checked-out revision
      ($before), because llama-server is not built yet"
    fi
  elif git -C "$src" symbolic-ref -q HEAD >/dev/null; then
    # The old form was `pull 2>/dev/null || pull || die "local changes in
    # llama.cpp/?"`. On an unreachable remote that swallowed git's real
    # message, spent a SECOND full connect timeout, and then blamed a dirty
    # worktree — minutes of stall ending in the wrong cause, in the script an
    # operator reaches for precisely when they are already confused.
    #
    # So: keep git's stderr, bound the wait, and tell the two failures apart.
    # lowSpeedLimit/Time turn a multi-minute hang into a bounded one. 60s, not
    # the original 15: a slow-but-alive link (a tether, a congested uplink)
    # dips under 1 KB/s for 15s in the middle of a healthy fetch.
    #
    # AND THE STALL THOSE TWO SETTINGS PRODUCE MUST BE IN THE REGEX. It was
    # not: curl reports it as "Operation too slow. Less than 1000 bytes/sec
    # transferred the last N seconds" (curl 28), mid-transfer git wraps it as
    # "RPC failed; curl 28 …" followed by "early EOF" / "the remote end hung
    # up unexpectedly" — and none of those matched, so the very timeout this
    # script configures was reported as a LOCAL fault ("dirty worktree?").
    local pull_out rc=0
    pull_out="$(git -C "$src" -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=60 \
                    pull --ff-only origin master 2>&1)" || rc=$?
    [[ $rc -eq 0 ]] && pulled=1
    if [[ $rc -ne 0 ]]; then
      if grep -qiE 'could not resolve host|unable to access|connection (timed out|refused|reset)|network is unreachable|failed to connect|no route to host|operation timed out|operation too slow|rpc failed|early eof|remote end hung up|unexpected disconnect|temporary failure in name resolution' <<< "$pull_out"; then
        warn "cannot reach the llama.cpp remote — NOT a local problem"
        echo "        git said: $(head -n1 <<< "$pull_out")"
        echo "        Rebuilding the revision already checked out ($before)."
      else
        # A real local failure (dirty tree, diverged branch, or a default
        # branch that is not called master). Try the branch-agnostic form,
        # then fail with git's OWN words rather than a guess.
        git -C "$src" -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=60 \
            pull --ff-only >/dev/null 2>&1 \
          || die "git pull failed in llama.cpp/ — git said:
       $(head -n2 <<< "$pull_out" | sed 's/^/       /')
       If that is a dirty worktree, stash or reset it; if it is a diverged
       branch, see docs/UPDATING.md."
      fi
    fi
  elif [[ -x "$build/bin/llama-server" && ${FORCE_REBUILD:-0} -eq 0 ]]; then
    # Same honesty as the OFFLINE branch: no pull means before == after, so
    # the gate below skips the rebuild. Do not promise one.
    warn "detached HEAD (pinned checkout): no pull; llama-server is already
      built, pass --force to rebuild this revision ($before)"
  else
    warn "detached HEAD (pinned checkout) — skipping pull, building as-is"
  fi
  if [[ $snapshot -eq 1 ]]; then
    after="$before"
  else
    after=$(git -C "$src" rev-parse --short HEAD)
  fi
  if [[ "$before" == "$after" && -x "$build/bin/llama-server" \
        && ${FORCE_REBUILD:-0} -eq 0 ]]; then
    ok "already up to date ($before) and built — skipping rebuild"
    _move_llama_pin
    return 0
  fi
  if [[ "$before" == "$after" ]]; then
    ok "rebuilding $before"
  else
    ok "updated $before → $after"
  fi

  # Rebuild with the SAME backend bootstrap used: GPU_BACKEND was persisted
  # in openbeast.conf and resolved by conf.sh; the flags come from the
  # shared lib (scripts/lib/hardware.sh) so bootstrap and update never drift.
  ob_detect_gpu
  ob_resolve_backend
  ob_backend_preflight \
    || die "toolchain for the '$OB_BACKEND' backend is missing (see above)"
  case "$OB_BACKEND" in
    hip|sycl) warn "'$OB_BACKEND' backend is UNTESTED by OpenBeast — reference profile is CUDA/5090" ;;
    cpu)      warn "CPU-only build — inference will be 10-50x slower than on a GPU" ;;
  esac
  local cmake_flags
  cmake_flags="$(ob_cmake_flags)" \
    || die "unknown GPU_BACKEND '$GPU_BACKEND' (valid: auto | cuda | hip | sycl | cpu)"
  ok "backend $OB_BACKEND → cmake flags: ${cmake_flags:-none (CPU-only)}"
  # A failed build must not leave the rig on a half-updated engine: the
  # binary links ~10 shared libs from build/bin, and a build that dies after
  # relinking libggml* but before llama-server leaves new libs next to the
  # old binary — the next serve launches a mismatched mix. Snapshot bin/
  # first (a reflink on btrfs/xfs: ~80 MB for free) and roll back on any
  # failure. Cheaper than a second full build tree, same guarantee.
  local snap="$build/bin.pre-update"
  rm -rf -- "$snap"
  if [[ -d "$build/bin" ]]; then
    cp -a --reflink=auto -- "$build/bin" "$snap" \
      || die "could not snapshot $build/bin before rebuilding (disk full?)"
  fi

  # A build dir configured under an old repo path (the repo was moved or
  # renamed, or the tree was built by hand elsewhere) has a stale CMake cache
  # and every rebuild fails confusingly. Wipe it for a clean reconfigure —
  # AFTER the snapshot, and keeping it: wiping first (as this did until
  # 2026-11-17) took bin/ with it, so a failed build left NO llama-server
  # despite the "restored" promise below.
  # -xF: literal whole-line match — a repo path containing regex chars
  # (dots, brackets) must not silently change what this matches.
  if [[ -f "$build/CMakeCache.txt" ]] \
     && ! grep -qxF "CMAKE_HOME_DIRECTORY:INTERNAL=$src" "$build/CMakeCache.txt"; then
    warn "build/ was configured under a different path — wiping for a clean reconfigure (bin/ is snapshotted)"
    find "$build" -mindepth 1 -maxdepth 1 ! -name bin.pre-update -exec rm -rf -- {} + \
      || die "could not wipe the stale $build"
  fi

  # The build number llama.cpp names its UI assets by (b<N>): its own
  # derivation is the commit count, which a shallow clone gets wrong (1).
  # Unknown → -U, so a number cached by an earlier configure cannot stick.
  local build_no build_flag
  build_no="$(ob_llama_build_number "$src")"
  if [[ -n "$build_no" ]]; then
    build_flag="-DLLAMA_BUILD_NUMBER=$build_no"
    ok "llama.cpp build number b$build_no"
  else
    build_flag="-ULLAMA_BUILD_NUMBER"
    warn "llama.cpp/ is a shallow clone with no bNNNN tag on HEAD, so its build
       number is unknown and the UI assets may not match the build. Fix:
       git -C llama.cpp fetch --unshallow (or OB_LLAMA_BUILD_NUMBER=<N>)"
  fi
  # $cmake_flags is deliberately unquoted — it's a flag list.
  if ! { cmake -S "$src" -B "$build" $cmake_flags "$build_flag" -DCMAKE_BUILD_TYPE=Release \
         && cmake --build "$build" --config Release -j"$(nproc)" --target llama-server \
         && [[ -x "$build/bin/llama-server" ]]; }; then
    if [[ -d "$snap" ]]; then
      rm -rf -- "${build:?}/bin" && mv -- "$snap" "$build/bin"
      die "rebuild FAILED — build/bin restored to the previous llama-server ($before); the rig is unchanged"
    fi
    die "rebuild did not produce llama-server"
  fi
  rm -rf -- "$snap"
  ok "rebuilt llama-server ($after)"
  _move_llama_pin
  warn "a running llama-server keeps the OLD binary until restarted"
  [[ "$before" == "$after" ]] || _warn_measured_peak "$before" "$after"
}

# _warn_measured_peak <before> <after> — after llama.cpp moved, say so LOUDLY
# when the conf's serve script is one whose card margin was measured on the
# pinned build. The 5090 default (serve-qwen4-35b-a3b-abl-mix33g.sh) peaks at
# 29,616 MiB against the card's 30,000 MiB rule, measured on llama.cpp v1.1.1
# @ 1579b025 with -ub 128 (docs/reports/DECISIONS-2026-12-14.md); a new build
# changes the compute buffer and graph sizes, so the next start may cross it.
# A bare update.sh still includes --llama (docs/UPDATING.md); this is the
# guard rail, not a refusal. A serve script opts in with its "THE 30 GB RULE"
# header, or by being a serve-qwen4-* script.
_warn_measured_peak() {
  local serve="${DEFAULT_SERVE_SCRIPT:-}" f
  [[ -n "$serve" ]] || return 0
  f="$REPO_DIR/scripts/$serve"
  [[ "$serve" == serve-qwen4-* ]] || { [[ -f "$f" ]] && head -n 80 "$f" | grep -q 'THE 30 GB RULE'; } || return 0
  echo
  warn "${c_bold}MEASURED-PEAK PROFILE ON A NEW ENGINE.${c_rst} openbeast.conf serves
       $serve, whose card peak (a few hundred MiB under this card's 30 GB
       rule) was measured on the llama.cpp build this update just replaced
       ($1 -> $2). Before it serves again, re-measure the peak under the
       guard (./stop.sh, then scripts/measure-vram.sh $serve, and one long
       prompt at its full context; the procedure is in
       docs/reports/DECISIONS-2026-12-14.md), or go back to the measured build:
         scripts/engine.sh rollback llama        (when the engine history has it:
                                                 scripts/engine.sh history llama)
         or: git checkout -- scripts/llama.cpp.ref; git -C llama.cpp checkout $1;
             ./scripts/update.sh --llama --force"
}

# ---- container images: Open WebUI + SearXNG + extension fragments ----------
# _webui_guard_after_bump <compose> <old-pin> <new-pin> <compose args...>
# The WebUI's DNS-rebinding Host guard (scripts/webui/sitecustomize.py) fails
# open by design, and a new image can break it (an upstream Starlette change)
# or skip it (an entrypoint that resets PYTHONPATH) with nothing more than a
# stderr line. --images moved the digest and recreated the container without
# asking (review 2026-11-16). Now: wait for the new WebUI, send it a rebound
# Host (lib/net.sh ob_webui_host_guard), and if it is SERVED, put the previous
# open-webui pin back and recreate again — the way --python rolls back pins.
_webui_guard_after_bump() {
  local compose="$1" old="$2" new="$3"; shift 3
  local url="http://${OPENBEAST_PROBE_HOST:-127.0.0.1}:3000" st="down" i
  declare -F ob_webui_host_guard >/dev/null || return 0
  if ! docker compose "$@" ps --status running --services 2>/dev/null | grep -qx open-webui; then
    ok "Open WebUI is not running — start.sh and doctor.sh check its Host guard when it comes up"
    return 0
  fi
  for i in $(seq 1 "${OB_WEBUI_GUARD_WAIT:-90}"); do
    st="$(ob_webui_host_guard "$url" || true)"
    [[ "$st" != "down" ]] && break
    sleep 2
  done
  case "$st" in
    ok)  ok "Open WebUI on the new image still refuses a rebound Host (DNS-rebinding guard live)" ;;
    off) ok "Open WebUI Host allowlist is off by configuration (login on, or opened on purpose) — nothing to check" ;;
    open)
      warn "the NEW Open WebUI image serves requests for unknown Host names — its DNS-rebinding
       guard did not load (with login off a rebound web page would get admin, with bash).
       Rolling the open-webui pin back to the previous digest."
      sed -i "s|${new}|${old}|" "$compose"
      if docker compose "$@" up -d; then
        warn "rolled back to ${old##*@}; the new image stays unpinned until the guard works with it
       (scripts/webui/sitecustomize.py; tests/test_webui_exposure.py). Re-run --images after fixing."
      else
        warn "rolled the pin back in docker-compose.yml, but the recreate FAILED — run: docker compose up -d"
      fi
      ;;
    *)
      warn "Open WebUI did not answer after the recreate, so its DNS-rebinding guard is UNVERIFIED on
       the new image — once it is up, run ./scripts/doctor.sh (it FAILs a missing guard)." ;;
  esac
}

update_images() {
  step "Container images (Open WebUI + SearXNG + extensions)"
  command -v docker >/dev/null 2>&1 || { warn "docker not found — skipping images"; return 0; }
  if [[ $CHECK_ONLY -eq 1 ]]; then
    docker images --format '  {{.Repository}}:{{.Tag}}  {{.ID}}  created {{.CreatedSince}}' \
      | grep -E 'open-webui|searxng' || warn "images not pulled yet"
    return 0
  fi
  # docker-compose.yml pins each image by digest. A plain `compose pull`
  # would just re-fetch the pinned digest, so --images is the SANCTIONED
  # bump: pull the moving TAG, read its new digest, rewrite the pin (same
  # pattern as requirements.txt). Repo:tag pairs, keep in sync with compose.
  if ob_offline; then
    warn "OFFLINE=true → not bumping image digests (that is a registry pull).
       The pinned digests keep working from the local image store; a closed
       box updates images the same way it installs them — docker save/load
       from a connected box, and note that a digest-pinned reference cannot
       be satisfied by a locally retagged image, so docker-compose.yml has to
       change too (docs/TODO.md, offline bundle)."
    return 0
  fi
  local compose="$REPO_DIR/docker-compose.yml"
  local bumped=0 unpinned=0 _webui_old="" _webui_new=""
  # The client-mode SearXNG (setup-client.sh --local-search) runs the SAME
  # digest-pinned image, and nothing moved its pin: it sat six weeks behind
  # the rig's (review network-exposure-5). Mirror every searxng bump — and
  # re-sync a pin that has already drifted — so the two move together.
  local client_compose="$REPO_DIR/scripts/client-searxng.compose.yml"
  _mirror_client_pin() { # _mirror_client_pin <repo> <spec@digest>
    [[ "$1" == "searxng/searxng" && -f "$client_compose" ]] || return 0
    local _cold
    _cold=$(grep -oE "${1}[^[:space:]]*@sha256:[a-f0-9]+" "$client_compose" | head -1 || true)
    if [[ -z "$_cold" ]]; then
      warn "scripts/client-searxng.compose.yml has no searxng digest pin — mirror $2 there by hand"
    elif [[ "$_cold" != "$2" ]]; then
      sed -i "s|${_cold}|${2}|" "$client_compose"
      ok "mirrored the searxng pin into scripts/client-searxng.compose.yml"
      bumped=1
    fi
  }
  for _spec in \
    "ghcr.io/open-webui/open-webui:main" \
    "searxng/searxng:latest"; do
    docker pull -q "$_spec" >/dev/null 2>&1 || { warn "pull failed: $_spec"; continue; }
    local _repo="${_spec%%:*}"
    local _newdigest
    _newdigest=$(docker inspect --format '{{index .RepoDigests 0}}' "$_spec" 2>/dev/null | sed 's/.*@//')
    [[ -n "$_newdigest" ]] || { warn "no digest for $_spec"; continue; }
    # Replace the "<repo>...@sha256:..." occurrence with the fresh digest.
    if grep -q "${_repo}[^[:space:]]*@sha256:" "$compose"; then
      local _old
      _old=$(grep -oE "${_repo}[^[:space:]]*@sha256:[a-f0-9]+" "$compose" | head -1)
      local _new="${_spec}@${_newdigest}"
      if [[ "$_old" != "$_new" ]]; then
        sed -i "s|${_old}|${_new}|" "$compose"
        ok "pinned $_spec -> ${_newdigest:0:19}…"
        bumped=1
        # Remembered for the Host-guard check after the recreate (below).
        [[ "$_repo" == ghcr.io/open-webui/open-webui ]] && { _webui_old="$_old"; _webui_new="$_new"; }
      else
        ok "$_spec already at latest digest"
      fi
      _mirror_client_pin "$_repo" "$_new"
    else
      # No "<repo>@sha256:" line. After `bundle.sh install` this service's
      # line reads `image: sha256:<content id>` (save/load cannot carry a
      # registry digest), and this loop used to fall through here SILENTLY —
      # then report the update as done while compose still ran the old image.
      # The box has a registry again (this is not OFFLINE), so restore digest
      # pinning for that service, at the digest just pulled. Which service is
      # read from docker-compose.yml.pre-bundle, by NAME (bundle.sh's rule).
      local _svc=""
      _svc="$(OB_REPO="$_repo" OB_NEW="${_spec}@${_newdigest}" \
                python3 - "$compose" "$compose.pre-bundle" <<'PYREPIN'
import os, re, sys
repo, new = os.environ["OB_REPO"], os.environ["OB_NEW"]
def lines_of(path):
    try:
        return open(path, encoding="utf-8").read().splitlines(keepends=True)
    except OSError:
        return None
def images_by_service(lines):
    out, svc = {}, None
    for line in lines or []:
        m = re.match(r"^  ([A-Za-z0-9._-]+):\s*(#.*)?$", line.rstrip("\n"))
        if m:
            svc = m.group(1); continue
        st = line.strip()
        if svc and st.startswith("image:"):
            out.setdefault(svc, st[len("image:"):].strip())
    return out
cur_lines = lines_of(sys.argv[1])
orig = images_by_service(lines_of(sys.argv[2]))
cur = images_by_service(cur_lines)
target = next((svc for svc, img in orig.items()
               if (img.startswith(repo + ":") or img.startswith(repo + "@"))
               and cur.get(svc, "").startswith("sha256:")), None)
if target is None:
    sys.exit(1)
svc, done, out = None, False, []
for line in cur_lines:
    m = re.match(r"^  ([A-Za-z0-9._-]+):\s*(#.*)?$", line.rstrip("\n"))
    if m:
        svc = m.group(1)
    elif svc == target and not done and line.strip().startswith("image:"):
        indent = line[: len(line) - len(line.lstrip())]
        line = f"{indent}image: {new}\n"
        done = True
    out.append(line)
open(sys.argv[1], "w", encoding="utf-8").writelines(out)
print(target)
PYREPIN
)" || _svc=""
      if [[ -n "$_svc" ]]; then
        ok "re-pinned '$_svc' to $_spec -> ${_newdigest:0:19}… (it was a bundle content ID; registry digest pinning resumes)"
        bumped=1
      else
        warn "docker-compose.yml has no registry-digest pin for $_repo, so it was NOT
       updated — the pulled image will not be used. Pin it by hand
       (image: ${_spec}@${_newdigest}), or restore docker-compose.yml.pre-bundle
       if this box was installed from an offline bundle, then re-run --images."
        unpinned=1
      fi
    fi
  done
  # EXTENSION FRAGMENTS (extensions/*/compose.yaml — ntfy, …) pin their
  # images by digest too, and nothing used to move them: the list above is
  # the core stack's. Their tag is a deliberate VERSION (ntfy:v2.38.0), so the
  # bump re-resolves THAT tag — a rebuilt tag (a security respin) moves the
  # digest; a new version stays a reviewed edit to the fragment. Every
  # fragment on disk, enabled or not: a pin nobody refreshes rots the same.
  local _cf _line _pin _tag _edigest _enew
  for _cf in "$REPO_DIR"/extensions/*/compose.yaml; do
    [[ -f "$_cf" ]] || continue
    while IFS= read -r _line; do
      _pin="$(sed -E 's/^[[:space:]]*image:[[:space:]]*//; s/[[:space:]]+#.*$//; s/[[:space:]]*$//' <<< "$_line")"
      if [[ "$_pin" == sha256:* ]]; then
        warn "${_cf#"$REPO_DIR"/} runs a bundle content ID ($_pin), not a registry pin —
       restore ${_cf#"$REPO_DIR"/}.pre-bundle, then re-run --images to resume digest pinning."
        unpinned=1
        continue
      fi
      if [[ "$_pin" != *@sha256:* ]]; then
        warn "${_cf#"$REPO_DIR"/}: $_pin is not digest-pinned — pin it (image: <repo>:<tag>@sha256:…)"
        unpinned=1
        continue
      fi
      _tag="${_pin%@sha256:*}"
      docker pull -q "$_tag" >/dev/null 2>&1 || { warn "pull failed: $_tag"; continue; }
      _edigest=$(docker inspect --format '{{index .RepoDigests 0}}' "$_tag" 2>/dev/null | sed 's/.*@//')
      [[ -n "$_edigest" ]] || { warn "no digest for $_tag"; continue; }
      _enew="${_tag}@${_edigest}"
      if [[ "$_pin" != "$_enew" ]]; then
        # On the `image:` line whose value IS the pin, never a comment that
        # quotes it (sed's "s|pin|new|" also rewrote a `# was <pin>` note).
        OB_OLD="$_pin" OB_NEW="$_enew" python3 - "$_cf" <<'PYPIN'
import os, sys
p, old, new = sys.argv[1], os.environ["OB_OLD"], os.environ["OB_NEW"]
out = []
for line in open(p, encoding="utf-8").read().splitlines(keepends=True):
    st = line.strip()
    if st.startswith("image:") and st[len("image:"):].split("#")[0].strip() == old:
        line = line.replace(old, new, 1)
    out.append(line)
open(p, "w", encoding="utf-8").writelines(out)
PYPIN
        ok "pinned $_tag -> ${_edigest:0:19}… (${_cf#"$REPO_DIR"/})"
        bumped=1
      else
        ok "$_tag already at latest digest (${_cf#"$REPO_DIR"/})"
      fi
    done < <(grep -E '^[[:space:]]*image:[[:space:]]*[^[:space:]]' "$_cf" || true)
  done
  [[ $bumped -eq 1 ]] && note_tracked "image digest pins (docker-compose.yml, extensions/*/compose.yaml, scripts/client-searxng.compose.yml)"
  # Recreate only containers actually running; a stopped stack stays stopped.
  # With the ENABLED extension fragments, the way start.sh composes the stack
  # — or a bumped extension image would never be recreated.
  local _compose_args=(-f "$REPO_DIR/docker-compose.yml") _xa
  if declare -F ob_ext_compose_args >/dev/null; then
    while IFS= read -r _xa; do [[ -n "$_xa" ]] && _compose_args+=("$_xa"); done < <(ob_ext_compose_args)
  fi
  local _running=""
  _running="$(docker compose "${_compose_args[@]}" ps --status running --quiet 2>/dev/null || true)"
  if [[ -n "$_running" ]]; then
    docker compose "${_compose_args[@]}" up -d
    if [[ $unpinned -eq 1 ]]; then
      warn "running containers recreated — but the image(s) warned about above are STILL the old ones"
    else
      ok "running containers recreated on the new images"
    fi
    if [[ -n "$_webui_old" ]]; then
      _webui_guard_after_bump "$compose" "$_webui_old" "$_webui_new" "${_compose_args[@]}"
    fi
  elif [[ $unpinned -eq 1 ]]; then
    warn "stack not running — and the image(s) warned about above will NOT change on the next ./start.sh"
  else
    ok "stack not running — new images take effect on next ./start.sh"
  fi
}

# ---- Python deps: mcp SDK, openai, fastapi, uvicorn, PyJWT, httpx, huggingface_hub
update_python() {
  step "Python packages (mcp, openai, fastapi, uvicorn, PyJWT, httpx, huggingface_hub)"
  # INSIDE A VENV, pip REFUSES --user (bootstrap.sh and scripts/pydeps.sh test
  # for this first; same test here), so the upgrade AND its rollback failed.
  local pip_user="--user"
  if python3 -c 'import sys; sys.exit(0 if sys.prefix != sys.base_prefix else 1)' 2>/dev/null; then
    pip_user=""
  fi
  if [[ $CHECK_ONLY -eq 1 ]]; then
    # `pip list --outdated` is an INDEX QUERY. Under OFFLINE it stalls per
    # package and then reports nothing, so --check looked like it had
    # answered when it had not. Report what the lock says instead, which is
    # the honest offline answer: these are the versions this box is pinned to
    # and can reinstall without a network.
    if ob_offline; then
      ok "OFFLINE=true — 'pip list --outdated' needs the index, so there is no
      upstream to compare against. Pinned here:"
      grep -vE '^\s*#|^\s*$' "$REPO_DIR/agents/requirements.txt" | sed 's/^/        /'
      if [[ -f "$REPO_DIR/agents/requirements.lock" ]]; then
        ok "the hash-pinned closure is reinstallable offline from a wheelhouse:
      ./scripts/pydeps.sh install --from wheels   (against the lock committed
      in this checkout — or --lock-sha256 <hash 'pydeps.sh wheelhouse' printed>)"
      fi
      return 0
    fi
    # The filter is built from the pins in requirements.txt (plus
    # huggingface_hub), the same list the upgrade below reads: a hand-kept
    # regex here missed every pin added to the file later (httpx).
    # pip prints a name with -, _ or . interchangeably: each becomes "any char".
    local _chk_re="huggingface.hub" _chk_line
    while IFS= read -r _chk_line; do
      _chk_line="${_chk_line%%#*}"; _chk_line="${_chk_line//[[:space:]]/}"
      [[ "$_chk_line" =~ ^([A-Za-z0-9][A-Za-z0-9._-]*)==[^=]+$ ]] || continue
      _chk_line="${BASH_REMATCH[1]}"
      _chk_re+="|${_chk_line//[-_.]/.}"
    done < "$REPO_DIR/agents/requirements.txt"
    python3 -m pip list $pip_user --outdated 2>/dev/null \
      | grep -Ei "^($_chk_re) " || ok "all current"
    return 0
  fi
  # PEP-668 "externally managed" environments (Arch, newer Debian) reject a
  # bare 'pip install --user'. --break-system-packages only touches ~/.local.
  # (Keep in sync with the identical detection in bootstrap.sh.)
  local pip_flags=""
  if python3 -c 'import sysconfig,os;p=sysconfig.get_path("stdlib");exit(0 if os.path.exists(os.path.join(p,"EXTERNALLY-MANAGED")) else 1)' 2>/dev/null; then
    pip_flags="--break-system-packages"
  fi
  # requirements.txt pins exact versions (supply-chain anchoring); a plain
  # `-U -r` would just reinstall the pins. --python is the SANCTIONED bump
  # path: upgrade the packages themselves, then rewrite the pins to match
  # what's now installed, so the next fresh install gets what we validated.
  #
  # "validated" is the load-bearing word, and it used to be a lie: this
  # function upgraded across ANY version jump, then immediately overwrote the
  # known-good pins — erasing the only record of what actually worked — and
  # reported success without importing a single line of our code. On
  # 2026-08-14 that shipped mcp 1.28.1 -> 2.0.0, which deleted the FastMCP
  # class agents/mcp_server.py is built on. The next `./start.sh` died on
  # ModuleNotFoundError and took the whole stack down with it.
  #
  # So the bump now has to earn the pin rewrite: snapshot what works, upgrade,
  # import the modules that matter, and roll back automatically if they break.
  local req="$REPO_DIR/agents/requirements.txt"
  # THE FILE IS THE LIST. A hand-kept `pkgs=(openai mcp fastapi uvicorn PyJWT)`
  # here rewrote requirements.txt from those five alone — so the first --python
  # after a pin was ADDED to the file (httpx, pinned explicitly once openai 3.x
  # stopped pulling it in) would have silently dropped it, and router.py/edge.py
  # with it at the next boot. Every `name==version` line in the file is a pin
  # this function must carry forward.
  local pkgs=() line
  while IFS= read -r line; do
    line="${line%%#*}"; line="${line//[[:space:]]/}"
    [[ "$line" =~ ^([A-Za-z0-9][A-Za-z0-9._-]*)==[^=]+$ ]] && pkgs+=("${BASH_REMATCH[1]}")
  done < "$req"
  ((${#pkgs[@]})) || die "no pins found in $req — nothing to upgrade"

  # Snapshot the rollback target BEFORE anything is touched.
  local req_backup; req_backup="$(mktemp)"
  cp "$req" "$req_backup"
  # Installed versions come from ob_py_versions (one python3 for every pin),
  # not a `pip show` per pin per pass: that was 18 pip startups, ~7 s on a
  # Spark (review 2026-11-16).
  local before_spec=() p v
  while read -r p v; do
    [[ -n "$v" ]] && before_spec+=("${p}==${v}")
  done < <(ob_py_versions "${pkgs[@]}" || true)

  _py_restore() {
    cp "$req_backup" "$req"
    if ((${#before_spec[@]})); then
      python3 -m pip install $pip_user $pip_flags -q "${before_spec[@]}" \
        || warn "automatic rollback FAILED — reinstall by hand: pip install $pip_user $pip_flags -r agents/requirements.txt"
    fi
  }

  if ob_offline; then
    warn "OFFLINE=true → skipping the python upgrade check (it needs the index).
       To move pins on a closed box: regenerate the lock on a connected one
       (./scripts/pydeps.sh lock), COMMIT it and bring that commit here, bring
       a fresh wheelhouse, then ./scripts/pydeps.sh install --from wheels.
       The lock does not travel with the wheels: install --from accepts only
       the lock committed in this checkout, or one you vouch for with
       --lock-sha256 <hash that 'pydeps.sh wheelhouse' printed>."
    return 0
  fi
  if ! python3 -m pip install $pip_user $pip_flags -q -U huggingface_hub "${pkgs[@]}"; then
    _py_restore
    die "pip upgrade failed — rolled back to the previous pins"
  fi

  # Report what moved, and shout about major jumps: those are where APIs get
  # deleted, and they are the ones worth a human's attention before committing.
  # What is installed now, read once: this report and the pin rewrite below
  # both use it (the upgrade above is the only thing that changed it).
  local after_spec=() majors=0 spec name old new a
  while read -r p v; do
    [[ -n "$v" ]] && after_spec+=("${p}==${v}")
  done < <(ob_py_versions "${pkgs[@]}" || true)
  for spec in ${before_spec[@]+"${before_spec[@]}"}; do
    name="${spec%%==*}"; old="${spec##*==}"; new=""
    for a in ${after_spec[@]+"${after_spec[@]}"}; do
      [[ "${a%%==*}" == "$name" ]] && { new="${a##*==}"; break; }
    done
    [[ -z "$new" || "$new" == "$old" ]] && continue
    if [[ "${old%%.*}" != "${new%%.*}" ]]; then
      warn "MAJOR bump ${name} ${old} -> ${new} — APIs may have been removed"
      majors=$((majors + 1))
    else
      ok "${name} ${old} -> ${new}"
    fi
  done

  # The gate. Import the modules that actually consume these packages — the
  # same ones start.sh launches — so a removed API fails HERE, in a command
  # the user is watching, instead of at the next boot.
  if ! python3 - "$REPO_DIR" <<'PY' >/dev/null 2>&1
import os, sys
sys.path.insert(0, os.path.join(sys.argv[1], "agents"))
import mcp_server     # noqa: F401  — the FastMCP consumer
import openapi_tools  # noqa: F401  — the identity tool server start.sh runs
PY
  then
    warn "the upgraded packages BREAK our tool server — agents/ failed to import"
    _py_restore
    warn "rolled back to: $(printf '%s ' "${before_spec[@]}")"
    die "no pins were rewritten. Migrate the code first, then re-run --python."
  fi

  # Rewrite the VERSION of each pin IN PLACE. Regenerating the whole file from
  # a list lost every comment (the file explains WHY each pin exists) and every
  # pin the list did not know about. A pin whose package pip cannot report
  # stays exactly as it was.
  local req_new; req_new="$(mktemp)"
  local want=(${after_spec[@]+"${after_spec[@]}"}) name lc sn spec
  # Plain bash, line by line: a comment or blank line is copied; a pin line is
  # matched on its NAME (case-insensitively, as pip does) and gets the new
  # version; anything else is copied untouched.
  while IFS= read -r line || [[ -n "$line" ]]; do
    lc="${line//[[:space:]]/}"; lc="${lc%%#*}"; lc="${lc,,}"
    name="${lc%%==*}"
    if [[ -n "$name" && "$lc" == *==* ]]; then
      for spec in "${want[@]}"; do
        sn="${spec%%==*}"
        if [[ "${sn,,}" == "$name" ]]; then line="$spec"; break; fi
      done
    fi
    printf '%s\n' "$line"
  done < "$req" > "$req_new"
  mv "$req_new" "$req"
  rm -f "$req_backup"
  ok "agents/ imports cleanly against the new versions"
  ok "upgraded + pins rewritten: $(grep -v '^#' "$req" | tr '\n' ' ')"
  # THE LOCK MOVES WITH THE PINS, or it is stale the moment this returns. It
  # used to be left alone: requirements.txt said the new versions, the
  # hash-pinned lock still said the old ones, CI's `pydeps.sh verify` went red
  # on the commit, and bootstrap installed the OLD closure from the lock on
  # every fresh box. `lock` needs what this function already has — the index
  # (pip's resolver) plus pypi.org's JSON API — and it only writes the file
  # after a complete resolve, so a failure here leaves the old lock intact
  # and detectably stale rather than half-written.
  local lock_ok=0
  if "$REPO_DIR/scripts/pydeps.sh" lock; then
    lock_ok=1
    ok "regenerated agents/requirements.lock for the new pins"
  else
    warn "could NOT regenerate agents/requirements.lock (pypi.org unreachable?).
       It is now STALE against the pins above: bootstrap.sh and 'pydeps.sh
       install' will refuse to install until it is regenerated, unless
       OPENBEAST_PIP_STRICT=0 (then requirements.txt, versions only), and CI
       will fail 'pydeps.sh verify'. Regenerate it:
           ./scripts/pydeps.sh lock"
  fi
  (( majors > 0 )) && warn "$majors major bump(s) above — smoke-test the stack before relying on it"
  warn "a running MCPO/mcp_server keeps old code until restarted"
  if [[ $lock_ok -eq 1 ]]; then
    note_tracked "agents/requirements.txt AND agents/requirements.lock" "the two TOGETHER"
  else
    note_tracked "agents/requirements.txt" "only TOGETHER with a regenerated lock (see above)" "it"
  fi
  return 0
}

# ---- OpenCode ---------------------------------------------------------------
# To the version pinned in scripts/opencode.ref, never "latest": a bare
# `opencode upgrade` and the vendor's `curl … | bash` both install whatever
# the vendor calls latest that day, against the pinned stance everything else
# here keeps (and a new major can drop what the tooling drives). A newer
# OpenCode than the pin is left alone and reported, never downgraded.
_opencode_pin() {
  sed -nE 's/^OPENCODE_VERSION=([0-9]+\.[0-9]+\.[0-9]+)[[:space:]]*$/\1/p' \
    "$REPO_DIR/scripts/opencode.ref" 2>/dev/null | tail -n1 || true
}
update_opencode() {
  step "OpenCode"
  local pin cur
  pin="$(_opencode_pin)"
  if ! command -v opencode >/dev/null 2>&1; then
    if ob_offline; then
      warn "opencode not installed, and OFFLINE=true — its install is a network fetch; skip"
    elif [[ -n "$pin" ]]; then
      warn "opencode not installed — skip (install the pinned version: npm install -g opencode-ai@$pin)"
    else
      warn "opencode not installed, and scripts/opencode.ref names no version — skip (git checkout -- scripts/opencode.ref)"
    fi
    return 0
  fi
  cur="$(opencode --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n1 || true)"
  if [[ -z "$pin" ]]; then
    warn "installed: ${cur:-?}; scripts/opencode.ref is missing or malformed, so there is no
      pinned version to move to — not upgrading (git checkout -- scripts/opencode.ref)"
    return 0
  fi
  if [[ "$cur" == "$pin" ]]; then
    ok "installed: $cur, the pinned version (scripts/opencode.ref)"
    return 0
  fi
  if [[ -n "$cur" && "$(printf '%s\n%s\n' "$pin" "$cur" | sort -V | tail -n1)" == "$cur" ]]; then
    warn "installed: $cur, newer than the pin $pin (scripts/opencode.ref) — left alone;
      OpenBeast is tested on $pin (to match it: opencode upgrade $pin)"
    return 0
  fi
  if [[ $CHECK_ONLY -eq 1 ]]; then
    ok "installed: ${cur:-?}; the pin is $pin (scripts/opencode.ref) — ./scripts/update.sh --opencode moves it"
    return 0
  fi
  # THE UPGRADE is the network call. The guard was on the "not installed"
  # branch above, which only prints advice — so offline this ran
  # `opencode upgrade` and stalled, in the script whose whole offline story
  # is "do not attempt what cannot succeed".
  if ob_offline; then
    ok "installed: ${cur:-?} — OFFLINE=true, so no upgrade to the pin $pin was
      attempted (it downloads a release)"
    return 0
  fi
  if opencode upgrade "$pin"; then
    ok "opencode now $(opencode --version 2>/dev/null || echo '?') (pin $pin)"
  else
    warn "'opencode upgrade $pin' failed — reinstall the pinned version with: npm install -g opencode-ai@$pin"
  fi
}

# ---- not under a measured run ------------------------------------------------
# NOT UNDER SOMEBODY ELSE'S LEASE, AND NOT UNDER AN EVAL ARM. Every component
# changes what a measured run is running on, and the eval era hashes none of
# them:
#   --llama     replaces llama.cpp/build/bin/llama-server, the binary every
#               serve script and campaign cell execs: the remaining cells
#               would launch a different build than the first ones, paired
#               rows straddling two engines (the pull alone moves the source
#               HEAD that provenance records);
#   --images    recreates the running Open WebUI and SearXNG containers
#               (web_search is part of eval tasks);
#   --python    upgrades openai, mcp and the rest in place and rewrites
#               requirements.txt and the lock while the arm imports them;
#   --opencode  swaps the client a harness arm may drive.
# Two markers answer "is something measuring here": scripts/gpu-lease.sh
# (a campaign that claimed the card) and agents/eval_lock.py (an
# evals/profile.py or campaign.py arm on this host, from any checkout: the
# lock has a host-wide copy). Checked ONCE, before the first component, so a
# refusal changes nothing. --ignore-lease overrides both; --check never
# changes anything and is never refused.
guard_measured_run() {
  [[ $CHECK_ONLY -eq 0 && ${IGNORE_LEASE:-0} -eq 0 ]] || return 0
  if [[ -x "$REPO_DIR/scripts/gpu-lease.sh" ]]; then
    local lease_rc=0 lease_msg
    lease_msg="$("$REPO_DIR/scripts/gpu-lease.sh" check 2>&1)" || lease_rc=$?
    if [[ $lease_rc -eq 4 ]]; then
      die "the GPU lease is $lease_msg
       Updating now ($_plan_txt) would change the stack under that job mid-run
       (its later cells would run on a different llama-server build, images or
       Python packages than its first ones). Wait for it
       (scripts/gpu-lease.sh status), or pass --ignore-lease if you are sure."
    fi
  fi
  if [[ -f "$REPO_DIR/agents/eval_lock.py" ]] && command -v python3 >/dev/null 2>&1; then
    local lock_rc=0 lock_msg
    lock_msg="$(python3 "$REPO_DIR/agents/eval_lock.py" --check 2>&1)" || lock_rc=$?
    case "$lock_rc" in
      0) ;;
      4) die "an eval arm is running on this host — ${lock_msg#live: }
       Updating now ($_plan_txt) would change what that arm measures mid-run.
       Wait for it (python3 agents/eval_lock.py), or pass --ignore-lease if you are sure." ;;
      *) die "could not read the eval-arm lock (python3 agents/eval_lock.py --check: rc=$lock_rc) —
       unknown is not free. $lock_msg
       Pass --ignore-lease if you are sure no eval arm is running here." ;;
    esac
  fi
}
guard_measured_run

[[ $DO_LLAMA -eq 1 ]]    && update_llama
[[ $DO_IMAGES -eq 1 ]]   && update_images
[[ $DO_PYTHON -eq 1 ]]   && update_python
[[ $DO_OPENCODE -eq 1 ]] && update_opencode

step "${c_grn}Done${c_rst}"
if [[ $CHECK_ONLY -eq 0 ]]; then
  echo "  Restart the stack to run on the fresh versions:"
  echo "      ${c_bold}./stop.sh && ./start.sh${c_rst}"
  echo "  Model weights are versionless snapshots — re-download only when a"
  echo "  repo publishes improved quants (see docs/UPDATING.md)."
fi
