#!/bin/bash
# End-to-end smoke test for the full stack.
#
# Prerequisites: ./start.sh must be running (llama.cpp + MCPO + Open WebUI + SearXNG)
#
# Tests:
#   1. Inference server health (llama.cpp, Basalt, vLLM or TensorFold)
#   2. Parallel slots active (llama.cpp only: the other engines have no /slots)
#   3. Identity tool server serving OpenAPI docs
#   4. Open WebUI responding
#   5. SearXNG responding
#   6. Chat completion (model generates a response)
#   7. Tool use via chat API (model calls a tool)
#   8. MCP tool invocation via MCPO (direct tool call)
#
# Usage: ./tests/test_smoke.sh
#
# The stack's settings come from openbeast.conf through scripts/lib/conf.sh,
# read-only (OB_CONF_READONLY=1: this script writes nothing): the inference
# engine and its URL (INFERENCE_BACKEND / INFERENCE_URL), the served model id
# (INFERENCE_MODEL, else the first id /v1/models lists), the inference key
# (LLAMA_API_KEY) and the tool server's admin key (MCPO_ADMIN_KEY). Env wins
# over the conf as everywhere else. Both keys are sent through
# scripts/lib/curl_auth.sh, so they never appear on a process's argv. A
# keyed tool server with no admin key known here counts step 8 as skipped.
# LLAMA_URL / MCPO_URL / WEBUI_URL / SEARXNG_URL still override each probe.
#
# Every probe tolerates a server that is down: a refused connection is a
# FAIL line and the summary still prints (set -e must never end the run).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
export OB_CONF_READONLY=1
source "$REPO_DIR/scripts/lib/conf.sh"
source "$REPO_DIR/scripts/lib/backend.sh"   # ob_backend_ready, ob_backend_models
# An adapter-only engine (Basalt) names itself and answers readiness through
# its adapter once lib/engine.sh is loaded.
[[ -f "$REPO_DIR/scripts/lib/engine.sh" ]] && source "$REPO_DIR/scripts/lib/engine.sh"
source "$REPO_DIR/scripts/lib/curl_auth.sh" # ob_curl_bearer: keys never on argv

PROBE_HOST="${OPENBEAST_PROBE_HOST:-127.0.0.1}"
LLAMA_URL="${LLAMA_URL:-$INFERENCE_URL}"
LLAMA_URL="${LLAMA_URL%/}"
MCPO_URL="${MCPO_URL:-http://$PROBE_HOST:3001}"
WEBUI_URL="${WEBUI_URL:-http://$PROBE_HOST:3000}"
SEARXNG_URL="${SEARXNG_URL:-http://$PROBE_HOST:8888}"
LLAMA_KEY="${LLAMA_API_KEY:-}"
MCPO_KEY="${OPENBEAST_MCPO_ADMIN_KEY:-${MCPO_ADMIN_KEY:-}}"
BACKEND="${INFERENCE_BACKEND:-llama}"
# vLLM and TensorFold reject an unknown model id; llama.cpp ignores it.
SMOKE_MODEL="${INFERENCE_MODEL:-}"
if [[ -z "$SMOKE_MODEL" ]]; then
  SMOKE_MODEL="$(ob_backend_models "$LLAMA_URL" 2>/dev/null | head -1 || true)"
fi
SMOKE_MODEL="${SMOKE_MODEL:-local-model}"

PASS=0
FAIL=0
SKIP=0

pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
skip() { echo "  SKIP: $1"; SKIP=$((SKIP + 1)); }

echo "========================================"
echo " Smoke Test — Full Stack"
echo "========================================"
echo ""

# --- 1. Inference server health ---
# ob_backend_ready knows each engine's answer (llama.cpp {"status":"ok"},
# vLLM an empty 200, TensorFold {"ok": true}); /health needs no key on any.
BACKEND_LABEL="$(ob_backend_label "$BACKEND")"
echo "1. Inference server ($BACKEND_LABEL, $BACKEND)"
if ob_backend_ready "$LLAMA_URL" "$BACKEND"; then
  pass "$BACKEND_LABEL health check"
else
  fail "$BACKEND_LABEL not ready at $LLAMA_URL/health"
fi

# --- 2. Parallel slots ---
echo ""
echo "2. Parallel slots"
# llama-server's /slots only (key-protected when LLAMA_API_KEY is set);
# Basalt, vLLM and TensorFold have none, so the step is skipped there, as
# scripts/healthcheck.sh does.
if [[ "$BACKEND" != "llama" ]]; then
  skip "$(ob_backend_na "slots check")"
else
SLOTS_JSON=$(ob_curl_bearer "$LLAMA_KEY" -s --max-time 5 "$LLAMA_URL/slots" 2>/dev/null || echo "[]")
SLOT_COUNT=$(echo "$SLOTS_JSON" | python3 -c "import sys,json; data=json.load(sys.stdin); print(len(data) if isinstance(data,list) else 0)" 2>/dev/null || echo "0")
# A single slot is CORRECT for MTP models — llama.cpp pins -np 1 for
# speculative decoding, and every shipped MTP serve script sets it. Asserting
# >1 here failed on the default config, which teaches people to ignore smoke
# output. Assert the endpoint answers with a sane slot count instead.
if [[ "$SLOT_COUNT" -ge 1 ]]; then
  if [[ "$SLOT_COUNT" -eq 1 ]]; then
    pass "slots endpoint healthy (1 slot — expected for an MTP model)"
  else
    pass "parallel slots active ($SLOT_COUNT slots)"
  fi
else
  fail "slots endpoint returned no slots (is --slots disabled?)"
fi
fi

# --- 3. Identity tool server (:3001; the mcpo proxy it replaced is gone) ---
echo ""
echo "3. Identity tool server"
if curl -s --max-time 5 "$MCPO_URL/openapi.json" | grep -q "openapi"; then
  pass "tool server serving OpenAPI docs"
  # Check that new tools are registered
  MCPO_TOOLS=$(curl -s --max-time 5 "$MCPO_URL/openapi.json" 2>/dev/null) || true
  for tool in edit_file fetch web_search start_agent check_agent tail_agent; do
    if echo "$MCPO_TOOLS" | grep -q "$tool"; then
      pass "MCPO exposes $tool"
    else
      fail "MCPO missing tool: $tool"
    fi
  done
else
  fail "MCPO not responding at $MCPO_URL"
  for tool in edit_file fetch web_search start_agent check_agent tail_agent; do
    skip "MCPO tool check: $tool (MCPO down)"
  done
fi

# --- 4. Open WebUI ---
echo ""
echo "4. Open WebUI"
if curl -s --max-time 5 "$WEBUI_URL/api/version" | grep -q "version"; then
  pass "Open WebUI responding"
else
  fail "Open WebUI not responding at $WEBUI_URL"
fi

# --- 5. SearXNG ---
echo ""
echo "5. SearXNG"
if curl -s --max-time 5 "$SEARXNG_URL" | grep -qi "searx"; then
  pass "SearXNG responding"
else
  fail "SearXNG not responding at $SEARXNG_URL (run: docker compose up -d searxng)"
fi

# --- 6. Chat completion ---
# enable_thinking:false is load-bearing. The shipped defaults are REASONING
# models with thinking ON, so a 50-token budget is consumed entirely by
# <think> and the reply comes back with content="" and finish_reason="length"
# — a false failure against a perfectly healthy stack. Automated checks that
# want a short deterministic answer should opt out of thinking, exactly as
# the agent router does for its classifier.
echo ""
echo "6. Chat completion"
CHAT_RESPONSE=$(ob_curl_bearer "$LLAMA_KEY" -s --max-time 60 "$LLAMA_URL/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "'"$SMOKE_MODEL"'",
    "messages": [{"role": "user", "content": "Reply with exactly: SMOKE_TEST_OK"}],
    "max_tokens": 50,
    "temperature": 0,
    "chat_template_kwargs": {"enable_thinking": false}
  }' 2>/dev/null) || CHAT_RESPONSE=""

if echo "$CHAT_RESPONSE" | python3 -c "
import sys, json
data = json.load(sys.stdin)
content = data['choices'][0]['message']['content']
print(content[:100])
sys.exit(0 if content.strip() else 1)
" 2>/dev/null; then
  pass "model generates a response"
else
  fail "chat completion failed or returned empty"
fi

# --- 7. Tool use via chat API ---
echo ""
echo "7. Tool use (function calling)"
# enable_thinking:false for the same reason as step 6: a reasoning default
# can spend all 200 tokens inside <think> before it emits the call. No
# tool_choice: the step proves the model picks the tool by itself.
TOOL_RESPONSE=$(ob_curl_bearer "$LLAMA_KEY" -s --max-time 120 "$LLAMA_URL/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "'"$SMOKE_MODEL"'",
    "messages": [{"role": "user", "content": "What files are in the current directory? Use the list_files tool to check."}],
    "tools": [{
      "type": "function",
      "function": {
        "name": "list_files",
        "description": "List files in a directory",
        "parameters": {
          "type": "object",
          "properties": {
            "directory": {"type": "string", "default": "."}
          }
        }
      }
    }],
    "max_tokens": 200,
    "temperature": 0,
    "chat_template_kwargs": {"enable_thinking": false}
  }' 2>/dev/null) || TOOL_RESPONSE=""

if echo "$TOOL_RESPONSE" | python3 -c "
import sys, json
data = json.load(sys.stdin)
msg = data['choices'][0]['message']
has_tool_calls = 'tool_calls' in msg and len(msg['tool_calls']) > 0
print('tool_calls' if has_tool_calls else 'no_tool_calls')
sys.exit(0 if has_tool_calls else 1)
" 2>/dev/null; then
  pass "model produces tool_calls (native function calling works)"
else
  fail "model did not produce tool_calls — check function calling mode"
fi

# --- 8. Direct MCPO tool call ---
echo ""
echo "8. MCPO direct tool invocation"
# The call lists a directory made here with one known file, and passes only
# on HTTP 200 with that file name in the body: a refusal (401/403 on a keyed
# server) is not a working tool call, and another file's name cannot decide.
SMOKE_DIR="$(mktemp -d /tmp/openbeast-smoke.XXXXXX)"
: > "$SMOKE_DIR/smoke-marker.txt"
MCPO_CODE=$(ob_curl_bearer "$MCPO_KEY" -s --max-time 10 -o "$SMOKE_DIR/.response" -w '%{http_code}' "$MCPO_URL/list_files" \
  -H "Content-Type: application/json" \
  -d "{\"directory\": \"$SMOKE_DIR\", \"pattern\": \"*.txt\"}" 2>/dev/null) || MCPO_CODE=000
MCPO_RESULT="$(cat "$SMOKE_DIR/.response" 2>/dev/null || true)"
rm -rf "$SMOKE_DIR"
if [[ "$MCPO_CODE" == "200" ]] && echo "$MCPO_RESULT" | grep -q "smoke-marker.txt"; then
  pass "MCPO tool invocation works (list_files)"
elif [[ "$MCPO_CODE" == "401" || "$MCPO_CODE" == "403" ]]; then
  skip "tool server is keyed (HTTP $MCPO_CODE): set MCPO_ADMIN_KEY in openbeast.conf or OPENBEAST_MCPO_ADMIN_KEY"
else
  fail "MCPO tool invocation failed (HTTP $MCPO_CODE: ${MCPO_RESULT:0:200})"
fi

# --- Summary ---
echo ""
echo "========================================"
TOTAL=$((PASS + FAIL + SKIP))
echo " Results: $PASS passed, $FAIL failed, $SKIP skipped (of $TOTAL)"
if [[ $FAIL -eq 0 ]]; then
  echo " STACK IS HEALTHY"
else
  echo " ISSUES DETECTED — review failures above"
fi
echo "========================================"

[[ $FAIL -eq 0 ]]
