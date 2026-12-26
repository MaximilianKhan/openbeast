# shellcheck shell=bash
# The tailnet policy rows doctor.sh prints (docs/TAILNET_POLICY.md). Sourced,
# never executed. Report only: nothing here talks to Tailscale's control
# plane, changes a setting or writes a file.
#
#   ob_tailnet_policy_file            the policy file to check, or nothing:
#                                     env OPENBEAST_TAILNET_POLICY_FILE, then
#                                     TAILNET_POLICY_FILE in openbeast.conf
#                                     (a relative conf value is relative to
#                                     REPO_DIR, as WEIGHTS_DIR is; the env
#                                     override stays relative to the cwd)
#   ob_tailnet_policy_rows <file>     one pass/warn/fail row per checker
#                                     finding (scripts/tailnet/policy-check.py,
#                                     offline)
#   ob_tailnet_runssh_row             warn when THIS node runs Tailscale SSH
#                                     (`tailscale debug prefs`, read only)
#
# The caller defines pass / warn / fail / info (doctor.sh's). REPO_DIR must be
# set. Bash 3.2-compatible.

ob_tailnet_policy_file() {
  local f="${OPENBEAST_TAILNET_POLICY_FILE:-}" from_conf=0
  if [[ -z "$f" ]] && declare -F _ob_conf_value >/dev/null 2>&1; then
    f="$(_ob_conf_value TAILNET_POLICY_FILE 2>/dev/null || true)"
    from_conf=1
  fi
  f="${f%%[[:space:]]#*}"
  f="${f%"${f##*[![:space:]]}"}"   # rtrim
  # ~ is not expanded inside a conf value; do it here, once.
  # shellcheck disable=SC2088  # the pattern IS a literal tilde
  case "$f" in "~/"*) f="$HOME/${f#\~/}" ;; esac
  # A relative conf value means the checkout, not wherever doctor was run
  # from (lib/weights.sh does the same for WEIGHTS_DIR).
  if [[ $from_conf -eq 1 ]]; then
    case "$f" in ''|/*) ;; *) f="$REPO_DIR/$f" ;; esac
  fi
  printf '%s' "$f"
}

ob_tailnet_policy_rows() {
  local file="$1" out rc lvl rule msg rows=0
  local checker="$REPO_DIR/scripts/tailnet/policy-check.py"
  if [[ ! -f "$file" ]]; then
    warn "TAILNET_POLICY_FILE=$file does not exist" \
         "point it at your exported policy, or copy scripts/tailnet/policy.example.hujson (docs/TAILNET_POLICY.md)"
    return 0
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    warn "no python3: the tailnet policy check cannot run"
    return 0
  fi
  # The checker prints one row per line as `level<TAB>rule<TAB>message`.
  out="$(python3 -I "$checker" --tsv "$file" 2>&1)"; rc=$?
  if [[ $rc -eq 2 ]]; then
    fail "tailnet policy $file does not parse: $(printf '%s' "$out" | tail -n1 | cut -f3)" \
         "python3 scripts/tailnet/policy-check.py $file"
    return 0
  fi
  while IFS=$'\t' read -r lvl rule msg; do
    [[ -n "$lvl" ]] || continue
    case "$lvl" in
      pass) pass "tailnet policy $rule: $msg"; rows=$((rows + 1)) ;;
      warn) warn "tailnet policy $rule: $msg" "python3 scripts/tailnet/policy-check.py $file (docs/TAILNET_POLICY.md)"; rows=$((rows + 1)) ;;
      fail) fail "tailnet policy $rule: $msg" "python3 scripts/tailnet/policy-check.py $file (docs/TAILNET_POLICY.md)"; rows=$((rows + 1)) ;;
    esac
  done <<< "$out"
  # A crash (a traceback, rc 1 like "has failures") or no output at all gave
  # no row of the shape above: an empty section reads as fine. Say so.
  if [[ $rows -eq 0 ]]; then
    warn "tailnet policy check produced no result (rc=$rc): $(printf '%s' "$out" | tail -n1)" \
         "python3 scripts/tailnet/policy-check.py $file"
  fi
  return 0
}

ob_tailnet_runssh_row() {
  command -v tailscale >/dev/null 2>&1 || return 0
  local v
  v="$(tailscale debug prefs 2>/dev/null | python3 -c 'import json,sys
try: print("1" if json.load(sys.stdin).get("RunSSH") else "0")
except Exception: print("")' 2>/dev/null)"
  case "$v" in
    1) warn "Tailscale SSH is ON on this node: it takes over :22 and refuses every login the policy's ssh section does not allow" \
            "on a Spark run: sudo tailscale set --ssh=false (docs/TAILNET_POLICY.md)" ;;
    0) pass "Tailscale SSH is off on this node (plain sshd answers :22)" ;;
    *) ;;
  esac
  return 0
}
