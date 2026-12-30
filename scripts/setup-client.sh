#!/usr/bin/env bash
# OpenBeast client mode — full local tool stack, the rig does the thinking.
# (docs/BEAST_SLOT.md; macOS + Linux. Windows/WSL2 untested.)
#
#   ./scripts/setup-client.sh [--host <rig-fqdn>] [--api-key <key>] [--name <rig>]
#                             [--no-search | --local-search] [--in-place]
#                             [--uninstall]
#
# What you get: OpenCode on THIS machine with the full OpenBeast tool
# arsenal running LOCALLY (bash/edit_file act on this machine's files, via a
# stdio MCP subprocess that dies with OpenCode — no tool daemon, no open
# port; the one background job is the 30 s autosync timer, OPENBEAST_AUTOSYNC=0
# skips it),
# while INFERENCE comes from your rig's beast-slot over the tailnet:
#
#   client: opencode + mcp_server.py ── HTTPS :8443 ─▶ rig llama-server
#   client: web_search ────────────── HTTPS :8889 ─▶ rig SearXNG (default)
#                              or ── 127.0.0.1:8888 ─▶ local SearXNG (--local-search)
#   client: client.sh status ──────── HTTPS :8444 ─▶ rig beast-slot API
#            (rig side: ./scripts/setup-tailscale.sh --publish-searxng --publish-slot)
#
# Every opencode session also loads the system prompt Open WebUI uses on the
# rigs (system-prompt.md + system-prompt-tools.md, copied to
# ~/.openbeast-client/prompts/ and listed in opencode.json `instructions`).
#
# Data flow, stated plainly: file contents the agent READS on this machine
# are sent to the rig as model context — the model must see data to reason
# about it. Both machines are on your tailnet, so the promise is "nothing
# leaves your tailnet", not "nothing leaves this machine".
#
# Flags:
#   --host <fqdn>    rig's tailnet FQDN (default: auto-detect a peer named 'beast')
#   --api-key <key>  the rig's LLAMA_API_KEY (also read from $OPENBEAST_API_KEY);
#                    wired into the env file + opencode.json (chmod 600)
#   --api-key-stdin  same, but read from stdin (prompted, hidden) — keeps the
#                    key out of `ps`; preferred on a shared machine
#   --name <rig>     the name this rig gets in the client's rig registry
#                    (default: the key file's name minus -gate, or the host's
#                    first label). Several rigs: run this once, then add more
#                    with `openbeast-client rig add` and switch with
#                    `openbeast-client use <rig>` (docs/SPARK_HYDRA.md § F2)
#   --no-search      skip search wiring (web_search disabled on the client)
#   --local-search   run SearXNG locally via Docker (bridge network — works on
#                    Docker Desktop) instead of using the rig's :8889
#   --in-place       run the client straight from THIS checkout instead of
#                    from its own copy (below). For developing OpenBeast
#                    itself: opencode then runs your working tree, uncommitted
#                    edits included. On macOS a checkout under ~/Documents,
#                    ~/Desktop, ~/Downloads, iCloud Drive or an external volume
#                    cannot be used this way: background processes are denied
#                    those folders, and the tool server is started by one
#   --uninstall      remove ~/.openbeast-client, the env file, the local
#                    SearXNG container, and our opencode.json entries
#   --purge-logs     with --uninstall: ALSO delete agent transcripts from an
#                    in-place checkout (they hold prompts + file contents)
#   --wheelhouse <dir>  install the pinned python deps from a wheelhouse made
#                    by `scripts/pydeps.sh wheelhouse <dir>` on a connected box
#                    (also $OPENBEAST_WHEELHOUSE): no package index is
#                    contacted. With a checkout copied over (run this script
#                    from inside it, no clone), that is the OFFLINE install;
#                    docs/BEAST_APPS.md § Offline client.
#
# WHERE THE CLIENT RUNS FROM: always its own copy, ~/.openbeast-client/repo
# (a sparse git checkout: agents/ skills/ scripts/ searxng/). Run from inside
# a clone, this script seeds that copy from the clone's checked-out commit,
# with no network; run on its own, it clones the copy from GitHub. Either way
# the checkout you ran it from is never what opencode executes, so it can
# live anywhere (see scripts/lib/client_copy.sh for why that matters on
# macOS), be moved, or be deleted. `openbeast-client update` updates the copy.
#
# After install, the client CLI lives at scripts/client.sh in that copy and
# is symlinked to ~/.local/bin/openbeast-client (created if needed). If that
# dir is not on your PATH — the macOS default — the installer prints the exact
# line to add, and the full path always works:
#   openbeast-client status|rigs|use|rig|agent|search|update|uninstall
#   ~/.openbeast-client/repo/scripts/client.sh status
#
# Bash 3.2-compatible on purpose (stock macOS ships it): avoids all
# bash-4-only builtins; tests/test_scripts.sh §13 enforces this.
set -euo pipefail

CLIENT_DIR="$HOME/.openbeast-client"
ENV_FILE="$HOME/.openbeast-client.env"
OC_CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
OC_CONFIG="$OC_CONFIG_DIR/opencode.json"
REPO_URL="https://github.com/MaximilianKhan/openbeast"

HOST_FQDN=""; RIG_NAME=""; NO_SEARCH=0; LOCAL_SEARCH=0; UNINSTALL=0; PURGE_LOGS=0
IN_PLACE=0
WHEELHOUSE="${OPENBEAST_WHEELHOUSE:-}"
API_KEY="${OPENBEAST_API_KEY:-}"
# Re-running without --api-key must not silently de-key a keyed install:
# fall back to the key already stored by a previous run (same treatment the
# client SearXNG secret gets below). Pass --api-key "" to deliberately clear.
# A stored key is a credential FOR ONE RIG: remember which host it was written
# next to, so a re-run against a DIFFERENT rig never presents it there
# (_forget_foreign_stored_key, once the target host is known).
KEY_FROM_STORE=0; STORED_HOST=""
if [ -z "$API_KEY" ] && [ -f "$HOME/.openbeast-client.env" ]; then
  API_KEY="$(sed -n "s/^OPENBEAST_API_KEY='\{0,1\}\([^']*\)'\{0,1\}$/\1/p" \
    "$HOME/.openbeast-client.env" 2>/dev/null | tail -1)"
  [ -n "$API_KEY" ] && KEY_FROM_STORE=1
  STORED_HOST="$(sed -n "s|^OPENBEAST_AGENT_INFERENCE_URL='\{0,1\}https\{0,1\}://\([^:/']*\).*|\1|p" \
    "$HOME/.openbeast-client.env" 2>/dev/null | tail -1)"
fi
_lc_host() { printf '%s' "$1" | tr 'A-Z' 'a-z' | sed 's/\.$//'; }
# The stored key goes only to the host it was stored for. Anything else — a
# different --host, a different auto-detected peer, an env file with no URL —
# gets no key unless one is passed again explicitly.
_forget_foreign_stored_key() {
  [ "$KEY_FROM_STORE" = "1" ] && [ -n "$API_KEY" ] || return 0
  if [ -n "$STORED_HOST" ] && [ "$(_lc_host "$STORED_HOST")" = "$(_lc_host "$HOST_FQDN")" ]; then
    return 0
  fi
  echo "  ! the stored device key belongs to ${STORED_HOST:-an unrecorded rig}, not $HOST_FQDN —"
  echo "    NOT sending it there. If $HOST_FQDN needs a key: --api-key-stdin"
  API_KEY=""; KEY_FROM_STORE=0
}
while [ $# -gt 0 ]; do
  case "$1" in
    --host)         HOST_FQDN="${2:?--host needs a value}"; shift ;;
    --api-key)      # arity check, NOT ${2:?...} — the header documents
                    # `--api-key ""` as the way to CLEAR a stored key, and a
                    # null-check would reject exactly that.
                    [ $# -ge 2 ] || { echo "--api-key needs a value (use \"\" to clear)" >&2; exit 2; }
                    API_KEY="$2"; KEY_FROM_STORE=0; shift ;;
    --api-key-stdin)
                    # The key as an ARGUMENT is readable by every local uid
                    # (ps) for the whole install — pip included. Read one
                    # line from stdin instead: prompted (silent) on a tty,
                    # piped otherwise. An empty line clears, like --api-key "".
                    if [ -t 0 ]; then
                      printf 'Rig API key (input hidden): ' >&2
                      IFS= read -rs API_KEY || API_KEY=""
                      echo >&2
                    else
                      IFS= read -r API_KEY || true
                    fi
                    API_KEY="$(printf '%s' "$API_KEY" | tr -d '\r')"; KEY_FROM_STORE=0 ;;
    --name)         RIG_NAME="${2:?--name needs a value}"; shift ;;
    --no-search)    NO_SEARCH=1 ;;
    --local-search) LOCAL_SEARCH=1 ;;
    --in-place)     IN_PLACE=1 ;;
    --uninstall)    UNINSTALL=1 ;;
    --purge-logs)   PURGE_LOGS=1 ;;
    --wheelhouse)   [ $# -ge 2 ] && [ -n "$2" ] || { echo "--wheelhouse needs a directory" >&2; exit 2; }
                    WHEELHOUSE="$2"; shift ;;
    -h|--help)      sed -n '2,74p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    status|agent|search|update|rigs|use|rig)
      # Two scripts, confusingly similar names: setup-client.sh INSTALLS
      # (flags), client.sh OPERATES (subcommands). Sending someone who typed
      # a subcommand here away with "unknown option" is a dead end — point
      # them at the right script instead.
      _here="$(cd "$(dirname "$0")" && pwd)"
      echo "'$1' is a command for the client CLI, not the installer." >&2
      echo "  Run:  $_here/client.sh $*" >&2
      if [ -x "$HOME/.local/bin/openbeast-client" ]; then
        echo "  or:   openbeast-client $*" >&2
      fi
      exit 2 ;;
    *) echo "Unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
  shift
done
if [ $NO_SEARCH -eq 1 ] && [ $LOCAL_SEARCH -eq 1 ]; then
  echo "--no-search and --local-search are mutually exclusive" >&2; exit 2
fi


# --- interpreter + tailscale resolution (macOS-safe) -------------------------
# Resolved ONCE, before anything uses them — the uninstall path shells out to
# python too, so this cannot live inside preflight.
_find_py() {
  for _c in "${OPENBEAST_PYTHON:-}" python3.14 python3.13 python3.12 python3.11 python3 python; do
    [ -n "$_c" ] || continue
    command -v "$_c" >/dev/null 2>&1 || continue
    if "$_c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' 2>/dev/null; then
      command -v "$_c"; return 0
    fi
  done
  return 1
}
_find_ts() {
  for _t in tailscale /Applications/Tailscale.app/Contents/MacOS/Tailscale \
            /opt/homebrew/bin/tailscale /usr/local/bin/tailscale; do
    if command -v "$_t" >/dev/null 2>&1; then command -v "$_t"; return 0; fi
    [ -x "$_t" ] && { printf '%s\n' "$_t"; return 0; }
  done
  return 1
}
PY_BIN="$(_find_py || true)"
TS_BIN="$(_find_ts || true)"

# ---- uninstall --------------------------------------------------------------
if [ $UNINSTALL -eq 1 ]; then
  echo "=== OpenBeast client uninstall ==="
  _left_behind=""
  "$(cd "$(dirname "$0")" && pwd)/client.sh" autosync uninstall >/dev/null 2>&1 || true
  # Local SearXNG container (best-effort — only if docker + compose file exist).
  if command -v docker >/dev/null 2>&1; then
    for _repo in "$CLIENT_DIR/repo" "$(cd "$(dirname "$0")/.." 2>/dev/null && pwd)"; do
      if [ -n "$_repo" ] && [ -f "$_repo/scripts/client-searxng.compose.yml" ]; then
        OPENBEAST_SEARXNG_SECRET="${OPENBEAST_SEARXNG_SECRET:-x}" \
          docker compose -p openbeast-client -f "$_repo/scripts/client-searxng.compose.yml" \
          down >/dev/null 2>&1 && echo "  ✓ stopped local SearXNG (project openbeast-client)" || true
        break
      fi
    done
  fi
  if [ -f "$OC_CONFIG" ]; then
    "${PY_BIN:-python3}" - "$OC_CONFIG" "$CLIENT_DIR" <<'PYEOF'
import json, os, sys
path, client_dir = sys.argv[1:3]
try:
    cfg = json.load(open(path))
except Exception as e:
    print("  ! could not parse %s (%s) — left untouched" % (path, e)); raise SystemExit
removed = []
mcp = cfg.get("mcp", {})
if "openbeast-tools" in mcp:
    del mcp["openbeast-tools"]; removed.append("mcp.openbeast-tools")
if isinstance(mcp.get("servers"), dict) and "openbeast-tools" in mcp["servers"]:
    del mcp["servers"]["openbeast-tools"]; removed.append("mcp.servers.openbeast-tools")
# Sweep the legacy "local-tools" key older installers wrote — but ONLY when its
# command points into our venv (~/.openbeast-client, true for both install
# shapes), so we never touch the checkout's own bare-python3 "local-tools".
lt = mcp.get("local-tools", {})
if ".openbeast-client" in " ".join(lt.get("command", [])):
    del mcp["local-tools"]; removed.append("mcp.local-tools (legacy)")
prov = cfg.get("provider", {})
# Remove our provider by its distinct id. Also sweep the legacy "llama-cpp"
# entry that older installers wrote (id-collision bug) — but ONLY when its
# baseURL is the rig's :8443/v1, so we never touch the checkout's local-dev
# "llama-cpp" pointed at localhost:8080.
if "openbeast-rig" in prov:
    del prov["openbeast-rig"]; removed.append("provider.openbeast-rig")
# The per-rig providers `openbeast-client` writes (openbeast-<rig>), named
# "OpenBeast <rig> (...)" — only those, never a user's own openbeast-* entry.
for pid in [p for p in prov if p.startswith("openbeast-")
            and str((prov[p] or {}).get("name", "")).startswith("OpenBeast ")]:
    del prov[pid]; removed.append("provider." + pid)
if prov.get("llama-cpp", {}).get("options", {}).get("baseURL", "").endswith(":8443/v1"):
    del prov["llama-cpp"]; removed.append("provider.llama-cpp (legacy)")
# Clear a default model we set — but only if it still points at our provider, so
# a user who repointed it keeps their choice and we leave no dangling default.
for key in ("model", "small_model"):
    if str(cfg.get(key, "")).startswith("openbeast-"):
        del cfg[key]; removed.append(key)
# The soul's `instructions` entries: ours are exactly the ones under
# $CLIENT_DIR/prompts/ (removed below with $CLIENT_DIR); the user's stay.
ins = cfg.get("instructions")
if isinstance(ins, list):
    soul = os.path.realpath(os.path.join(client_dir, "prompts")) + os.sep
    keep = [e for e in ins if not (isinstance(e, str) and
            os.path.realpath(os.path.expanduser(e)).startswith(soul))]
    if len(keep) != len(ins):
        removed.append("instructions (%d soul file%s)" % (len(ins) - len(keep), "" if len(ins) - len(keep) == 1 else "s"))
        if keep:
            cfg["instructions"] = keep
        else:
            del cfg["instructions"]
# Drop containers we emptied, so an uninstall does not leave "mcp": {} behind.
for k in ("mcp", "provider"):
    if k in cfg and not cfg[k]:
        del cfg[k]
# Atomic, keeping the file's mode (and a symlinked config stays a symlink):
# a crash mid-write must not leave the user's opencode.json truncated.
import tempfile
real = os.path.realpath(path)
fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(real) + ".", dir=os.path.dirname(real))
try:
    os.fchmod(fd, os.stat(real).st_mode & 0o777)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(cfg, indent=2) + "\n")
    os.replace(tmp, real)
except BaseException:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
print("  ✓ opencode.json: removed " + (", ".join(removed) or "nothing (no entries of ours)"))
# client_rigs.py keeps one rolling backup beside the config on every sync;
# it holds the device key(s) and our providers, so it goes with the rest.
try:
    os.unlink(real + ".openbeast-prev")
    print("  ✓ removed %s.openbeast-prev (held the device key)" % os.path.basename(real))
except FileNotFoundError:
    pass
# Timestamped backups OUR tools made beside the config (beast-apps before
# every write, client-e2e before step d) hold the device key(s) too: they go.
# Any other opencode.json.bak* is not ours to delete: listed.
import glob
ours, others = set(), set()
for d in sorted({os.path.dirname(path) or ".", os.path.dirname(real)}):
    for b in glob.glob(os.path.join(d, "opencode.json.bak*")):
        n = os.path.basename(b)
        (ours if n.startswith(("opencode.json.bak-beast-apps-", "opencode.json.bak-e2e-")) else others).add(b)
for b in sorted(ours):
    try:
        os.unlink(b)
    except OSError:
        others.add(b)
if ours - others:
    print("  ✓ removed %d opencode.json backup(s) made by beast-apps / client-e2e (they held the device key)"
          % len(ours - others))
for b in sorted(others):
    print("  - kept %s (not made by us; it may hold a key — delete it yourself if done)" % b)
PYEOF
  fi
  if [ -L "$HOME/.local/bin/openbeast-client" ]; then
    rm -f "$HOME/.local/bin/openbeast-client"
    echo "  ✓ removed ~/.local/bin/openbeast-client"
  fi

  # Agent transcripts are the one artifact worth naming explicitly: they hold
  # full prompts AND the contents of every file an agent read on this machine.
  # For a slim install they sit under $CLIENT_DIR and vanish below. For an
  # IN-PLACE clone install they live in the user's own git checkout, where we
  # must not delete without being asked — but must not silently leave either.
  _checkout="$(cd "$(dirname "$0")/.." 2>/dev/null && pwd)"
  _logdir="$_checkout/agents/logs"
  case "$_checkout" in
    "$CLIENT_DIR"*) : ;;   # slim install: removed with $CLIENT_DIR
    *)
      if [ -d "$_logdir" ]; then
        _n=$(find "$_logdir" -name 'agent-*.jsonl' 2>/dev/null | wc -l | tr -d ' ')
        if [ "${_n:-0}" -gt 0 ]; then
          if [ "${PURGE_LOGS:-0}" = "1" ]; then
            # REFUSE to purge a RIG checkout. A client uninstall must never
            # destroy a server's own agent history: the two share a repo
            # layout, so --purge-logs pointed at a rig would delete months of
            # transcripts that have nothing to do with any client. Learned the
            # hard way — this exact mistake cost 6035 files during testing.
            if [ -f "$_checkout/openbeast.conf" ] || [ -d "$_checkout/weights" ] \
               || [ -e "$_checkout/.run/supervisor.pid" ]; then
              echo "  ! REFUSING to purge $_logdir"
              echo "    This checkout looks like a RIG install (openbeast.conf /"
              echo "    weights/ / a running supervisor). Those transcripts are the"
              echo "    server's, not a client's. Delete them yourself if you mean to."
              _left_behind="$_logdir"
            else
              rm -f "$_logdir"/agent-*.jsonl
              echo "  ✓ purged $_n agent transcript(s) from $_logdir"
            fi
          else
            _left_behind="$_logdir"
          fi
        fi
      fi ;;
  esac

  rm -rf "$CLIENT_DIR"
  rm -f "$ENV_FILE"
  echo "  ✓ removed $CLIENT_DIR and $ENV_FILE"
  # The rig registry goes; the device KEYS stay: each was printed once on its
  # rig, and re-enrolling is the only way back. Say where they are.
  _obcfg="${XDG_CONFIG_HOME:-$HOME/.config}/openbeast"
  if [ -f "$_obcfg/rigs.json" ]; then
    rm -f "$_obcfg/rigs.json"
    echo "  ✓ removed the rig registry ($_obcfg/rigs.json)"
  fi
  if ls "$_obcfg"/*.key >/dev/null 2>&1 || ls "$_obcfg"/rigs/*.key >/dev/null 2>&1; then
    echo "  - device key files kept in $_obcfg (delete them yourself if you are done with them)"
  fi
  if [ -n "$_left_behind" ]; then
    echo ""
    echo "  ! LEFT IN PLACE: $_left_behind"
    echo "    Agent transcripts contain full prompts and the contents of files"
    echo "    the agent read on this machine. They are inside your own git"
    echo "    checkout, so uninstall does not delete them by default."
    echo "    Remove them with:  $0 --uninstall --purge-logs"
  fi
  echo ""
  echo "Client mode uninstalled."
  echo "  Your checkout at $_checkout was NOT removed (it is yours — 'rm -rf' it if you want)."
  exit 0
fi

echo "=== OpenBeast client mode setup ==="

# ---- 1. preflight (read-only) ----------------------------------------------
fail=0
OS="$(uname -s)"
case "$OS" in
  Darwin) echo "  ✓ macOS" ;;
  Linux)
    if grep -qi microsoft /proc/version 2>/dev/null; then
      echo "  ! WSL detected — untested territory, proceeding at your own risk"
    else
      echo "  ✓ Linux"
    fi ;;
  *) echo "  ! $OS — untested territory, proceeding at your own risk" ;;
esac
# python3 on macOS is a minefield: /usr/bin/python3 from the Xcode Command
# Line Tools is frequently 3.9.6, which is BELOW our floor, while a perfectly
# good 3.11/3.12/3.13 sits alongside it under a versioned name. Hard-coding
# "python3" reported "not installed" on a Mac that had three usable
# interpreters. Search, and say what we found.
PY="$PY_BIN"
if [ -n "$PY" ]; then
  echo "  ✓ python $("$PY" -c 'import sys;print(".".join(map(str,sys.version_info[:3])))') ($PY)"
else
  echo "  ✗ no python ≥3.11 found (checked python3.14/3.13/3.12/3.11/python3/python)"
  _seen="$(python3 -c 'import sys;print(".".join(map(str,sys.version_info[:3])))' 2>/dev/null || true)"
  [ -n "$_seen" ] && echo "    python3 on PATH is $_seen — too old (macOS Xcode CLT ships 3.9)"
  echo "    macOS:  brew install python@3.12"
  echo "    or set OPENBEAST_PYTHON=/path/to/python3 and re-run"
  fail=1
fi

# The macOS Tailscale app does NOT put its CLI on PATH — the binary lives
# inside the app bundle. `command -v tailscale` therefore fails on a Mac that
# is connected and working perfectly. Look where it actually is.
TS="$TS_BIN"
if [ -n "$TS" ] && "$TS" status >/dev/null 2>&1; then
  echo "  ✓ tailscale up ($TS)"
elif [ -n "$TS" ]; then
  echo "  ✗ tailscale CLI found ($TS) but 'status' failed — is it signed in?"
  echo "    a full-tunnel VPN (NordVPN etc.) can also sever the tailnet"
  fail=1
else
  echo "  ✗ tailscale not found — install + sign in first (tailscale.com/download)"
  echo "    macOS: the App Store build hides the CLI in the app bundle;"
  echo "    this script checks there automatically, so a miss means it isn't installed"
  fail=1
fi
command -v opencode >/dev/null 2>&1 && echo "  ✓ opencode" \
  || echo "  ! opencode not found — config will be written; install it from opencode.ai"
if [ $LOCAL_SEARCH -eq 1 ]; then
  if docker compose version >/dev/null 2>&1; then
    echo "  ✓ docker compose (for --local-search)"
  else
    echo "  ✗ --local-search needs Docker (Desktop on macOS) with the compose plugin"; fail=1
  fi
fi

if [ -z "$HOST_FQDN" ] && [ $fail -eq 0 ]; then
  # Only a peer under OUR OWN MagicDNS suffix can be the rig. A node named
  # `beast` that someone shared in from another tailnet has a different
  # suffix; picking it by first label alone would send it the key (the
  # health probe below presents the bearer) and then every prompt.
  # The suffix alone is not enough either: on a multi-user tailnet any member
  # can name a device `beast`, and the rig receives every prompt and every
  # file the agent reads, and its completions drive THIS machine's tools.
  # So a `beast` owned by the same tailnet user as this device is taken as
  # is; one owned by anyone else (or a tagged node — no user to compare) is
  # used only after a human confirms it, key or no key.
  # One line per peer: "rig <fqdn>" (ours, named beast, same owner),
  # "rigx <fqdn>" (ours, named beast, other owner), "own <fqdn>",
  # "foreign <fqdn>".
  _peers="$("$TS" status --json 2>/dev/null | "$PY" -c '
import json, sys
d = json.load(sys.stdin)
self_ = d.get("Self") or {}
me = (self_.get("DNSName") or "").rstrip(".")
my_uid = self_.get("UserID")
suffix = me.partition(".")[2] or (d.get("MagicDNSSuffix") or "").strip(".")
for p in (d.get("Peer") or {}).values():
    dns = (p.get("DNSName") or "").rstrip(".")
    if not dns:
        continue
    name, _, rest = dns.partition(".")
    ours = bool(suffix) and rest == suffix
    if not ours:
        kind = "foreign"
    elif name != "beast":
        kind = "own"
    else:
        same = my_uid is not None and p.get("UserID") == my_uid
        kind = "rig" if same else "rigx"
    print(kind, dns)
' || true)"
  HOST_FQDN="$(printf '%s\n' "$_peers" | sed -n 's/^rig //p' | sed -n '1p')"
  _other_owner=0
  if [ -z "$HOST_FQDN" ]; then
    HOST_FQDN="$(printf '%s\n' "$_peers" | sed -n 's/^rigx //p' | sed -n '1p')"
    [ -n "$HOST_FQDN" ] && _other_owner=1
  fi
  if [ -n "$HOST_FQDN" ]; then
    echo "  ✓ rig auto-detected: $HOST_FQDN"
    _forget_foreign_stored_key
    _confirmed=0
    if [ "$_other_owner" = "1" ]; then
      # Not this user's device: it would get every prompt and drive local tools.
      if [ -t 0 ]; then
        printf '    %s is owned by ANOTHER tailnet user (or is a tagged node). Use it as\n' "$HOST_FQDN" >&2
        printf '    your rig — it receives every prompt%s and drives tools here? [y/N] ' \
          "$([ -n "$API_KEY" ] && echo ' and the rig API key')" >&2
        IFS= read -r _yn || _yn=""
        case "$_yn" in
          y|Y|yes|YES) _confirmed=1 ;;
          *) echo "  ✗ not confirmed — name the rig yourself: --host <rig-fqdn>"; fail=1 ;;
        esac
      else
        echo "  ✗ refusing to wire an AUTO-DETECTED rig owned by another tailnet user"
        echo "    (or a tagged node) with no terminal to confirm on. Name it explicitly:"
        echo "      $0 --host $HOST_FQDN"
        fail=1
      fi
    fi
    # A key is about to be presented to a host nobody typed. Have a human
    # confirm it, or refuse when there is no terminal to ask on.
    if [ -n "$API_KEY" ] && [ $fail -eq 0 ] && [ $_confirmed -eq 0 ]; then
      if [ -t 0 ]; then
        printf '    Send the rig API key to %s? [y/N] ' "$HOST_FQDN" >&2
        IFS= read -r _yn || _yn=""
        case "$_yn" in
          y|Y|yes|YES) : ;;
          *) echo "  ✗ not confirmed — name the rig yourself: --host <rig-fqdn>"; fail=1 ;;
        esac
      else
        echo "  ✗ refusing to send the rig API key to an AUTO-DETECTED host with no"
        echo "    terminal to confirm on. Name the rig explicitly:"
        echo "      $0 --host $HOST_FQDN --api-key-stdin"
        fail=1
      fi
    fi
  else
    echo "  ✗ no peer named 'beast' on your tailnet — pass --host <rig-fqdn>"
    _own="$(printf '%s\n' "$_peers" | sed -n 's/^own //p')"
    if [ -n "$_own" ]; then
      echo "    peers on your tailnet (is the rig one of these?):"
      printf '%s\n' "$_own" | sed 's/^/      /'
    else
      echo "    (no other device on your tailnet is visible from here — is the rig signed in?)"
    fi
    _foreign="$(printf '%s\n' "$_peers" | sed -n 's/^foreign \(beast\..*\)$/\1/p')"
    if [ -n "$_foreign" ]; then
      echo "    ignored — named 'beast' but shared in from ANOTHER tailnet:"
      printf '%s\n' "$_foreign" | sed 's/^/      /'
      echo "    (pass --host to use one of those deliberately)"
    fi
    fail=1
  fi
fi
[ $fail -eq 0 ] || { echo "Preflight failed — nothing was changed."; exit 1; }
[ -n "$HOST_FQDN" ] && _forget_foreign_stored_key

API_URL="https://$HOST_FQDN:8443/v1"
SLOT_URL="https://$HOST_FQDN:8444/api/slot"
if [ $LOCAL_SEARCH -eq 1 ]; then
  SEARCH_URL="http://127.0.0.1:8888"
else
  SEARCH_URL="https://$HOST_FQDN:8889"
fi

# The bearer goes through lib/curl_auth.sh (a curl --config on an fd), never
# curl's argv. A copy of this script fetched on its own (the documented
# no-clone path) has no lib/ yet — the slim checkout comes later — so the
# fallback inlines the same fd-3 idiom: dropping the key there would 401 a
# keyed rig and report a live stack as "not answering".
_curl_lib="$(cd "$(dirname "$0")" 2>/dev/null && pwd)/lib/curl_auth.sh"
if [ -f "$_curl_lib" ]; then
  # shellcheck source=lib/curl_auth.sh
  . "$_curl_lib"
else
  ob_curl_bearer() {
    local _k="$1"; shift
    [ -z "$_k" ] && { curl "$@"; return; }
    case "$_k" in *[[:cntrl:]]*) echo "api key contains a control character — refusing" >&2; return 2 ;; esac
    _k="$(printf '%s' "$_k" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')"
    curl --config /dev/fd/3 "$@" 3<<EOF
header = "Authorization: Bearer $_k"
EOF
  }
fi
# Read the STATUS, not the body. `curl -f … | grep ok` collapsed a rig that
# wants a key (401), one that never published :8443 (nothing answers) and a
# published rig whose stack is down (502) into one "not answering — is the
# stack up?", and the install then finished "ready" in all three. Each has a
# different fix on a different machine, so say which. curl prints 000 AND
# exits non-zero when nothing answers — capture, ignore the status.
RIG_NOTE=""
probe_code="$(ob_curl_bearer "$API_KEY" -sS -m 5 -o /dev/null -w '%{http_code}' \
  "https://$HOST_FQDN:8443/health" 2>/dev/null)" || true
if [ "$probe_code" = "200" ]; then
  # /health is public on a raw llama-server even when LLAMA_API_KEY is set
  # (beast-gate is what 401s it), so a 200 proves reachability, not that the
  # key is accepted. Ask a protected endpoint; only a 401/403 changes the verdict.
  _mc="$(ob_curl_bearer "$API_KEY" -sS -m 5 -o /dev/null -w '%{http_code}' \
    "$API_URL/models" 2>/dev/null)" || true
  case "$_mc" in 401|403) probe_code="$_mc" ;; esac
fi
case "${probe_code:-000}" in
  200)
    echo "  ✓ rig model API reachable ($API_URL)" ;;
  401|403)
    if [ -z "$API_KEY" ]; then
      echo "  ✗ This rig requires a device key (HTTP $probe_code from $API_URL)."
      echo "    Ask its owner to run ./scripts/clients.sh enroll <name>,"
      echo "    then re-run with --api-key-stdin:"
      echo "      $0 --host $HOST_FQDN --api-key-stdin"
    else
      echo "  ✗ The rig rejected this device key (HTTP $probe_code from $API_URL) —"
      echo "    mistyped, rotated, or the device was revoked. Ask its owner to run"
      echo "    ./scripts/clients.sh rotate <name> (or enroll), then re-run:"
      echo "      $0 --host $HOST_FQDN --api-key-stdin"
    fi
    echo "Nothing was changed."
    exit 1 ;;
  000)
    RIG_NOTE="nothing answers on $HOST_FQDN:8443"
    echo "  ! Rig is not published on :8443 (nothing answers at $API_URL) —"
    echo "    on the rig: ./scripts/setup-tailscale.sh"
    echo "    (if it IS published: check the host name, and that both machines are"
    echo "    on the tailnet — a full-tunnel VPN severs it). Wiring anyway." ;;
  502|504)
    RIG_NOTE="the rig's stack is down (HTTP $probe_code)"
    echo "  ! Published, but the stack is down (HTTP $probe_code) —"
    echo "    on the rig: ./start.sh -d      Wiring anyway." ;;
  503)
    RIG_NOTE="the rig is still loading its model (HTTP 503)"
    echo "  ! rig is up but still loading the model (HTTP 503) — retry shortly. Wiring anyway." ;;
  *)
    RIG_NOTE="unexpected HTTP $probe_code from $HOST_FQDN:8443/health"
    echo "  ! rig answered /health with HTTP $probe_code ($API_URL) — is :8443 this"
    echo "    rig's model API? On the rig: ./scripts/doctor.sh      Wiring anyway." ;;
esac
# beast-slot discovery (informational — tells you what the rig has loaded).
SLOT_INFO="$(curl -s -m 5 "$SLOT_URL" 2>/dev/null | "$PY" -c '
import json, sys
try:
    d = json.load(sys.stdin)
    m, s = d.get("model") or {}, d.get("slots") or {}
    print("model %s, slots %s/%s busy, ctx %s" % (
        m.get("id") or "?", s.get("busy", "?"),
        s.get("total", "?"), m.get("ctx") or "?"))
except Exception:
    pass' || true)"
if [ -n "$SLOT_INFO" ]; then
  echo "  ✓ beast-slot: $SLOT_INFO"
else
  echo "  ! beast-slot status not published (optional) — on the rig:"
  echo "      ./scripts/setup-tailscale.sh --publish-slot"
fi
if [ $NO_SEARCH -eq 0 ] && [ $LOCAL_SEARCH -eq 0 ]; then
  # /healthz + a query-less format=json request (400 "No query" when JSON is
  # on): no live search fanned out to upstream engines (scripts/client.sh).
  if [ "$(curl -s -m 5 "$SEARCH_URL/healthz" 2>/dev/null)" = "OK" ] \
     && [ "$(curl -s -o /dev/null -w '%{http_code}' -m 5 "$SEARCH_URL/search?format=json" 2>/dev/null)" = "400" ]; then
    echo "  ✓ rig search reachable ($SEARCH_URL)"
  else
    echo "  ! rig search not answering ($SEARCH_URL) — on the rig, run:"
    echo "      ./scripts/setup-tailscale.sh --publish-searxng"
    echo "    (wiring the URL anyway; web_search will work once published)"
  fi
fi

# ---- 2. the client's own copy of the code ------------------------------------
# The client always runs from $CLIENT_DIR/repo, never from the checkout this
# script was started in (scripts/lib/client_copy.sh says why). Inside a clone
# the copy is seeded from that clone's HEAD commit, offline; with no clone
# around it is cloned from GitHub. --in-place is the developer's opt-out.
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
_use_in_place() {   # $1 = why
  CLIENT_REPO="$SRC_REPO"
  echo "  ✓ $1 — using it in place: $CLIENT_REPO"
  if ob_copy_protected "$(ob_copy_phys "$CLIENT_REPO")"; then
    echo "  ! $CLIENT_REPO is in a folder macOS keeps from background processes."
    echo "    opencode starts the tool server from one, so its tools will fail with"
    echo "    'Operation not permitted'. Move the checkout out of Documents / Desktop /"
    echo "    Downloads / iCloud, or install without --in-place."
  fi
}
if [ -f "$SCRIPT_DIR/../agents/tools.py" ]; then
  SRC_REPO="$(cd "$SCRIPT_DIR/.." && pwd)"
  if [ -f "$SCRIPT_DIR/lib/client_copy.sh" ]; then
    # shellcheck source=lib/client_copy.sh
    . "$SCRIPT_DIR/lib/client_copy.sh"
  else
    # a partial checkout without the helper: behave as before it existed
    ob_copy_phys() { (cd "$1" 2>/dev/null && pwd -P) || true; }
    ob_copy_protected() { return 1; }
    ob_copy_is_checkout() { return 1; }
  fi
  mkdir -p "$CLIENT_DIR"
  if [ "$(ob_copy_phys "$SRC_REPO")" = "$(ob_copy_phys "$CLIENT_DIR/repo")" ]; then
    # Re-run from the copy itself (what `openbeast-client update` and the
    # printed paths lead to): it IS the install.
    CLIENT_REPO="$CLIENT_DIR/repo"
    rm -f "$CLIENT_DIR/in-place"
    echo "  ✓ running from the client copy: $CLIENT_REPO"
  elif [ $IN_PLACE -eq 1 ]; then
    _use_in_place "--in-place"
    printf '%s\n' "$SRC_REPO" > "$CLIENT_DIR/in-place"
  elif ! ob_copy_is_checkout "$SRC_REPO"; then
    # No git history to seed a copy from (an unpacked archive, or no git).
    _use_in_place "not a git checkout"
  elif ob_copy_seed "$SRC_REPO" "$CLIENT_DIR/repo"; then
    CLIENT_REPO="$CLIENT_DIR/repo"
    rm -f "$CLIENT_DIR/in-place"
    _dirty="$(ob_copy_dirty "$SRC_REPO" | sed -n '1,5p')"
    if [ -n "$_dirty" ]; then
      echo "  ! uncommitted changes in $SRC_REPO are NOT in the copy:"
      printf '%s\n' "$_dirty" | sed 's/^/      /'
      echo "    (commit them and re-run, or install with --in-place to run the working tree)"
    fi
  else
    echo "  ! could not make the client copy in $CLIENT_DIR/repo (reason above)."
    _use_in_place "falling back to this checkout"
  fi
else
  CLIENT_REPO="$CLIENT_DIR/repo"
  if [ $IN_PLACE -eq 1 ]; then
    echo "  ✗ --in-place needs a checkout to run from: run scripts/setup-client.sh from inside one"; exit 1
  fi
  command -v git >/dev/null 2>&1 || { echo "  ✗ git required for the slim checkout"; exit 1; }
  if [ -d "$CLIENT_REPO/.git" ]; then
    # Non-fatal (the old copy still works), but never claim a refresh that
    # did not happen: a diverged or offline copy stays on old code.
    _sc_err="$(git -C "$CLIENT_REPO" sparse-checkout set agents skills scripts searxng 2>&1 >/dev/null)" && _sc_rc=0 || _sc_rc=$?
    if [ $_sc_rc -eq 0 ]; then
      _sc_err="$(git -C "$CLIENT_REPO" pull --ff-only 2>&1 >/dev/null)" && _sc_rc=0 || _sc_rc=$?
    fi
    if [ $_sc_rc -eq 0 ]; then
      echo "  ✓ slim checkout refreshed ($CLIENT_REPO)"
    else
      _sc_sha="$(git -C "$CLIENT_REPO" rev-parse --short HEAD 2>/dev/null || echo unknown)"
      echo "  ! could not refresh $CLIENT_REPO (offline? diverged?) — still on $_sc_sha"
      _sc_line="$(printf '%s\n' "$_sc_err" | sed -n '/./{p;q;}')"
      [ -z "$_sc_line" ] || echo "    git: $_sc_line"
    fi
  else
    mkdir -p "$CLIENT_DIR"
    git clone --depth 1 --filter=blob:none --sparse "$REPO_URL" "$CLIENT_REPO" >/dev/null 2>&1 || {
      echo "  ✗ cannot clone $REPO_URL (offline, or GitHub unreachable)."
      echo "    Offline: copy a checkout to this machine (a clone, or one made from an"
      echo "    openbeast.bundle on a USB stick) and run scripts/setup-client.sh from"
      echo "    INSIDE it: the client copy is then made from it and nothing is cloned."
      echo "    Add --wheelhouse <dir> for the python deps (docs/BEAST_APPS.md § Offline client)."
      exit 1
    }
    # scripts/ + searxng/ ride along for client.sh, the local-search compose
    # variant, and its settings.yml. conf.sh stays UNUSED on a client (it is
    # rig-shaped: it would generate a SearXNG secret into openbeast.conf).
    git -C "$CLIENT_REPO" sparse-checkout set agents skills scripts searxng >/dev/null 2>&1
    echo "  ✓ slim checkout created (agents/ skills/ scripts/ searxng/ → $CLIENT_REPO)"
  fi
  rm -f "$CLIENT_DIR/in-place"
fi
# Which release and commit the client runs (`openbeast-client version`). The
# copy is a git checkout and answers for itself; the commit is ALSO recorded
# in $CLIENT_DIR/source-commit, so a copy whose .git is gone, or a box with
# no git left, still names it. Nothing is written when no commit is known.
if [ -f "$CLIENT_REPO/scripts/lib/release.sh" ]; then
  # shellcheck source=lib/release.sh
  . "$CLIENT_REPO/scripts/lib/release.sh"
  _src_commit="$(ob_release_commit "$CLIENT_REPO")"
  if [ -n "$_src_commit" ]; then
    printf '%s\n' "$_src_commit" > "$CLIENT_DIR/source-commit"
  else
    rm -f "$CLIENT_DIR/source-commit"
  fi
  echo "  ✓ $(ob_release_line "$CLIENT_REPO" "$CLIENT_DIR/source-commit")"
fi

# ---- 3. isolated venv with the pinned deps ----------------------------------
_old_venv=""
VENV="$CLIENT_DIR/venv"
mkdir -p "$CLIENT_DIR"
# Build the venv with the interpreter we VETTED, not whatever "python3"
# resolves to — otherwise a 3.9 on PATH silently creates a 3.9 venv.
# An EXISTING venv is checked too: one an older install built with 3.10
# (accepted back then) would be reused here, and the lock (starlette, jiter,
# rpds-py need >=3.11) would then die inside pip with a resolver error that
# reads like a hostile mirror — the very failure the 3.11 floor exists for.
if [ -x "$VENV/bin/python3" ] && ! "$VENV/bin/python3" -c \
     'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  echo "  ! $VENV is $("$VENV/bin/python3" -V 2>&1 | head -1), below 3.11 — rebuilding it with $PY"
  # Keep the candidate at its final path (pip scripts embed absolute paths).
  _old_venv=$VENV
  VENV=$(mktemp -d "$CLIENT_DIR/.venv.XXXXXXXX")
  trap 'rm -rf -- "$VENV"' EXIT
  "$PY" -m venv "$VENV"
fi
[ -x "$VENV/bin/python3" ] || "$PY" -m venv "$VENV"
# THE HASH-PINNED LOCK, the same closure the rig and CI install. This venv
# runs the tool arsenal (bash, file edits) on THIS machine, and it used to be
# built from requirements.txt alone: 7 direct versions, ~36 transitive
# packages resolved fresh from the index, no content pinned — so a
# compromised transitive release would land here while the rig refused it.
# pydeps.sh verifies the lock is current and installs with --require-hashes.
# Its exit 3 is a HASH MISMATCH (the index served substituted bytes): fatal,
# never a reason to fall back. Any OTHER failure is fatal too, unless
# OPENBEAST_PIP_STRICT=0 is set explicitly: a hostile mirror need not serve
# wrong bytes, it can withhold one locked file ("No matching distribution",
# exit 1), and an automatic fallback would then install the same names
# unverified from that same mirror. The opt-out is for a python the closure
# does not cover (Intel macOS needs a compiler for cffi, see pydeps.sh).
_pd_rc=0
WHEELHOUSE="${WHEELHOUSE:-}"       # this step also runs on its own (tests/test_supply_chain.sh)
if [ -n "$WHEELHOUSE" ]; then
  # --from first: pydeps.sh stops reading its own flags at -q. It verifies the
  # lock (the committed one, or OPENBEAST_LOCK_SHA256) and audits the dir.
  echo "  installing the pinned python deps from $WHEELHOUSE (no index)"
  OPENBEAST_PYTHON="$VENV/bin/python3" "$CLIENT_REPO/scripts/pydeps.sh" install --from "$WHEELHOUSE" -q || _pd_rc=$?
else
  OPENBEAST_PYTHON="$VENV/bin/python3" "$CLIENT_REPO/scripts/pydeps.sh" install -q || _pd_rc=$?
fi
if [ "$_pd_rc" -eq 0 ]; then
  _pins="hash-pinned closure from agents/requirements.lock"
elif [ "$_pd_rc" -eq 3 ]; then
  echo "  ✗ HASH MISMATCH installing the client's python deps (pip's report is above)."
  echo "    The index served bytes that are NOT the ones agents/requirements.lock pins."
  echo "    Refusing, and NOT falling back to requirements.txt (same packages, unverified)."
  echo "    If a mirror or proxy is configured (pip config list, PIP_INDEX_URL), suspect it first."
  exit 1
elif [ "${OPENBEAST_PIP_STRICT:-1}" != "0" ]; then
  echo "  ✗ the hash-pinned install failed, and NOT on a hash (pip's report is above)."
  echo "    Refusing to fall back to agents/requirements.txt: that installs the same"
  echo "    packages UNVERIFIED, which is what an index that withholds a locked file wants."
  echo "    If a mirror or proxy is configured (pip config list, PIP_INDEX_URL), suspect it first."
  echo "    If this python is simply not covered by the lock, opt out explicitly:"
  echo "      OPENBEAST_PIP_STRICT=0 $0 --host <rig-fqdn>"
  exit 1
else
  echo "  ! the hash-pinned install failed on this python, and NOT on a hash (see above) —"
  echo "    OPENBEAST_PIP_STRICT=0: falling back to agents/requirements.txt, which pins"
  echo "    VERSIONS but not content."
  _fl=""; [ -n "$WHEELHOUSE" ] && _fl="--no-index"
  "$VENV/bin/pip" install -q ${_fl:+$_fl --find-links "$WHEELHOUSE"} -r "$CLIENT_REPO/agents/requirements.txt"
  _pins="pins from agents/requirements.txt — NOT hash-verified"
fi
"$VENV/bin/python3" -c "import mcp, openai" || { echo "  ✗ venv deps failed to import"; exit 1; }
if [ -n "${_old_venv:-}" ]; then
  trap - EXIT
  _rollback=$(mktemp -d "$CLIENT_DIR/.previous.XXXXXXXX")
  mv "$_old_venv" "$_rollback/venv"
  if ! ln -s "$VENV" "$_old_venv"; then
    mv "$_rollback/venv" "$_old_venv"
    exit 1
  fi
  echo "  Previous environment retained at $_rollback/venv"
  VENV=$_old_venv
fi
echo "  ✓ venv ready ($VENV, $_pins)"

# ---- 4. env file (sourced by scripts/client.sh) -----------------------------
umask 077
SEARXNG_CLIENT_SECRET=""
if [ $LOCAL_SEARCH -eq 1 ]; then
  # Per-install secret, never shipped — same idiom as the rig's conf.sh.
  # Reuse an existing one across re-runs so the container keeps its sessions.
  if [ -f "$ENV_FILE" ]; then
    SEARXNG_CLIENT_SECRET="$(sed -n "s/^OPENBEAST_SEARXNG_SECRET='\{0,1\}\([^']*\)'\{0,1\}$/\1/p" \
      "$ENV_FILE" 2>/dev/null | tail -1)"
  fi
  if [ -z "$SEARXNG_CLIENT_SECRET" ]; then
    SEARXNG_CLIENT_SECRET="$(openssl rand -hex 32 2>/dev/null \
      || od -vN32 -An -tx1 /dev/urandom | tr -d ' \n')"
  fi
fi
# Values are single-quoted: this file is SOURCED by client.sh, so an
# unquoted key containing shell metacharacters would execute or break every
# client command. (Embedded single quotes are escaped the POSIX way.)
_q() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }
{
  echo "# OpenBeast client mode — written by setup-client.sh (re-run to refresh)."
  echo "# Sourced by scripts/client.sh; OpenCode gets its copy via the"
  echo "# environment block in opencode.json."
  echo "OPENBEAST_AGENT_INFERENCE_URL=$(_q "$API_URL")"
  echo "OPENBEAST_SLOT_URL=$(_q "$SLOT_URL")"
  [ $NO_SEARCH -eq 0 ] && echo "SEARXNG_URL=$(_q "$SEARCH_URL")"
  if [ -n "$API_KEY" ]; then
    echo "OPENBEAST_API_KEY=$(_q "$API_KEY")"
    echo "OPENAI_API_KEY=$(_q "$API_KEY")"
  else
    echo "# If the rig sets LLAMA_API_KEY, re-run with --api-key-stdin."
  fi
  [ -n "$SEARXNG_CLIENT_SECRET" ] && echo "OPENBEAST_SEARXNG_SECRET=$(_q "$SEARXNG_CLIENT_SECRET")"
} > "$ENV_FILE"
# umask only sets the mode of a file this run CREATES. A pre-existing env file
# (hand-made, or restored by a dotfile manager at 0644) keeps its mode through
# the redirect above — and it now holds the bearer key.
chmod 600 "$ENV_FILE"
echo "  ✓ wrote $ENV_FILE (0600)"
# The rig registry (openbeast-client rigs / use): this rig becomes the active
# one — added, or updated if its host is already registered. Its key stays
# in a 0600 file (an existing one holding the same key is referenced).
if [ -f "$CLIENT_REPO/scripts/lib/client_rigs.py" ]; then
  OB_TS_BIN="$TS" OB_REPO="$CLIENT_REPO" "$PY" "$CLIENT_REPO/scripts/lib/client_rigs.py" \
    adopt-env ${RIG_NAME:+--name "$RIG_NAME"} \
    || echo "  ! could not update the rig registry — openbeast-client rigs will retry"
fi

# ---- 4b. local SearXNG (--local-search) -------------------------------------
if [ $LOCAL_SEARCH -eq 1 ]; then
  OPENBEAST_SEARXNG_SECRET="$SEARXNG_CLIENT_SECRET" \
    docker compose -p openbeast-client \
    -f "$CLIENT_REPO/scripts/client-searxng.compose.yml" up -d
  echo "  ✓ local SearXNG up (127.0.0.1:8888, project openbeast-client)"
fi

# ---- 5. merge opencode.json (never clobber user config) ---------------------
mkdir -p "$OC_CONFIG_DIR"
[ -f "$OC_CONFIG" ] || echo '{}' > "$OC_CONFIG"
# "$PY", the interpreter preflight vetted — never bare python3: on a Mac that
# is the Xcode shim (3.9, or an install prompt), and dying here under set -e
# leaves the env file and venv written but no config and no CLI symlink.
NO_SEARCH="$NO_SEARCH" API_KEY="$API_KEY" \
  "$PY" - "$OC_CONFIG" "$CLIENT_REPO" "$VENV" "$API_URL" "$SEARCH_URL" "$HOST_FQDN" <<'PYEOF'
import json, os, sys
oc_path, repo, venv, api_url, search_url, host = sys.argv[1:7]
no_search = os.environ.get("NO_SEARCH") == "1"
api_key = os.environ.get("API_KEY") or ""
cfg = json.load(open(oc_path))
cfg.setdefault("$schema", "https://opencode.ai/config.json")

env = {"OPENBEAST_AGENT_INFERENCE_URL": api_url}
if not no_search:
    env["SEARXNG_URL"] = search_url
if api_key:
    # The MCP subprocess spawns agents that call the keyed rig; runner.py
    # resolves OPENBEAST_API_KEY from env. A literal (not {env:...}) is
    # deliberate: OpenCode 1.18.x doesn't substitute env refs in provider
    # apiKey (upstream #27853/#19946), and this file is chmod 600 below.
    env["OPENBEAST_API_KEY"] = api_key
# Key is "openbeast-tools", NOT "local-tools" — same shadowing hazard as the
# provider above: the checkout's ./opencode.json defines mcp."local-tools" with
# a bare `python3 agents/mcp_server.py` (relative path, whatever python is on
# PATH — often one without the mcp module). Run `opencode` from inside the repo
# and that project entry shadows a same-key global one, so the tool server dies
# on ModuleNotFoundError ("server unavailable"). A distinct key can't be
# shadowed; we pin the venv python + an absolute path. Do NOT rename to
# "local-tools".
entry = {
    "type": "local",
    "command": [os.path.join(venv, "bin", "python3"),
                os.path.join(repo, "agents", "mcp_server.py")],
    "environment": env,
}
# opencode v2 keeps MCP servers under mcp.servers.<name> and does NOT merge a
# v1 top-level mcp.<name> entry with them: a file mixing the two layouts loses
# servers silently (seen 2026-11-15: `opencode mcp list` said "No MCP servers
# configured" once beast-apps had added a v2 entry next to our v1 one). So on
# v2 — detected from the CLI, or from a file that already uses mcp.servers —
# write the v2 shape and move any other v1 server entries in with it.
mcp = cfg.setdefault("mcp", {})
def _oc_major():
    try:
        import re, subprocess
        out = subprocess.run(["opencode", "--version"], capture_output=True, text=True, timeout=20).stdout
        m = re.search(r"(\d+)\.\d+", out)
        return int(m.group(1)) if m else 0
    except Exception:
        return 0
if isinstance(mcp.get("servers"), dict) or _oc_major() >= 2:
    servers = mcp.setdefault("servers", {})
    for k in [k for k, v in mcp.items() if k != "servers" and isinstance(v, dict) and "type" in v]:
        v = mcp.pop(k)
        if v.pop("enabled", True) is False:
            v["disabled"] = True
        servers.setdefault(k, v)
    # Code Mode (v2's default) wraps tools in an `execute` script; OpenBeast's
    # conformance and evals measure plain tool calls, so expose them directly.
    servers["openbeast-tools"] = dict(entry, codemode=False)
    mcp.pop("openbeast-tools", None)
else:
    mcp["openbeast-tools"] = dict(entry, enabled=True)

# Model list: copy from the checkout's opencode.json (kept current with the
# rig's serve scripts); fall back to the default model alone.
models = {"qwen4-35b-a3b-abl-mix33g": {"name": "Qwen4-35B-A3B Abliterated MTP Mix-33G (RTX 5090 default; single-slot, speculative)"}}
try:
    models = json.load(open(os.path.join(repo, "opencode.json")))["provider"]["llama-cpp"]["models"]
except Exception:
    pass
# Provider id is deliberately "openbeast-rig", NOT "llama-cpp". The checkout's
# own ./opencode.json ships a "llama-cpp" provider pointed at localhost:8080
# (the local-dev pointer). opencode deep-merges a project-dir config OVER the
# global one, so sharing the id means: run `opencode` from inside this repo and
# the rig provider silently collapses to the dead localhost:8080 — an instant
# "Unable to connect" that curl/the doctor never see. A distinct id cannot be
# shadowed. Do NOT rename this back to "llama-cpp".
cfg.setdefault("provider", {})["openbeast-rig"] = {
    "npm": "@ai-sdk/openai-compatible",
    "name": f"OpenBeast rig ({host})",
    "options": {"baseURL": api_url, "apiKey": api_key or "not-needed"},
    "models": models,
}
# Pin the default model to our provider. Without it, from inside this repo
# opencode also sees the checkout's local-dev "llama-cpp/<same-model-ids>" and
# can default into that dead localhost provider. A model default on our id keeps
# `opencode` (no -m) pointed at the rig. Kept non-clobbering so we never stomp a
# user's own default; small_model too, since the rig serves a single model.
# (llama-server ignores the model id, so any id in the catalog reaches the rig.)
# The catalog's first row is an old model; pick the row the catalog itself
# labels the default (the RTX 5090 one first), so a rig that is down at
# install time does not leave OpenCode showing a stale id until the next sync.
def _default_id(models):
    names = [(k, str((v or {}).get("name", "")) if isinstance(v, dict) else "") for k, v in models.items()]
    for want in ("RTX 5090 default", "(default"):
        for k, n in names:
            if want in n:
                return k
    return next(iter(models))
default_model = "openbeast-rig/" + _default_id(models)
cfg.setdefault("model", default_model)
cfg.setdefault("small_model", default_model)
# Atomic, and private from the first byte when it holds the key: the file is
# written to a 0600 temp file next to it and renamed over the old one. Writing
# into the existing (often 0644) file and chmod'ing afterwards let another
# local user who had it open, or opened it in between, read the key. The
# rename also replaces the inode, so an fd held on the old file sees no key.
import tempfile
real = os.path.realpath(oc_path)          # a dotfile manager's symlink stays one
mode = 0o600 if api_key else (os.stat(real).st_mode & 0o777)
fd, tmp = tempfile.mkstemp(prefix=".opencode.json.", dir=os.path.dirname(real))
try:
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    os.chmod(tmp, mode)
    os.replace(tmp, real)
except BaseException:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
if api_key:
    print(f"  ✓ merged provider + MCP config into {oc_path} (chmod 600 — holds the key)")
else:
    print(f"  ✓ merged provider + MCP config into {oc_path}")
PYEOF

# ---- 5a. the soul: the same system prompt Open WebUI runs with ---------------
# system-prompt.md + system-prompt-tools.md (what configure-webui.sh installs
# as the WebUI model's system prompt) are COPIED to $CLIENT_DIR/prompts/ and
# put at the front of opencode's `instructions`; the user's own entries stay.
# Every later sync (use, rig add, refresh-config, update) refreshes them.
if [ -f "$CLIENT_REPO/scripts/lib/client_rigs.py" ]; then
  OB_REPO="$CLIENT_REPO" "$PY" "$CLIENT_REPO/scripts/lib/client_rigs.py" soul --oc "$OC_CONFIG" \
    || echo "  ! could not wire the soul into opencode.json — openbeast-client refresh-config retries"
fi

# ---- 5b. client CLI on PATH -------------------------------------------------
# Two Linux assumptions used to break this on macOS: ~/.local/bin usually does
# NOT exist there, and even when it does it is NOT on PATH by default. The old
# code silently skipped the symlink and then told the user to run
# `openbeast-client`, which of course was not a command.
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR" 2>/dev/null || true
CLI_LINKED=0
if [ -d "$BIN_DIR" ] && ln -sf "$CLIENT_REPO/scripts/client.sh" "$BIN_DIR/openbeast-client" 2>/dev/null; then
  CLI_LINKED=1
  case ":$PATH:" in
    *":$BIN_DIR:"*)
      echo "  ✓ openbeast-client on PATH ($BIN_DIR)" ;;
    *)
      # Name the RIGHT file for the user's shell. macOS defaults to zsh, whose
      # login shell reads ~/.zprofile; bash uses ~/.bash_profile.
      # Tilde is intentional: this string is DISPLAYED for the user to
      # copy-paste, and it expands in their shell, not in ours.
      # shellcheck disable=SC2088
      case "$(basename "${SHELL:-/bin/zsh}")" in
        zsh)  _rc="~/.zprofile" ;;
        bash) _rc="~/.bash_profile" ;;
        *)    _rc="your shell profile" ;;
      esac
      echo "  ! $BIN_DIR is not on your PATH — 'openbeast-client' won't resolve yet."
      echo "    Add it (then open a new terminal):"
      echo "      echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> $_rc"
      echo "    Or just use the full path, which always works:"
      echo "      $CLIENT_REPO/scripts/client.sh status" ;;
  esac
else
  echo "  ! could not create $BIN_DIR/openbeast-client — use the full path:"
  echo "      $CLIENT_REPO/scripts/client.sh status"
fi

# ---- 5b. add the live-rig row -----------------------------------------------
# Step 5 wrote the STATIC catalog copied from the checkout. This asks the rig
# what it is actually serving and pins that as the default, so a fresh install
# and an `openbeast-client update` land on an identical config instead of
# differing by one row. Best-effort by design — a rig that is down at install
# time just leaves the static catalog, and `openbeast-client refresh-config`
# fills it in later.
"$CLIENT_REPO/scripts/client.sh" refresh-config 2>/dev/null \
  || echo "  ! could not probe the rig for its live model — run 'openbeast-client refresh-config' once it is up"
# Keep it current: a rig that switches models (beastglm / beastds on the Sparks)
# is picked up within 30 s instead of when someone next runs refresh-config.
# OPENBEAST_AUTOSYNC=0 skips it (tests, or a machine that must not run timers).
AUTOSYNC_ON=0
if [ "${OPENBEAST_AUTOSYNC:-1}" != 0 ]; then
  "$CLIENT_REPO/scripts/client.sh" autosync install && AUTOSYNC_ON=1 \
    || echo "  ! autosync not installed — after a rig switches models run: openbeast-client refresh-config"
fi

# ---- 6. report --------------------------------------------------------------
echo ""
if [ -n "$RIG_NOTE" ]; then
  # Installed is not the same as working: do not say "ready" over a rig that
  # did not answer. The fix is on the rig and was named at the probe above.
  echo "Client mode INSTALLED, but the rig is not usable yet: $RIG_NOTE."
  echo "Fix that on the rig (see the '!' line above), then check: $CLIENT_REPO/scripts/client.sh status"
  echo "Once it answers:"
else
  echo "Client mode ready. Use it:"
fi
echo "  cd <any project> && opencode     # pick an 'openbeast-rig' model"
if [ "${CLI_LINKED:-0}" = "1" ]; then
  case ":$PATH:" in
    *":$HOME/.local/bin:"*) echo "  openbeast-client status          # client doctor + beast-slot view" ;;
    *)                      echo "  $CLIENT_REPO/scripts/client.sh status   # (until ~/.local/bin is on PATH)" ;;
  esac
else
  echo "  $CLIENT_REPO/scripts/client.sh status   # client doctor + beast-slot view"
fi
echo ""
echo "  • bash/read/write/edit act on THIS machine's files"
echo "  • the model runs on the rig ($HOST_FQDN) — start the one you want there first"
if [ $LOCAL_SEARCH -eq 1 ]; then
  echo "  • web_search uses the LOCAL SearXNG container (openbeast-client)"
elif [ $NO_SEARCH -eq 0 ]; then
  echo "  • web_search uses the rig's private SearXNG"
fi
[ -n "$API_KEY" ] && echo "  • keyed mode: requests carry the bearer; env + opencode.json are 0600"
echo "  • every session loads the rig's WebUI system prompt (the soul + tool guide),"
echo "    copied to $CLIENT_DIR/prompts/ and listed in opencode's 'instructions'"
echo "  • quitting OpenCode reaps the tool subprocess"
if [ "$AUTOSYNC_ON" = 1 ]; then
  echo "  • one background job keeps running: autosync refreshes the rig's model every"
  echo "    30 s (openbeast-client autosync status | uninstall; OPENBEAST_AUTOSYNC=0 skips it)"
fi
echo "  • more rigs: openbeast-client rig add <name> --host <fqdn> --api-key-stdin,"
echo "    then openbeast-client use <name>; openbeast-client rigs lists them"
echo ""
echo "Uninstall any time:  $CLIENT_REPO/scripts/setup-client.sh --uninstall"
