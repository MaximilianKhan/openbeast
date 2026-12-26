#!/usr/bin/env bash
# OpenBeast — per-device enrollment and revocation for beast-slot clients.
#
# Tailnet device identity is the default boundary (docs/BEAST_SLOT.md). A single
# shared LLAMA_API_KEY is the next step up — but one key for every device means
# losing a laptop costs you a stack-wide rotation. This registry gives each
# device its OWN bearer key, so a lost device is one `revoke` away from silence
# and every other device keeps working.
#
#   ./scripts/clients.sh enroll <id> [--label "text"] [--slot N] [--rate N] [--max-inflight N] [--scope S] [--login L] [--expires DAYS] [--class C]
#   ./scripts/clients.sh list [--json]
#   ./scripts/clients.sh show <id> [--json]
#   ./scripts/clients.sh scope <id> add|remove <name> [--expires DAYS|never]
#   ./scripts/clients.sh class <id> laptop|phone|server|none   # the den defaults below
#   ./scripts/clients.sh max-tokens <id> N|0|default   # this device's default max_tokens
#   ./scripts/clients.sh max-inflight <id> N|default    # this device's concurrent generations
#   ./scripts/clients.sh revoke <id>
#   ./scripts/clients.sh unrevoke <id>
#   ./scripts/clients.sh rotate <id>            # = enroll <id> --force
#   ./scripts/clients.sh remove <id> --yes      # hard delete (drops the audit row)
#
# The registry lives at .run/clients.json (mode 0600, gitignored). It stores the
# SHA-256 of each key and NEVER the key itself: the plaintext is printed exactly
# once, at enroll/rotate time, and is not recoverable afterwards. The gate
# (agents/edge.py) hashes the presented bearer and matches it here, hot-reloading
# the file — revocation needs no restart.
#
# Registry schema (version 1) — the shared contract with agents/edge.py:
#   {"version":1,"devices":[{"id","label","key_sha256","enrolled_at",
#                            "revoked_at","slot","rate_limit_per_min",
#                            "last_seen","scopes","enroll_nonce",
#                            "max_tokens_default"}]}
# enroll_nonce: random, written once per enrollment (kept on rotate) so two
# enrollments of one id inside the same second still get distinct device_uids.
# Unknown/future fields are round-tripped untouched, so a newer edge.py can add
# fields (and keep writing last_seen) without this CLI dropping them. `scopes`
# arrived that way and is why the version stays 1: a consumer that has never
# heard of it reads the record exactly as before.
#
# SCOPES grant a device capabilities BEYOND inference. Inference needs no
# scope — an enrolled, un-revoked key is the whole check, which is what every
# existing device already relies on. A scope is asked for by name, by a
# consumer that decides acting is riskier than reading:
#   chat   — write access to beast-chat (send a message to a live session,
#            stop one, start a new agent). Starting an agent is remote code
#            execution on the rig, so watching is tailnet identity and ACTING
#            is this key. See docs/BEAST_CHAT.md.
#   artifact — lifecycle access to beast-artifact from that device's browser:
#            pin, tags, share/unshare, rollback and delete, on pages its
#            tailnet login owns (or administers). Never publishing — that
#            stays on the rig. `enroll phone --scope artifact --login
#            <login>` (bound to that tailnet login: no other login's header
#            can use it), then paste the key into a page's Manage sheet. An
#            existing unbound key: `rotate <id> --login <login>`. Enrolling
#            an artifact key without --login warns. See docs/BEAST_ARTIFACT.md.
#   den    — write access to beast-den's live terminals (start one, type into
#            it, resize it, end it) through beast-chat. A den terminal is a
#            shell on this host as the operator, so this is the strongest
#            grant here. `chat` does NOT imply it. See docs/BEAST_DEN.md.
#   den-read — read a den terminal's screen and live output, no input. A
#            tailnet login alone lists terminals but never reads one: the
#            screen needs this key (or `den`), so `revoke` cuts reads too.
# A device with no `scopes` field, or an empty one, has no scopes — absence is
# never a grant.
#
# --expires DAYS puts an end date on the grants a command gives: the chat,
# den and den-read scopes named with --scope on enroll/rotate, or the one
# scope of `scope <id> add`. beast-chat stops honouring a scope at that time
# (UTC, stored per scope in `scope_expires`); the key itself and its other
# scopes are untouched. `scope <id> add <name> --expires never` lifts it.
# Only the scopes beast-chat checks can carry one: beast-gate and
# beast-artifact would ignore it, so they are refused rather than misled.
#
# --class C (enroll/rotate) or `class <id> C` gives the recommended den grant
# for a kind of device and keeps its limit on every later change
# (docs/TAILNET_POLICY.md §3):
#   laptop (macbook)  den
#   phone             den, which always expires: 90 days unless --expires is
#                     shorter; `never` or a longer --expires is refused, and
#                     a later `scope add den` keeps the 90-day ceiling
#   server (mini)     den-read only; `den` is refused for this device
# The class is stored as `device_class`; `class <id> none` clears it. Other
# scopes (chat, artifact) are unaffected. A class only adds its grant; it
# never removes one.
#
# Inside a beast-den terminal (OPENBEAST_DEN_TERMINAL is set) every command
# that prints key material or widens a grant refuses: enroll, rotate, show,
# scope, class, unrevoke, max-tokens, max-inflight and remove. list and revoke
# still work.
#
# max_tokens_default: the max_tokens beast-gate gives this device's chat and
# completions requests that set neither max_tokens nor max_completion_tokens.
# Absent / null = the gate's GATE_DEFAULT_MAX_TOKENS (8192 on the Spark pair
# under AGENT_PROFILE=deepseek-best, off elsewhere); N = N; 0 = never inject
# for this device. A request that sets its own cap is never changed. Set it
# with `max-tokens` (no key rotation; the gate hot-reloads it on the next
# request). docs/SPARK_HYDRA.md, "beast-gate's default max_tokens".
#
# max_inflight: how many generations beast-gate lets this device run at once.
# Absent = the gate's EDGE_MAX_INFLIGHT (INFERENCE_SLOTS when that is unset);
# N >= 1 = N. Set it with `max-inflight` or `enroll --max-inflight N`; hot-
# reloaded like max_tokens_default.
#
# den-* devices (beast-den M4, docs/BEAST_DEN.md): an id that starts with
# `den-` is a host's den agent key (a den OpenCode terminal, or Continue run
# from the rig against spark-1's gate, DEN_CONTINUE_TARGET=gate). A fresh
# enrollment of one gets max_inflight 1 and a rate of 30 requests a minute
# unless --max-inflight / --rate say otherwise. beast-gate reads that
# max_inflight field, never the name, so a den stream takes at most one of
# the pair's slots. Example (on spark-1, for the rig):
#   ./scripts/clients.sh enroll den-rig --label "rig den agents"

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="${REPO_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"
# Deliberately does NOT source lib/conf.sh: sourcing it has a SIDE EFFECT (the
# SearXNG-secret bootstrap creates and appends to openbeast.conf), and a
# read-only command like `clients.sh list` must not mutate the rig's config.
# The two booleans needed here are read directly by _conf_bool below.

RUN_DIR="$REPO_DIR/.run"
REGISTRY="$RUN_DIR/clients.json"

# The whole header block above IS the help text (lib/usage.sh): the synopsis
# alone said nothing about what a key, a scope or a revocation means. Sourced
# only here, so nothing but --help depends on the helper being present.
_usage() {
  # shellcheck source=scripts/lib/usage.sh
  source "$SCRIPT_DIR/lib/usage.sh"
  ob_usage "$0"
}
_die() { echo "ERROR: $*" >&2; exit 2; }

# _conf_bool KEY — "true" or "false" for a boolean setting, default false,
# with conf.sh's precedence (env OPENBEAST_<KEY>, then openbeast.conf, last
# assignment wins) and its _ob_bool reading (first token, `#comment` and
# quotes dropped, true|yes|1|on) — but without sourcing it.
_conf_bool() {
  local key="$1" ev="OPENBEAST_$1" conf="$REPO_DIR/openbeast.conf" raw="" tok rest
  raw="${!ev:-}"
  if [[ -z "$raw" && -f "$conf" ]]; then
    raw="$(grep -E "^[[:space:]]*${key}[[:space:]]*=" "$conf" 2>/dev/null | tail -n1 || true)"
    raw="${raw#*=}"
  fi
  read -r tok rest <<< "$raw" || true
  tok="${tok%%#*}"
  tok="${tok//[\"\']/}"
  case "$(printf '%s' "$tok" | tr 'A-Z' 'a-z')" in
    true|yes|1|on) echo true ;;
    *)             echo false ;;
  esac
}

# Device keys are checked by beast-gate and by nothing else: with the gate off,
# :8443 is the raw inference server, which ignores a bearer it was not started with. An
# enroll then hands out a key that gates nothing and a revoke "succeeds" while
# the laptop keeps working — so say so, on every command an operator runs
# believing it changes who may use the rig.
_warn_gate_off() {
  [[ "$(_conf_bool EDGE_GATE)" == "true" ]] && return 0
  {
    echo "WARNING: EDGE_GATE is not true — device keys are NOT enforced."
    echo "         :8443 points at the inference server itself, which never checks them:"
    echo "         a revoked or never-enrolled device still gets served."
    echo "         Set EDGE_GATE=true in openbeast.conf, restart"
    echo "         (./stop.sh && ./start.sh -d), then re-run ./scripts/setup-tailscale.sh."
    echo ""
  } >&2
}

# An `artifact` key not bound to a login (no --login) manages the pages of
# WHATEVER login the Tailscale-User-Login header names, and a process on the
# rig can set that header (docs/BEAST_ARTIFACT.md, review U003-1). Still
# accepted, so phones enrolled the old way keep working; said loudly instead.
# Reads the record as stored, so a rotate that kept an earlier binding is
# quiet. Never fails the command.
_warn_unbound_artifact() {
  [[ -f "$REGISTRY" ]] || return 0
  OB_REG="$REGISTRY" OB_ID="$1" python3 - <<'PY' >&2 || true
import json, os
try:
    with open(os.environ["OB_REG"], encoding="utf-8") as fh:
        doc = json.load(fh)
except (OSError, ValueError):
    raise SystemExit(0)
for d in doc.get("devices") or []:
    if not isinstance(d, dict) or d.get("id") != os.environ["OB_ID"]:
        continue
    scopes = d.get("scopes") if isinstance(d.get("scopes"), list) else []
    if "artifact" in scopes and not str(d.get("login") or "").strip():
        i = d["id"]
        print(f"WARNING: '{i}' carries the artifact scope but is not bound to a login.")
        print("         Its key manages the pages of whichever login a request's")
        print("         Tailscale-User-Login header names. Bind it (a new key):")
        print(f"           ./scripts/clients.sh rotate {i} --login <your-tailnet-login>")
        print("")
PY
}

# 32 random bytes, hex. Same idiom as scripts/setup-mcpo-keys.sh / lib/conf.sh:
# openssl when present, /dev/urandom via od otherwise (no openssl dependency).
genkey() {
  openssl rand -hex 32 2>/dev/null \
    || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'
}

# SHA-256 of stdin. Never takes the key on argv — argv is world-readable in ps.
_sha256_stdin() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 | awk '{print $1}'
  else
    python3 -c 'import sys,hashlib; sys.stdout.write(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())'
  fi
}

# Best-effort tailnet FQDN for the copy-paste client command. Read-only and
# fully optional — falls back to a placeholder when tailscale isn't around.
_rig_host() {
  local h=""
  h="$(tailscale status --json 2>/dev/null \
       | python3 -c 'import sys,json; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null)" || h=""
  [[ -n "$h" ]] || h="<rig-fqdn>"
  printf '%s\n' "$h"
}

_no_registry() {
  echo "No devices enrolled yet." >&2
  echo "  Enroll one:  ./scripts/clients.sh enroll <id> --label \"My laptop\"" >&2
}

_valid_id() {
  local re='^[a-z0-9][a-z0-9-]{0,30}$'
  [[ "$1" =~ $re ]]
}

# Scope names are compared byte-for-byte by consumers, so keep the alphabet
# narrow: a stray capital or space would silently never match a grant.
_valid_scope() {
  local re='^[a-z0-9][a-z0-9_-]{0,30}$'
  [[ "$1" =~ $re ]]
}

# --expires: whole days, 1..3650 (or `never` where lifting one makes sense).
_valid_expires() {
  # No leading zero: bash's [[ -ge ]] reads 010 as octal (8) and 08 as an
  # error, while the Python side would grant int("010") = 10 days.
  local re='^[1-9][0-9]{0,3}$'
  [[ "$1" =~ $re ]] && (( 10#$1 <= 3650 ))
}
_expirable() { case "$1" in chat|den|den-read) return 0 ;; *) return 1 ;; esac; }

# --class: the recommended den grant per kind of device (D6). The registry's
# Python half (CLASS_GRANTS, enforce_class) owns the rules; this only names
# them. macbook and mini are accepted as the everyday words for two classes.
_class_norm() {
  case "$1" in
    laptop|macbook) echo laptop ;;
    phone)          echo phone ;;
    server|mini)    echo server ;;
    *)              return 1 ;;
  esac
}
_class_says() {
  case "$1" in
    laptop) echo "den: start, type into and end terminals" ;;
    phone)  echo "den, expiring in 90 days at most; renew with: scope <id> add den --expires 90" ;;
    server) echo "den-read only: read terminals, never type; den is refused for this device" ;;
  esac
}

# A beast-den terminal is a shell the operator reaches from a phone. Nothing
# run inside one may print a key or widen a grant (docs/BEAST_DEN.md, gate 7).
_refuse_in_den() {
  if [[ -n "${OPENBEAST_DEN_TERMINAL:-}" ]]; then
    echo "ERROR: clients.sh $1 refuses inside a beast-den terminal (it prints key material or widens a grant)." >&2
    echo "       Run it in a local terminal on this host." >&2
    exit 2
  fi
}

_int_or_die() { # _int_or_die <value> <flag> <min>
  local re='^[0-9]+$'
  [[ "$1" =~ $re ]] || _die "$2 takes a non-negative integer (got: $1)"
  [[ "$1" -ge "$3" ]] || _die "$2 must be >= $3 (got: $1)"
}

# Every read-modify-write of the registry goes through this single Python
# program (stdlib only). Bash never parses or emits JSON. The write is atomic:
# a 0600 temp file in .run/ replaced over the live file, so a concurrently
# reading edge.py sees either the old or the new document, never a truncated
# one, and the key material never lands in a world-readable temp.
_registry_op() {
  OB_REG="$REGISTRY" python3 - <<'PY'
import datetime
import fcntl
import json
import os
import secrets
import sys
import tempfile

REG = os.environ["OB_REG"]
CMD = os.environ.get("OB_CMD", "")


def last_seen_of(dev):
    """Live last-seen, read from the gate's sidecar.

    beast-gate deliberately does NOT write clients.json (an unlocked
    read-modify-write on the data path could resurrect a revoked device, and
    rewriting it per request is needless disk churn). It records last-seen in
    .run/clients-lastseen.json instead, so this is a DISPLAY-ONLY overlay —
    without it the column reads "never" for every device forever, which is an
    affirmative false statement that feeds a revocation decision.
    """
    try:
        with open(os.path.join(os.path.dirname(REG), "clients-lastseen.json")) as fh:
            seen = json.load(fh) or {}
    except (OSError, ValueError):
        seen = {}
    # Valid JSON that is not an object (a list, a bare string) would make
    # .get() raise and take down `list`/`show` with a traceback.
    if not isinstance(seen, dict):
        seen = {}
    return seen.get(dev.get("id")) or dev.get("last_seen")


def prune_last_seen(dev_id):
    """Drop a removed id from the gate's last-seen sidecar.

    The sidecar is keyed by id, so without this a later `enroll` of the same
    id showed the PREVIOUS device's last use before the new key was ever
    presented. Best effort, atomic like the gate's own write.
    """
    path = os.path.join(os.path.dirname(REG), "clients-lastseen.json")
    try:
        with open(path) as fh:
            seen = json.load(fh)
    except (OSError, ValueError):
        return
    if not isinstance(seen, dict) or dev_id not in seen:
        return
    del seen[dev_id]
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path),
                               prefix=".lastseen-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(seen, fh)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def die(msg, code=2):
    sys.stderr.write("ERROR: %s\n" % msg)
    sys.exit(code)

def load():
    if not os.path.exists(REG):
        return {"version": 1, "devices": []}
    try:
        with open(REG, "r") as fh:
            doc = json.load(fh)
    except ValueError as exc:
        die("%s is not valid JSON (%s).\n       Refusing to touch it — fix or "
            "move it aside." % (REG, exc), 4)
    if not isinstance(doc, dict) or not isinstance(doc.get("devices"), list):
        die("%s has an unexpected shape (want {\"version\":1,\"devices\":[...]}).\n"
            "       Refusing to touch it." % REG, 4)
    doc.setdefault("version", 1)
    return doc

def lock():
    """Serialize every read-modify-write of the registry.

    load -> modify -> save is three steps, and the atomic replace only
    protects READERS. Two writers that overlap (a cron `revoke laptop` and a
    human `enroll phone`) each load the same document, and the later save
    puts its stale copy back — silently un-revoking the laptop. An exclusive
    flock on a sidecar (not on clients.json: save() replaces that inode)
    makes the second writer wait, then load the first one's result. Held
    until this process exits.
    """
    d = os.path.dirname(REG) or "."
    if not os.path.isdir(d):
        os.makedirs(d, 0o700)
    fd = os.open(REG + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd

def save(doc):
    d = os.path.dirname(REG) or "."
    if not os.path.isdir(d):
        os.makedirs(d, 0o700)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".clients.json.", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(doc, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, REG)          # atomic within the filesystem
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.chmod(REG, 0o600)
    # beast-gate's sticky "this rig has had a registry" marker (edge.py
    # ENROLLED_MARKER): with it, deleting or moving clients.json aside keeps
    # EDGE_ALLOW_ANON off instead of reopening the gate to the tailnet.
    try:
        os.close(os.open(os.path.join(d, "clients.enrolled"),
                         os.O_WRONLY | os.O_CREAT, 0o600))
    except OSError:
        pass

def find(doc, dev_id):
    for dev in doc["devices"]:
        if isinstance(dev, dict) and dev.get("id") == dev_id:
            return dev
    return None

def need(doc, dev_id):
    dev = find(doc, dev_id)
    if dev is None:
        die("no device with id '%s' (see: ./scripts/clients.sh list)" % dev_id, 3)
    return dev

def status(dev):
    return "REVOKED" if dev.get("revoked_at") else "active"

def scopes_of(dev):
    """A device's scope list, defensively: never None, never a non-string."""
    raw = dev.get("scopes")
    if not isinstance(raw, list):
        return []
    return [s for s in raw if isinstance(s, str) and s]

def parse_scopes(raw):
    """Comma-separated --scope values -> deduped list, order preserved."""
    out = []
    for item in (raw or "").split(","):
        item = item.strip()
        if item and item not in out:
            out.append(item)
    return out

# Scopes whose consumer (agents/chat_server.py _has_scope) honours an expiry.
EXPIRABLE = ("chat", "den", "den-read")

def expiry_in(days):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=int(days))
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")

def expiries_of(dev):
    raw = dev.get("scope_expires")
    return dict(raw) if isinstance(raw, dict) else {}

def set_expiries(dev, table):
    """Write scope_expires back, dropping entries for scopes it no longer has."""
    have = scopes_of(dev)
    table = {k: v for k, v in table.items() if k in have and v}
    if table:
        dev["scope_expires"] = table
    else:
        dev.pop("scope_expires", None)

# Device classes (docs/TAILNET_POLICY.md §3; beast-den D6): the recommended
# den grant per kind of device, and the limit that comes with it. Stored as
# `device_class` and enforced on every later enroll, rotate, scope or class.
CLASS_GRANTS = {"laptop": ("den",), "phone": ("den",), "server": ("den-read",)}
PHONE_MAX_DAYS = 90

def _parse_utc(raw):
    try:
        return datetime.datetime.strptime(str(raw), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None

def add_class_grants(dev, cls):
    have = scopes_of(dev)
    for name in CLASS_GRANTS.get(cls, ()):
        if name not in have:
            have.append(name)
    dev["scopes"] = have

def enforce_class(dev, table, days):
    """The class's limits, on the device's state AFTER this command.
    server: never `den` (a write key on the internet-facing host).
    phone: `den` always expires, at most PHONE_MAX_DAYS from now; a missing
    or longer expiry is brought down to that, `never` and a longer
    --expires are refused."""
    cls = dev.get("device_class")
    have = scopes_of(dev)
    if cls == "server" and "den" in have:
        die("'%s' is a server-class device: it gets den-read, never den (a den write\n"
            "       key on an always-on host is a shell for whoever reaches it).\n"
            "       Change its class first if you mean it: clients.sh class %s laptop"
            % (dev.get("id"), dev.get("id")))
    if cls == "phone" and "den" in have:
        if days == "never":
            die("'%s' is a phone: its den grant always expires (%d days at most)."
                % (dev.get("id"), PHONE_MAX_DAYS))
        if days and int(days) > PHONE_MAX_DAYS:
            die("'%s' is a phone: its den grant expires within %d days (asked: %s)."
                % (dev.get("id"), PHONE_MAX_DAYS, days))
        limit = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
                 + datetime.timedelta(days=PHONE_MAX_DAYS, minutes=5))
        cur = _parse_utc(table.get("den")) if table.get("den") else None
        if cur is None or cur > limit:
            table["den"] = expiry_in(PHONE_MAX_DAYS)
            sys.stderr.write("'%s' is a phone: its den grant expires at %s (UTC), %d days from now.\n"
                             % (dev.get("id"), table["den"], PHONE_MAX_DAYS))

def short(val, width):
    val = "-" if val in (None, "") else str(val)
    return val if len(val) <= width else val[: width - 1] + "…"

def stamp(val):
    if not val:
        return "never"
    val = str(val)
    return val[:16].replace("T", " ") if len(val) >= 16 else val

def redact(dev):
    """Public view of a device: hash prefix only, never the full digest."""
    out = {}
    for k, v in dev.items():
        if k == "key_sha256":
            out["key_sha256_prefix"] = (str(v)[:8] if v else None)
        else:
            out[k] = v
    out["status"] = "revoked" if dev.get("revoked_at") else "active"
    # Display-only overlay, same reason as list (see last_seen_of).
    out["last_seen"] = last_seen_of(dev)
    return out

# --- commands -----------------------------------------------------------
if CMD in ("enroll", "scope", "class", "revoke", "unrevoke", "remove", "max-tokens",
           "max-inflight"):
    _lock_fd = lock()

if CMD == "enroll":
    dev_id = os.environ["OB_ID"]
    doc = load()
    dev = find(doc, dev_id)
    force = os.environ.get("OB_FORCE") == "1"
    if dev is not None and not force:
        die("device '%s' is already enrolled.\n"
            "       Rotate its key instead:  ./scripts/clients.sh rotate %s"
            % (dev_id, dev_id), 3)
    # rotate re-checks here, under the lock: the shell's pre-check is unlocked,
    # and a `remove` racing in between must not turn a rotate into a fresh
    # enrollment of a brand-new live device.
    if dev is None and os.environ.get("OB_ROTATE") == "1":
        die("no device '%s' to rotate (it was removed meanwhile?).\n"
            "       ./scripts/clients.sh list          # see enrolled devices" % dev_id, 3)
    if dev is None:
        dev = {
            "id": dev_id,
            "label": os.environ.get("OB_LABEL") or dev_id,
            "key_sha256": os.environ["OB_HASH"],
            "enrolled_at": now(),
            "revoked_at": None,
            "slot": None,
            "rate_limit_per_min": None,
            "last_seen": None,
            # Always present on a fresh row (empty = no grants), so a
            # consumer can read the field instead of probing for it.
            "scopes": parse_scopes(os.environ.get("OB_SCOPES")),
            # Bound into the gate's device_uid: enrolled_at is one-second
            # resolution, so a scripted remove + enroll inside one second
            # would otherwise share a uid (limiter bucket, audit identity).
            "enroll_nonce": secrets.token_hex(8),
        }
        if dev_id.startswith("den-"):
            # beast-den M4: a den host's agent key takes at most one of the
            # pair's slots and a modest rate unless the operator said more.
            dev["max_inflight"] = 1
            dev["rate_limit_per_min"] = 30
        doc["devices"].append(dev)
        action = "enrolled"
    else:
        # Rotation: new key, everything else (enrolled_at, label, slot, rate,
        # last_seen, unknown future fields) survives untouched unless the
        # caller explicitly passed a new value.
        dev["key_sha256"] = os.environ["OB_HASH"]
        action = "rotated"
    if os.environ.get("OB_HAS_LABEL") == "1":
        dev["label"] = os.environ.get("OB_LABEL") or dev_id
    if os.environ.get("OB_HAS_SLOT") == "1":
        dev["slot"] = int(os.environ["OB_SLOT"])
    if os.environ.get("OB_HAS_RATE") == "1":
        dev["rate_limit_per_min"] = int(os.environ["OB_RATE"])
    if os.environ.get("OB_HAS_INFLIGHT") == "1":
        dev["max_inflight"] = int(os.environ["OB_INFLIGHT"])
    # On a rotate, --scope REPLACES the list (it is the only way to express
    # "these and no others"); without the flag the existing grants survive,
    # same as label/slot/rate.
    if os.environ.get("OB_HAS_SCOPES") == "1":
        dev["scopes"] = parse_scopes(os.environ.get("OB_SCOPES"))
    cls = os.environ.get("OB_CLASS", "")
    if cls:
        dev["device_class"] = cls
        add_class_grants(dev, cls)
    table = expiries_of(dev)
    days = os.environ.get("OB_EXPIRES", "")
    if days:
        for name in parse_scopes(os.environ.get("OB_SCOPES")) + list(CLASS_GRANTS.get(cls, ())):
            table[name] = expiry_in(days)
    enforce_class(dev, table, days)
    set_expiries(dev, table)
    if os.environ.get("OB_HAS_LOGIN") == "1":
        dev["login"] = os.environ.get("OB_LOGIN", "").strip().lower()
    save(doc)
    print(action)
    if action == "rotated" and dev.get("revoked_at"):
        sys.stderr.write(
            "WARNING: '%s' is REVOKED — the new key stays rejected until:\n"
            "         ./scripts/clients.sh unrevoke %s\n" % (dev_id, dev_id))

elif CMD == "list":
    doc = load()
    devices = [d for d in doc["devices"] if isinstance(d, dict)]
    if os.environ.get("OB_JSON") == "1":
        print(json.dumps({"version": doc.get("version", 1),
                          "devices": [redact(d) for d in devices]}, indent=2))
        sys.exit(0)
    if not devices:
        print("No devices enrolled yet.")
        print("  Enroll one:  ./scripts/clients.sh enroll <id> --label \"My laptop\"")
        sys.exit(0)
    fmt = "%-20s  %-22s  %-4s  %-14s  %-16s  %-16s  %s"
    # The stamps are stored and shown in UTC; say so, or a 16:40 read at
    # 09:40 local looks like a device from the future.
    print(fmt % ("ID", "LABEL", "SLOT", "SCOPES", "ENROLLED (UTC)",
                 "LAST-SEEN (UTC)", "STATUS"))
    print(fmt % ("-" * 20, "-" * 22, "----", "-" * 14, "-" * 16, "-" * 16, "------"))
    for dev in devices:
        print(fmt % (short(dev.get("id"), 20), short(dev.get("label"), 22),
                     short(dev.get("slot"), 4),
                     short(",".join(scopes_of(dev)), 14),
                     stamp(dev.get("enrolled_at")),
                     stamp(last_seen_of(dev)), status(dev)))
    revoked = sum(1 for d in devices if d.get("revoked_at"))
    print("")
    print("%d device(s): %d active, %d revoked."
          % (len(devices), len(devices) - revoked, revoked))

elif CMD == "show":
    doc = load()
    dev = need(doc, os.environ["OB_ID"])
    if os.environ.get("OB_JSON") == "1":
        print(json.dumps(redact(dev), indent=2))
        sys.exit(0)
    pub = redact(dev)
    prefix = pub.pop("key_sha256_prefix", None)
    order = ["id", "label", "status", "device_class", "slot", "rate_limit_per_min",
             "max_inflight", "max_tokens_default", "scopes", "enrolled_at", "revoked_at",
             "last_seen"]
    # `scopes` is printed even when the row predates the field. An operator
    # reading this to answer "may this device act on my rig?" must see the
    # answer, not the absence of a line they have to know to look for.
    pub.setdefault("scopes", [])
    keys = [k for k in order if k in pub] + [k for k in pub if k not in order]
    exp = expiries_of(dev)
    for k in keys:
        val = pub[k]
        if k == "scopes":
            _now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
            def _tag(s):
                if not exp.get(s):
                    return ""
                when = _parse_utc(exp[s])
                # beast-chat treats an unparsable expiry as already expired
                if when is None or when <= _now:
                    return " (EXPIRED %s)" % exp[s]
                return " (until %s)" % exp[s]
            val = ", ".join(s + _tag(s) for s in scopes_of(dev)) or None
        elif k == "scope_expires":
            continue
        print("  %-20s %s" % (k + ":", "-" if val is None else val))
    print("  %-20s %s… (sha256; the key itself is not stored)"
          % ("key:", prefix or "?"))

elif CMD == "scope":
    dev_id = os.environ["OB_ID"]
    action = os.environ["OB_ACTION"]
    name = os.environ["OB_SCOPE"]
    doc = load()
    dev = need(doc, dev_id)
    current = scopes_of(dev)
    table = expiries_of(dev)
    days = os.environ.get("OB_EXPIRES", "")
    had = name in current
    if action == "add":
        if had and not days:
            print("'%s' already has scope '%s' — nothing to do." % (dev_id, name))
            sys.exit(0)
        if name not in current:
            current.append(name)
        if days == "never":
            table.pop(name, None)
        elif days:
            table[name] = expiry_in(days)
    else:
        if name not in current:
            print("'%s' does not have scope '%s' — nothing to do." % (dev_id, name))
            sys.exit(0)
        current = [s for s in current if s != name]
        table.pop(name, None)
    dev["scopes"] = current
    if action == "add":
        enforce_class(dev, table, days)
    set_expiries(dev, table)
    save(doc)
    if action == "add" and had:
        print("Scope '%s' of '%s': %s." % (name, dev_id,
              ("expires at %s (UTC)" % table[name]) if table.get(name) else "no expiry"))
    else:
        print("%s scope '%s' %s '%s'. Scopes now: %s"
              % ("Granted" if action == "add" else "Removed", name,
                 "to" if action == "add" else "from", dev_id,
                 ", ".join(current) or "(none)"))
        if action == "add" and table.get(name):
            print("'%s' expires at %s (UTC)." % (name, table[name]))
    print("")
    print("Takes effect on the device's NEXT request — the consumer hot-reloads")
    print("this file, so no restart and no re-enrollment.")

elif CMD == "class":
    dev_id = os.environ["OB_ID"]
    cls = os.environ["OB_CLASS"]
    doc = load()
    dev = need(doc, dev_id)
    before = list(scopes_of(dev))
    if cls == "none":
        dev.pop("device_class", None)
    else:
        dev["device_class"] = cls
        add_class_grants(dev, cls)
    table = expiries_of(dev)
    enforce_class(dev, table, "")
    set_expiries(dev, table)
    save(doc)
    added = [s for s in scopes_of(dev) if s not in before]
    print("'%s' is now %s.%s Scopes: %s"
          % (dev_id, ("class " + cls) if cls != "none" else "without a class",
             (" Granted: %s." % ", ".join(added)) if added else "",
             ", ".join(scopes_of(dev)) or "(none)"))
    if table.get("den") and cls == "phone":
        print("'den' expires at %s (UTC)." % table["den"])
    print("")
    print("Takes effect on the device's NEXT request — no restart, no re-enrollment.")

elif CMD == "max-tokens":
    dev_id = os.environ["OB_ID"]
    raw = os.environ["OB_MAXTOK"]
    doc = load()
    dev = need(doc, dev_id)
    if raw == "default":
        dev.pop("max_tokens_default", None)
        what = "the gate's default (GATE_DEFAULT_MAX_TOKENS)"
    else:
        dev["max_tokens_default"] = int(raw)
        what = ("none: the gate never adds max_tokens for this device"
                if int(raw) == 0 else "max_tokens=%d" % int(raw))
    save(doc)
    print("'%s': requests that set no max_tokens / max_completion_tokens get %s."
          % (dev_id, what))
    print("")
    print("Takes effect on the device's NEXT request (the gate hot-reloads this")
    print("file): no restart, no key rotation. A request's own cap always wins.")

elif CMD == "max-inflight":
    dev_id = os.environ["OB_ID"]
    raw = os.environ["OB_INFLIGHT"]
    doc = load()
    dev = need(doc, dev_id)
    if raw == "default":
        if dev_id.startswith("den-"):
            # The gate reads only the field (edge.py device_max_inflight),
            # never the name: a den device's default is written out.
            dev["max_inflight"] = 1
            what = "1 (a den-* device's default)"
        else:
            dev.pop("max_inflight", None)
            what = "the gate's EDGE_MAX_INFLIGHT"
    else:
        dev["max_inflight"] = int(raw)
        what = "%d" % int(raw)
    save(doc)
    print("'%s': at most %s generation(s) in flight at once." % (dev_id, what))
    print("")
    print("Takes effect on the device's NEXT request (the gate hot-reloads this")
    print("file): no restart, no key rotation.")

elif CMD in ("revoke", "unrevoke"):
    dev_id = os.environ["OB_ID"]
    doc = load()
    dev = need(doc, dev_id)
    if CMD == "revoke":
        if dev.get("revoked_at"):
            print("'%s' was already revoked at %s — nothing to do."
                  % (dev_id, dev["revoked_at"]))
            sys.exit(0)
        dev["revoked_at"] = now()
        save(doc)
        print("Revoked '%s' at %s." % (dev_id, dev["revoked_at"]))
        print("")
        print("The device row stays in the registry for audit. Revocation takes")
        print("effect within the gate's hot-reload window — NO restart needed.")
    else:
        if not dev.get("revoked_at"):
            print("'%s' is already active — nothing to do." % dev_id)
            sys.exit(0)
        was = dev["revoked_at"]
        dev["revoked_at"] = None
        save(doc)
        print("Un-revoked '%s' (was revoked at %s). Its existing key works again."
              % (dev_id, was))

elif CMD == "remove":
    dev_id = os.environ["OB_ID"]
    doc = load()
    need(doc, dev_id)
    doc["devices"] = [d for d in doc["devices"]
                      if not (isinstance(d, dict) and d.get("id") == dev_id)]
    save(doc)
    prune_last_seen(dev_id)
    print("Removed '%s' from the registry." % dev_id)
    print("")
    print("Its audit row is GONE — past `last_seen` and enrollment history for")
    print("this device are unrecoverable. `revoke` keeps that trail; `remove`")
    print("does not. A future enroll of the same id starts a fresh history.")
    # An emptied registry is still a registry to beast-gate (edge.py
    # Registry.exists): EDGE_ALLOW_ANON stays ignored and every remote
    # caller — the removed device included — now gets 401. Say so, so an
    # operator who expected the anon opt-in back is not left guessing.
    if not doc["devices"] and os.environ.get("OB_ALLOW_ANON") == "true":
        sys.stderr.write(
            "\nNOTE: the registry is now EMPTY. beast-gate stays CLOSED: once a\n"
            "      registry has existed it ignores EDGE_ALLOW_ANON=true, so every\n"
            "      remote caller (including '%s') gets 401 until you enroll a\n"
            "      device: ./scripts/clients.sh enroll <id>\n" % dev_id)

else:
    die("internal: unknown OB_CMD '%s'" % CMD)
PY
}

# ---------------------------------------------------------------------------
cmd="${1:-list}"
if [[ $# -gt 0 ]]; then shift; fi

case "$cmd" in
  enroll|rotate|show|scope|class|unrevoke|max-tokens|max-inflight|remove) _refuse_in_den "$cmd" ;;
esac

case "$cmd" in
  enroll|rotate)
    dev_id="${1:-}"
    [[ -n "$dev_id" ]] || _die "usage: clients.sh $cmd <id> [--label \"text\"] [--slot N] [--rate N] [--scope NAME]"
    shift
    _valid_id "$dev_id" || _die "invalid id '$dev_id' — use [a-z0-9][a-z0-9-]{0,30} (e.g. laptop-air)"
    label=""; slot=""; rate=""; scopes=""; inflight=""
    has_label=0; has_slot=0; has_rate=0; has_scopes=0; has_inflight=0
    login=""; has_login=0
    expires=""
    dev_class=""
    force=0
    rotate=0
    # rotate implies --force, but ALSO requires the device to already exist:
    # rotating a mistyped id must fail loudly, not silently enroll a brand-new
    # live device while the key the operator meant to rotate stays valid.
    # The check here is unlocked and only gives the early friendly message;
    # OB_ROTATE=1 makes the locked enroll refuse again if the device is gone.
    if [[ "$cmd" == "rotate" ]]; then
      force=1
      rotate=1
      _exists=0
      if [[ -f "$REGISTRY" ]]; then
        _exists="$(OB_ID="$dev_id" python3 -c '
import json, os, sys
try:
    doc = json.load(open(sys.argv[1]))
except Exception:
    print(0); raise SystemExit
print(int(any(isinstance(d, dict) and d.get("id") == os.environ["OB_ID"]
              for d in doc.get("devices", []))))' "$REGISTRY" 2>/dev/null || echo 0)"
      fi
      if [[ "$_exists" != "1" ]]; then
        echo "ERROR: no device '$dev_id' to rotate." >&2
        echo "       ./scripts/clients.sh list          # see enrolled devices" >&2
        echo "       ./scripts/clients.sh enroll $dev_id  # if you meant to add it" >&2
        exit 3
      fi
    fi
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --label)   label="${2:-}"; [[ $# -ge 2 ]] || _die "--label needs a value"; has_label=1; shift 2 ;;
        --label=*) label="${1#*=}"; has_label=1; shift ;;
        --slot)    [[ $# -ge 2 ]] || _die "--slot needs a value"; slot="$2"; has_slot=1; shift 2 ;;
        --slot=*)  slot="${1#*=}"; has_slot=1; shift ;;
        --rate)    [[ $# -ge 2 ]] || _die "--rate needs a value"; rate="$2"; has_rate=1; shift 2 ;;
        --rate=*)  rate="${1#*=}"; has_rate=1; shift ;;
        --max-inflight)   [[ $# -ge 2 ]] || _die "--max-inflight needs a value"; inflight="$2"; has_inflight=1; shift 2 ;;
        --max-inflight=*) inflight="${1#*=}"; has_inflight=1; shift ;;
        # Repeatable: --scope chat --scope admin. Accumulated as a comma-
        # separated string because bash 3.2 cannot export an array.
        --scope)   [[ $# -ge 2 ]] || _die "--scope needs a value"
                   _valid_scope "$2" || _die "invalid scope '$2' — use [a-z0-9][a-z0-9_-]{0,30} (e.g. chat)"
                   scopes="${scopes:+$scopes,}$2"; has_scopes=1; shift 2 ;;
        --scope=*) _scope_val="${1#*=}"
                   _valid_scope "$_scope_val" || _die "invalid scope '$_scope_val' — use [a-z0-9][a-z0-9_-]{0,30} (e.g. chat)"
                   scopes="${scopes:+$scopes,}$_scope_val"; has_scopes=1; shift ;;
        # The tailnet login this key answers for (beast-artifact: a bound key
        # is refused under any other login, and only a bound key carries
        # that login's admin power). Stored lowercased in `login`.
        --login)   [[ $# -ge 2 && -n "${2:-}" ]] || _die "--login needs a value"
                   login="$2"; has_login=1; shift 2 ;;
        --login=*) login="${1#*=}"; [[ -n "$login" ]] || _die "--login needs a value"
                   has_login=1; shift ;;
        --expires) [[ $# -ge 2 ]] || _die "--expires needs a number of days"
                   expires="$2"; shift 2 ;;
        --expires=*) expires="${1#*=}"; shift ;;
        --class)   [[ $# -ge 2 ]] || _die "--class needs a value (laptop, phone or server)"
                   dev_class="$2"; shift 2 ;;
        --class=*) dev_class="${1#*=}"; shift ;;
        --force)   force=1; shift ;;
        *)         _die "unknown option for $cmd: $1" ;;
      esac
    done
    if [[ -n "$dev_class" ]]; then
      dev_class="$(_class_norm "$dev_class")" \
        || _die "--class takes laptop (or macbook), phone, or server (or mini)"
    fi
    if [[ -n "$expires" ]]; then
      _valid_expires "$expires" || _die "--expires takes whole days, 1 to 3650 (got: $expires)"
      [[ $has_scopes -eq 1 || -n "$dev_class" ]] || _die "--expires applies to the scopes of this command: add --scope den (or chat, den-read)"
      _old_ifs="$IFS"; IFS=','
      for _s in $scopes; do
        _expirable "$_s" || { IFS="$_old_ifs"; _die "--expires: scope '$_s' cannot carry an expiry (only chat, den and den-read: beast-chat checks them; other consumers would ignore it)"; }
      done
      IFS="$_old_ifs"
    fi
    if [[ $has_slot -eq 1 ]]; then _int_or_die "$slot" --slot 0; fi
    if [[ $has_rate -eq 1 ]]; then _int_or_die "$rate" --rate 1; fi
    if [[ $has_inflight -eq 1 ]]; then _int_or_die "$inflight" --max-inflight 1; fi

    # .run/ may not exist on a stack that has never started. 0700: the registry
    # is key-adjacent material, and the temp file lives here mid-write.
    [[ -d "$RUN_DIR" ]] || (umask 077; mkdir -p "$RUN_DIR")

    key="$(genkey)"
    key_hash="$(printf '%s' "$key" | _sha256_stdin)"
    [[ ${#key} -eq 64 && ${#key_hash} -eq 64 ]] || _die "key generation failed (no openssl and no readable /dev/urandom?)"

    # The plaintext key is passed to nothing: only its hash crosses into Python.
    action="$(OB_CMD=enroll OB_ID="$dev_id" OB_LABEL="$label" OB_HASH="$key_hash" \
              OB_SLOT="$slot" OB_RATE="$rate" OB_FORCE="$force" OB_SCOPES="$scopes" \
              OB_HAS_LABEL="$has_label" OB_HAS_SLOT="$has_slot" OB_HAS_RATE="$has_rate" \
              OB_HAS_SCOPES="$has_scopes" OB_LOGIN="$login" OB_HAS_LOGIN="$has_login" \
              OB_EXPIRES="$expires" OB_INFLIGHT="$inflight" OB_HAS_INFLIGHT="$has_inflight" \
              OB_CLASS="$dev_class" OB_ROTATE="$rotate" _registry_op)"

    echo ""
    if [[ "$action" == "rotated" ]]; then
      echo "Rotated the key for '$dev_id'. Its PREVIOUS key stops working within"
      echo "the gate's hot-reload window."
    else
      echo "Enrolled '$dev_id'."
    fi
    if [[ -n "$scopes" ]]; then
      echo "Scopes: $scopes"
    fi
    if [[ -n "$dev_class" ]]; then
      echo "Class: $dev_class ($(_class_says "$dev_class"))"
    fi
    if [[ -n "$expires" ]]; then
      echo "Those scopes expire in $expires day(s) (see: ./scripts/clients.sh show $dev_id)."
    fi
    echo ""
    echo "  ┌─ copy this now — it is NOT recoverable ──────────────────────────"
    echo "  │  $key"
    echo "  └──────────────────────────────────────────────────────────────────"
    echo ""
    echo "  Only its SHA-256 is stored (.run/clients.json). Nothing on this rig"
    echo "  can print it again — lose it and you rotate."
    echo ""
    # --api-key-stdin, not `--api-key <key>`: a key on the command line sits
    # in the client's shell history and in /proc/<pid>/cmdline, which every
    # local uid can read while setup-client.sh runs.
    echo "  On the client device, run (and paste the key above when prompted):"
    echo "    ./scripts/setup-client.sh --host $(_rig_host) --api-key-stdin"
    echo ""
    _warn_unbound_artifact "$dev_id"
    _warn_gate_off
    ;;

  list)
    json=0
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --json) json=1; shift ;;
        *)      _die "unknown option for list: $1" ;;
      esac
    done
    if [[ ! -f "$REGISTRY" ]] && [[ $json -eq 0 ]]; then
      _no_registry
      exit 0
    fi
    OB_CMD=list OB_JSON="$json" _registry_op
    ;;

  show)
    dev_id="${1:-}"
    [[ -n "$dev_id" ]] || _die "usage: clients.sh show <id> [--json]"
    shift
    json=0
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --json) json=1; shift ;;
        *)      _die "unknown option for show: $1" ;;
      esac
    done
    if [[ ! -f "$REGISTRY" ]]; then _no_registry; exit 1; fi
    OB_CMD=show OB_ID="$dev_id" OB_JSON="$json" _registry_op
    ;;

  scope)
    dev_id="${1:-}"
    action="${2:-}"
    scope_name="${3:-}"
    [[ -n "$dev_id" && -n "$action" && -n "$scope_name" ]] \
      || _die "usage: clients.sh scope <id> add|remove <name> [--expires DAYS|never]"
    shift 3
    expires=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --expires)   [[ $# -ge 2 ]] || _die "--expires needs a number of days (or never)"
                     expires="$2"; shift 2 ;;
        --expires=*) expires="${1#*=}"; shift ;;
        *)           _die "unknown option for scope: $1" ;;
      esac
    done
    case "$action" in
      add|remove) ;;
      *) _die "scope action must be 'add' or 'remove' (got: $action)" ;;
    esac
    _valid_scope "$scope_name" || _die "invalid scope '$scope_name' — use [a-z0-9][a-z0-9_-]{0,30} (e.g. chat)"
    if [[ -n "$expires" ]]; then
      [[ "$action" == add ]] || _die "--expires goes with 'add'"
      [[ "$expires" == never ]] || _valid_expires "$expires" \
        || _die "--expires takes whole days, 1 to 3650, or never (got: $expires)"
      _expirable "$scope_name" \
        || _die "--expires: scope '$scope_name' cannot carry an expiry (only chat, den and den-read)"
    fi
    if [[ ! -f "$REGISTRY" ]]; then _no_registry; exit 1; fi
    OB_CMD=scope OB_ID="$dev_id" OB_ACTION="$action" OB_SCOPE="$scope_name" \
      OB_EXPIRES="$expires" _registry_op
    if [[ "$action" == add && "$scope_name" == artifact ]]; then
      _warn_unbound_artifact "$dev_id"
    fi
    ;;

  class)
    dev_id="${1:-}"
    cls="${2:-}"
    [[ -n "$dev_id" && -n "$cls" ]] || _die "usage: clients.sh class <id> laptop|phone|server|none"
    shift 2
    [[ $# -eq 0 ]] || _die "unknown option for class: $1"
    if [[ "$cls" != none ]]; then
      cls="$(_class_norm "$cls")" || _die "class takes laptop (or macbook), phone, server (or mini), or none"
    fi
    if [[ ! -f "$REGISTRY" ]]; then _no_registry; exit 1; fi
    OB_CMD=class OB_ID="$dev_id" OB_CLASS="$cls" _registry_op
    ;;

  max-tokens)
    dev_id="${1:-}"
    val="${2:-}"
    [[ -n "$dev_id" && -n "$val" ]] || _die "usage: clients.sh max-tokens <id> N|0|default"
    shift 2
    [[ $# -eq 0 ]] || _die "unknown option for max-tokens: $1"
    [[ "$val" == default ]] || _int_or_die "$val" max-tokens 0
    if [[ ! -f "$REGISTRY" ]]; then _no_registry; exit 1; fi
    OB_CMD=max-tokens OB_ID="$dev_id" OB_MAXTOK="$val" _registry_op
    ;;

  max-inflight)
    dev_id="${1:-}"
    val="${2:-}"
    [[ -n "$dev_id" && -n "$val" ]] || _die "usage: clients.sh max-inflight <id> N|default"
    shift 2
    [[ $# -eq 0 ]] || _die "unknown option for max-inflight: $1"
    [[ "$val" == default ]] || _int_or_die "$val" max-inflight 1
    if [[ ! -f "$REGISTRY" ]]; then _no_registry; exit 1; fi
    OB_CMD=max-inflight OB_ID="$dev_id" OB_INFLIGHT="$val" _registry_op
    ;;

  revoke|unrevoke)
    dev_id="${1:-}"
    [[ -n "$dev_id" ]] || _die "usage: clients.sh $cmd <id>"
    shift
    [[ $# -eq 0 ]] || _die "unknown option for $cmd: $1"
    if [[ ! -f "$REGISTRY" ]]; then _no_registry; exit 1; fi
    OB_CMD="$cmd" OB_ID="$dev_id" _registry_op
    if [[ "$cmd" == "revoke" ]]; then echo ""; _warn_gate_off; fi
    ;;

  remove)
    dev_id="${1:-}"
    [[ -n "$dev_id" ]] || _die "usage: clients.sh remove <id> --yes"
    shift
    yes=0
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --yes) yes=1; shift ;;
        *)     _die "unknown option for remove: $1" ;;
      esac
    done
    if [[ ! -f "$REGISTRY" ]]; then _no_registry; exit 1; fi
    if [[ $yes -ne 1 ]]; then
      echo "Refusing: 'remove' hard-deletes '$dev_id' and DESTROYS its audit trail" >&2
      echo "(enrollment time, last-seen, the hash that ties past requests to it)." >&2
      echo "" >&2
      echo "  Cut the device off and keep the history:  ./scripts/clients.sh revoke $dev_id" >&2
      echo "  Really delete the row:                    ./scripts/clients.sh remove $dev_id --yes" >&2
      exit 2
    fi
    OB_CMD=remove OB_ID="$dev_id" OB_ALLOW_ANON="$(_conf_bool EDGE_ALLOW_ANON)" _registry_op
    ;;

  -h|--help|help) _usage ;;
  *) echo "Unknown command: $cmd" >&2; echo "" >&2; _usage >&2; exit 2 ;;
esac
