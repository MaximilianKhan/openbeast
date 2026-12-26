#!/bin/bash
# Fetch ONE weight named in scripts/weights.registry, and verify it against
# its pin.
#
#   ./scripts/fetch-weight.sh Qwen3-0.6B-Q8_0.gguf
#   ./scripts/fetch-weight.sh --list
#
# WHY THIS EXISTS. bootstrap.sh downloads exactly one weight — the default
# model — and nothing could fetch any of the other 20-odd registry entries by
# name. That gap had a live consequence: scripts/serve-bootstrap.sh needs
# Qwen3-0.6B-Q8_0.gguf for the FAST_BOOT bridge, the file is registry-pinned
# (weights.registry), conf-exposed and documented in docs/REFERENCE.md — and
# no code path ever downloaded it. On any fresh install with FAST_BOOT=true,
# start.sh:415 exited 1 and the WHOLE stack failed to boot, with the
# diagnostic "bootstrap model failed to load" pointing at llama-server rather
# than at a file that was never fetched.
#
# Verification is not optional here. A weight that downloaded badly is worse
# than one that is absent: absent fails at load with a clear error, corrupt
# fails somewhere inside inference. So a size or sha256 mismatch DELETES the
# file rather than leaving it to be found later.
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
REGISTRY="$SCRIPT_DIR/weights.registry"

# This tool's JOB is to populate the weights directory, so it must work on a
# machine that does not have one yet — which is precisely the machine you
# reach for it on. lib/weights.sh is otherwise fatal when the dir is missing
# (a deliberate friendly guard for serve scripts), and it already ships the
# escape hatch bootstrap.sh uses for the same reason. Use it rather than
# inventing a second path resolver.
export OPENBEAST_WEIGHTS_MKDIR=1
# shellcheck source=/dev/null
source "$SCRIPT_DIR/lib/weights.sh"
# Portable size + sha256 (BSD stat on a Mac has no -c; no sha256sum there).
# shellcheck source=scripts/lib/filesum.sh
source "$SCRIPT_DIR/lib/filesum.sh"

say()  { printf '%s\n' "$*"; }
ok()   { printf '  ✓ %s\n' "$*"; }
warn() { printf '  ! %s\n' "$*" >&2; }
die()  { printf 'Error: %s\n' "$*" >&2; exit 1; }

[[ -f "$REGISTRY" ]] || die "$REGISTRY is missing — restore it from git"

# --- the two settings this tool honours, read WITHOUT sourcing lib/conf.sh --
# (conf.sh mints and appends a SearXNG secret; a weight fetch must not write
# the conf). Same precedence as conf.sh: OPENBEAST_<KEY>, then the value a
# parent that sourced conf.sh exported, then openbeast.conf. First token
# only, lowercased, so `OFFLINE=true  # air-gapped` reads as true.
_fw_setting() {                       # _fw_setting KEY -> lowercased value
  local ev="OPENBEAST_$1" v=""
  if   [[ -n "${!ev:-}" ]]; then v="${!ev}"
  elif [[ -n "${!1:-}"  ]]; then v="${!1}"
  else v="$(_ob_weights_conf_key "$1" || true)"; fi
  read -r v _ <<< "$v" || true
  v="${v%%#*}"; v="${v//[\"\']/}"
  printf '%s' "$v" | tr 'A-Z' 'a-z'
}
case "$(_fw_setting OFFLINE)" in true|yes|1|on) FW_OFFLINE=1 ;; *) FW_OFFLINE=0 ;; esac
FW_ENFORCE="$(_fw_setting WEIGHT_ENFORCE)"

cmd_list() {
  say "weight registry — $REGISTRY"
  say ""
  printf '  %-4s %-62s %10s  %s\n' "HAVE" "FILE" "SIZE" "HF REPO"
  while IFS=$'\t' read -r sha bytes name repo _remote _licence; do
    [[ -z "${name:-}" || "$sha" == \#* ]] && continue
    # ASCII only: printf pads by BYTES, so a multi-byte dash skews the column.
    local_mark="no"
    [[ -f "$WEIGHTS_DIR/$name" ]] && local_mark="yes"
    size="?"
    [[ "${bytes:-0}" -gt 0 ]] 2>/dev/null && size="$(awk -v b="$bytes" 'BEGIN{printf "%.1f GB", b/1e9}')"
    printf '  %-4s %-62s %10s  %s\n' "$local_mark" "${name:0:62}" "$size" "$repo"
  done < <(grep -vE '^\s*#|^\s*$' "$REGISTRY")
  say ""
  say "weights dir: $WEIGHTS_DIR"
}

# --- online? Bounded, and it never blocks for long ------------------------
# A closed-network rig must get a SENTENCE, not a five-retry backoff chain
# ending in a python traceback. This is the whole difference between "no
# network, here is what to do" and hanging for minutes.
# Probe the endpoint the download will actually use: huggingface_hub honours
# HF_ENDPOINT (a mirror or an internal proxy), and a box that reaches HF only
# through one was told "no route" here and refused a download that would
# have worked.
HF_BASE="${HF_ENDPOINT:-https://huggingface.co}"
HF_BASE="${HF_BASE%/}"
online() {
  curl -fsS --max-time 6 -o /dev/null "$HF_BASE/api/whoami-v2" 2>/dev/null && return 0
  curl -fsS --max-time 6 -o /dev/null "$HF_BASE" 2>/dev/null
}

sideload_help() {                     # sideload_help <name> <repo> <remote> [why]
  local name="$1" repo="$2" remote="$3" why="${4:-No route to $HF_BASE.}"
  say ""
  say "  $why This weight can still be sideloaded:"
  say "    1. on a connected machine:  scripts/weights-download.sh https://huggingface.co/$repo --include '$remote'"
  say "       (it lands in ~/Documents/weights/$repo/; every file is checked against the Hub's hash)"
  say "    2. copy that file to this box as:  $WEIGHTS_DIR/$name"
  say "    3. verify the pin:                 ./scripts/verify-weights.sh --file $name"
  say ""
}

# The weights' licence, from the registry's sixth column, said BEFORE anything is
# fetched or built: OpenBeast's Apache-2.0 covers its code, not the weights, and
# some publishers add an acceptable-use policy on top of the licence. Offline: the
# column is read from the card once (docs/MODELS.md "Licences of the shipped
# weights"), never looked up here. A row without the column reads as unread.
licence_note() {                      # licence_note <licence column> <repo>
  local lic="${1:-}" repo="$2" card
  card="the card of $repo on the Hub"
  [[ "$repo" == "derived" ]] && card="the cards of the weights it is built from (the registry comment above its row)"
  [[ -z "$lic" || "$lic" == "-" ]] && lic="unread"
  if [[ "$lic" == "unread" ]]; then
    say "licence: not recorded in this repo — read $card before you serve it"
  else
    say "licence: $lic  (read from $card; those terms govern the weights)"
  fi
  say "         OpenBeast's Apache-2.0 licence covers OpenBeast's code, not these weights."
}

cmd_fetch() {
  local name="$1" row sha bytes repo remote licence dest
  row="$(awk -F'\t' -v f="$name" '$3 == f {print; exit}' "$REGISTRY")"
  [[ -n "$row" ]] || die "no registry entry for '$name' — try: $0 --list"
  # Six fields since the licence column; `remote` must not swallow it.
  IFS=$'\t' read -r sha bytes _name repo remote licence <<< "$row"
  [[ "$remote" == "-" || -z "$remote" ]] && remote="$name"
  dest="$WEIGHTS_DIR/$name"
  # A "derived" row is a file built here from other pinned files (the fifth column names the script that rebuilds
  # it offline); it is on no Hub repo, so there is nothing to download. Present: verify it as any other.
  if [[ "$repo" == "derived" ]]; then
    licence_note "$licence" "$repo"
    [[ -f "$dest" ]] && exec "$SCRIPT_DIR/verify-weights.sh" --file "$name"
    die "$name is built locally, not downloaded: run $remote (see its header), then put it at $dest"
  fi

  say "weight:  $name"
  say "repo:    $repo  (remote name: $remote)"
  say "dest:    $dest"
  licence_note "$licence" "$repo"
  if [[ "$sha" == "PENDING" ]]; then
    # A PENDING row has no hash, and its download comes from the MOVING main
    # of the HF repo: whatever is there today is what gets installed. Said in
    # capitals because the rest of this tool's output reads as "verified".
    warn "UNVERIFIED: the registry row for $name is PENDING — it has no sha256"
    warn "pin, so this file is NOT checked against anything. Whatever the HF repo"
    warn "serves today is what you get. Pin it after vetting (see the end of this run)."
  else
    say "pinned:  ${bytes} bytes, sha256 ${sha:0:16}…"
  fi
  say ""

  if [[ -f "$dest" ]]; then
    ok "already present"
    exec "$SCRIPT_DIR/verify-weights.sh" --file "$name"
  fi

  # WEIGHT_ENFORCE=strict means "refuse a weight that is not pinned" (serve.sh
  # refuses an unregistered one at load time). A PENDING row is unpinned, so
  # strict refuses to DOWNLOAD it — before any network or disk is touched.
  if [[ "$sha" == "PENDING" && "$FW_ENFORCE" == "strict" ]]; then
    die "refusing to fetch $name: its registry row is PENDING (no sha256 pin) and
       WEIGHT_ENFORCE=strict. Nothing was downloaded. Either pin the row in
       $REGISTRY after vetting the file on another box, or fetch it once
       with  OPENBEAST_WEIGHT_ENFORCE=warn $0 $name"
  fi

  # OFFLINE=true (conf.sh: "steps which cannot possibly succeed are not
  # attempted"): no probe at all. A proxy or captive portal answering the
  # probe would otherwise start a 20 GB download on a closed network.
  if [[ $FW_OFFLINE -eq 1 ]]; then
    warn "OFFLINE=true — not contacting $HF_BASE"
    sideload_help "$name" "$repo" "$remote" "OFFLINE=true, so nothing is downloaded."
    exit 4
  fi

  mkdir -p "$WEIGHTS_DIR" || die "cannot create $WEIGHTS_DIR"

  # --- room for it? Asked BEFORE the download, from the registry's own size --
  # The byte count has been sitting in the row all along, and nothing compared
  # it to the disk: a box 5 GB short found out some 15 GB in, from hf's raw
  # "No space left on device". What a resumed download already holds (the
  # stage, below) is not needed twice. If df cannot say, the download is
  # allowed to try — this is a courtesy, not a gate on an unknown.
  if [[ "$bytes" =~ ^[0-9]+$ && "$bytes" -gt 0 ]]; then
    local free_kb have_kb need_kb
    free_kb="$(df -Pk "$WEIGHTS_DIR" 2>/dev/null | awk 'NR==2 {print $4}')" || free_kb=""
    have_kb="$(du -sk "$WEIGHTS_DIR/.fetch.$name" 2>/dev/null | awk '{print $1}')" || have_kb=""
    [[ "$have_kb" =~ ^[0-9]+$ ]] || have_kb=0
    need_kb=$(( (bytes + 1023) / 1024 - have_kb ))
    if [[ "$free_kb" =~ ^[0-9]+$ && "$need_kb" -gt "$free_kb" ]]; then
      die "not enough disk for $name: need $(awk -v k="$need_kb" 'BEGIN{printf "%.1f", k*1024/1e9}') GB in $WEIGHTS_DIR, have $(awk -v k="$free_kb" 'BEGIN{printf "%.1f", k*1024/1e9}') GB free.
       Nothing was downloaded. Free some space there, or point WEIGHTS_DIR at a
       bigger disk (WEIGHTS_DIR=/path in openbeast.conf, or OPENBEAST_WEIGHTS_DIR=/path)."
    fi
  fi

  if ! online; then
    warn "offline"
    sideload_help "$name" "$repo" "$remote"
    exit 4
  fi

  local hf; hf="$(command -v hf || command -v huggingface-cli || true)"
  if [[ -z "$hf" ]]; then
    warn "the hf CLI is not installed (pipx install huggingface-hub, or a venv: python3 -m venv ~/.venvs/hf && ~/.venvs/hf/bin/pip install huggingface-hub, then put ~/.venvs/hf/bin on PATH; scripts/weights-download.sh needs no hf CLI)"
    sideload_help "$name" "$repo" "$remote"
    exit 3
  fi

  # --- download into a PRIVATE staging dir, never into WEIGHTS_DIR itself ----
  # THIS DESTROYED WEIGHTS. The download used to go `--local-dir "$WEIGHTS_DIR"`
  # under the REMOTE name and get renamed afterwards. But one row's remote name
  # can be ANOTHER row's local name, and in this registry it is:
  #   Qwen3.6-27B-MTP-UD-Q5_K_XL.gguf   remote: Qwen3.6-27B-UD-Q5_K_XL.gguf
  #   Qwen3.6-27B-UD-Q5_K_XL.gguf       (a separate, non-MTP weight)
  # (the 35B-A3B pair collides the same way). With the non-MTP file already on
  # disk, hf saw a same-named file with a different etag, re-fetched OVER it,
  # and the rename then moved it to the MTP name — 20 GB of the user's other
  # model gone, and its serve script broken until re-downloaded.
  #
  # So nothing is ever written to "$WEIGHTS_DIR/$remote". The stage is:
  #   - INSIDE $WEIGHTS_DIR, so it is the same filesystem and the final mv is
  #     an atomic rename, not a second 20 GB copy across devices;
  #   - keyed on the LOCAL name (unique in the registry), NOT on $$: hf keeps
  #     its resume state in <local-dir>/.cache/huggingface/*.incomplete, so a
  #     per-pid directory would throw away a half-finished 20 GB download on
  #     every retry. A stable name means re-running this RESUMES.
  # It is therefore kept when the DOWNLOAD fails or is interrupted (that is
  # the resume case) and removed on every other exit — success, a verify
  # failure, or a download that produced no file.
  local stage="$WEIGHTS_DIR/.fetch.$name" staged
  staged="$stage/$remote"
  mkdir -p "$stage" || die "cannot create the staging dir $stage"
  _FETCH_STAGE="$stage"; _FETCH_KEEP=1
  trap '[[ "${_FETCH_KEEP:-0}" -eq 1 ]] || rm -rf -- "${_FETCH_STAGE:-}"' EXIT

  say "downloading…"
  if ! "$hf" download "$repo" "$remote" --local-dir "$stage"; then
    die "download failed for $repo/$remote
       The partial download is kept in $stage —
       re-run this command to resume it, or delete that directory to start over."
  fi
  _FETCH_KEEP=0
  [[ -f "$staged" ]] || die "download reported success but $staged is not there"

  # --- verify IN THE STAGE, and DELETE on mismatch ---------------------------
  # Verified before it is given its final name, so a file that fails its pin
  # never exists under a name a serve script would load.
  if [[ "$sha" != "PENDING" ]]; then
    local got_bytes got_sha
    # Delete only on a REAL mismatch between two numbers. An unreadable size
    # (BSD stat on a Mac printed nothing here) is not evidence of corruption,
    # and deleting a multi-GB download on it threw away a good file.
    if ! got_bytes="$(ob_fsize "$staged")"; then
      _FETCH_KEEP=1
      die "could not read the size of $staged — kept it, unverified. Re-run this command
       to verify it again (the finished download is reused)."
    fi
    if [[ -n "$bytes" && "$got_bytes" != "$bytes" ]]; then
      rm -f "$staged"
      die "SIZE MISMATCH for $name: got $got_bytes, pinned $bytes. Deleted — a corrupt
       weight on disk fails inside inference, which is far worse than a missing one."
    fi
    say "  verifying sha256…"
    if ! got_sha="$(ob_sha256 "$staged")"; then
      _FETCH_KEEP=1
      die "could not hash $staged (needs sha256sum or shasum) — kept it, unverified.
       Install one of them and re-run this command."
    fi
    if [[ "$got_sha" != "$sha" ]]; then
      rm -f "$staged"
      die "CHECKSUM MISMATCH for $name
       got    $got_sha
       pinned $sha
       Deleted. Either the upstream repo changed the file (vet it, then re-pin
       in $REGISTRY) or the transfer corrupted it (re-run this)."
    fi
  fi

  # -n: never replace a weight that appeared at $dest while we were downloading.
  [[ ! -e "$dest" ]] || die "$dest appeared during the download — left alone.
       Verify it:  ./scripts/verify-weights.sh --file $name"
  mv -n -- "$staged" "$dest" || die "could not move $staged -> $dest"
  [[ -f "$dest" ]] || die "could not move $staged -> $dest"

  if [[ "$sha" == "PENDING" ]]; then
    warn "UNVERIFIED: downloaded $name ($(ob_fsize "$dest" || echo '?') bytes) WITHOUT any hash check —"
    warn "its registry row is PENDING. Treat it as unvetted until you pin it."
    say "  Pin it:  sha256sum '$dest' (macOS: shasum -a 256)  &&  wc -c < '$dest'   then edit $REGISTRY"
    return 0
  fi
  ok "downloaded and verified against the pin"
}

case "${1:-}" in
  --list|-l)      cmd_list ;;
  -h|--help|"")   sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//' ;;
  -*)             die "unknown option: $1" ;;
  *)              cmd_fetch "$1" ;;
esac
