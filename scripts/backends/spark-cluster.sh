#!/bin/bash
# Run a DGX Spark cluster of 1 to 8 nodes from its head (rank 0).
# docs/SPARK_HYDRA.md ("Scaling: 1 to 8 Sparks")
#
#   scripts/backends/spark-cluster.sh check                      every node: reachable, aarch64 + GB10, docker, NCCL, same
#                                                                checkout as rank 0, fabric pairing + SPARK_HEAD_IP reach;
#                                                                free memory and disk are shown, not judged
#   scripts/backends/spark-cluster.sh sync-weights --profile NAME   head -> workers over the fabric (model + drafter), verified vs the HEAD's lock; SYNC_STREAMS=N parallel rsyncs (4)
#   scripts/backends/spark-cluster.sh sync-image IMAGE           docker save | load to every worker that lacks it
#   scripts/backends/spark-cluster.sh save-image IMAGE FILE      write IMAGE to FILE (carry it to an offline cluster)
#   scripts/backends/spark-cluster.sh start --profile NAME [--engine tensorfold|vllm]   refuses unless every worker's profile file hash-matches the head's
#   scripts/backends/spark-cluster.sh stop  [--engine tensorfold|vllm]   every rank, rank 0 first; no profile needed (default: both engines)
#   scripts/backends/spark-cluster.sh status
#   ... --cluster FILE (default scripts/backends/cluster.env)  --dry-run (print, run nothing)
#
# The nodes and their rank order come from cluster.env (CLUSTER_NODES, rank 0
# first, `local` = this machine). A profile's TENSOR_PARALLEL_SIZE must equal
# the node count: one rank per Spark. Each node launches its own rank with its
# own spark.env through scripts/backends/<engine>/spark-node.sh; start goes
# N-1..0 and stops the ranks it started if a later one fails. Only N = 1 and
# N = 2 have run on hardware; past 2 Sparks this is untested.
#
# OFFLINE: nothing here reaches the internet. Weights travel head -> worker
# with rsync and are checked against the head's sha256 lock on arrival;
# images travel with docker save | docker load (or a file, save-image, for a
# cluster with no registry at all).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
source "$HERE/lib.sh"

CMD="${1:-}"; [[ $# -gt 0 ]] && shift
CLUSTER_FILE="" PROFILE="" ENGINE=tensorfold ENGINE_SET=0 DRY=0 ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --cluster) CLUSTER_FILE="${2:?}"; shift 2 ;;
    --profile) PROFILE="${2:?}"; shift 2 ;;
    --engine)  ENGINE="${2:?}"; ENGINE_SET=1; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) ARGS+=("$1"); shift ;;
  esac
done
case "$CMD" in
  check|sync-weights|sync-image|save-image|start|stop|status) ;;
  ""|-h|--help) sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) echo "Unknown command: $CMD (see --help)" >&2; exit 2 ;;
esac
case "$ENGINE" in tensorfold|vllm) ;; *) echo "Error: --engine tensorfold|vllm" >&2; exit 2 ;; esac

CLUSTER_FILE="${CLUSTER_FILE:-$HERE/cluster.env}"
[[ -f "$CLUSTER_FILE" ]] || { echo "Error: no cluster file at $CLUSTER_FILE (copy $HERE/cluster.env.example)" >&2; exit 1; }
CLUSTER_NODES="" CLUSTER_NAME=""
sp_load "$CLUSTER_FILE" CLUSTER_NODES CLUSTER_NAME
# Raw, NOT through sp_load: that expands ~ to the HEAD's home, and a worker
# reached as another ssh user has another home. A literal ~/ reaches each
# node and expands there.
CLUSTER_REPO="$(_sp_env_value "$CLUSTER_FILE" CLUSTER_REPO || true)"
read -r -a NODES <<< "$CLUSTER_NODES"
N=${#NODES[@]}
CLUSTER_NAME="${CLUSTER_NAME:-cluster}"
# shellcheck disable=SC2088  # a literal ~ on purpose: it expands on each node
CLUSTER_REPO="${CLUSTER_REPO:-~/openbeast}"
if (( N < 1 || N > 8 )); then
  echo "Error: CLUSTER_NODES lists $N node(s) — 1 to 8 (one rank per Spark)" >&2; exit 1
fi
[[ "${NODES[0]}" == local ]] || { echo "Error: rank 0 must be \`local\` — run this on the head" >&2; exit 1; }
for ((i = 1; i < N; i++)); do
  [[ "${NODES[$i]}" == local ]] && { echo "Error: only rank 0 may be \`local\` (entry $i)" >&2; exit 1; }
  [[ "${NODES[$i]}" =~ ^[A-Za-z0-9._@:-]+$ ]] || { echo "Error: node $i '${NODES[$i]}' is not a plain ssh target" >&2; exit 1; }
done

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=8)
# on_node <rank> <command string> — run in the node's login shell. The command
# is built by the caller from %q-quoted pieces only.
on_node() {
  local r="$1" c="$2"
  if [[ $DRY -eq 1 ]]; then echo "[rank $r ${NODES[$r]}] $c"; return 0; fi
  if [[ "${NODES[$r]}" == local ]]; then bash -c "$c"; else ssh "${SSH_OPTS[@]}" "${NODES[$r]}" "$c"; fi
}
q() { printf '%q' "$1"; }
REPO_Q="$(q "$CLUSTER_REPO")"
# shellcheck disable=SC2088  # a literal ~ on purpose: it expands on the NODE
case "$CLUSTER_REPO" in "~") REPO_Q="~" ;; "~/"*) REPO_Q="~/$(q "${CLUSTER_REPO#"~/"}")" ;; esac

need_profile() {
  [[ -n "$PROFILE" ]] || { echo "Error: --profile NAME is required" >&2; exit 2; }
  sp_profile_load "$PROFILE" "$ENGINE" || { echo "Error: profile '$PROFILE' is invalid (above)" >&2; exit 1; }
  if [[ "$PF_TENSOR_PARALLEL_SIZE" != "$N" ]]; then
    echo "Error: profile '$PF_PROFILE_NAME' is TENSOR_PARALLEL_SIZE=$PF_TENSOR_PARALLEL_SIZE but $CLUSTER_FILE lists $N node(s) — one rank per Spark" >&2
    exit 1
  fi
}

case "$CMD" in
check)
  echo "== $CLUSTER_NAME: $N node(s)"
  case "$N" in
    1) echo "   topology: one Spark — no fabric needed" ;;
    2) echo "   topology: two Sparks — one direct QSFP cable (both rails used when addressed)" ;;
    3) echo "   topology: three Sparks — a switch, or one subnet every Spark is on (NOT a cabled ring with a subnet per cable: the launchers rendezvous on one fabric address). Untested on hardware." ;;
    4) echo "   topology: four Sparks — a cabled ring (each Spark to its two neighbours; no switch) or a RoCE-capable switch. The ring has a subnet per cable, so spark-node.sh's one-address rendezvous cannot start it yet (GLM 1104's start-tp4-switchless.sh can; SPARK_HYDRA A2): this check names a ring as such, and fails it for spark-node.sh. Use the switch, or one subnet every Spark is on. Untested on hardware." ;;
    *) echo "   topology: $N Sparks — a RoCE-capable switch; every node on the fabric subnet(s). Untested on hardware." ;;
  esac
  # One probe script for every node; it prints KEY=VALUE lines. SPARK_HEAD_IP
  # and MODELS_DIR come from that node's own spark.env (parsed, never sourced).
  IFS= read -r -d '' PROBE <<'P' || true
kv() { awk -v k="$1" '$0 ~ "^[[:space:]]*" k "[[:space:]]*=" {v = substr($0, index($0, "=") + 1)} END {sub(/[[:space:]]+#.*/, "", v); gsub(/^[[:space:]]+|[[:space:]]+$/, "", v); gsub(/^["\047]|["\047]$/, "", v); print v}' @REPO@/scripts/backends/spark.env 2>/dev/null; }
echo host=$(hostname); echo arch=$(uname -m)
echo gpu=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1)
echo mem_avail_gib=$(awk '/MemAvailable/ {printf "%.1f", $2/1048576}' /proc/meminfo 2>/dev/null)
m=$(kv MODELS_DIR); case "$m" in "~"*) m="$HOME${m#"~"}" ;; esac
echo disk_free_gib=$(df -Pk "${m:-@REPO@}" 2>/dev/null | awk 'NR == 2 {printf "%.0f", $4/1048576}')
echo nccl=$(dpkg-query -W -f='${Version}' libnccl2 2>/dev/null)
echo docker=$(docker info >/dev/null 2>&1 && echo ok || echo no)
echo tensorfold=$( (~/.local/bin/tensorfold --version 2>/dev/null || true) | awk '{print $NF}')
echo fabric=$(for i in $(ibdev2netdev 2>/dev/null | awk '/\(Up\)/ {print $5}'); do ip -4 -o addr show dev $i | awk '{print $4}'; done | paste -sd, -)
echo head_ip=$(kv SPARK_HEAD_IP)
for k in TENSORFOLD_ENGINE TENSORFOLD_VERSION TENSORFOLD_REF TENSORFOLD_IMAGE TENSORFOLD_IMAGE_DIGEST TENSORFOLD_IMAGE_ID VLLM_IMAGE VLLM_IMAGE_DIGEST VLLM_IMAGE_ID; do echo "pin_$k=$(kv $k)"; done
echo repo=$(test -d @REPO@/.git && git -C @REPO@ rev-parse --short HEAD 2>/dev/null || echo missing)
P
  PROBE="${PROBE//@REPO@/$REPO_Q}"
  FAIL=0
  declare -a FAB HIP
  REPO0=""
  # The engine build every rank must share: the native binary, and each
  # node's spark.env pins (a per-node file, outside the commit the repo
  # check compares — `engine.sh update` on one Spark rewrites only its own).
  BUILD_KEYS="tensorfold pin_TENSORFOLD_ENGINE pin_TENSORFOLD_VERSION pin_TENSORFOLD_REF pin_TENSORFOLD_IMAGE pin_TENSORFOLD_IMAGE_DIGEST pin_TENSORFOLD_IMAGE_ID pin_VLLM_IMAGE pin_VLLM_IMAGE_DIGEST pin_VLLM_IMAGE_ID"
  BUILD0="" HAVE0=0   # rank 0's values as key=value lines (bash 3.2: no assoc arrays)
  for ((r = 0; r < N; r++)); do
    FAB[$r]="" HIP[$r]=""
    if ! out="$(on_node "$r" "$PROBE" 2>&1)"; then
      echo "   rank $r ${NODES[$r]}: UNREACHABLE — $out"; FAIL=1; continue
    fi
    [[ $DRY -eq 1 ]] && { echo "$out"; continue; }
    get() { sed -n "s/^$1=//p" <<< "$out" | head -1; }
    FAB[$r]="$(get fabric)" HIP[$r]="$(get head_ip)"
    line="   rank $r ${NODES[$r]}: $(get host) $(get arch) gpu=$(get gpu) mem_free=$(get mem_avail_gib)GiB disk_free=$(get disk_free_gib)GiB nccl=$(get nccl) docker=$(get docker) tensorfold=$(get tensorfold) repo=$(get repo) fabric=${FAB[$r]:-none}"
    echo "$line"
    [[ "$(get arch)" == aarch64 ]] || { echo "     ! not aarch64 — is this a DGX Spark?"; FAIL=1; }
    [[ "$(get gpu)" == *GB10* ]] || { echo "     ! GPU '$(get gpu)' is not a GB10 (nvidia-smi) — is this a DGX Spark?"; FAIL=1; }
    [[ "$(get docker)" == ok ]] || { echo "     ! docker not reachable for this user"; FAIL=1; }
    if [[ "$(get repo)" == missing ]]; then
      echo "     ! no OpenBeast checkout at $CLUSTER_REPO"; FAIL=1
    elif [[ $r -eq 0 ]]; then
      REPO0="$(get repo)"
    elif [[ -n "$REPO0" && "$(get repo)" != "$REPO0" ]]; then
      # start runs each node's OWN spark-node.sh and lock: a skewed checkout
      # runs another launcher against another lock.
      echo "     ! checkout is at $(get repo), rank 0's at $REPO0 — check out the same commit on every node"; FAIL=1
    fi
    for k in $BUILD_KEYS; do
      if [[ $r -eq 0 ]]; then
        BUILD0+="$k=$(get "$k")"$'\n'; HAVE0=1
      elif [[ $HAVE0 -eq 1 ]]; then
        want="$(sed -n "s/^$k=//p" <<< "$BUILD0")"
        if [[ "$(get "$k")" != "$want" ]]; then
          echo "     ! ${k#pin_} is '$(get "$k")' here, '$want' on rank 0 — every rank must run the same engine build (engine.sh install/update on each Spark, or align its spark.env)"; FAIL=1
        fi
      fi
    done
    if (( N > 1 )); then
      [[ -n "$(get nccl)" ]] || { echo "     ! libnccl2 missing (spark-root-setup.sh)"; FAIL=1; }
      [[ -n "${FAB[$r]}" ]] || { echo "     ! no addressed ConnectX-7 link"; FAIL=1; }
      [[ -n "${HIP[$r]}" ]] || { echo "     ! SPARK_HEAD_IP is not set in this node's spark.env (start needs it: rank 0's fabric address)"; FAIL=1; }
    fi
  done
  # The fabric, as the launchers use it. NCCL and RoCE connect pairwise, so
  # for spark-node.sh every pair of ranks must share a subnet (a mirrored ring
  # has one that does not). A cabled 4-Spark ring (each Spark to its two
  # neighbours, a subnet per cable) is told apart: its two diagonals share no
  # subnet BY DESIGN, so it is named valid cabling that spark-node.sh cannot
  # start, never a wiring fault. Either way the check fails (FAIL=1): start
  # would hang. And the whole rendezvous — SPARK_HEAD_IP as NCCL_COMM_ID /
  # --master / --master-addr, and the bootstrap sockets pinned to SPARK_IFACE
  # — sits on ONE fabric address of rank 0: every rank must have a subnet
  # holding it. A cabled 3-Spark ring (a subnet per cable) fails that: no
  # address of rank 0 is on a subnet with both peers.
  if (( N > 1 && DRY == 0 )); then
    args=(); for ((r = 0; r < N; r++)); do args+=("${FAB[$r]}|${HIP[$r]}"); done
    python3 - "${args[@]}" <<'PY' || FAIL=1
import ipaddress, sys
ranks = [a.split("|", 1) for a in sys.argv[1:]]
ifs = [[ipaddress.ip_interface(x) for x in fab.split(",") if x] for fab, _ in ranks]
nets = [{i.network for i in f} for f in ifs]
bad = False
n = len(nets)
pairs = [f"{i}-{j}" for i in range(n) for j in range(i + 1, n) if not nets[i] & nets[j]]
def four_ring():
    # Four ranks, each sharing a subnet with exactly two others (a 4-cycle:
    # connected, every degree 2), and no subnet held by more than two ranks
    # (no switch subnet): only the two diagonals are unpaired.
    if n != 4:
        return False
    nbrs = [{j for j in range(n) if j != i and nets[i] & nets[j]} for i in range(n)]
    if any(len(x) != 2 for x in nbrs):
        return False
    seen, todo = {0}, [0]
    while todo:
        for j in nbrs[todo.pop()] - seen:
            seen.add(j); todo.append(j)
    held = {}
    for s in nets:
        for net in s:
            held[net] = held.get(net, 0) + 1
    return len(seen) == n and max(held.values()) <= 2
ring4 = bool(pairs) and four_ring()
if ring4:
    print(f"   ! 4-ring detected: valid cabling (each Spark cabled to its two neighbours, a subnet per cable; "
          f"the diagonals {' '.join(pairs)} reach each other through a neighbour). spark-node.sh cannot rendezvous "
          "on it (one fabric address for every rank: beast-recipe's topology gap). Use a recipe launcher with a "
          "LAN-side rendezvous and NCCL_IB_SUBNET_AWARE_ROUTING=1 (spark-guard.sh --peer for each other Spark's "
          "LAN address), or a switch / one subnet every Spark is on")
    bad = True
elif pairs:
    print(f"   ! rank pairs with no common fabric subnet: {' '.join(pairs)} (rewire, or address them on one subnet)")
    bad = True
else:
    print("   fabric: every pair of ranks shares a subnet")
heads = {h for _, h in ranks if h}
if len(heads) > 1:
    print(f"   ! the nodes' spark.env disagree on SPARK_HEAD_IP ({', '.join(sorted(heads))}): every rank must rendezvous at the same address")
    bad = True
for h in sorted(heads):
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        print(f"   ! SPARK_HEAD_IP {h!r} is not an IP address"); bad = True; continue
    if ip not in {i.ip for i in ifs[0]}:
        print(f"   ! SPARK_HEAD_IP {h} is not one of rank 0's fabric addresses ({', '.join(str(i.ip) for i in ifs[0]) or 'none'})")
        bad = True
        continue
    lost = [r for r in range(1, len(nets)) if not any(ip in n for n in nets[r])]
    for r in lost:
        print(f"   ! rank {r} cannot reach SPARK_HEAD_IP {h}: none of its fabric subnets holds it")
    if lost:
        bad = True
    else:
        print(f"   fabric: every rank reaches SPARK_HEAD_IP {h} on its own subnet")
if len(nets) >= 3 and not ring4 and not any(all(n in nets[r] for r in range(1, len(nets))) for n in nets[0]):
    print("   ! no fabric subnet of rank 0 reaches every rank (e.g. a cabled 3-Spark ring, a subnet per cable): "
          "spark-node.sh rendezvous on one fabric address, so this cannot start — use a switch or one shared "
          "subnet (the GLM recipe's start-tp3.sh handles a ring its own way)")
    bad = True
sys.exit(1 if bad else 0)
PY
  fi
  [[ $FAIL -eq 0 ]] && echo "== OK" || { echo "== problems above"; exit 1; }
  ;;

sync-weights)
  need_profile
  MODELS_DIR="${MODELS_DIR:-}"; sp_load "${SPARK_ENV:-$HERE/spark.env}" MODELS_DIR
  sp_profile_locate "$PROFILE" "${MODELS_DIR:-}"
  [[ $SP_LOCATE_RC -eq 0 && -n "$SP_MODEL_DIR" ]] || { echo "Error: '$PF_PROFILE_NAME' is not on the head, or does not match its lock (model-fetch.sh --profile $PF_PROFILE_NAME [--verify])" >&2; exit 1; }
  [[ -z "$PF_DRAFTER_SOURCE" || -n "$SP_DRAFTER_DIR" ]] || { echo "Error: the drafter of '$PF_PROFILE_NAME' is not on the head (model-fetch.sh --profile $PF_PROFILE_NAME)" >&2; exit 1; }
  # The HEAD's lock is the pin every worker's copy is checked against, so it
  # must pin every artifact. (--locate passes a local SOURCE with no lock at
  # all; a worker's --verify would then record a fresh trust-on-first-use
  # lock of whatever arrived and call it verified.)
  if ! python3 - "$PF_PROFILE_LOCK" model ${PF_DRAFTER_SOURCE:+drafter} <<'PY'
import json, sys
try:
    arts = json.load(open(sys.argv[1])).get("artifacts") or {}
except (OSError, ValueError):
    sys.exit(1)
sys.exit(0 if all((arts.get(k) or {}).get("files") for k in sys.argv[2:]) else 1)
PY
  then
    echo "Error: $PF_PROFILE_LOCK has no lock entry for every artifact of '$PF_PROFILE_NAME' — run model-fetch.sh --profile $PF_PROFILE_NAME on the head first (it locks a local SOURCE on its first run), then sync" >&2
    exit 1
  fi
  (( N > 1 )) || { echo "One node: nothing to sync."; exit 0; }
  sha() { python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"; }
  PSHA="$(sha "$PF_PROFILE_PATH")" LSHA="$(sha "$PF_PROFILE_LOCK")"
  NAME_Q="$(q "$PF_PROFILE_NAME")"
  # Same parent for the model and the drafter (MODELS_DIR); none for a local SOURCE.
  MDIR=""
  if [[ -n "$SP_DRAFTER_DIR" ]]; then MDIR="$(dirname "$SP_DRAFTER_DIR")"; elif [[ "$PF_PROFILE_IS_HF" == 1 ]]; then MDIR="$(dirname "$SP_MODEL_DIR")"; fi
  DIRS=("$SP_MODEL_DIR"); [[ -n "$SP_DRAFTER_DIR" ]] && DIRS+=("$SP_DRAFTER_DIR")
  # The worker launches the profile by NAME from its own checkout, against its
  # own lock: both must be byte-identical to the head's. Checked before any
  # copy; a worker with no lock gets the head's after its hash is confirmed.
  # shellcheck disable=SC2016  # $p, $l, $1 expand on the worker
  H='h() { { sha256sum "$1" 2>/dev/null || shasum -a 256 "$1"; } | cut -d" " -f1; }'
  PRE="cd $REPO_Q && p=scripts/backends/models/$NAME_Q.env l=scripts/backends/models/$NAME_Q.lock && $H"'
if [ ! -f "$p" ] || [ "$(h "$p")" != '"$PSHA"' ]; then echo "this node'"'"'s $p is missing or differs from the head'"'"'s — check out the head'"'"'s commit (spark-cluster.sh check compares them)"; exit 1; fi
if [ -f "$l" ] && [ "$(h "$l")" != '"$LSHA"' ]; then echo "this node'"'"'s $l differs from the head'"'"'s — the head'"'"'s lock is the pin: restore it from git, or remove it here to take the head'"'"'s"; exit 1; fi'
  POST="cd $REPO_Q && l=scripts/backends/models/$NAME_Q.lock && $H"'
if [ -f "$l" ]; then cat > /dev/null; else t="$l.partial.$$"; if cat > "$t" && [ "$(h "$t")" = '"$LSHA"' ]; then mv "$t" "$l"; echo "installed the head'"'"'s lock as $l"; else rm -f "$t"; echo "the head'"'"'s lock did not arrive intact"; exit 1; fi; fi
scripts/backends/model-fetch.sh --profile '"$NAME_Q ${MDIR:+--models-dir $(q "$MDIR")}"' --verify || exit 1
scripts/backends/model-fetch.sh --profile '"$NAME_Q"' --locate > /dev/null || { echo "verified where the head wrote it, but this node'"'"'s own MODELS_DIR (its spark.env) does not lead there, so its launcher will not find it — make MODELS_DIR match the head'"'"'s"; exit 1; }'
  echo "== $PF_PROFILE_NAME: ${DIRS[*]} -> ranks 1..$((N - 1)), checked against the head's lock ($PF_PROFILE_LOCK)"
  # One ssh stream tops out near 0.46 GB/s on a GB10 (its cipher runs on one
  # core) while the ConnectX link is 200 Gb/s: measured on the pair, 4
  # streams moved 1.73 GB/s. So each directory's files are split by size
  # into SYNC_STREAMS lists, one rsync each, in parallel. Whole-file (-W):
  # on the fabric, delta checksums only cost CPU. 4 by default, leaving the
  # link room for the RoCE all-gathers while the pair serves.
  STREAMS="${SYNC_STREAMS:-4}"
  [[ "$STREAMS" =~ ^([1-9]|1[0-6])$ ]] || { echo "Error: SYNC_STREAMS='$STREAMS' — 1..16 parallel rsync streams" >&2; exit 2; }
  LISTS="$(mktemp -d "${TMPDIR:-/tmp}/obsync.XXXXXX")"
  trap 'rm -rf "$LISTS"' EXIT
  for ((i = 0; i < ${#DIRS[@]}; i++)); do
    python3 - "${DIRS[$i]}" "$LISTS/$i" "$STREAMS" <<'PY'
import os, sys
root, out, k = sys.argv[1], sys.argv[2], int(sys.argv[3])
files = []
for dp, dns, fns in os.walk(root):
    dns.sort()
    for n in fns + [d for d in dns if os.path.islink(os.path.join(dp, d))]:
        p = os.path.join(dp, n)
        files.append((os.lstat(p).st_size, os.path.relpath(p, root)))
buckets = [[0, []] for _ in range(k)]
for size, rel in sorted(files, key=lambda x: (-x[0], x[1])):   # largest first, onto the lightest list
    b = min(buckets, key=lambda x: x[0])
    b[0] += size
    b[1].append(rel)
os.makedirs(out)
for j, (_, rels) in enumerate(b for b in buckets if b[1]):
    with open(os.path.join(out, f"{j}.list"), "wb") as f:
        f.write(b"".join(r.encode() + b"\0" for r in sorted(rels)))
PY
  done
  pids=()
  for ((r = 1; r < N; r++)); do
    (
      on_node "$r" "$PRE"
      for ((i = 0; i < ${#DIRS[@]}; i++)); do
        d="${DIRS[$i]}"
        on_node "$r" "mkdir -p $(q "$d")"
        spids=()
        for lst in "$LISTS/$i"/*.list; do
          [[ -f "$lst" ]] || continue
          if [[ $DRY -eq 1 ]]; then
            echo "[rank $r] rsync -a -W --partial --from0 --files-from=$lst $d/ ${NODES[$r]}:$d/"
          else
            rsync -a -W --partial --from0 --files-from="$lst" \
              -e "ssh ${SSH_OPTS[*]} -c aes128-gcm@openssh.com -o Compression=no" \
              "$d/" "${NODES[$r]}:$d/" &
            spids+=($!)
          fi
        done
        # The first stream to fail, whichever it is, stops its siblings: left
        # running, they would keep writing to the worker unattended and race a
        # re-run. Polled, since bash 3.2 has no `wait -n`.
        left=(${spids[@]+"${spids[@]}"})
        while [[ ${#left[@]} -gt 0 ]]; do
          still=()
          for p in "${left[@]}"; do
            if kill -0 "$p" 2>/dev/null; then still+=("$p"); continue; fi
            wait "$p" && continue
            echo "an rsync stream into $d failed — stopping the other streams to this node"
            kill "${spids[@]}" 2>/dev/null || true
            # Only the streams: a bare `wait` (bash >= 5.1) also waits for this
            # subshell's output process substitution, which never ends first.
            wait "${spids[@]}" 2>/dev/null || true
            exit 1
          done
          left=(${still[@]+"${still[@]}"})
          [[ ${#left[@]} -eq 0 ]] || sleep 1
        done
      done
      on_node "$r" "$POST" < "$PF_PROFILE_LOCK"
    ) > >(sed "s/^/  [rank $r] /") 2>&1 &
    pids+=($!)
  done
  rc=0; for p in "${pids[@]}"; do wait "$p" || rc=1; done
  [[ $rc -eq 0 ]] && echo "== every worker holds $PF_PROFILE_NAME, verified against the head's lock" || { echo "== a worker failed (above)"; exit 1; }
  ;;

sync-image|save-image)
  IMAGE="${ARGS[0]:-}"; [[ -n "$IMAGE" ]] || { echo "Error: $CMD IMAGE" >&2; exit 2; }
  if [[ "$CMD" == save-image ]]; then
    FILE="${ARGS[1]:-}"; [[ -n "$FILE" ]] || { echo "Error: save-image IMAGE FILE" >&2; exit 2; }
    [[ $DRY -eq 1 ]] && { echo "docker save $IMAGE | gzip > $FILE"; exit 0; }
    docker save "$IMAGE" | gzip > "$FILE"
    echo "wrote $FILE ($(du -h "$FILE" | cut -f1)). On the offline head: gunzip -c $FILE | docker load; then $0 sync-image $IMAGE"
    echo "  docker load keeps the image id but not the registry's RepoDigest: pin it by id (VLLM_IMAGE_ID / TENSORFOLD_IMAGE_ID = $(docker image inspect -f '{{.Id}}' "$IMAGE"))"
    exit 0
  fi
  # The image ID (sha256 of the image config, which names every layer) is
  # what survives docker save | load; a RepoDigest (the registry manifest's
  # hash, what *_IMAGE_DIGEST pins) does not on the classic overlay2 store.
  # So the workers are compared, and the launchers can be pinned, by ID.
  want="$( [[ $DRY -eq 1 ]] && echo "<head image id>" || docker image inspect -f '{{.Id}}' "$IMAGE")"
  nodigest=()
  for ((r = 1; r < N; r++)); do
    have="$(on_node "$r" "docker image inspect -f '{{.Id}}' $(q "$IMAGE") 2>/dev/null || true")"
    if [[ "$have" == "$want" ]]; then echo "  rank $r: has $IMAGE ($want)"; continue; fi
    echo "  rank $r: sending $IMAGE"
    if [[ $DRY -eq 1 ]]; then echo "  docker save $IMAGE | ssh ${NODES[$r]} docker load"; continue; fi
    docker save "$IMAGE" | ssh "${SSH_OPTS[@]}" "${NODES[$r]}" "docker load" >/dev/null
    have="$(on_node "$r" "docker image inspect -f '{{.Id}}' $(q "$IMAGE")")"
    [[ "$have" == "$want" ]] || { echo "  rank $r: image id $have after load, head has $want" >&2; exit 1; }
    echo "  rank $r: loaded, identical (image id $want)"
    digs="$(on_node "$r" "docker image inspect -f '{{join .RepoDigests \" \"}}' $(q "$IMAGE") 2>/dev/null || true")"
    if [[ -z "${digs// /}" ]]; then
      echo "  rank $r: has no RepoDigest after docker load — an *_IMAGE_DIGEST pin cannot resolve there offline (docker would try to pull)"
      nodigest+=("$r")
    fi
  done
  if [[ ${#nodigest[@]} -gt 0 || $DRY -eq 1 ]]; then
    echo "== pin the image by ID in every node's spark.env (runs that exact image, never pulls):"
    echo "     VLLM_IMAGE_ID=$want      (vLLM)"
    echo "     TENSORFOLD_IMAGE_ID=$want      (TensorFold container engine)"
  fi
  ;;

start)
  need_profile
  LAUNCH="scripts/backends/$ENGINE/spark-node.sh --profile $(q "$PF_PROFILE_NAME")"
  # Every worker launches the profile by NAME from its OWN checkout, and reads
  # its own copy of every per-rank setting (TENSORFOLD_RANK_ENV such as
  # TF_GLM_DENSE_BITS, the reserve, the window): a worker on another commit
  # would serve other numerics than rank 0 and the ranks would disagree
  # silently. So each worker's profile file must hash-match the head's before
  # anything starts (sync-weights checks the same, before a copy).
  if (( N > 1 )); then
    PSHA="$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$PF_PROFILE_PATH")"
    # shellcheck disable=SC2016  # $p, $1 expand on the worker
    PCHK="cd $REPO_Q && p=scripts/backends/models/$(q "$PF_PROFILE_NAME").env"'; if [ -f "$p" ]; then { sha256sum "$p" 2>/dev/null || shasum -a 256 "$p"; } | cut -d" " -f1; else echo missing; fi'
    skew=()
    for ((r = 1; r < N; r++)); do
      if [[ $DRY -eq 1 ]]; then on_node "$r" "$PCHK   # must print $PSHA"; continue; fi
      have="$(on_node "$r" "$PCHK" 2>/dev/null | tail -n 1)" || have=""
      [[ "$have" == "$PSHA" ]] && continue
      echo "Error: rank $r (${NODES[$r]}): scripts/backends/models/$PF_PROFILE_NAME.env is ${have:-unreadable} there, the head's is $PSHA" >&2
      skew+=("$r")
    done
    if [[ ${#skew[@]} -gt 0 ]]; then
      echo "Error: rank(s) ${skew[*]} would launch another '$PF_PROFILE_NAME' than rank 0 (each rank reads its own checkout's profile). Nothing was started. Put every node on the head's commit (spark-cluster.sh check compares them), or copy the head's profile there, then start again" >&2
      exit 1
    fi
  fi
  # Workers first (TensorFold's container engine needs them waiting; vLLM
  # and native GLM ranks wait for each other either way), then rank 0. A
  # rank that fails stops the ranks already started: they would otherwise sit
  # at the rendezvous holding memory, waiting for ranks that never come.
  started=()
  for ((r = N - 1; r >= 0; r--)); do
    echo "== rank $r (${NODES[$r]}): start"
    if on_node "$r" "cd $REPO_Q && $LAUNCH --rank $r"; then
      started+=("$r"); continue
    fi
    echo "== rank $r (${NODES[$r]}) failed to start (above)" >&2
    left=()
    if [[ ${#started[@]} -gt 0 ]]; then
      echo "== rolling back rank(s) ${started[*]}, started by this run" >&2
      for s in "${started[@]}"; do
        on_node "$s" "cd $REPO_Q && scripts/backends/$ENGINE/spark-node.sh --rank $s --stop" || left+=("$s")
      done
    fi
    if [[ ${#left[@]} -gt 0 ]]; then
      echo "== STILL RUNNING: rank(s) ${left[*]} — stop them: $0 stop --cluster $CLUSTER_FILE --engine $ENGINE" >&2
    else
      echo "== acknowledged starts rolled back. Rank $r state unknown. Reconcile before retrying" >&2
    fi
    exit 1
  done
  echo "== started $N rank(s); rank 0 serves once every rank has loaded. Logs: each node's journalctl --user / docker logs"
  echo "   (a rank that dies after launching shows only in its own log: $0 status)"
  ;;

stop)
  # Every rank, rank 0 first, whatever happens to the others: a rank that is
  # already down (the usual reason to stop) must not keep the rest running.
  # No profile needed. Without --engine, both engines' ranks are stopped.
  if [[ $ENGINE_SET -eq 1 ]]; then
    engines=("$ENGINE")
  else
    engines=(tensorfold vllm)
  fi
  failed=()
  for ((r = 0; r < N; r++)); do
    echo "== rank $r (${NODES[$r]}): stop"
    c="cd $REPO_Q && rc=0"
    for e in "${engines[@]}"; do c+=" && { scripts/backends/$e/spark-node.sh --rank $r --stop || rc=1; }"; done
    on_node "$r" "$c; exit \$rc" || failed+=("$r")
  done
  if [[ ${#failed[@]} -gt 0 ]]; then
    echo "== could not stop rank(s): ${failed[*]} (above) — the other ranks were stopped" >&2
    exit 1
  fi
  echo "== every rank is stopped"
  ;;

status)
  rc=0
  for ((r = 0; r < N; r++)); do
    if ! out="$(on_node "$r" 'echo "$(hostname) mem_free=$(awk "/MemAvailable/ {printf \"%.1f\", \$2/1048576}" /proc/meminfo)GiB units=$(systemctl --user list-units --plain --no-legend "openbeast-*" "spark-hydra-*" "beast-recipe-*" "deepseek-v41-*" "hy4-vllm-*" 2>/dev/null | awk "{print \$1\":\"\$4}" | paste -sd, -) containers=$(docker ps --format "{{.Names}}" 2>/dev/null | paste -sd, -)"' 2>&1)"; then
      out="UNREACHABLE"
      rc=1
    fi
    echo "  rank $r ${NODES[$r]}: $out"
  done
  exit "$rc"
  ;;
esac
