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
  echo "       Install it:  python3 -m pip install pytest   (CI: .github/ci-requirements.txt)"
  echo "       The shell suites run below; this run will end in SOME TESTS FAILED."
  echo ""
fi

# --- Script structure tests ---
echo "--- Script structure tests ---"
echo ""
if bash "$REPO_DIR/tests/test_scripts.sh"; then
  echo ""
  echo "Script tests: ALL PASSED"
else
  echo ""
  echo "Script tests: SOME FAILED"
  OVERALL=1
fi

echo ""
echo ""

# --- Per-device enrollment CLI tests ---
echo "--- Client enrollment tests (scripts/clients.sh) ---"
echo ""
if bash "$REPO_DIR/tests/test_clients.sh"; then
  echo ""
  echo "Client enrollment tests: ALL PASSED"
else
  echo ""
  echo "Client enrollment tests: SOME FAILED"
  OVERALL=1
fi

if bash "$REPO_DIR/tests/test_job_sh.sh"; then
  echo ""
  echo "Job session tests: ALL PASSED"
else
  echo ""
  echo "Job session tests: SOME FAILED"
  OVERALL=1
fi

echo ""
echo ""

# --- beast-artifact CLI tests ---
echo "--- Artifact CLI tests (scripts/artifact.sh) ---"
echo ""
if bash "$REPO_DIR/tests/test_artifact_cli.sh"; then
  echo ""
  echo "Artifact CLI tests: ALL PASSED"
else
  echo ""
  echo "Artifact CLI tests: SOME FAILED"
  OVERALL=1
fi

echo ""
echo ""

# --- Offline / bundle / fetch-weight fixes (2026-09-17 review) ---
echo "--- Offline + bundle + fetch-weight tests (stubbed hf/pip/docker/git) ---"
echo ""
if bash "$REPO_DIR/tests/test_offline_fixes.sh"; then
  echo ""
  echo "Offline fixes tests: ALL PASSED"
else
  echo ""
  echo "Offline fixes tests: SOME FAILED"
  OVERALL=1
fi

echo ""
echo ""

# --- Remote-skill import gate (docs/EXTERNAL_SKILLS_PLAN.md) ---
echo "--- Skill import gate tests (scripts/skill-import.sh; stub scanner + stub git) ---"
echo ""
if bash "$REPO_DIR/tests/test_skill_import.sh"; then
  echo ""
  echo "Skill import tests: ALL PASSED"
else
  echo ""
  echo "Skill import tests: SOME FAILED"
  OVERALL=1
fi

echo ""
echo ""

# --- BEAST_ESCALATE conf forwarding (review open-prs-5) ---
echo "--- BEAST_ESCALATE conf forwarding (scripts/lib/conf.sh) ---"
echo ""
if bash "$REPO_DIR/tests/test_escalate_conf.sh"; then
  echo ""
  echo "Escalate conf tests: ALL PASSED"
else
  echo ""
  echo "Escalate conf tests: SOME FAILED"
  OVERALL=1
fi

echo ""
echo ""

# --- AGENT_PROFILE + daily-agent switches (v5 T2 as the DeepSeek default) ---
echo "--- AGENT_PROFILE / daily-agent switch forwarding (scripts/lib/conf.sh) ---"
echo ""
if bash "$REPO_DIR/tests/test_agent_profile_conf.sh"; then
  echo ""
  echo "Agent profile conf tests: ALL PASSED"
else
  echo ""
  echo "Agent profile conf tests: SOME FAILED"
  OVERALL=1
fi

echo ""
echo ""

# --- Drive wear tracking tests ---
echo "--- SSD/NVMe wear tests (scripts/ssd-wear.sh) ---"
echo ""
if bash "$REPO_DIR/tests/test_ssd_wear.sh"; then
  echo ""
  echo "SSD wear tests: ALL PASSED"
else
  echo ""
  echo "SSD wear tests: SOME FAILED"
  OVERALL=1
fi

echo ""
echo ""

# --- The 2026-09-29 review's hermetic shell suites ---
# Each builds its own throwaway rig with stub binaries (no GPU, docker,
# network or stack). test_lifecycle.sh and test_uninstall.sh are not listed:
# test_scripts.sh above already runs both. CI runs these same files.
#
# A suite that exits 0 after printing "SKIP:" and no "N passed" summary line
# ran no checks (a missing dependency). It is reported as NOT RUN, never as
# ALL PASSED, and named again before the final banner.
NOT_RUN=()
_suite_log="$(mktemp "${TMPDIR:-/tmp}/openbeast-run-tests.XXXXXX")"
for _suite in \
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
  if [[ $_rc -eq 0 ]] && grep -qE '^ *SKIP:' "$_suite_log" && ! grep -qE '[0-9]+ passed' "$_suite_log"; then
    _why="$(grep -E '^ *SKIP:' "$_suite_log" | head -1 | sed -E 's/^ *SKIP: *//')"
    echo ""
    echo "$_label tests: NOT RUN (skipped: $_why)"
    NOT_RUN+=("tests/$_file ($_why)")
    [[ $STRICT -eq 1 ]] && OVERALL=1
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

# --- beast-hydra / beast-instinct Python suites ---
# Hermetic: fake engines, a stub scorer and uvicorn/TestClient on ephemeral
# loopback ports. Also part of the full pytest run below; listed on its own
# so a failure here is named, as in CI.
if [[ $HAVE_PYTEST -eq 1 ]]; then
  echo "--- beast-hydra / beast-instinct tests (tests/test_hydra_*.py, test_instinct_*.py, test_router_instinct.py) ---"
  echo ""
  if python3 -m pytest "$REPO_DIR"/tests/test_hydra_*.py "$REPO_DIR"/tests/test_instinct_*.py \
       "$REPO_DIR/tests/test_router_instinct.py" -q; then
    echo ""
    echo "beast-hydra / beast-instinct tests: ALL PASSED"
  else
    echo ""
    echo "beast-hydra / beast-instinct tests: SOME FAILED"
    OVERALL=1
  fi
  echo ""
  echo ""
fi

# --- beast-docs (docs/BEAST_DOCS.md) ---
# Hermetic: a stub HTTP server on loopback serves synthetic DocC JSON,
# Android-shaped markdown and HTML. Also part of the full pytest run below;
# listed on its own so a failure here is named, as in CI.
if [[ $HAVE_PYTEST -eq 1 ]]; then
  echo "--- beast-docs tests (tests/test_beast_docs.py, test_platform_docs_tool.py) ---"
  echo ""
  if python3 -m pytest "$REPO_DIR/tests/test_beast_docs.py" "$REPO_DIR/tests/test_platform_docs_tool.py" -q; then
    echo ""
    echo "beast-docs tests: ALL PASSED"
  else
    echo ""
    echo "beast-docs tests: SOME FAILED"
    OVERALL=1
  fi
  echo ""
  echo ""
fi

# --- Spark model onboarding (profiles, inspect, fetch, conformance) ---
# Hermetic: a stub Hugging Face Hub and stub OpenAI servers on ephemeral
# loopback ports. Also part of the full pytest run below; listed on its own
# so a failure here is named, as in CI.
if [[ $HAVE_PYTEST -eq 1 ]]; then
  echo "--- Model onboarding tests (tests/test_model_{profiles,inspect,fetch}.py, test_conformance.py, test_use_model.py) ---"
  echo ""
  if python3 -m pytest "$REPO_DIR/tests/test_model_profiles.py" "$REPO_DIR/tests/test_model_inspect.py" \
       "$REPO_DIR/tests/test_model_fetch.py" "$REPO_DIR/tests/test_conformance.py" \
       "$REPO_DIR/tests/test_use_model.py" -q; then
    echo ""
    echo "Model onboarding tests: ALL PASSED"
  else
    echo ""
    echo "Model onboarding tests: SOME FAILED"
    OVERALL=1
  fi
  echo ""
  echo ""
fi

# --- Python tool tests ---
echo "--- Python tool tests ---"
echo ""
export OPENBEAST_SKIP_NETWORK_TESTS="${OPENBEAST_SKIP_NETWORK_TESTS:-1}"  # network tests opt-in (httpbin flakiness)
# The identity tool server appends to .run/tool-audit.jsonl by default. The
# pytest suites point it at their own tmp dirs, but the unittest fallback
# below imports the same modules with nothing overriding it — and fixture
# identities (alice, bob, '../../etc') landed in the REAL rig's audit trail.
# Aim it at a throwaway file for the whole run unless the caller chose one.
if [[ -z "${OPENBEAST_TOOL_AUDIT_PATH:-}" ]]; then
  _AUDIT_TMP="$(mktemp -d "${TMPDIR:-/tmp}/ob-tests-audit-XXXXXX")"
  trap 'rm -rf "$_AUDIT_TMP"' EXIT
  export OPENBEAST_TOOL_AUDIT_PATH="$_AUDIT_TMP/tool-audit.jsonl"
fi
if [[ $HAVE_PYTEST -eq 1 ]]; then
  if python3 -m pytest "$REPO_DIR/tests/test_tools.py" -v --tb=short; then
    echo ""
    echo "Tool tests: ALL PASSED"
  else
    echo ""
    echo "Tool tests: SOME FAILED"
    OVERALL=1
  fi
else
  echo "Tool tests: NOT RUN (pytest is not installed)"
fi

# --- beast-apps (scripts/apps.sh, agents/apps/; docs/BEAST_APPS.md) ---------
# Named so a failure here reads as "beast-apps", not as one line in the full
# run below (which skips it, as CI does: it has its own CI step).
if [[ $HAVE_PYTEST -eq 1 ]]; then
  echo ""
  echo "--- beast-apps tests (stub toolchains, stub MCP server, local registry) ---"
  echo ""
  if python3 -m pytest "$REPO_DIR/tests/test_apps.py" -q; then
    echo ""
    echo "beast-apps tests: ALL PASSED"
  else
    echo ""
    echo "beast-apps tests: SOME FAILED"
    OVERALL=1
  fi
else
  echo "beast-apps tests: NOT RUN (pytest is not installed)"
fi

# --- Full Python suite -----------------------------------------------------
# The block above runs ONE file. CI runs `pytest tests/ -q` as a separate step,
# so for a long time every suite outside test_tools.py (the artifact, chat,
# session, steering and identity suites — several hundred tests) was green in
# CI and never executed by this script. A local runner that reports "ALL TESTS
# PASSED" while skipping most of the tests is worse than having no runner, so
# it now runs what CI runs.
if [[ $HAVE_PYTEST -eq 1 ]]; then
  echo ""
  echo "--- Full Python suite (everything CI runs) ---"
  echo ""
  if python3 -m pytest "$REPO_DIR/tests" -q --ignore="$REPO_DIR/tests/test_apps.py"; then
    echo ""
    echo "Full Python suite: ALL PASSED"
  else
    echo ""
    echo "Full Python suite: SOME FAILED"
    OVERALL=1
  fi
else
  echo ""
  echo "Full Python suite: NOT RUN (pytest is not installed)"
fi

echo ""
if [[ ${#NOT_RUN[@]} -gt 0 ]]; then
  echo "NOT RUN (skipped without running a check)$( [[ $STRICT -eq 1 ]] && echo ', a failure under --strict'):"
  for _n in "${NOT_RUN[@]}"; do echo "  $_n"; done
  echo ""
fi
echo "========================================"
if [[ $OVERALL -eq 0 && ${#NOT_RUN[@]} -gt 0 ]]; then
  echo " ALL TESTS PASSED (${#NOT_RUN[@]} suites NOT RUN)"
elif [[ $OVERALL -eq 0 ]]; then
  echo " ALL TESTS PASSED"
elif [[ $HAVE_PYTEST -eq 0 ]]; then
  echo " SOME TESTS FAILED — the Python suites did NOT RUN (pytest is not installed)"
else
  echo " SOME TESTS FAILED"
fi
echo "========================================"

exit $OVERALL
