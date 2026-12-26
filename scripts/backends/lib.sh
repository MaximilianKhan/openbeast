#!/bin/bash
# Shared helpers for the DGX Spark launch scaffolds (scripts/backends/*/
# spark-node.sh). Sourced, never executed. These run ON A SPARK, not on the
# rig, and deliberately depend on nothing else in the repo: a Spark may hold
# only a copy of scripts/backends/.
#
# Settings resolve: command-line flag > environment variable > spark.env >
# default. spark.env is PARSED, never sourced — it holds an API-key path and
# network settings, and executing it would make every line code.

# _sp_env_value <file> <KEY> — the last KEY=... in <file>, unquoted.
_sp_env_value() {
  local file="$1" key="$2" line v
  [[ -f "$file" ]] || return 1
  line="$(grep -E "^[[:space:]]*${key}[[:space:]]*=" "$file" 2>/dev/null | tail -n1 || true)"
  [[ -n "$line" ]] || return 1
  v="${line#*=}"
  v="${v#"${v%%[![:space:]]*}"}"
  if [[ "$v" == \"*\"* ]]; then
    v="${v#\"}"; v="${v%%\"*}"
  elif [[ "$v" == \'*\'* ]]; then
    v="${v#\'}"; v="${v%%\'*}"
  else
    v="${v%%[[:space:]]#*}"        # `value   # comment`
    v="${v%"${v##*[![:space:]]}"}"
  fi
  printf '%s\n' "$v"
}

# sp_den_drain <reason> — beast-den M4 (docs/BEAST_DEN.md §15): end THIS host's den
# terminals before a rank starts here, so every Spark drains itself (beast-spark's
# own drain reaches only the head). scripts/den-spark.sh drain --hook: a no-op when
# the den is off or this copy has no den (only scripts/backends/ here); never fails
# the launch. SP_DEN_SPARK is the test seam.
sp_den_drain() {
  local d="${SP_DEN_SPARK:-$(dirname "${BASH_SOURCE[0]}")/../den-spark.sh}"
  [[ -f "$d" ]] || return 0
  bash "$d" drain --hook --reason "$1" </dev/null || true
}

# sp_load <env-file> <KEY>... — set each KEY from the environment, else the
# file, leaving it empty when neither has it.
sp_load() {
  local file="$1" key v; shift
  for key in "$@"; do
    if [[ -n "${!key:-}" ]]; then
      continue
    fi
    v="$(_sp_env_value "$file" "$key" || true)"
    # shellcheck disable=SC2088  # matching a literal ~
    case "$v" in "~") v="$HOME" ;; "~/"*) v="$HOME/${v#\~/}" ;; esac
    printf -v "$key" '%s' "$v"
  done
}

SP_ERRORS=0
sp_need() {   # sp_need <VAR> <why> — record a missing required setting
  if [[ -z "${!1:-}" ]]; then
    echo "Error: $1 is not set — $2" >&2
    SP_ERRORS=$((SP_ERRORS + 1))
  fi
}
sp_err() { echo "Error: $*" >&2; SP_ERRORS=$((SP_ERRORS + 1)); }
# sp_need_arg "$@" — before `shift 2` on a value flag: a flag given last is a
# usage error with a message, not a silent exit 1 from `shift 2` failing under
# set -e. An empty value is left to the flag's own check (--rank "" names the
# rank rule).
sp_need_arg() { [[ $# -ge 2 ]] || { echo "Error: $1 needs a value (see --help)" >&2; exit 2; }; }

sp_is_true() { case "$(printf '%s' "${1:-}" | tr 'A-Z' 'a-z')" in true|yes|1|on) return 0 ;; esac; return 1; }

# sp_image <image> <digest> <print-mode 0|1> [<image-id>] — sets SP_IMAGE_REF,
# the reference to run (a global, not stdout: sp_err must count in THIS shell).
# A real run requires a pin. Two kinds:
#   <image-id>  (*_IMAGE_ID) the local image ID, sha256 of the image config
#               (which names every layer). It survives docker save | load,
#               so it is the pin for an offline cluster fed by
#               spark-cluster.sh sync-image; the run is by ID, which docker
#               never pulls, and a real run first checks the ID is present.
#   <digest>    (*_IMAGE_DIGEST) the registry RepoDigest. docker load does
#               NOT restore it (classic overlay2 store), so on a node that
#               loaded the image, IMAGE@DIGEST misses locally and docker
#               tries to pull.
# The ID wins when both are set. --print shows the tag with a warning.
sp_image() {
  local image="$1" digest="$2" printing="$3" id="${4:-}" have
  SP_IMAGE_REF="$image"
  if [[ -n "$id" ]]; then
    if [[ ! "$id" =~ ^sha256:[0-9a-f]{64}$ ]]; then
      sp_err "image ID '$id' is not sha256:<64 hex> (docker image inspect -f '{{.Id}}' $image)"
      return 0
    fi
    SP_IMAGE_REF="$id"
    if [[ "$printing" -ne 1 ]]; then
      have="$(docker image inspect -f '{{.Id}}' "$id" 2>/dev/null || true)"
      [[ "$have" == "$id" ]] || sp_err "image $id ($image) is not on this node — docker load it, or run spark-cluster.sh sync-image $image on the head"
    fi
  elif [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    SP_IMAGE_REF="$image@$digest"
  elif [[ "$printing" -eq 1 ]]; then
    echo "Warning: no image digest pinned (placeholder '$digest') — showing the tag only; a real run refuses this." >&2
  else
    sp_err "image digest is not pinned ('$digest'): docker pull $image, then paste the sha256 from docker inspect --format '{{index .RepoDigests 0}}' $image into *_IMAGE_DIGEST — or, for an image that arrived by docker load (no RepoDigest), its docker image inspect -f '{{.Id}}' into *_IMAGE_ID"
  fi
}

# sp_bind_class <host> — how the socket layer reads a bind host: unspecified
# (every interface), loopback, address (a specific address or a name) or
# malformed. Normalised first — brackets stripped, legacy IPv4 spellings
# expanded — so '0', '::0', '[::0]' and 0:0:0:0:0:0:0:0 are the wildcard they
# bind, not a "specific address" that slips past a literal match.
sp_bind_class() {
  python3 - "$1" <<'PY'
import ipaddress, socket, sys
h = sys.argv[1]
if any(c.isspace() for c in h):
    print("malformed"); sys.exit()
if h.startswith("[") and h.endswith("]"):
    h = h[1:-1]
if h == "":
    print("unspecified"); sys.exit()
if h.lower() in ("localhost", "localhost."):
    print("loopback"); sys.exit()
ip = None
try:
    ip = ipaddress.ip_address(h.split("%", 1)[0])
except ValueError:
    try:
        ip = ipaddress.IPv4Address(socket.inet_aton(h))   # '0', '0x0', '127.1', ...
    except OSError:
        pass
if ip is None:
    print("address"); sys.exit()
if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
    ip = ip.ipv4_mapped
print("unspecified" if ip.is_unspecified else "loopback" if ip.is_loopback else "address")
PY
}

# sp_check_bind <host> [keyless 0|1] — rank 0's HTTP bind. Never a wildcard
# unless the operator acknowledged it (vLLM /health + /metrics are open even
# with a key). A server with NO API key (TensorFold's container engine, or
# SPARK_NO_API_KEY=true) binds loopback only — 127.0.0.1 behind beast-gate —
# unless SPARK_ALLOW_KEYLESS_BIND=true says someone firewalls it.
sp_check_bind() {
  local host="$1" keyless="${2:-0}" cls
  cls="$(sp_bind_class "$host")"
  case "$cls" in
    malformed)
      sp_err "SPARK_SERVE_HOST='$host' contains whitespace — one address, e.g. 127.0.0.1" ;;
    unspecified)
      if ! sp_is_true "${SPARK_ALLOW_WILDCARD_BIND:-}"; then
        sp_err "SPARK_SERVE_HOST='$host' binds every interface — use 127.0.0.1 behind beast-gate, or (for a server with an API key) this Spark's tailnet or private-LAN address. A wildcard needs SPARK_ALLOW_WILDCARD_BIND=true and your own firewall"
      fi ;;
  esac
  if [[ "$keyless" == 1 && "$cls" != loopback && "$cls" != malformed ]] \
     && ! sp_is_true "${SPARK_ALLOW_KEYLESS_BIND:-}"; then
    sp_err "SPARK_SERVE_HOST='$host' is not loopback, and this server has NO API key: anything that reaches it gets unauthenticated generations. Use 127.0.0.1 behind beast-gate (docs/SPARK_HYDRA.md), or set SPARK_ALLOW_KEYLESS_BIND=true and firewall it yourself"
  fi
}

# sp_check_guarded_port <port> — on a Spark where spark-guard is installed,
# a rendezvous port (and its +1, the second line each rank keeps to rank 0)
# must be one the installed ruleset drops off the fabric. spark-guard runs
# separately under sudo and reads master ports only from spark.env, so a port
# moved through the environment or another --env file would otherwise listen
# unauthenticated on every interface, past the guard. No guard installed: no
# check (the launcher's own "firewall it" note stands).
sp_check_guarded_port() {
  local port="$1" rules="${SPARK_GUARD_RULES:-/etc/openbeast/spark-guard.nft}"
  local line r lo hi p ok missing=""
  [[ "$port" =~ ^[0-9]+$ && -r "$rules" ]] || return 0
  # (a --peer install appends "   LAN peers: ..." to the same header line)
  line="$(sed -n 's/^# fabric:.*guarded TCP:[[:space:]]*//p' "$rules" | head -n1 | sed 's/[[:space:]]*LAN peers:.*//')"
  [[ -n "$line" ]] || return 0
  for p in "$port" "$((10#$port + 1))"; do
    ok=0
    for r in $line; do
      [[ "$r" =~ ^[0-9]+(-[0-9]+)?$ ]] || continue
      lo="${r%-*}"; hi="${r#*-}"
      if (( p >= lo && p <= hi )); then ok=1; break; fi
    done
    [[ $ok -eq 1 ]] || missing+="${missing:+ }$p"
  done
  [[ -z "$missing" ]] && return 0
  sp_err "rendezvous port(s) $missing not guarded by spark-guard ($rules guards: $line) — rank 0 binds them on every interface with no authentication. spark-guard reads master ports only from spark.env: set the port there and re-run sudo scripts/backends/spark-guard.sh (or add it by hand: --port $port --port $((10#$port + 1)))"
}

# sp_check_secret_file <path> — exists, a regular file, owned by us, and not
# readable by group/other.
sp_check_secret_file() {
  local f="$1" mode owner
  if [[ ! -f "$f" ]]; then
    sp_err "API key file '$f' does not exist (create it: (umask 077; openssl rand -hex 32 > '$f'))"
    return 0
  fi
  mode="$(stat -c '%a' "$f" 2>/dev/null || stat -f '%Lp' "$f" 2>/dev/null || echo "")"
  owner="$(stat -c '%u' "$f" 2>/dev/null || stat -f '%u' "$f" 2>/dev/null || echo "")"
  if [[ -z "$mode" || "${mode: -2}" != "00" ]]; then
    sp_err "API key file '$f' is mode ${mode:-?} — chmod 600 it"
  fi
  if [[ -n "$owner" && "$owner" != "$(id -u)" ]]; then
    sp_err "API key file '$f' is not owned by $(id -un)"
  fi
  if [[ ! -s "$f" ]]; then
    sp_err "API key file '$f' is empty"
  fi
}

# ── Ranks: one GPU per Spark, so TENSOR_PARALLEL_SIZE N = N Sparks = ranks
# 0..N-1. Rank 0 serves HTTP; every other rank is a headless worker.
# sp_rank_syntax <rank> — a plain decimal 0..99 (no sign, no leading zero).
# Checked before the profile is read (--stop needs only the unit name).
sp_rank_syntax() { [[ "$1" =~ ^(0|[1-9][0-9]?)$ ]]; }

# sp_check_rank <rank> <tp> — the profile's TP has this rank. Returns 1 when
# TP itself is not 1..8 (nothing after can do arithmetic on it); a rank
# outside 0..TP-1 is counted with sp_err like any other refusal.
sp_check_rank() {
  local rank="$1" tp="$2"
  if [[ ! "$tp" =~ ^[1-8]$ ]]; then
    echo "Error: profile '${PF_PROFILE_NAME:-?}' is TENSOR_PARALLEL_SIZE='$tp' — 1..8 (one rank per Spark)" >&2
    return 1
  fi
  if [[ "$tp" == 1 && "$rank" != 0 ]]; then
    sp_err "profile '$PF_PROFILE_NAME' is TENSOR_PARALLEL_SIZE=1: it runs on ONE Spark — start --rank 0 only"
  elif (( rank >= tp )); then
    sp_err "profile '$PF_PROFILE_NAME' is TENSOR_PARALLEL_SIZE=$tp: its ranks are 0..$((tp - 1)), one per Spark — there is no --rank $rank"
  fi
}

# sp_workers <tp> — "rank 1" for TP 2, "ranks 1..N-1" above: the workers,
# for messages.
sp_workers() { if [[ "$1" == 2 ]]; then echo "rank 1"; else echo "ranks 1..$(($1 - 1))"; fi; }

# sp_print_cmd <argv...> — the exact command, shell-quoted, one line.
sp_print_cmd() {
  local out="" a
  for a in "$@"; do out+="$(printf '%q' "$a") "; done
  printf '%s\n' "${out% }"
}

# ── Model profiles (scripts/backends/models/<name>.env) ─────────────────────
# Every per-model fact lives in a profile; the launchers know no model. The
# profile is validated and resolved by pylib/obprofile.py (parsed, never
# sourced) and handed back as NUL-separated KEY/VALUE pairs, so no value is
# ever evaluated by this shell.
SP_PYLIB="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/pylib"

# sp_profile_load <name|path> <backend> — sets PF_<KEY> for every profile key
# and the PF_EXTRA and PF_RANK_ENV arrays (PF_RANK_ENV: "<model_type>:<NAME>=<value>",
# from TENSORFOLD_RANK_ENV). Returns 1 (messages on stderr) on any refusal.
sp_profile_load() {
  local spec="$1" backend="$2" tmp k v
  PF_EXTRA=() PF_RANK_ENV=()
  tmp="$(mktemp "${TMPDIR:-/tmp}/obprofile.XXXXXX")"
  if ! python3 "$SP_PYLIB/obprofile.py" resolve "$spec" --backend "$backend" > "$tmp"; then
    rm -f "$tmp"
    return 1
  fi
  while IFS= read -r -d '' k && IFS= read -r -d '' v; do
    if [[ "$k" == EXTRA_ARG ]]; then
      PF_EXTRA+=("$v")
    elif [[ "$k" == RANK_ENV ]]; then
      PF_RANK_ENV+=("$v")
    elif [[ "$k" =~ ^[A-Z][A-Z0-9_]*$ ]]; then
      printf -v "PF_$k" '%s' "$v"
    fi
  done < "$tmp"
  rm -f "$tmp"
}

# sp_profile_locate <profile> <models-dir> — the fetched, size-checked dirs.
# Sets SP_MODEL_DIR / SP_DRAFTER_DIR (empty when absent) and SP_LOCATE_RC:
# 0 = present and matching the lock, 3 = not fetched, other = mismatch.
sp_profile_locate() {
  local spec="$1" mdir="$2" out k line
  SP_MODEL_DIR="" SP_DRAFTER_DIR="" SP_LOCATE_RC=0
  out="$(python3 "$SP_PYLIB/model_fetch.py" --profile "$spec" --locate ${mdir:+--models-dir "$mdir"})" || SP_LOCATE_RC=$?
  while IFS=$'\t' read -r k line; do
    case "$k" in
      model)   SP_MODEL_DIR="$line" ;;
      drafter) SP_DRAFTER_DIR="$line" ;;
    esac
  done <<< "$out"
}

# sp_backends_hub_env <backends-dir> [args...] — export the Hub / storage
# settings the python helpers read (HF_ENDPOINT, HF_TOKEN_FILE, MODELS_DIR,
# OFFLINE) from the environment, else spark.env (or --env FILE in args), else
# — for OFFLINE only — the rig's openbeast.conf. Values are exported by name;
# the token itself is only ever read from its file, by python.
sp_backends_hub_env() {
  local here="$1" env_file="" conf k; shift
  while [[ $# -gt 0 ]]; do
    [[ "$1" == --env ]] && env_file="${2:-}"
    shift
  done
  env_file="${env_file:-${SPARK_ENV:-$here/spark.env}}"
  sp_load "$env_file" HF_ENDPOINT HF_TOKEN_FILE MODELS_DIR OFFLINE
  conf="$here/../../openbeast.conf"
  if [[ -z "${OFFLINE:-}" && -z "${OPENBEAST_OFFLINE:-}" && -f "$conf" ]]; then
    OFFLINE="$(_sp_env_value "$conf" OFFLINE || true)"
  fi
  for k in HF_ENDPOINT HF_TOKEN_FILE MODELS_DIR OFFLINE; do
    if [[ -n "${!k:-}" ]]; then export "${k?}"; fi
  done
}

# Model settings that used to live in spark.env. Say so instead of silently
# ignoring a file written for the old layout.
sp_warn_legacy_model_keys() {
  local file="$1" key found=()
  [[ -f "$file" ]] || return 0
  for key in MODEL SERVED_MODEL_NAME MAX_MODEL_LEN GPU_MEMORY_UTILIZATION TENSOR_PARALLEL_SIZE \
             MAX_NUM_SEQS REASONING_PARSER TOOL_CALL_PARSER SPECULATIVE_CONFIG VLLM_EXTRA_ARGS \
             TENSORFOLD_CKPT TENSORFOLD_NAME TENSORFOLD_PARALLEL TENSORFOLD_CONTEXT; do
    if grep -qE "^[[:space:]]*${key}[[:space:]]*=[[:space:]]*[^[:space:]#]" "$file" 2>/dev/null; then
      found+=("$key")
    fi
  done
  if [[ ${#found[@]} -gt 0 ]]; then
    echo "Warning: $file still sets ${found[*]} — model settings now live in a profile (scripts/backends/models/<name>.env, --profile); these lines are IGNORED." >&2
  fi
}
