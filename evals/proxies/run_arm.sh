#!/usr/bin/env bash
# Run one campaign arm through the budget-schedule proxy (evals/proxies/schedule_proxy.py).
#
#   evals/proxies/run_arm.sh --upstream https://spark-1.tailnet.example:8443 --engine tensorfold \
#       --policy sandwich --log-dir ~/openbeast-runs/sched -- \
#       --campaign v5-thinking-first --only T2 \
#       --model-name "DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) sched:{sched}" \
#       --api-key-env OPENBEAST_SPARK_API_KEY --jobs 4 --slots 4
#
# Starts the proxy on a free loopback port, waits for READY, then runs
# `evals/campaign.py run <args after -->` with --base-url pointed at the proxy
# (`-- rerun-lost --arm T2_ar ...` runs that subcommand instead, for an arm's
# lost units).
# Every literal {sched} in those args becomes <policy>@<sha>, so the row's name
# carries the exact policy. The proxy's decision log is
# <log-dir>/schedule-<policy>-<UTC stamp>.jsonl (each line carries the sha) and its
# stats are printed at the end. CAMPAIGN_PY overrides evals/campaign.py (tests).
# The proxy is stopped when the campaign exits, however it exits.
#
# The campaign arm itself is unchanged (T2, Q4_T2, ...): the difference is in
# the requests, so the row is a harness change recorded as serving. Probe the
# engine first: evals/proxies/probe_knobs.py. The campaign gets
# OPENBEAST_SCHED_PROXY=<policy>@<sha>: an arm that declares
# "requires": {"sched": "<policy>"} (T2_ar, T2_rb) is refused by campaign.py
# unless that tag and the proxy's /_schedule/stats at --base-url both name its
# policy, so it never runs bare as its base arm.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PY="${PY:-python3}"
CAMPAIGN_PY="${CAMPAIGN_PY:-$ROOT/evals/campaign.py}"
UPSTREAM="" ENGINE="generic" POLICY="passthrough" LOGDIR="." EXTRA=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --upstream) UPSTREAM="$2"; shift 2 ;;
    --engine) ENGINE="$2"; shift 2 ;;
    --policy) POLICY="$2"; shift 2 ;;
    --log-dir) LOGDIR="$2"; shift 2 ;;
    --fit-context|--temperature|--api-key-env|--timeout) EXTRA+=("$1" "$2"); shift 2 ;;
    --no-strip-on-refusal) EXTRA+=("$1"); shift ;;
    --) shift; break ;;
    *) echo "run_arm.sh: unknown option $1 (campaign args go after --)" >&2; exit 2 ;;
  esac
done
[[ -n "$UPSTREAM" ]] || { echo "run_arm.sh: --upstream is required" >&2; exit 2; }
mkdir -p "$LOGDIR"
P="${POLICY##*/}"; P="${P%.json}"
LOG="$LOGDIR/schedule-$P-$(date -u +%Y%m%dT%H%M%SZ).jsonl"
TMP="$(mktemp -d)"
PROXY_PID=""
cleanup() { [[ -n "$PROXY_PID" ]] && kill "$PROXY_PID" 2>/dev/null; wait 2>/dev/null; rm -rf "$TMP"; }
trap cleanup EXIT INT TERM

"$PY" "$ROOT/evals/proxies/schedule_proxy.py" --upstream "$UPSTREAM" --engine "$ENGINE" \
  --policy "$POLICY" --log "$LOG" ${EXTRA[@]+"${EXTRA[@]}"} >"$TMP/out" 2>"$TMP/err" &
PROXY_PID=$!
for _ in $(seq 1 100); do
  grep -q '^READY ' "$TMP/out" 2>/dev/null && break
  kill -0 "$PROXY_PID" 2>/dev/null || { cat "$TMP/err" >&2; exit 1; }
  sleep 0.1
done
PORT="$(awk '/^READY /{print $2}' "$TMP/out")"
[[ -n "$PORT" ]] || { echo "run_arm.sh: the proxy did not start" >&2; cat "$TMP/err" >&2; exit 1; }
SHA="$(sed -n 's/.* sha \([0-9a-f]\{12\}\) .*/\1/p' "$TMP/err" | head -1)"
SCHED="$P@$SHA"
cat "$TMP/err" >&2
echo "run_arm.sh: proxy on 127.0.0.1:$PORT, policy $SCHED, log $LOG" >&2

SUB="run"
if [[ "${1:-}" == "run" || "${1:-}" == "rerun-lost" ]]; then SUB="$1"; shift; fi
ARGS=()
for a in "$@"; do ARGS+=("${a//\{sched\}/$SCHED}"); done
set +e
OPENBEAST_SCHED_PROXY="$SCHED" "$PY" "$CAMPAIGN_PY" "$SUB" ${ARGS[@]+"${ARGS[@]}"} \
  --base-url "http://127.0.0.1:$PORT/v1"
rc=$?
set -e
curl -s "http://127.0.0.1:$PORT/_schedule/stats" >&2 || true
echo >&2
exit "$rc"
