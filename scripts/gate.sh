#!/bin/bash
# The local merge gate (CI is off since 2026-11-17: CONTRIBUTING.md "CI is off").
#
#   scripts/gate.sh [--ref REF] [--linux] [--offline] [--quick] [--keep] [--audit]
#
# Runs the checks the CI workflows defined, in a PRISTINE tree: a fresh
# `git worktree add --detach` of REF (default HEAD), so only committed files
# count. Untracked or ignored files in your checkout (an `.env` profile that
# .gitignore hid, a generated file, a stray patch) cannot make a run pass:
# #314 merged a main where 17 Basalt tests failed because the author's
# checkout held a file the commit did not (fixed in #316).
#
#   1. ruff E9,F                (python -m ruff: no need for ruff on PATH)
#   2. shellcheck -S error      over every tracked *.sh (skipped, said so, if not installed)
#   3. evals/suite_stats.py --check and evals/v5_board.py --check
#   4. pytest tests/ -q         (--quick: only the doc-pinning tests)
# --linux: the same tree in the Linux test image (docker, $OB_GATE_IMAGE,
# default ob-review1116-test) with --init (pytest must not be a child of PID
# 1) and --network none, re-committed as a git repo inside, then
# tests/run_tests.sh (the shell suites that need GNU tools, and pytest).
# Then, in the same image WITH the network (pip asks the index; --offline
# skips it and says so), a hash-checked dry run of agents/requirements.lock:
# CI's ubuntu-24.04-arm lock-installs leg while Actions is off. On an Apple
# Silicon Mac the image is aarch64 Linux, what the Sparks run; the step prints
# the image's machine and python, and says when it is NOT aarch64.
# --audit (ONLINE, opt-in; the gate itself stays offline-capable): one more
# step, .github/scripts/audit_all.sh --scheduled, the weekly dependency audit
# CI would run (every tracked requirements file through pip-audit; FAIL on a
# finding with a fixed release). Needs pip-audit: `$PY -m pip_audit`, else
# `pip-audit` on PATH (install .github/ci-requirements/audit.txt).
#
# Prints the tree's commit and one PASS/FAIL line per step; exit 0 only when
# every step passed. Paste that block into the PR body.
#   PY=~/.local/opt/openbeast-eval-venv/bin/python scripts/gate.sh     (the Mac)
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
REF=HEAD LINUX=0 OFFLINE=0 QUICK=0 KEEP=0 AUDIT=0
while (( $# )); do
  case "$1" in
    --ref) REF="${2:?--ref needs a commit}"; shift ;;
    --linux) LINUX=1 ;;
    --offline) OFFLINE=1 ;;
    --quick) QUICK=1 ;;
    --keep) KEEP=1 ;;
    --audit) AUDIT=1 ;;
    -h|--help) sed -n '2,34p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "gate.sh: unknown argument $1 (--help)" >&2; exit 2 ;;
  esac
  shift
done
PY="${PY:-python3}"
# Scripts and tests that call a bare `python3` must get the same interpreter (with the
# locked deps), not whatever is first on PATH (on the Mac: a python 3.9 with no tomllib
# and no openai, which failed 4 tests that pass under the venv).
if [[ "$PY" == */* ]]; then
  PYDIR="$(cd "$(dirname "$PY")" && pwd)"
  [[ -x "$PYDIR/python3" ]] && export PATH="$PYDIR:$PATH"
fi
SHA="$(git -C "$REPO_DIR" rev-parse --verify "$REF^{commit}")"
WT="$(mktemp -d "${TMPDIR:-/tmp}/ob-gate.XXXXXX")"
cleanup() { (( KEEP )) && { echo "kept: $WT"; return; }; git -C "$REPO_DIR" worktree remove --force "$WT" >/dev/null 2>&1 || rm -rf "$WT"; git -C "$REPO_DIR" worktree prune 2>/dev/null || true; }
trap cleanup EXIT
rmdir "$WT"
git -C "$REPO_DIR" worktree add -q --detach "$WT" "$SHA"
# shellcheck disable=SC2034  # read in the summary
declare -a RESULTS=()
FAILED=0
step() {  # name command...
  local name="$1"; shift
  echo "=== $name"
  if ( cd "$WT" && "$@" ); then RESULTS+=("PASS  $name"); else RESULTS+=("FAIL  $name"); FAILED=1; fi
}

if (( LINUX )); then
  IMG="${OB_GATE_IMAGE:-ob-review1116-test}"
  docker image inspect "$IMG" >/dev/null 2>&1 || { echo "gate.sh: no docker image $IMG (OB_GATE_IMAGE)" >&2; exit 2; }
  # shellcheck disable=SC2016  # expands in the container
  step "linux: tests/run_tests.sh in $IMG (--init, --network none)" \
    docker run --rm --init --network none -v "$WT:/src:ro" "$IMG" bash -c '
      set -e; cp -a /src /tmp/ob; cd /tmp/ob; rm -f .git
      git init -q; git add -A; git -c user.email=gate@local -c user.name=gate commit -qm gate
      ./tests/run_tests.sh'
  if (( OFFLINE )); then
    RESULTS+=("SKIP  linux: the lock installs here (online; --offline)")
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
  if command -v shellcheck >/dev/null 2>&1; then
    # shellcheck disable=SC2016
    step "shellcheck -S error (tracked *.sh)" bash -c 'git ls-files -z "*.sh" | xargs -0 shellcheck -S error'
  else
    RESULTS+=("SKIP  shellcheck -S error (not installed)")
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
fi

if (( AUDIT )); then
  # On the host even with --linux: the container has --network none.
  if "$PY" -m pip_audit --version >/dev/null 2>&1; then _pa="$PY -m pip_audit"
  elif command -v pip-audit >/dev/null 2>&1; then _pa=pip-audit
  else _pa=""; fi
  if [[ -n "$_pa" ]]; then
    step "pip-audit every requirements file (online)" env PIP_AUDIT="$_pa" PYTHON="$PY" .github/scripts/audit_all.sh --scheduled
  else
    echo "=== pip-audit: not installed ($PY -m pip install --require-hashes -r .github/ci-requirements/audit.txt)"
    RESULTS+=("FAIL  pip-audit every requirements file (pip-audit not installed)"); FAILED=1
  fi
fi

echo
echo "gate: $SHA ($(git -C "$REPO_DIR" log -1 --format=%s "$SHA" | cut -c1-72)) in a clean worktree, $(uname -s)$( (( LINUX )) && echo " + ${OB_GATE_IMAGE:-ob-review1116-test}")"
printf '  %s\n' "${RESULTS[@]}"
(( FAILED )) && { echo "gate: FAILED"; exit 1; }
echo "gate: PASSED"
