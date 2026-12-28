#!/bin/bash
# beast-den's keys in openbeast.conf (scripts/lib/conf.sh, docs/BEAST_DEN.md).
#
# Usage: bash tests/test_den_conf.sh
#
# What is pinned:
#   - off by default, and OFF EXPORTS NOTHING: with BEAST_DEN unset the
#     environment of every process is what it was before the den existed;
#   - on, the plain names den.py reads (BEAST_DEN, DEN_WORK_ROOTS, ...) and
#     OPENBEAST_BEAST_DEN (what chat_server checks) are exported, and the
#     REAL agents/den.py and agents/den_api.py agree with them;
#   - DEN_NOTIFY_TOPIC (a credential, like CHAT_NOTIFY_URL) is never
#     exported; ob_exec_chat_server hands it to the chat server's process only;
#   - ob_conf_lint reports den values that cannot work.
#
# Runs the REAL conf.sh against a throwaway conf in a clean env (env -i): no
# stack, no real openbeast.conf.

set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "$REPO_DIR/tests/lib/skip.sh"   # ob_skip / ob_skip_env / ob_skip_suite (CI=true, --strict)

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
SKIP=0
# A failure under CI=true / --strict (tests/lib/skip.sh). "  SKIP:" is the
# line tests/run_tests.sh reads to report a partial run.
skip() { ob_skip "$1"; SKIP=$((SKIP + 1)); }

T="$(mktemp -d "${TMPDIR:-/tmp}/ob-den-conf-XXXXXX")"
trap 'rm -rf "$T"' EXIT

SB="$T/rig"
mkdir -p "$SB/scripts/lib" "$T/home/work"
install -m 644 "$REPO_DIR/scripts/lib/conf.sh" "$SB/scripts/lib/"
install -m 644 "$REPO_DIR/openbeast.conf.example" "$SB/"

# conf_eval <conf body> <env assignments…> -- <snippet>; stderr → $T/conf.err
conf_eval() {
  local body="$1"; shift
  local envs=()
  while [[ $# -gt 0 && "$1" != "--" ]]; do envs+=("$1"); shift; done
  shift
  # WEBUI_AUTH=true: conf.sh otherwise probes this host's real `tailscale serve`
  # and warns on a rig that publishes the WebUI on :443 (not hermetic).
  printf 'SEARXNG_SECRET=s\nWEBUI_AUTH=true\n%s\n' "$body" > "$SB/openbeast.conf"
  env -i HOME="$T/home" PATH="$PATH" REPO_DIR="$SB" ${envs[@]+"${envs[@]}"} \
    bash -c "source '$SB/scripts/lib/conf.sh'; $1" 2>"$T/conf.err"
}

SHOW='for v in BEAST_DEN OPENBEAST_BEAST_DEN DEN_WORK_ROOTS DEN_MAX_TERMINALS \
  DEN_MEM_MAX DEN_SPAWN_FLOOR_GIB DEN_HOST_ROLE DEN_NOTIFY_TOPIC OPENBEAST_DEN_NOTIFY_TOPIC; do
  if printenv "$v" >/dev/null; then printf "%s=%s\n" "$v" "$(printenv "$v")"; else printf "%s=ABSENT\n" "$v"; fi; done'

want_line() { # want_line <output> <NAME=value> <label>
  if grep -qxF "$2" <<< "$1"; then pass "$3"; else fail "$3 (want $2; got: $(tr '\n' ' ' <<< "$1"))"; fi
}

echo "=== beast-den conf keys (lib/conf.sh) ==="

# --- off ---------------------------------------------------------------------
OUT="$(conf_eval 'BEAST_CHAT=true' -- "$SHOW")"
if [[ "$(grep -vc '=ABSENT$' <<< "$OUT")" == "0" ]]; then
  pass "BEAST_DEN unset exports nothing den-related"
else
  fail "the den leaked into the environment while off: $(grep -v '=ABSENT$' <<< "$OUT" | tr '\n' ' ')"
fi
OUT="$(conf_eval $'BEAST_DEN=false\nDEN_WORK_ROOTS=/x\nDEN_MAX_TERMINALS=3\nDEN_NOTIFY_TOPIC=t1' -- "$SHOW")"
if [[ "$(grep -vc '=ABSENT$' <<< "$OUT")" == "0" ]]; then
  pass "BEAST_DEN=false with den keys set still exports nothing"
else
  fail "BEAST_DEN=false exported: $(grep -v '=ABSENT$' <<< "$OUT" | tr '\n' ' ')"
fi
OUT="$(conf_eval 'BEAST_DEN=true' OPENBEAST_BEAST_DEN=false -- "$SHOW")"
want_line "$OUT" "BEAST_DEN=ABSENT" "the env override OPENBEAST_BEAST_DEN=false beats the conf"

# --- on ----------------------------------------------------------------------
ON_BODY="BEAST_CHAT=true
BEAST_DEN=true   # live terminals
DEN_WORK_ROOTS=~/work:/srv/clones
DEN_MAX_TERMINALS=4
DEN_SPAWN_FLOOR_GIB=5.5
DEN_MEM_MAX=2
DEN_HOST_ROLE=rig
CHAT_NOTIFY_URL=http://127.0.0.1:3005/chat-topic
DEN_NOTIFY_TOPIC=den-topic-abc"
OUT="$(conf_eval "$ON_BODY" -- "$SHOW")"
for kv in BEAST_DEN=true OPENBEAST_BEAST_DEN=true "DEN_WORK_ROOTS=~/work:/srv/clones" \
          DEN_MAX_TERMINALS=4 DEN_SPAWN_FLOOR_GIB=5.5 DEN_MEM_MAX=2 DEN_HOST_ROLE=rig; do
  want_line "$OUT" "$kv" "BEAST_DEN=true exports $kv"
done
want_line "$OUT" "DEN_NOTIFY_TOPIC=ABSENT" "the den notify topic is NOT exported"
want_line "$OUT" "OPENBEAST_DEN_NOTIFY_TOPIC=ABSENT" "nor under its OPENBEAST_ name"
if [[ ! -s "$T/conf.err" ]]; then
  pass "a clean den conf produces no warnings"
else
  fail "warnings from a clean den conf: $(cat "$T/conf.err")"
fi
OUT="$(conf_eval "$ON_BODY" OPENBEAST_DEN_MAX_TERMINALS=6 -- "$SHOW")"
want_line "$OUT" DEN_MAX_TERMINALS=6 "OPENBEAST_DEN_MAX_TERMINALS overrides the conf"

# ob_exec_chat_server: the topic reaches the chat server's process, alone.
cat > "$T/fake_chat.py" <<'PY'
import os
print("TOPIC=" + os.environ.get("OPENBEAST_DEN_NOTIFY_TOPIC", "ABSENT"))
print("URL=" + os.environ.get("OPENBEAST_CHAT_NOTIFY_URL", "ABSENT"))
PY
OUT="$(conf_eval "$ON_BODY" -- "ob_exec_chat_server '$T/fake_chat.py'")"
want_line "$OUT" "TOPIC=den-topic-abc" "ob_exec_chat_server hands the topic to the chat server"
want_line "$OUT" "URL=http://127.0.0.1:3005/chat-topic" "...beside the chat notify URL, as before"
OUT="$(conf_eval "$ON_BODY" OPENBEAST_DEN_NOTIFY_TOPIC=env-topic -- \
        "printenv OPENBEAST_DEN_NOTIFY_TOPIC || echo GONE; ob_exec_chat_server '$T/fake_chat.py'")"
want_line "$OUT" "GONE" "an env-supplied topic is removed from the shell's environment"
want_line "$OUT" "TOPIC=env-topic" "...and still reaches the chat server"
OUT="$(conf_eval "${ON_BODY/BEAST_DEN=true   # live terminals/BEAST_DEN=false}" -- \
        "ob_exec_chat_server '$T/fake_chat.py'")"
want_line "$OUT" "TOPIC=ABSENT" "den off: the chat server gets no den topic"

# The readers agree: agents/den.py and agents/den_api.py, fed the exports.
# fastapi lives in the test venv on a dev box; the system python3 may lack it.
PY="python3"
[[ -x "$HOME/.cache/openbeast-testvenv/bin/python" ]] && PY="$HOME/.cache/openbeast-testvenv/bin/python"
READ="$PY"' -c "
import sys; sys.path.insert(0, \"'"$REPO_DIR"'/agents\")
import den
print(\"roots=\" + \":\".join(den.work_roots()))
print(\"max=%d\" % den._int_conf(\"DEN_MAX_TERMINALS\", 8, 1, 64))
print(\"enabled=%s\" % den.enabled())
try:
    import den_api
    print(\"api=%s\" % den_api.enabled())
    print(\"floor=%s\" % den_api.spawn_floor_gib())
except ImportError:
    print(\"api=skip\"); print(\"floor=skip\")
"'
OUT="$(conf_eval "$ON_BODY" OPENBEAST_CONF="$T/absent.conf" -- "$READ")"
REAL_WORK="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$T/home/work")"
REAL_SRV="$(python3 -c 'import os; print(os.path.realpath("/srv/clones"))')"
want_line "$OUT" "roots=$REAL_WORK:$REAL_SRV" "den.work_roots() reads the exported DEN_WORK_ROOTS (~ expanded)"
want_line "$OUT" "max=4" "den.py reads DEN_MAX_TERMINALS"
want_line "$OUT" "enabled=True" "den.enabled() agrees BEAST_DEN is on"
if grep -qxF "api=skip" <<< "$OUT"; then
  skip "den_api check (fastapi not importable by this python3)"
else
  want_line "$OUT" "api=True" "den_api.enabled() agrees BEAST_DEN is on"
  want_line "$OUT" "floor=5.5" "den_api reads DEN_SPAWN_FLOOR_GIB"
fi

# --- lint --------------------------------------------------------------------
lint_has() { # lint_has <conf body> <regex> <label>
  conf_eval "$1" -- ':' >/dev/null
  if grep -qE "$2" "$T/conf.err"; then pass "$3"; else fail "$3 (stderr: $(cat "$T/conf.err"))"; fi
}
lint_has $'BEAST_CHAT=true\nDEN_MAX_TERMINALS=0' "DEN_MAX_TERMINALS='0' is not a whole number from 1 to 64" \
  "lint: DEN_MAX_TERMINALS=0"
lint_has $'BEAST_CHAT=true\nDEN_MAX_TERMINALS=many' "DEN_MAX_TERMINALS='many'" "lint: DEN_MAX_TERMINALS=many"
lint_has $'BEAST_CHAT=true\nDEN_SPAWN_FLOOR_GIB=2.5' "DEN_SPAWN_FLOOR_GIB='2.5' is at or below memguard" \
  "lint: a spawn floor at memguard's floor"
lint_has $'BEAST_CHAT=true\nDEN_SPAWN_FLOOR_GIB=3.0' "DEN_SPAWN_FLOOR_GIB='3.0' is below 4.5" \
  "lint: a spawn floor inside the shedder's stop and kill zone"
lint_has $'BEAST_CHAT=true\nDEN_SPAWN_FLOOR_GIB=4GiB' "DEN_SPAWN_FLOOR_GIB='4GiB' is not a number" \
  "lint: a spawn floor with units"
lint_has $'BEAST_CHAT=true\nDEN_MEM_MAX=0' "DEN_MEM_MAX='0' is not a positive number" "lint: DEN_MEM_MAX=0"
lint_has $'BEAST_CHAT=true\nCHAT_NOTIFY_URL=http://x/y\nDEN_NOTIFY_TOPIC=has/slash' \
  "DEN_NOTIFY_TOPIC='has/slash' is not an ntfy topic" "lint: a bad topic name"
lint_has $'BEAST_CHAT=true\nDEN_NOTIFY_TOPIC=lonely' "DEN_NOTIFY_TOPIC is set but CHAT_NOTIFY_URL is not" \
  "lint: a den topic without a chat notify server"
lint_has $'BEAST_CHAT=true\nDEN_WORK_ROOTS=relative/dir' "DEN_WORK_ROOTS entry 'relative/dir' is not an absolute path" \
  "lint: a relative work root"
lint_has "$(printf 'BEAST_CHAT=true\nDEN_WORK_ROOTS=%s' "$SB/sub")" "is the live checkout \\(or inside it\\)" \
  "lint: a work root inside the live checkout"
lint_has $'BEAST_DEN=true' "BEAST_DEN=true but BEAST_CHAT is not" "lint: the den without beast-chat"
# beast-den M4 and D9 keys
lint_has $'BEAST_CHAT=true\nDEN_DRAIN=some' "DEN_DRAIN='some' is not all, agents or off" "lint: DEN_DRAIN=some"
lint_has $'BEAST_CHAT=true\nDEN_MAX_AGENT_TERMINALS=-1' "DEN_MAX_AGENT_TERMINALS='-1' is not a whole number" \
  "lint: DEN_MAX_AGENT_TERMINALS=-1"
lint_has $'BEAST_CHAT=true\nDEN_BOOT_GRACE_S=5m' "DEN_BOOT_GRACE_S='5m' is not a whole number" "lint: DEN_BOOT_GRACE_S=5m"
lint_has $'BEAST_CHAT=true\nDEN_CONTINUE_TARGET=spark' "DEN_CONTINUE_TARGET='spark' is not host or gate" \
  "lint: DEN_CONTINUE_TARGET=spark"
lint_has $'BEAST_CHAT=true\nDEN_CONTINUE_TARGET=gate' "DEN_CONTINUE_TARGET=gate needs DEN_CONTINUE_GATE_URL" \
  "lint: the gate target without a URL"
lint_has $'BEAST_CHAT=true\nDEN_SHDE=true' "unknown key 'DEN_SHDE' — did you mean DEN_SHED" \
  "lint: a misspelt M4 key gets a did-you-mean"
lint_has $'BEAST_CHAT=true\nDEN_MAX_TERMINAL=4' "unknown key 'DEN_MAX_TERMINAL' — did you mean DEN_MAX_TERMINALS" \
  "lint: a misspelt den key gets a did-you-mean"
lint_has $'BEAST_CHAT=true\nDEN_MODE=Q' "DEN_MODE='Q' is not O or S" "lint: a bad DEN_MODE"
lint_has "$(printf 'BEAST_CHAT=true\nDEN_MODE=S\nDEN_S_PREFIX=%s' "$T/no-install")" \
  "DEN_MODE=S but the isolated install is missing" "lint: mode S without its install"
lint_has $'BEAST_CHAT=true\nDEN_MODE=S\nDEN_BACKEND=herdr' "DEN_MODE=S with DEN_BACKEND=herdr" \
  "lint: mode S with the herdr backend"
conf_eval $'BEAST_CHAT=true\nDEN_WORK_ROOTS=/srv/a:~/b\nDEN_SPAWN_FLOOR_GIB=4.5\nDEN_MEM_MAX=0.5\nDEN_HOST_ROLE=spark-2\nDEN_SPARK=true\nDEN_SHED=true\nDEN_SCOPES=true\nDEN_SERVER_UNIT=true\nDEN_BOOT_GATE=true\nDEN_BOOT_GRACE_S=300\nDEN_BOOT_READY_URL=http://127.0.0.1:9/api/slot\nDEN_DRAIN=all\nDEN_MAX_AGENT_TERMINALS=1\nDEN_CONTINUE_TARGET=gate\nDEN_CONTINUE_GATE_URL=https://spark-1.tailnet.example:8443/v1\nDEN_CONTINUE_GATE_KEY_FILE=~/k\nDEN_CONTINUE_MODEL=m\nDEN_CONTINUE_PROFILE=deepseek-best\nDEN_MODE=O' -- ':' >/dev/null
if [[ ! -s "$T/conf.err" ]]; then
  pass "valid den keys with the den off produce no warnings"
else
  fail "valid den keys warned: $(cat "$T/conf.err")"
fi

echo ""
echo "Results: $PASS passed, $FAIL failed, $SKIP skipped"
[[ $FAIL -eq 0 ]]
