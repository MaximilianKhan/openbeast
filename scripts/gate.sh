#!/bin/bash
# The local merge gate (CI is off since 2026-11-17: CONTRIBUTING.md "CI is off").
#
#   scripts/gate.sh [--ref REF] [--base REF] [--linux] [--build-image] [--offline]
#                   [--quick] [--keep] [--audit] [--allow-skip]
#   scripts/gate.sh --setup [--from DIR]
#
# Runs the checks the CI workflows defined, in a PRISTINE tree: a fresh
# `git worktree add --detach` of REF (default HEAD), so only committed files
# count. Untracked or ignored files in your checkout (an `.env` profile that
# .gitignore hid, a generated file, a stray patch) cannot make a run pass:
# #314 merged a main where 17 Basalt tests failed because the author's
# checkout held a file the commit did not (fixed in #316).
#
#   1. ruff E9,F                (python -m ruff: no need for ruff on PATH)
#   2. shellcheck -S error      over every tracked *.sh ($SHELLCHECK, default shellcheck)
#   3. evals/suite_stats.py --check and evals/v5_board.py --check
#   4. pytest tests/ -q         (--quick: only the doc-pinning tests)
#   5. pip-audit of the requirements files this change touches (CI's required
#      "Dependency vulnerability audit"): .github/scripts/audit_all.sh --pr
#      against the merge base with --base REF (default origin/main, else
#      main); FAIL on an advisory the change brings in. Only when a tracked
#      *requirements*.{txt,lock} differs from the base; ONLINE (--offline
#      skips it); needs pip-audit (`$PY -m pip_audit` or `pip-audit`).
#
# THE PYTHON. $PY, else the active venv ($VIRTUAL_ENV), else the gate venv
# (--setup makes it), else python3. It
# needs python >= 3.11 with agents/requirements.lock, pytest and ruff.
# --setup builds ${OB_GATE_VENV:-~/.local/opt/openbeast-gate/venv} from the
# eval prefix's pinned cpython ($OPENBEAST_EVAL_PY, or
# ~/.local/opt/openbeast-eval/venv/bin/python, which ./scripts/eval-host.sh
# setup makes; else python3) and installs, all hash-checked, the lock plus
# .github/ci-requirements/test.txt and lint.txt; --from DIR: offline, from a
# wheelhouse. The eval venv itself is NOT the gate's python: it carries the
# lock only (no pytest, no ruff), and adding tools to it would change the
# interpreter the eval harness measures with.
#
# SKIPS. A required step that cannot run here (shellcheck or pip-audit not
# installed, no base to compare with) is a SKIP, and a SKIP FAILS the gate
# unless --allow-skip is given: a skipped required check must not read as
# passed. --offline is your say-so for the online steps it skips. Either
# way the last line is "gate: PASSED with skips" when anything was skipped:
# say which in the PR.
#
# --linux: the same tree in the Linux test image (docker, $OB_GATE_IMAGE,
# default openbeast-gate:<hash of tests/docker/Dockerfile, the lock and
# test.txt at REF>) with --init (pytest must not be a child of PID 1) and
# --network none, re-committed as a git repo inside, then tests/run_tests.sh
# (the shell suites that need GNU tools, and pytest). Then, in the same image
# WITH the network (pip asks the index; --offline skips it and says so), a
# hash-checked dry run of agents/requirements.lock: CI's ubuntu-24.04-arm
# lock-installs leg while Actions is off. On an Apple Silicon Mac the image
# is aarch64 Linux, what the Sparks run; the step prints the image's machine
# and python, and says when it is NOT aarch64.
# --build-image (ONLINE): build that image from tests/docker/Dockerfile at
# REF (a digest-pinned ubuntu base, the locked deps, sha256-checked zig), then
# run --linux if it was given too, else stop. Offline: build it on a connected
# box and carry it: docker save IMAGE | gzip > gate-image.tar.gz, then
# docker load < gate-image.tar.gz (tests/docker/Dockerfile, header).
# --audit (ONLINE, opt-in): one more step, .github/scripts/audit_all.sh
# --scheduled, the weekly dependency audit CI would run (every tracked
# requirements file through pip-audit; FAIL on a finding with a fixed
# release). Needs pip-audit (install .github/ci-requirements/audit.txt).
#
# Prints the tree's commit and one PASS/FAIL/SKIP line per step; exit 0 only
# when every step passed (or was skipped with --allow-skip / --offline).
# Paste that block into the PR body.
#   ./scripts/eval-host.sh setup && scripts/gate.sh --setup     (once per box)
#   scripts/gate.sh                                             (then, every PR)
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
REF=HEAD BASE="" LINUX=0 BUILD=0 OFFLINE=0 QUICK=0 KEEP=0 AUDIT=0 ALLOW_SKIP=0 SETUP=0 FROM=""
while (( $# )); do
  case "$1" in
    --ref) REF="${2:?--ref needs a commit}"; shift ;;
    --base) BASE="${2:?--base needs a commit}"; shift ;;
    --linux) LINUX=1 ;;
    --build-image) BUILD=1 ;;
    --offline) OFFLINE=1 ;;
    --quick) QUICK=1 ;;
    --keep) KEEP=1 ;;
    --audit) AUDIT=1 ;;
    --allow-skip) ALLOW_SKIP=1 ;;
    --setup) SETUP=1 ;;
    --from) FROM="${2:?--from needs a directory}"; shift ;;
    -h|--help) sed -n '2,69p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "gate.sh: unknown argument $1 (--help)" >&2; exit 2 ;;
  esac
  shift
done
GATE_VENV="${OB_GATE_VENV:-$HOME/.local/opt/openbeast-gate/venv}"

if (( SETUP )); then
  base="${GATE_BASE_PY:-}"
  if [[ -z "$base" ]]; then
    for c in "${OPENBEAST_EVAL_PY:-}" "$HOME/.local/opt/openbeast-eval/venv/bin/python" python3; do
      [[ -n "$c" ]] && command -v "$c" >/dev/null 2>&1 && { base="$c"; break; }
    done
  fi
  [[ -n "$base" ]] || { echo "gate.sh --setup: no python (./scripts/eval-host.sh setup, or GATE_BASE_PY=...)" >&2; exit 2; }
  "$base" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
    || { echo "gate.sh --setup: $base is older than python 3.11" >&2; exit 2; }
  _pip=()
  if [[ -n "$FROM" ]]; then
    [[ -d "$FROM" ]] || { echo "gate.sh --setup: --from $FROM is not a directory" >&2; exit 2; }
    _pip=(--no-index --find-links "$FROM")
  fi
  echo "gate venv: $GATE_VENV (base $("$base" -c 'import sys; print(sys._base_executable, "%d.%d.%d" % sys.version_info[:3])'))"
  "$base" -m venv --clear "$GATE_VENV"
  vpy="$GATE_VENV/bin/python"
  # The lock through pydeps.sh (it verifies the lock against requirements.txt
  # and tells a hash mismatch from a missing pin), then CI's own tool pins.
  if [[ -n "$FROM" ]]; then OPENBEAST_PYTHON="$vpy" "$REPO_DIR/scripts/pydeps.sh" install --from "$FROM"
  else OPENBEAST_PYTHON="$vpy" "$REPO_DIR/scripts/pydeps.sh" install; fi
  "$vpy" -m pip install -q ${_pip[@]+"${_pip[@]}"} --require-hashes --no-deps -r "$REPO_DIR/.github/ci-requirements/test.txt"
  "$vpy" -m pip install -q ${_pip[@]+"${_pip[@]}"} --require-hashes -r "$REPO_DIR/.github/ci-requirements/lint.txt"
  "$vpy" -c 'import pytest, openai' && "$vpy" -m ruff --version >/dev/null
  echo "gate venv ready: scripts/gate.sh now uses $vpy (PY= overrides)"
  exit 0
fi

if [[ -z "${PY:-}" ]]; then
  if [[ -n "${VIRTUAL_ENV:-}" && -x "$VIRTUAL_ENV/bin/python" ]]; then PY="$VIRTUAL_ENV/bin/python"
  elif [[ -x "$GATE_VENV/bin/python" ]]; then PY="$GATE_VENV/bin/python"
  else PY=python3; fi
fi
# Scripts and tests that call a bare `python3` must get the same interpreter (with the
# locked deps), not whatever is first on PATH (on the Mac: a python 3.9 with no tomllib
# and no openai, which failed 4 tests that pass under the venv).
if [[ "$PY" == */* ]]; then
  PYDIR="$(cd "$(dirname "$PY")" && pwd)"
  [[ -x "$PYDIR/python3" ]] && export PATH="$PYDIR:$PATH"
fi
SHELLCHECK="${SHELLCHECK:-shellcheck}"
SHA="$(git -C "$REPO_DIR" rev-parse --verify "$REF^{commit}")"
WT="$(mktemp -d "${TMPDIR:-/tmp}/ob-gate.XXXXXX")"
cleanup() { (( KEEP )) && { echo "kept: $WT"; return; }; git -C "$REPO_DIR" worktree remove --force "$WT" >/dev/null 2>&1 || rm -rf "$WT"; git -C "$REPO_DIR" worktree prune 2>/dev/null || true; }
trap cleanup EXIT
rmdir "$WT"
git -C "$REPO_DIR" worktree add -q --detach "$WT" "$SHA"
# shellcheck disable=SC2034  # read in the summary
declare -a RESULTS=()
FAILED=0 SKIPPED=0 REQ_SKIPPED=0
step() {  # name command...
  local name="$1"; shift
  echo "=== $name"
  if ( cd "$WT" && "$@" ); then RESULTS+=("PASS  $name"); else RESULTS+=("FAIL  $name"); FAILED=1; fi
}
skip() {  # skip <online|required> "name (why)": recorded, and counted against the gate
  RESULTS+=("SKIP  $2"); SKIPPED=1
  [[ "$1" == online ]] && (( OFFLINE )) || REQ_SKIPPED=1
}
pip_audit_cmd() {
  if "$PY" -m pip_audit --version >/dev/null 2>&1; then echo "$PY -m pip_audit"
  elif command -v pip-audit >/dev/null 2>&1; then echo pip-audit
  fi
}

# The Linux image: named by what goes into it at REF, so a changed lock or
# Dockerfile is a different tag (and an old image is never taken for it).
_img_tag() {
  { git -C "$REPO_DIR" show "$SHA:tests/docker/Dockerfile" 2>/dev/null
    git -C "$REPO_DIR" show "$SHA:agents/requirements.lock" 2>/dev/null
    git -C "$REPO_DIR" show "$SHA:.github/ci-requirements/test.txt" 2>/dev/null
  } | "$PY" -c 'import hashlib, sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest()[:12])'
}
IMG="${OB_GATE_IMAGE:-}"
if (( LINUX || BUILD )); then
  [[ -n "$IMG" ]] || IMG="openbeast-gate:$(_img_tag)"
fi
if (( BUILD )); then
  [[ -f "$WT/tests/docker/Dockerfile" ]] || { echo "gate.sh: no tests/docker/Dockerfile at $SHA" >&2; exit 2; }
  # A small context (the Dockerfile and the two pinned files), not the repo.
  ctx="$WT/.gate-image"
  mkdir -p "$ctx/tests/docker" "$ctx/agents" "$ctx/.github/ci-requirements"
  cp "$WT/tests/docker/Dockerfile" "$ctx/tests/docker/"
  cp "$WT/agents/requirements.lock" "$ctx/agents/"
  cp "$WT/.github/ci-requirements/test.txt" "$ctx/.github/ci-requirements/"
  echo "=== build $IMG from tests/docker/Dockerfile at ${SHA:0:12} (online)"
  docker build -t "$IMG" -f "$ctx/tests/docker/Dockerfile" "$ctx"
  rm -rf "$ctx"
  echo "built $IMG"
  (( LINUX )) || exit 0
fi

if (( LINUX )); then
  docker image inspect "$IMG" >/dev/null 2>&1 || { echo "gate.sh: no docker image $IMG: build it with scripts/gate.sh --build-image (online; offline: docker load one built elsewhere), or name one with OB_GATE_IMAGE" >&2; exit 2; }
  # shellcheck disable=SC2016  # expands in the container
  step "linux: tests/run_tests.sh in $IMG (--init, --network none)" \
    docker run --rm --init --network none -v "$WT:/src:ro" "$IMG" bash -c '
      set -e; cp -a /src /tmp/ob; cd /tmp/ob; rm -f .git
      git init -q; git add -A; git -c user.email=gate@local -c user.name=gate commit -qm gate
      ./tests/run_tests.sh'
  if (( OFFLINE )); then
    RESULTS+=("SKIP  linux: the lock installs here (online; --offline)"); SKIPPED=1
  else
    # shellcheck disable=SC2016  # expands in the container
    step "linux: agents/requirements.lock installs in $IMG (dry run, hash-checked; online)" \
      docker run --rm --init -v "$WT:/src:ro" "$IMG" bash -c '
        set -e
        m="$(uname -m)"; v="$(python3 -c "import sys; print(\"%d.%d\" % sys.version_info[:2])")"
        echo "machine $m, python $v"
        [[ "$m" == aarch64 ]] || echo "NOTE: not aarch64, so this is not the Sparks platform (run it on an arm64 host)"
        [[ "$v" == 3.12 ]] || echo "NOTE: the Sparks run python 3.12; markers are evaluated for $v here"
        # --report: a dry run with a report is not an install into this
        # python, so pip skips its PEP 668 (externally-managed) refusal on a
        # distro python3; nothing is written but the report, to /dev/null.
        python3 -m pip install -q --report /dev/null --dry-run --ignore-installed --require-hashes -r /src/agents/requirements.lock'
  fi
else
  step "ruff E9,F" "$PY" -m ruff check agents evals tests scripts extensions --select E9,F
  if command -v "$SHELLCHECK" >/dev/null 2>&1; then
    # shellcheck disable=SC2016
    step "shellcheck -S error (tracked *.sh)" env SC="$SHELLCHECK" bash -c 'git ls-files -z "*.sh" | xargs -0 "$SC" -S error'
  else
    skip required "shellcheck -S error (not installed)"
  fi
  step "suite_stats --check" "$PY" evals/suite_stats.py --check
  step "v5_board --check" "$PY" evals/v5_board.py --check
  if (( QUICK )); then
    step "pytest (doc-pinning)" "$PY" -m pytest -q -p no:cacheprovider tests/test_suite_stats.py tests/test_beast_docs.py \
      tests/test_beast_slot_ports_doc.py tests/test_v5_board.py tests/test_profiles_tracked.py \
      tests/test_docs_anchors.py tests/test_tutorials_index.py
  else
    step "pytest tests/" "$PY" -m pytest -q -p no:cacheprovider tests/
  fi
  # 5. CI's required pip-audit gate: what THIS change brings in.
  _base="$BASE"
  if [[ -z "$_base" ]]; then
    for c in origin/main main; do
      git -C "$REPO_DIR" rev-parse --verify -q "$c^{commit}" >/dev/null && { _base="$c"; break; }
    done
  fi
  _mb=""
  [[ -n "$_base" ]] && _mb="$(git -C "$REPO_DIR" merge-base "$_base" "$SHA" 2>/dev/null)" || true
  if [[ -z "$_mb" ]]; then
    skip required "pip-audit of changed requirements files (no base to compare with: --base REF)"
  else
    _changed="$(git -C "$REPO_DIR" diff --name-only "$_mb" "$SHA" -- '*requirements*.txt' '*requirements*.lock')"
    if [[ -z "$_changed" ]]; then
      RESULTS+=("PASS  pip-audit of changed requirements files (none changed since ${_mb:0:12})")
    elif (( OFFLINE )); then
      skip online "pip-audit of $(wc -l <<< "$_changed" | tr -d ' ') changed requirements file(s) (online; --offline)"
    else
      _pa="$(pip_audit_cmd)"
      if [[ -z "$_pa" ]]; then
        skip required "pip-audit of changed requirements files (pip-audit not installed: $PY -m pip install --require-hashes -r .github/ci-requirements/audit.txt)"
      else
        step "pip-audit of changed requirements files vs ${_mb:0:12} (online)" \
          env PIP_AUDIT="$_pa" PYTHON="$PY" .github/scripts/audit_all.sh --pr "$_mb"
      fi
    fi
  fi
fi

if (( AUDIT )); then
  # On the host even with --linux: the container has --network none.
  _pa="$(pip_audit_cmd)"
  if [[ -n "$_pa" ]]; then
    step "pip-audit every requirements file (online)" env PIP_AUDIT="$_pa" PYTHON="$PY" .github/scripts/audit_all.sh --scheduled
  else
    echo "=== pip-audit: not installed ($PY -m pip install --require-hashes -r .github/ci-requirements/audit.txt)"
    RESULTS+=("FAIL  pip-audit every requirements file (pip-audit not installed)"); FAILED=1
  fi
fi

echo
echo "gate: $SHA ($(git -C "$REPO_DIR" log -1 --format=%s "$SHA" | cut -c1-72)) in a clean worktree, $(uname -s)$( (( LINUX )) && echo " + $IMG"), python $PY"
printf '  %s\n' "${RESULTS[@]}"
(( FAILED )) && { echo "gate: FAILED"; exit 1; }
if (( REQ_SKIPPED && ! ALLOW_SKIP )); then
  echo "gate: FAILED (a required step was SKIPPED: install what it needs, or pass --allow-skip and name the skip in the PR)"
  exit 1
fi
(( SKIPPED )) && { echo "gate: PASSED with skips (name them in the PR)"; exit 0; }
echo "gate: PASSED"
