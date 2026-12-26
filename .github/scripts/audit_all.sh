#!/usr/bin/env bash
# pip-audit every tracked requirements file: ONE list and ONE loop, shared by
# the PR gate (pr-quality.yml), the weekly audit (dependency-audit.yml) and
# the local `scripts/gate.sh --audit`.
#
#   .github/scripts/audit_all.sh --list            # the files it audits, one per line
#   .github/scripts/audit_all.sh --pr BASE_SHA     # PR gate: a file this change touches
#                                                  # fails on an advisory it introduces
#   .github/scripts/audit_all.sh --scheduled       # weekly: fail on any finding with a fix
#   .github/scripts/audit_all.sh                   # advisory: warnings only, exit 0
#
# WHICH FILES. Every tracked `*requirements*.txt` / `*requirements*.lock`
# (`git ls-files`), so a new pinned set is audited the day it lands. The two
# workflows used to carry their own hand-kept lists, and both missed the
# Project Maya set (scripts/engines/maya/requirements.{txt,lock}) and the
# xharness lock (evals/xharness/mini-requirements.lock); the PR gate also
# missed Open-Jev. tests/test_review1027_ci.py pins that the list covers every
# tracked requirements file and that both workflows call this script.
#
# Each file is audited with `--disable-pip --no-deps` (every line is an exact
# pin, hashed or not) and judged by .github/scripts/audit_gate.py. Labels are
# dirname-basename (agents-requirements.lock, maya-requirements.lock), so two
# files both named requirements.txt cannot overwrite each other's report.
#
# ONLINE: pip-audit asks the advisory database. Needs pip-audit
# (.github/ci-requirements/audit.txt): $PIP_AUDIT overrides the command
# (e.g. "python3 -m pip_audit"), $PYTHON the interpreter for audit_gate.py,
# $AUDIT_OUT the report directory (default $RUNNER_TEMP/audit, or a temp dir).
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_DIR"

MODE="advisory" BASE_SHA=""
case "${1:-}" in
  --list) git ls-files '*requirements*.txt' '*requirements*.lock'; exit 0 ;;
  --pr) MODE="pr"; BASE_SHA="${2:-}"
        # A PR gate that cannot compare against its base must not pass.
        [[ "$BASE_SHA" =~ ^[0-9a-f]{40}$ ]] || { echo "::error::audit_all.sh --pr: no valid base commit ('$BASE_SHA')"; exit 1; }
        git cat-file -e "$BASE_SHA^{commit}" 2>/dev/null \
          || { echo "::error::audit_all.sh --pr: base commit $BASE_SHA is not in this checkout (fetch it; re-run the job)"; exit 1; } ;;
  --scheduled) MODE="scheduled" ;;
  "") ;;
  -h|--help) sed -n '2,28p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) echo "audit_all.sh: unknown argument $1 (--help)" >&2; exit 2 ;;
esac

read -ra PA <<< "${PIP_AUDIT:-pip-audit}"
PY="${PYTHON:-python3}"
d="${AUDIT_OUT:-}"
if [[ -z "$d" ]]; then
  if [[ -n "${RUNNER_TEMP:-}" ]]; then d="$RUNNER_TEMP/audit"
  else d="$(mktemp -d "${TMPDIR:-/tmp}/ob-audit.XXXXXX")"; trap 'rm -rf "$d"' EXIT; fi
fi
mkdir -p "$d"

files=()
while IFS= read -r f; do files+=("$f"); done < <(git ls-files '*requirements*.txt' '*requirements*.lock')
[[ ${#files[@]} -gt 0 ]] || { echo "::error::audit_all.sh: no tracked requirements files found"; exit 1; }

rc=0
for f in "${files[@]}"; do
  n="$(basename "$(dirname "$f")")-$(basename "$f")"
  "${PA[@]}" -r "$f" --disable-pip --no-deps -f json -o "$d/$n.head.json" || true
  args=()
  case "$MODE" in
    scheduled) args=(--fail-fixable) ;;
    pr)
      if ! git diff --quiet "$BASE_SHA" HEAD -- "$f"; then
        if git cat-file -e "$BASE_SHA:$f" 2>/dev/null; then
          git show "$BASE_SHA:$f" > "$d/$n.base.txt"
          "${PA[@]}" -r "$d/$n.base.txt" --disable-pip --no-deps -f json -o "$d/$n.base.json" || true
          args=(--gate --base "$d/$n.base.json")
        else
          args=(--gate --base-absent)
        fi
      fi ;;
  esac
  "$PY" .github/scripts/audit_gate.py --label "$f" --head "$d/$n.head.json" ${args[@]+"${args[@]}"} || rc=1
done
exit $rc
