#!/usr/bin/env bash
# OpenBeast: see and change the reply and reasoning limits of this rig, live.
#
#   scripts/limits.sh                         every limit in effect, and where each comes from
#   scripts/limits.sh reply 32k               the reply cap for a request that names none
#   scripts/limits.sh reply off               the gate adds no cap (the engine's own default applies)
#   scripts/limits.sh reply default           back to what openbeast.conf / the profile says
#   scripts/limits.sh thinking on|off|none    the gate's thinking default (none = adds nothing)
#   scripts/limits.sh thinking default        back to INFERENCE_THINKING
#   scripts/limits.sh device <id> 16k|0|default   one device's own cap (0 = never add one)
#   scripts/limits.sh reset                   drop every live override
#   scripts/limits.sh schema [on|off|clear]   the serve's declaration for the gate's tool-schema pass
#   scripts/limits.sh --json                  the same facts as `show`, for a program
#
# `schema` writes .run/gate-serve.json, the SERVE's declaration (whether its
# engine needs beast-gate's tool-schema pass: inline $refs, drop unanchored
# patterns, required first; off when nothing declares it). It is live too, but
# the next model switch (beast-spark) or start.sh with an engine it launches
# writes it again: for a lasting choice set GATE_SCHEMA_INLINE=on|off in
# openbeast.conf (explicit, wins over the declaration; restart the gate).
#
# `reply` and `thinking` take effect on the NEXT request, with no restart: they
# write .run/gate-limits.json, which beast-gate re-reads when it changes
# (agents/gate_limits.py). They survive a restart. openbeast.conf is not
# touched. `device` is `clients.sh max-tokens`, also hot.
#
# What a "reply cap" is: max_tokens for ONE model call. The model's reasoning
# counts against it. It is not a budget for a conversation or for an agent's
# whole task: each call gets it again. A request that sends its own cap
# (opencode always does) is never changed by any of this; that side is
#   openbeast-client output-limit <tokens|16k|default> [rig]      (on the client)
#
# From another machine:  ssh spark-1 '~/openbeast/scripts/limits.sh reply 32k'
# (keep the quotes: an unquoted ~ expands on the machine you type on).
# The guide: docs/LIMITS.md
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="${REPO_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"
RUN_DIR="$REPO_DIR/.run"
FILE="$RUN_DIR/gate-limits.json"
GL="$REPO_DIR/agents/gate_limits.py"
PY="${PY:-python3}"

_die() { echo "limits.sh: $*" >&2; exit 2; }
_usage() { sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; }

# What the gate starts with: env > openbeast.conf > AGENT_PROFILE, resolved by
# lib/conf.sh in read-only mode (it writes nothing, generates no secret).
_conf() {
  OB_CONF_READONLY=1 bash -c '
    REPO_DIR="$1"; source "$REPO_DIR/scripts/lib/conf.sh" >/dev/null 2>&1 || true
    printf "EDGE_GATE=%s\nEDGE_PORT=%s\nSTART_CAP=%s\nSTART_THINK=%s\nRUNNER_CAP=%s\nPROFILE=%s\n" \
      "${EDGE_GATE:-false}" "${EDGE_PORT:-8090}" \
      "${OPENBEAST_GATE_DEFAULT_MAX_TOKENS:-}" "${OPENBEAST_INFERENCE_THINKING:-}" \
      "${OPENBEAST_AGENT_MAX_TOKENS:-}" "${AGENT_PROFILE:-${OPENBEAST_AGENT_PROFILE:-}}"' _ "$REPO_DIR"
}

_show() {
  local json="$1" conf
  conf="$(_conf)"
  OB_CONF="$conf" OB_FILE="$FILE" OB_RUN="$RUN_DIR" OB_GL="$GL" OB_JSON="$json" \
  OB_HOST="${HEALTH_HOST:-127.0.0.1}" "$PY" - <<'PY'
import importlib.util, json, os, socket, urllib.request

spec = importlib.util.spec_from_file_location("gate_limits", os.environ["OB_GL"])
gl = importlib.util.module_from_spec(spec); spec.loader.exec_module(gl)
conf = dict(l.split("=", 1) for l in os.environ["OB_CONF"].splitlines() if "=" in l)
run = os.environ["OB_RUN"]
over = gl.read(os.environ["OB_FILE"])

def num(s):
    s = (s or "").split("#", 1)[0].strip()
    return int(s) if s.isdigit() else 0

start_cap = num(conf.get("START_CAP"))
st = (conf.get("START_THINK") or "").split("#", 1)[0].strip().lower()
start_think = st if st in ("on", "off") else None
cap = over.get("max_tokens_default", start_cap)
think = over.get("thinking_default", start_think or "none")
think = None if think == "none" else think
gate_on = (conf.get("EDGE_GATE") or "").strip().lower() in ("true", "yes", "1", "on")

# The running gate's own answer (loopback + the local token; never printed).
live, live_err = None, None
if gate_on:
    try:
        tok = open(os.path.join(run, "edge-local.token")).read().strip()
        req = urllib.request.Request(
            "http://%s:%s/gate/health" % (os.environ["OB_HOST"], conf.get("EDGE_PORT") or "8090"),
            headers={"X-OpenBeast-Local": tok})
        with urllib.request.urlopen(req, timeout=4) as r:
            live = json.loads(r.read().decode())
    except Exception as e:                      # down, restarting, no token yet
        live_err = type(e).__name__

devices = []
try:
    for d in json.load(open(os.path.join(run, "clients.json"))).get("devices", []):
        v = d.get("max_tokens_default")
        if isinstance(v, int) and not isinstance(v, bool) and not d.get("revoked_at"):
            devices.append({"id": d.get("id"), "max_tokens_default": v})
except (OSError, ValueError):
    pass

hot = bool(live) and "live_override" in live
doc = {
    "host": socket.gethostname(), "gate": gate_on,
    "reply_cap": cap, "reply_cap_source": "live override" if "max_tokens_default" in over else "openbeast.conf / profile",
    "thinking": think, "thinking_source": "live override" if "thinking_default" in over else "openbeast.conf",
    "started_with": {"reply_cap": start_cap, "thinking": start_think},
    "override": over, "devices": devices,
    "runner_max_tokens": num(conf.get("RUNNER_CAP")) or None,
    "profile": (conf.get("PROFILE") or "").split("#", 1)[0].strip() or None,
    "running_gate": ({"reply_cap": live.get("max_tokens_default"), "thinking": live.get("thinking_default"),
                      "hot_reload": hot} if live else None),
    "running_gate_error": live_err,
}
if os.environ["OB_JSON"] == "1":
    print(json.dumps(doc, indent=2)); raise SystemExit(0)

n = lambda v: "{:,}".format(v)
print("Reply and reasoning limits on %s" % doc["host"])
if not gate_on:
    print("  beast-gate is off (EDGE_GATE): nothing here adds a cap or a thinking default.")
    print("  Each client's own request decides; the engine's default applies to the rest.")
print("  %-28s %s   (%s)" % ("reply cap, none sent",
      "%s tokens per model call" % n(cap) if cap else "none added: the engine's own default", doc["reply_cap_source"]))
print("  %-28s %s   (%s)" % ("thinking default", think or "none added", doc["thinking_source"]))
if over:
    print("  %-28s reply cap %s, thinking %s" % ("without the override",
          n(start_cap) if start_cap else "none", start_think or "none"))
for d in devices:
    v = d["max_tokens_default"]
    print("  %-28s %s" % ("device %s" % d["id"], "%s tokens (its own cap)" % n(v) if v else "never capped by the gate"))
if doc["runner_max_tokens"]:
    print("  %-28s %s tokens per turn (AGENT_MAX_TOKENS%s)" % ("this host's own agents", n(doc["runner_max_tokens"]),
          ", profile %s" % doc["profile"] if doc["profile"] else ""))
if gate_on:
    if live is None:
        print("  ! the gate did not answer on loopback (%s): the lines above are what it will apply" % live_err)
    elif not hot:
        print("  ! the running gate predates live limits: it still applies reply cap %s, thinking %s."
              % (live.get("max_tokens_default"), live.get("thinking_default")))
        print("    Restart the command center once (systemctl --user restart openbeast, or ./stop.sh && ./start.sh -d).")
    elif (live.get("max_tokens_default") or 0) != cap or live.get("thinking_default") != think:
        print("  ! the running gate reports reply cap %s, thinking %s: not what the files say"
              % (live.get("max_tokens_default"), live.get("thinking_default")))
    else:
        print("  ok the running gate confirms both")
print("")
print("  A reply cap is per model call (reasoning included), not per conversation.")
print("  A request that sends its own cap is never changed; opencode always sends one:")
print("    openbeast-client output-limit <tokens|16k|default> [rig]     on the client")
print("  Change these:  scripts/limits.sh reply 32k | reply off | reply default")
print("                 scripts/limits.sh thinking on|off|none|default")
print("                 scripts/limits.sh device <id> 16k|0|default      (docs/LIMITS.md)")
PY
}

_set() {  # KEY VALUE
  mkdir -p "$RUN_DIR"
  if [[ "$2" == default ]]; then
    "$PY" "$GL" unset "$FILE" "$1" >/dev/null
  else
    "$PY" "$GL" set "$FILE" "$1" "$2" >/dev/null || exit 2
  fi
}

CMD="${1:-show}"; [[ $# -gt 0 ]] && shift
case "$CMD" in
  show)      [[ $# -eq 0 ]] || _die "show takes no argument"; _show 0 ;;
  --json)    _show 1 ;;
  reply)
    [[ $# -eq 1 ]] || _die "usage: limits.sh reply <tokens|16k|off|default>"
    _set max_tokens_default "$1"; _show 0 ;;
  thinking)
    [[ $# -eq 1 ]] || _die "usage: limits.sh thinking <on|off|none|default>"
    _set thinking_default "$1"; _show 0 ;;
  device)
    [[ $# -eq 2 ]] || _die "usage: limits.sh device <id> <tokens|16k|0|default>"
    v="$2"
    if [[ "$v" != default ]]; then
      v="$("$PY" -c 'import importlib.util,sys
s=importlib.util.spec_from_file_location("g",sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
n=m.parse_tokens(sys.argv[2]); print("" if n is None else n)' "$GL" "$2")"
      [[ -n "$v" ]] || _die "'$2' is not a token count (a whole number, 16k, 0 or default)"
    fi
    "$SCRIPT_DIR/clients.sh" max-tokens "$1" "$v"; _show 0 ;;
  reset)
    [[ $# -eq 0 ]] || _die "reset takes no argument"
    rm -f "$FILE"; _show 0 ;;
  schema)
    SFILE="$RUN_DIR/gate-serve.json"
    if [[ $# -eq 1 ]]; then
      case "$1" in on|off|clear) "$PY" "$GL" serve-set "$SFILE" "$1" "by hand" "scripts/limits.sh schema $1" >/dev/null || exit 2 ;;
        *) _die "usage: limits.sh schema [on|off|clear]" ;; esac
    elif [[ $# -gt 1 ]]; then _die "usage: limits.sh schema [on|off|clear]"; fi
    forced="$(OB_CONF_READONLY=1 bash -c 'REPO_DIR="$1"; source "$REPO_DIR/scripts/lib/conf.sh" >/dev/null 2>&1 || true
      printf %s "${OPENBEAST_GATE_SCHEMA_INLINE:-}"' _ "$REPO_DIR")"
    echo "serve declaration ($SFILE): $("$PY" "$GL" serve-get "$SFILE")"
    if [[ -n "$forced" ]]; then echo "GATE_SCHEMA_INLINE=$forced (openbeast.conf / env) forces the pass $forced over the declaration"
    else echo "GATE_SCHEMA_INLINE unset: the declaration decides (no schema_compat = off); live, no restart"; fi ;;
  -h|--help|help) _usage ;;
  *) _die "unknown command '$CMD' (show | reply | thinking | device | reset | schema | --json | --help)" ;;
esac
