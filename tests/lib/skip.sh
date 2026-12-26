# shellcheck shell=bash
# One rule for every shell suite that can skip: a skip is said out loud, and
# under strict mode it is a FAILURE. Source it after the suite's FAIL counter:
#
#   source "$REPO_DIR/tests/lib/skip.sh"
#
# Strict mode is CI=true (GitHub sets it: CI installs everything a suite
# needs, so a skip there means the suite stopped testing) or
# OB_STRICT_SKIPS=1 (`tests/run_tests.sh --strict`, for a host with every
# dependency installed: the rig, the Linux test image). It is opt-in on
# purpose: a developer's Mac without GNU rsync or OpenSSL 3 legitimately
# skips, and a green run there must stay green.
#
#   ob_skip MSG...        a part of the suite did not run because a dependency
#                         is missing. Prints "  SKIP: MSG"; under strict mode
#                         also prints a FAIL line and adds 1 to $FAIL.
#   ob_skip_env MSG...    a part did not run because of what this HOST is (an
#                         OS, a kernel feature, running as root, an opt-in
#                         input): never a failure, strict or not.
#   ob_skip_suite MSG...  the WHOLE suite cannot run. Exits 0 after the SKIP
#                         line, or 1 under strict mode.
#   ob_skip_suite_env MSG...
#                         the WHOLE suite cannot run because of what this HOST
#                         is (a Linux-only suite on macOS): exits 0 after the
#                         SKIP line, strict or not. Call it before the suite
#                         starts anything.
#
# The "SKIP:" line format is what tests/run_tests.sh parses to report a suite
# that ran no check as NOT RUN; keep it.

ob_strict_skips() { [[ "${CI:-}" == "true" || "${OB_STRICT_SKIPS:-}" == "1" ]]; }

ob_skip() {
  echo "  SKIP: $*"
  if ob_strict_skips; then
    echo "  FAIL: skipped under CI=true or OB_STRICT_SKIPS=1: $*" >&2
    FAIL=$(( ${FAIL:-0} + 1 ))
  fi
  return 0
}

ob_skip_env() { echo "  SKIP: $*"; return 0; }

ob_skip_suite() {
  echo "SKIP: $*"
  ob_strict_skips || exit 0
  echo "FAIL: skipped under CI=true or OB_STRICT_SKIPS=1" >&2
  exit 1
}

ob_skip_suite_env() { echo "SKIP: $*"; exit 0; }
