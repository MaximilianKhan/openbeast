#!/bin/bash
# Run the full test suite.
#
# Usage: ./tests/run_tests.sh [--strict]
#
# --strict: a skipped dependency is a FAILURE (exports OB_STRICT_SKIPS=1 for
# tests/lib/skip.sh, the rule CI=true applies), and so is a suite reported
# NOT RUN. For a host with every dependency installed (the rig, the Linux
# test image); a skip that depends on the host itself (an OS, a kernel
# feature, root) stays a skip. Off by default: a Mac legitimately skips.
#
# Tests run without a GPU or llama.cpp server — they validate scripts,
# path references, tool implementations, and Python compilation.

set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
STRICT=0
while (( $# )); do
  case "$1" in
    --strict) STRICT=1; export OB_STRICT_SKIPS=1 ;;
    -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "run_tests.sh: unknown argument $1 (--help)" >&2; exit 2 ;;
  esac
  shift
done

echo "========================================"
echo " OpenBeast — Test Suite"
echo "========================================"
echo ""

OVERALL=0

# pytest is not optional. Without it this script used to skip the hydra,
# instinct and onboarding blocks without a word, run 252 of ~3,100 tests
# through a unittest fallback, and print "ALL TESTS PASSED". The shell suites
# below still run, so their results are not lost; the run as a whole fails.
HAVE_PYTEST=1
if ! python3 -c "import pytest" 2>/dev/null; then
  HAVE_PYTEST=0
  OVERALL=1
  echo "ERROR: pytest is not installed for $(command -v python3) — the Python suites cannot run."
  echo "       Install it, hash-pinned with pytest-timeout as CI did:"
  echo "         python3 -m pip install --require-hashes -r .github/ci-requirements/test.txt"
  echo "       The shell suites run below; this run will end in SOME TESTS FAILED."
  echo ""
fi

# Every pytest call goes through pyt(), so each gets the same options: -rfEs
# (failures and skip reasons listed; CI had -rs) and, when pytest-timeout is installed, a
# 300 s per-test timeout, so a hung den/chat/server test fails by name instead
# of blocking the run forever. Never a bare --timeout: without the plugin
# pytest refuses it as an unrecognized argument.
PYTEST_OPTS=(-rfEs)
if [[ $HAVE_PYTEST -eq 1 ]]; then
  if python3 -c "import pytest_timeout" 2>/dev/null; then
    PYTEST_OPTS+=(--timeout=300)
  else
    echo "WARN: pytest-timeout is not installed: the pytest runs below have NO per-test timeout"
    echo "      (a hung test blocks the run). It is pinned in .github/ci-requirements/test.txt."
    echo ""
  fi
fi
pyt() { python3 -m pytest "${PYTEST_OPTS[@]}" "$@"; }

# The files the named pytest blocks run. The full run ignores exactly these,
# so every file runs once (they used to run twice: ~700 tests). The named
# blocks stay so a failure is attributed by name.
PY_HYDRA=("$REPO_DIR"/tests/test_hydra_*.py "$REPO_DIR"/tests/test_instinct_*.py
          "$REPO_DIR/tests/test_router_instinct.py")
PY_DOCS=("$REPO_DIR/tests/test_beast_docs.py" "$REPO_DIR/tests/test_platform_docs_tool.py")
PY_ONBOARD=("$REPO_DIR/tests/test_model_profiles.py" "$REPO_DIR/tests/test_model_inspect.py"
            "$REPO_DIR/tests/test_model_fetch.py" "$REPO_DIR/tests/test_conformance.py"
            "$REPO_DIR/tests/test_use_model.py")
PY_TOOLS=("$REPO_DIR/tests/test_tools.py")
PY_APPS=("$REPO_DIR/tests/test_apps.py")
# The privacy guards: no account, tailnet or address in a tracked file
# (evals/privacy_scan.py; review X02-4).
PY_PRIVACY=("$REPO_DIR/tests/test_privacy_scan.py" "$REPO_DIR/tests/test_scripts_privacy.py")
PYTEST_IGNORES=()
for _f in "${PY_HYDRA[@]}" "${PY_DOCS[@]}" "${PY_ONBOARD[@]}" "${PY_TOOLS[@]}" "${PY_APPS[@]}" "${PY_PRIVACY[@]}"; do
  PYTEST_IGNORES+=("--ignore=$_f")
done

# --- The off-mode byte-identity proof (tests/test_hydra_instinct_wiring.sh) ---
# Its side-by-side diff against a pre-wiring release runs only when
# WIRING_BASELINE_REF is set. CI set it; with CI off, every local run skipped
# it, and a row rename once went green through every local run. The pin lives
# in tests/wiring-baseline.ref, which ci.yml reads too. A clone without the
# tag (a shallow or tag-less copy) still runs the suite; the skipped proof is
# then reported as partial below.
if [[ -z "${WIRING_BASELINE_REF:-}" && -f "$REPO_DIR/tests/wiring-baseline.ref" ]]; then
  _wref="$(tr -d '[:space:]' < "$REPO_DIR/tests/wiring-baseline.ref")"
  if git -C "$REPO_DIR" rev-parse -q --verify "${_wref}^{commit}" >/dev/null 2>&1; then
    export WIRING_BASELINE_REF="$_wref"
  else
    echo "NOTE: the wiring baseline $_wref is not in this clone (git fetch origin tag $_wref);"
    echo "      the off-mode byte-identity proof will NOT RUN and the wiring suite is reported partial."
    echo ""
  fi
fi

# --- Shell suites ---
# Each builds its own throwaway rig with stub binaries (no GPU, docker,
# network or stack). test_lifecycle.sh and test_uninstall.sh are not listed:
# test_scripts.sh already runs both. CI runs these same files.
#
# Every suite gets the same reading of its log:
#   exit 0, a "SKIP:" line and no non-zero "N passed" line: it ran no check
#     (a missing dependency). NOT RUN, never ALL PASSED, named again before
#     the final banner, and a failure under --strict.
#   exit 0, a "SKIP:" line and a pass count: some of its checks did not run.
#     PASSED (partial), also named before the final banner. Not a failure
#     under --strict: there tests/lib/skip.sh has already failed a skipped
#     dependency, so what is left is a skip that depends on the host itself.
NOT_RUN=()
PARTIAL=()
_suite_log="$(mktemp "${TMPDIR:-/tmp}/openbeast-run-tests.XXXXXX")"
for _suite in \
  "test_scripts.sh|Script structure" \
  "test_clients.sh|Client enrollment (scripts/clients.sh)" \
  "test_job_sh.sh|Job session" \
  "test_artifact_cli.sh|Artifact CLI (scripts/artifact.sh)" \
  "test_offline_fixes.sh|Offline + bundle + fetch-weight (stubbed hf/pip/docker/git)" \
  "test_skill_import.sh|Skill import gate (scripts/skill-import.sh; stub scanner + stub git)" \
  "test_escalate_conf.sh|BEAST_ESCALATE conf forwarding (scripts/lib/conf.sh)" \
  "test_agent_profile_conf.sh|AGENT_PROFILE / daily-agent switch forwarding (scripts/lib/conf.sh)" \
  "test_ssd_wear.sh|SSD/NVMe wear (scripts/ssd-wear.sh)" \
  "test_conf_secrets.sh|Conf parsing + secrets-off-argv" \
  "test_gpu_ops.sh|GPU lease / update / ops" \
  "test_llama_serving.sh|llama-serving (serve.sh, run.sh, scorer, measure-vram, profilers)" \
  "test_supply_chain.sh|Supply-chain (hash-pinned installs, pin parity)" \
  "test_shell_ops.sh|Shell ops (doctor, tailscale, conf, keys)" \
  "test_ops_chat_artifact.sh|beast-chat / beast-artifact ops" \
  "test_backends.sh|Inference backends (vLLM / TensorFold, unmanaged)" \
  "test_engine_switch_env.sh|Engine switch restarts with the new conf (engine.sh use, no stale env)" \
  "test_engines.sh|Engine plane (scripts/engine.sh: swap / pin / update / rollback, managed vLLM / TensorFold)" \
  "test_weight_streaming.sh|Weight streaming (per-profile memory scope, MoE-cache / big-mode profiles, the pinned llama.cpp's flags, tok/s gate)" \
  "test_spark_cluster.sh|DGX Spark cluster of 1-8 nodes (spark-cluster.sh)" \
  "test_spark_guard.sh|DGX Spark guard (nftables for the rendezvous ports)" \
  "test_spark_fabric_mtu.sh|DGX Spark fabric MTU 9000 (netplan drop-in for the next reboot)" \
  "test_spark_os_update.sh|DGX Spark OS updates by tier (plan, guarded apply and reboot, verify, the sudoers rule)" \
  "test_spark_supply.sh|DGX Spark supply chain (install-native, root-setup debs and key)" \
  "test_spark_deepseek_pack.sh|DGX Spark DeepSeek pack swap (managed local.sh block, local revision)" \
  "test_spark_backup.sh|DGX Spark backup / restore / N-node provisioning (spark-backup.sh, spark-restore.sh)" \
  "test_spark_model_intake.sh|DGX Spark model intake preflight (offline verdicts for an EXL3 folder)" \
  "test_spark_beast.sh|DGX Spark shortcuts (beastup / beastdown / beastglm / beastds / beasthy4)" \
  "test_spark_hy4.sh|DGX Spark Hy4-flash NVFP4 on vLLM TP2 (staging, start/stop, memguard, unit)" \
  "test_opencode_sessions.sh|opencode session clearing" \
  "test_tier3_harness.sh|Tier-3 campaign harness (manifest, stop file, drift)" \
  "test_hydra_ready_parity.sh|beast-hydra readiness parity (hydra_core vs backend.sh)" \
  "test_hydra_sim.sh|beast-hydra simulated fleet + scripts/hydra.sh" \
  "test_hydra_instinct_wiring.sh|beast-hydra / beast-instinct stack wiring (conf, start, stop, healthcheck)" \
  "test_setup_client.sh|Client installer (scripts/setup-client.sh)" \
  "test_client_copy.sh|Client runs from its own copy (client_copy.sh, relocate, update)" \
  "test_publish_slot.sh|beast-slot :8444 mount (setup-tailscale.sh --publish-slot)" \
  "test_tailscale_raw_inference.sh|Raw :8443 target follows INFERENCE_URL (setup-tailscale.sh)" \
  "test_chat_unix_login.sh|beast-chat unix-socket login (CHAT_LOGIN_FROM, :8445 mount)" \
  "test_tailscale_hostname.sh|Tailnet machine name from TS_HOSTNAME (setup-tailscale.sh)" \
  "test_operator_scripts.sh|Operator scripts (2026-10-09 review fixes)" \
  "test_review1027_ci.sh|Review 2026-10-27 land-dependabot fixes (red checks, PRs with no relock)" \
  "test_review1027_install.sh|Review 2026-10-27 install fixes (fetch-weight, doctor zig/tailscale rows)" \
  "test_ark.sh|beast-ark (scripts/ark.sh, the drive's bare-box ./ark)" \
  "test_den_sh.sh|beast-den CLI (den.sh, den-exec)" \
  "test_den_conf.sh|beast-den conf keys (BEAST_DEN, DEN_*)" \
  "test_den_ops.sh|beast-den stack wiring (doctor, healthcheck, stop, start reserve)" \
  "test_den_herdr_sh.sh|beast-den optional herdr-core backend (herdr.sh, conf, den-exec)" \
  "test_den_m5.sh|beast-den M5/D7 conf keys (DEN_OPENCODE*, DEN_PUSH_*) and entry points" \
  "test_tailnet_policy.sh|tailnet policy checker and doctor rows"; do
  _file="${_suite%%|*}"; _label="${_suite#*|}"
  echo "--- $_label tests (tests/$_file) ---"
  echo ""
  set +e
  bash "$REPO_DIR/tests/$_file" | tee "$_suite_log"
  _rc=${PIPESTATUS[0]}
  set -e
  _skips="$(grep -cE '^ *SKIP:' "$_suite_log" || true)"
  _why="$(grep -E '^ *SKIP:' "$_suite_log" | head -1 | sed -E 's/^ *SKIP: *//' || true)"
  if [[ $_rc -eq 0 && $_skips -gt 0 ]] && ! grep -qE '(^|[^0-9])[1-9][0-9]* passed' "$_suite_log"; then
    echo ""
    echo "$_label tests: NOT RUN (skipped: $_why)"
    NOT_RUN+=("tests/$_file ($_why)")
    [[ $STRICT -eq 1 ]] && OVERALL=1
  elif [[ $_rc -eq 0 && $_skips -gt 0 ]]; then
    _more=""; [[ $_skips -gt 1 ]] && _more=" (+$((_skips - 1)) more SKIP lines)"
    echo ""
    echo "$_label tests: PASSED (partial: $_why$_more)"
    PARTIAL+=("tests/$_file ($_why$_more)")
  elif [[ $_rc -eq 0 ]]; then
    echo ""
    echo "$_label tests: ALL PASSED"
  else
    echo ""
    echo "$_label tests: SOME FAILED"
    OVERALL=1
  fi
  echo ""
  echo ""
done
rm -f "$_suite_log"

# --- Python suites ---------------------------------------------------------
# Network tests are opt-in (httpbin / example.com flakiness, offline Sparks);
# tests/conftest.py sets the same default for a bare `pytest tests/`.
export OPENBEAST_SKIP_NETWORK_TESTS="${OPENBEAST_SKIP_NETWORK_TESTS:-1}"
# The identity tool server appends to .run/tool-audit.jsonl by default. The
# pytest suites point it at their own tmp dirs, but a module imported with
# nothing overriding it once wrote fixture identities (alice, bob,
# '../../etc') into the REAL rig's audit trail. Aim it at a throwaway file for
# the whole run unless the caller chose one.
if [[ -z "${OPENBEAST_TOOL_AUDIT_PATH:-}" ]]; then
  _AUDIT_TMP="$(mktemp -d "${TMPDIR:-/tmp}/ob-tests-audit-XXXXXX")"
  trap 'rm -rf "$_AUDIT_TMP"' EXIT
  export OPENBEAST_TOOL_AUDIT_PATH="$_AUDIT_TMP/tool-audit.jsonl"
fi

# One named pytest block: "label" "pytest args...". Not part of the full run
# below (PYTEST_IGNORES leaves its files out), so it runs once, by name.
py_block() {
  local label="$1"; shift
  if [[ $HAVE_PYTEST -eq 0 ]]; then
    echo "$label tests: NOT RUN (pytest is not installed)"
    return 0
  fi
  if pyt "$@"; then
    echo ""
    echo "$label tests: ALL PASSED"
  else
    echo ""
    echo "$label tests: SOME FAILED"
    OVERALL=1
  fi
  echo ""
  echo ""
}

# beast-hydra / beast-instinct: fake engines, a stub scorer and
# uvicorn/TestClient on ephemeral loopback ports.
echo "--- beast-hydra / beast-instinct tests (tests/test_hydra_*.py, test_instinct_*.py, test_router_instinct.py) ---"
echo ""
py_block "beast-hydra / beast-instinct" "${PY_HYDRA[@]}" -q

# beast-docs (docs/BEAST_DOCS.md): a stub HTTP server on loopback serves
# synthetic DocC JSON, Android-shaped markdown and HTML.
echo "--- beast-docs tests (tests/test_beast_docs.py, test_platform_docs_tool.py) ---"
echo ""
py_block "beast-docs" "${PY_DOCS[@]}" -q

# Spark model onboarding: a stub Hugging Face Hub and stub OpenAI servers on
# ephemeral loopback ports.
echo "--- Model onboarding tests (tests/test_model_{profiles,inspect,fetch}.py, test_conformance.py, test_use_model.py) ---"
echo ""
py_block "Model onboarding" "${PY_ONBOARD[@]}" -q

echo "--- Python tool tests (tests/test_tools.py) ---"
echo ""
py_block "Tool" "${PY_TOOLS[@]}" -v --tb=short

# beast-apps (scripts/apps.sh, agents/apps/; docs/BEAST_APPS.md).
echo "--- beast-apps tests (stub toolchains, stub MCP server, local registry) ---"
echo ""
py_block "beast-apps" "${PY_APPS[@]}" -q

# Privacy (evals/privacy_scan.py): every tracked file against the documented
# placeholders, and this machine's ~/.config/openbeast/DEVICES.md values when
# it has one (read at run time, never printed).
echo "--- Privacy scan (tests/test_privacy_scan.py, test_scripts_privacy.py) ---"
echo ""
py_block "Privacy" "${PY_PRIVACY[@]}" -q

# --- Full Python suite -----------------------------------------------------
# Everything the named blocks above did not run. For a long time this script
# ran only test_tools.py while CI ran `pytest tests/`, so several hundred
# tests were green in CI and never executed here; then it ran all of tests/
# AND the named blocks, so ~700 tests ran twice. Now each file runs once.
#
# Tests that skip without a browser or node are listed under NOT RUN: with CI
# off, nothing else would say they have not run for months.
if [[ $HAVE_PYTEST -eq 1 ]]; then
  if ! python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); from _cdp_pipe import find_chrome; sys.exit(find_chrome() is None)' \
       "$REPO_DIR/tests" 2>/dev/null; then
    echo "NOTE: no Chrome/Chromium found (set CHROME_BIN): the browser suites will skip."
    NOT_RUN+=("browser suites: tests/test_*_browser.py, test_e2e_chat_artifact.py, test_chat_continue.py's console test (no Chrome/Chromium; set CHROME_BIN)")
    [[ $STRICT -eq 1 ]] && OVERALL=1
  fi
  if ! command -v node >/dev/null 2>&1; then
    echo "NOTE: node is not installed: the node-run tests will skip."
    NOT_RUN+=("node-run tests: tests/test_chat_console_static.py's console helpers, test_dashboard_v2.py, test_dashboard_v3.py, test_opencode_tps.py, test_video.py (node is not installed)")
    [[ $STRICT -eq 1 ]] && OVERALL=1
  fi
  echo "--- Full Python suite (every file the named blocks did not run) ---"
  echo ""
fi
py_block "Full Python suite" "$REPO_DIR/tests" -q "${PYTEST_IGNORES[@]}"

if [[ ${#PARTIAL[@]} -gt 0 ]]; then
  echo "PASSED (partial): some checks were skipped, the rest passed:"
  for _n in "${PARTIAL[@]}"; do echo "  $_n"; done
  echo ""
fi
if [[ ${#NOT_RUN[@]} -gt 0 ]]; then
  echo "NOT RUN (skipped without running a check)$( [[ $STRICT -eq 1 ]] && echo ', a failure under --strict'):"
  for _n in "${NOT_RUN[@]}"; do echo "  $_n"; done
  echo ""
fi
_notes=()
[[ ${#NOT_RUN[@]} -gt 0 ]] && _notes+=("${#NOT_RUN[@]} suites NOT RUN")
[[ ${#PARTIAL[@]} -gt 0 ]] && _notes+=("${#PARTIAL[@]} partial")
_note=""
if [[ ${#_notes[@]} -gt 0 ]]; then
  _note=" ($(IFS=,; echo "${_notes[*]}" | sed 's/,/, /g'))"
fi
echo "========================================"
if [[ $OVERALL -eq 0 ]]; then
  echo " ALL TESTS PASSED$_note"
elif [[ $HAVE_PYTEST -eq 0 ]]; then
  echo " SOME TESTS FAILED — the Python suites did NOT RUN (pytest is not installed)"
else
  echo " SOME TESTS FAILED"
fi
echo "========================================"

exit $OVERALL
