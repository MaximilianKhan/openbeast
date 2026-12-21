#!/usr/bin/env bash
# eval-host-container — the eval harness host as a container (Linux, docker).
#
#   ./scripts/eval-host-container.sh build [--no-cache]
#         build the image from evals/host/Containerfile; its tag is a hash of
#         the pins (toolchains.lock, requirements.lock, Containerfile), so a
#         changed pin means a new image
#   ./scripts/eval-host-container.sh save [FILE]      the image to FILE.tar.gz (+ .sha256)
#   ./scripts/eval-host-container.sh load FILE        sha256-check FILE, then docker load it
#   ./scripts/eval-host-container.sh check            eval-host.sh check + the integrity
#         probe (evals/host/probe.py: root-owned pins, a planted compiler refused,
#         landlock + seccomp confinement), inside the container; exit 1 on any problem
#   ./scripts/eval-host-container.sh shell            an interactive shell inside
#   ./scripts/eval-host-container.sh run [--pass NAME]... -- CMD...
#         run CMD inside, from the checkout, e.g.
#           run -- python3 evals/profile.py --model <slug> ...
#           run -- python3 evals/campaign.py run --model <slug> ...
#         (a leading python3/python runs the eval venv's interpreter,
#          /opt/openbeast-eval/venv/bin/python: the image's bare cpython has
#          no agent dependencies)
#   ./scripts/eval-host-container.sh xh --harness-root DIR --out DIR
#         [--network host|none] [--mount SRC:DST[:ro]]... [--pass NAME]... -- CMD...
#         a foreign-harness arm (evals/xharness/drive.py) in the same image:
#         the checkout READ-ONLY, the harness root read-only, the out dir
#         read-write, nothing else of the host; a memory cap
#         (OPENBEAST_XH_MEMORY, default 48g, swap included: --memory-swap is
#         the same number) and a pids cap (OPENBEAST_XH_PIDS, default 8192);
#         no Basalt mount. drive.py wraps the harness in the Linux seal
#         (evals/xharness/linux_seal.py, Landlock), which leaves the checkout
#         out of the harness's view: the grader must see the tree, the
#         harness must not, and only a per-process seal can split them inside
#         one container (docs/TODO.md, the rig XH container fix)
#   ./scripts/eval-host-container.sh xh-args ...   the same, printing the
#         docker argv (one per line) instead of running it
#
# WHY. The harness runs agents' tools, compilers and validators where it runs.
# evals/vlib.py pins root-owned compilers first, so a host whose distro ships
# another go or rustc in /usr/bin (the 5090 rig: Arch) is `blocked` by
# eval-host.sh check. In the image the pinned toolchains of
# evals/toolchains.lock ARE the root-owned ones (/opt/openbeast-eval), and
# no other go, rustc or zig exists. docs/MODEL_CAMPAIGN.md "Eval host in a
# container (Linux)".
#
# HOW IT RUNS. The checkout this script lives in is mounted read-write at
# its own path (and, for a git worktree, the main repository's .git dir too,
# so git works), so the harness version is the mounted tree's. Host
# networking: the model URL is whatever it is on the host (the rig's own
# model through beast-gate is http://127.0.0.1:8091; the Sparks over the
# tailnet). The harness runs as the non-root user `eval` with the operator's
# uid/gid (set at build), no capabilities, no-new-privileges, docker's
# default seccomp profile, and --init to reap orphans. No --privileged and
# no --security-opt that loosens anything: landlock and the harness's own
# seccomp filter work unprivileged (`check` proves it).
#
# SECRETS. Only variable NAMES are passed (`docker run -e NAME`: the value
# comes from this environment and never appears in an argv): every exported
# *_API_KEY, plus each --pass NAME. Nothing reads openbeast.conf.
#
# OFFLINE. `save` writes a gzipped `docker save` and its sha256; `load`
# checks the sha256 before loading. That tarball is the offline path: build
# once on a connected box, carry it, load it.
#
# Environment: OPENBEAST_EVAL_IMAGE (an image to use instead of the computed
# tag), OPENBEAST_EVAL_CONTAINER_CPUS (docker --cpus, e.g. 12; unset = no
# limit), DOCKER (the client, default docker).
set -euo pipefail
EVAL_VENV_PY=/opt/openbeast-eval/venv/bin/python   # OPENBEAST_EVAL_PY in the image (evals/host/Containerfile)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd -P)"
# shellcheck source=lib/usage.sh
source "$SCRIPT_DIR/lib/usage.sh"

DOCKER="${DOCKER:-docker}"
NAME="openbeast-eval-host"
# What the image is built from (staged into a private build context).
INPUTS=(evals/host/Containerfile evals/toolchains.lock agents/requirements.lock
        agents/requirements.txt scripts/eval-host.sh scripts/pydeps.sh
        scripts/lib/usage.sh scripts/lib/pydeps_lock.py)

die() { echo "eval-host-container: $*" >&2; exit 1; }
say() { echo "eval-host-container: $*" >&2; }

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'
  else shasum -a 256 "$1" | awk '{print $1}'; fi
}

# The tag: a hash of every build input and of the uid/gid baked in.
image_tag() {
  local f
  {
    for f in "${INPUTS[@]}"; do printf '%s %s\n' "$f" "$(sha256_of "$REPO_DIR/$f")"; done
    printf 'uid %s gid %s\n' "$(id -u)" "$(id -g)"
  } | { if command -v sha256sum >/dev/null 2>&1; then sha256sum; else shasum -a 256; fi; } \
    | cut -c1-12
}

IMAGE="${OPENBEAST_EVAL_IMAGE:-$NAME:$(image_tag)}"

need_docker() {
  command -v "$DOCKER" >/dev/null 2>&1 || die "$DOCKER is not installed"
  "$DOCKER" info >/dev/null 2>&1 \
    || die "cannot reach the docker daemon as $(id -un) (is the user in the docker group?)"
}

need_image() {
  "$DOCKER" image inspect "$IMAGE" >/dev/null 2>&1 && return 0
  die "no image $IMAGE (the pins changed, or it was never built): $0 build, or $0 load FILE"
}

cmd_build() {
  local ctx f rc=0
  need_docker
  [ "$(uname -s)" = Linux ] || say "warning: built for a Linux host; on $(uname -s) the harness's Linux confinement runs in a VM"
  ctx="$(mktemp -d)"
  for f in "${INPUTS[@]}"; do
    mkdir -p "$ctx/$(dirname "$f")"; cp "$REPO_DIR/$f" "$ctx/$f"
  done
  say "building $IMAGE (context: the ${#INPUTS[@]} pinned inputs only)"
  nice -n 10 "$DOCKER" build -f "$ctx/evals/host/Containerfile" -t "$IMAGE" \
    --build-arg "EVAL_UID=$(id -u)" --build-arg "EVAL_GID=$(id -g)" \
    --label "openbeast.lock-sha256=$(sha256_of "$REPO_DIR/evals/toolchains.lock")" \
    --label "openbeast.requirements-sha256=$(sha256_of "$REPO_DIR/agents/requirements.lock")" \
    --label "openbeast.git=$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)" \
    "$@" "$ctx" || rc=$?
  rm -rf "$ctx"
  [ "$rc" -eq 0 ] || die "build failed (exit $rc)"
  "$DOCKER" image inspect "$IMAGE" --format "built {{.Id}} ({{.Size}} bytes)" >&2
}

cmd_save() {
  local out="${1:-$PWD/${IMAGE//[:\/]/-}.tar.gz}"
  need_docker; need_image
  say "saving $IMAGE to $out"
  "$DOCKER" save "$IMAGE" | gzip -1 > "$out.part"
  mv -f "$out.part" "$out"
  printf '%s  %s\n' "$(sha256_of "$out")" "$(basename "$out")" > "$out.sha256"
  echo "$out ($(du -h "$out" | awk '{print $1}')); sha256 in $out.sha256"
  echo "offline box: $0 load $(basename "$out")"
}

cmd_load() {
  local f="${1:-}" want have
  if [ -z "$f" ] || [ ! -f "$f" ]; then die "load FILE (a tarball from \`save\`)"; fi
  need_docker
  if [ -f "$f.sha256" ]; then
    want="$(awk '{print $1; exit}' "$f.sha256")"; have="$(sha256_of "$f")"
    [ "$want" = "$have" ] || die "SHA256 MISMATCH for $f: expected $want, got $have; not loading"
    say "sha256 ok ($have)"
  else
    say "warning: no $f.sha256 next to it; loading unverified"
  fi
  gzip -dc "$f" | "$DOCKER" load
}

# docker run argv for this checkout
run_args() {
  local common v
  RUN=(run --rm --init --network host
       --cap-drop ALL --security-opt no-new-privileges
       --label openbeast.eval-host=1
       -v "$REPO_DIR:$REPO_DIR" -w "$REPO_DIR")
  # A git worktree's .git is a file pointing into the main repository: mount
  # that too (same path), or every `git rev-parse` the harness runs fails.
  common="$(git -C "$REPO_DIR" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  if [ -n "$common" ] && [ -d "$common" ]; then
    case "$common" in "$REPO_DIR"/*) ;; *) RUN+=(-v "$common:$common") ;; esac
  fi
  [ -z "${OPENBEAST_EVAL_CONTAINER_CPUS:-}" ] || RUN+=(--cpus "$OPENBEAST_EVAL_CONTAINER_CPUS")
  [ -t 0 ] && [ -t 1 ] && RUN+=(-it)
  # names only: docker takes each value from this environment
  for v in $(compgen -e | grep -E '_API_KEY$' || true) "${PASS[@]+"${PASS[@]}"}"; do
    RUN+=(-e "$v")
  done
  for v in OPENBEAST_TIMEOUT_SCALE OPENBEAST_EVAL_ENV_ERA; do
    [ -z "${!v:-}" ] || RUN+=(-e "$v")
  done
  basalt_build_args
}

# The Basalt build that serves, for the row's provenance (evals/run_eval.py
# capture_basalt_engine_info): inside there is no docker and no ~/.local/opt,
# so the build dir the one running openbeast.engine=basalt container mounts
# at /opt/basalt is mounted read-only at /run/openbeast-basalt-build. None
# running (or more than one): nothing added.
BASALT_BUILD_MNT=/run/openbeast-basalt-build
basalt_build_args() {
  local names src
  names="$("$DOCKER" ps --filter label=openbeast.engine=basalt --format '{{.Names}}' 2>/dev/null || true)"
  [ -n "$names" ] && [ "$(printf '%s\n' "$names" | wc -l | tr -d ' ')" = 1 ] || return 0
  src="$("$DOCKER" inspect -f '{{range .Mounts}}{{if eq .Destination "/opt/basalt"}}{{.Source}}{{end}}{{end}}' "$names" 2>/dev/null || true)"
  [ -n "$src" ] && [ -f "$src/OPENBEAST_BUILD" ] || return 0
  RUN+=(-v "$src:$BASALT_BUILD_MNT:ro" -e "OPENBEAST_BASALT_BUILD_DIR=$BASALT_BUILD_MNT")
}

# The foreign-harness container (xh). Sizing, 2026-12-21: the rig has 122 GiB
# of RAM, of which the serving llama-server holds ~18 GiB resident and the
# weights another ~33 GiB of page cache. The weekend XH arms had no cap:
# mini-swe-agent's endless probe reached 122 GB (a host OOM) and two
# OpenCode background test runs 65 and 120 GB (global OOMs: the kernel had to
# choose among every process on the rig, llama-server included). 48 GiB is
# above the runner's own per-command cap (tools._CHILD_AS_LIMIT, 32 GiB) plus
# the driver and the harness, so nothing the runner's shell may do is
# refused here, and below what would squeeze the serve. Swap is not allowed
# past it (--memory-swap = --memory): a runaway is ended, not paged.
XH_MEMORY_DEFAULT=48g
XH_PIDS_DEFAULT=8192
xh_args() {
  local net=host hroot="" out="" common v m
  local mounts=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --network) [ $# -ge 2 ] || die "--network needs host or none"
                 case "$2" in host|none) net="$2" ;; *) die "--network takes host or none, not $2" ;; esac
                 shift 2 ;;
      --harness-root) [ $# -ge 2 ] || die "--harness-root needs a dir"; hroot="$2"; shift 2 ;;
      --out) [ $# -ge 2 ] || die "--out needs a dir"; out="$2"; shift 2 ;;
      --mount) [ $# -ge 2 ] || die "--mount needs SRC:DST[:ro]"
               [[ "$2" =~ ^/[^:]+:/[^:]+(:ro)?$ ]] || die "--mount takes SRC:DST[:ro] (absolute paths), not $2"
               mounts+=("$2"); shift 2 ;;
      --pass) [ $# -ge 2 ] || die "--pass needs a variable name"
              [[ "$2" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || die "--pass takes a variable NAME, not $2"
              PASS+=("$2"); shift 2 ;;
      --) shift; break ;;
      *) die "xh: unknown option $1 (--harness-root DIR --out DIR [--network host|none] [--mount S:D[:ro]] [--pass NAME] -- CMD)" ;;
    esac
  done
  [ -n "$hroot" ] && [ -d "$hroot" ] || die "xh: --harness-root DIR (an existing dir) is required"
  [ -n "$out" ] && [ -d "$out" ] || die "xh: --out DIR (an existing dir) is required"
  hroot="$(cd "$hroot" && pwd -P)"; out="$(cd "$out" && pwd -P)"
  case "$hroot/" in "$REPO_DIR"/*) die "xh: the harness root must sit outside the checkout" ;; esac
  case "$out/" in "$REPO_DIR"/*) die "xh: --out must sit outside the checkout (reference rows never land in evals/results)" ;; esac
  [ $# -gt 0 ] || die "xh ... -- CMD..."
  m="${OPENBEAST_XH_MEMORY:-$XH_MEMORY_DEFAULT}"
  [[ "$m" =~ ^[0-9]+[kmg]$ ]] || die "OPENBEAST_XH_MEMORY must look like 48g, not $m"
  v="${OPENBEAST_XH_PIDS:-$XH_PIDS_DEFAULT}"
  [[ "$v" =~ ^[0-9]+$ ]] || die "OPENBEAST_XH_PIDS must be a number, not $v"
  RUN=(run --rm --init --network "$net"
       --cap-drop ALL --security-opt no-new-privileges
       --memory "$m" --memory-swap "$m" --pids-limit "$v"
       --label openbeast.eval-host=1 --label openbeast.xh=1
       -v "$REPO_DIR:$REPO_DIR:ro" -w "$REPO_DIR"
       -v "$hroot:$hroot:ro" -v "$out:$out")
  common="$(git -C "$REPO_DIR" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  if [ -n "$common" ] && [ -d "$common" ]; then
    case "$common" in "$REPO_DIR"/*) ;; *) RUN+=(-v "$common:$common:ro") ;; esac
  fi
  for v in "${mounts[@]+"${mounts[@]}"}"; do RUN+=(-v "$v"); done
  [ -z "${OPENBEAST_EVAL_CONTAINER_CPUS:-}" ] || RUN+=(--cpus "$OPENBEAST_EVAL_CONTAINER_CPUS")
  for v in $(compgen -e | grep -E '_API_KEY$' || true) "${PASS[@]+"${PASS[@]}"}"; do
    RUN+=(-e "$v")
  done
  for v in OPENBEAST_TIMEOUT_SCALE OPENBEAST_EVAL_ENV_ERA; do
    [ -z "${!v:-}" ] || RUN+=(-e "$v")
  done
  case "$1" in python|python3|python3.12) set -- "$EVAL_VENV_PY" "${@:2}" ;; esac
  XH_CMD=("$@")
}

in_container() {
  need_docker; need_image; run_args
  "$DOCKER" "${RUN[@]}" "$IMAGE" "$@"
}

cmd_check() {
  local rc=0
  # shellcheck disable=SC2016  # expanded inside the container
  in_container bash -c '
    set -u
    rc=0
    echo "== scripts/eval-host.sh check"
    bash scripts/eval-host.sh check || rc=1
    echo "== evals/host/probe.py (integrity)"
    "$OPENBEAST_EVAL_PY" -I evals/host/probe.py || rc=1
    exit $rc' || rc=$?
  [ "$rc" -eq 0 ] && echo "eval host container ready ($IMAGE)"
  return "$rc"
}

PASS=()
CMD="${1:-}"
[ $# -gt 0 ] && shift
case "$CMD" in
  -h|--help|help|"") ob_usage "$0"; exit 0 ;;
  build) cmd_build "$@" ;;
  save)  cmd_save "$@" ;;
  load)  cmd_load "$@" ;;
  check) cmd_check ;;
  tag)   echo "$IMAGE" ;;
  shell) in_container bash ;;
  run)
    while [ $# -gt 0 ]; do
      case "$1" in
        --pass) [ $# -ge 2 ] || die "--pass needs a variable name"
                [[ "$2" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || die "--pass takes a variable NAME, not $2"
                PASS+=("$2"); shift 2 ;;
        --) shift; break ;;
        *) break ;;
      esac
    done
    [ $# -gt 0 ] || die "run -- CMD..."
    # A bare python3/python is the image's pinned cpython, which has no agent
    # dependencies: the profile preflight refuses it ("No module named
    # 'openai'"). The harness runs under the eval venv, so map it there.
    case "$1" in python|python3|python3.12) set -- "$EVAL_VENV_PY" "${@:2}" ;; esac
    in_container "$@" ;;
  xh)
    need_docker; need_image; xh_args "$@"
    "$DOCKER" "${RUN[@]}" "$IMAGE" "${XH_CMD[@]}" ;;
  xh-args)
    xh_args "$@"
    printf '%s\n' "$DOCKER" "${RUN[@]}" "$IMAGE" "${XH_CMD[@]}" ;;
  *) die "unknown command '$CMD' (build | save | load | check | shell | run | xh | xh-args | tag; --help)" ;;
esac
