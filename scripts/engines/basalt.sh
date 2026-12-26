#!/bin/bash
# shellcheck disable=SC2034  # ENG_RESULT_*, PF_* and SP_* are read by lib/engine.sh and scripts/engine.sh
# Engine adapter: Basalt (github.com/jesdga95/basalt, MIT), the C++/CUDA
# engine with a Python stdlib OpenAI server that serves Inkling 2 Mini on the
# RTX 5090. The contract is in docs/ENGINES.md "Adapter contract"; why Basalt
# and what was reviewed: docs/reports/STRATA_INKLING_5090-2026-11-23.md §11
# and §15. Sourced by lib/engine.sh; functions only.
#
# THE RTX 5090'S ROLLBACK AND SPEED PROFILE since 2026-12-14 (Max;
# docs/reports/DECISIONS-2026-12-14.md: the 5090 default is Qwen4-35B-A3B
# abliterated Mix-33G on llama.cpp, scripts/serve-qwen4-35b-a3b-abl-mix33g.sh).
# This engine was the RTX 5090 default 2026-11-24 to 2026-12-14: from
# 2026-11-25 (DECISIONS-2026-11-25 §7) with SC117's
# abliterated Inkling 2 Mini pack (built offline by
# scripts/engines/inkling-sc117-pack.sh), profile inkling2-mini-sc117, still
# this adapter's default profile; before
# that (2026-11-24, DECISIONS-2026-11-24 §10) the stock pack, profile
# inkling2-mini-stock, the rollback before it. Their serve args and agent setup are
# board rows INK-T2-SC117's and INK-T2-STOCK's; the build is the pin PLUS the
# #588 fix (PR #632, DECISIONS-2026-11-24 §11), which both rows ran without: no
# board row has measured that exact combination yet (the profile's PATCHES key says
# which build it serves, and the launch refuses any other). From 2026-12-15
# the pin is v0.7.3 with the fix ported (basalt-pr632-v073-fc721dec.patch;
# docs/reports/BASALT_V073_UPGRADE-2026-12-15.md); v0.5.7 + 55f9be17 is the
# build `engine.sh rollback basalt` returns to. The runtime
# fallback of an unset conf stays llama.cpp (conf.sh). `engine.sh use
# default` on an RTX 5090 no longer picks this engine (lib/engine.sh
# ob_engine_default); the way back to it is
#   scripts/engine.sh use basalt --profile inkling2-mini-sc117
#
# What closes the Strata report §15.8 "before default" items:
#   1. Source at a reviewed commit, built offline. Only a version in
#      _ENG_BASALT_REVIEWED is built (v0.7.3 = fc721dec…, v0.5.7 = 400b411c…); --digest names
#      another commit only on the command line. The compile runs in the env
#      image with --network none. Offline: `engine.sh stage basalt` writes a
#      bare one-commit repo + the docker-saved env image + a MANIFEST with
#      their sha256, image id and Dockerfile sha256; `install --from` checks
#      the commit against the pin, the Dockerfile hash against this
#      checkout's, the tarball against its MANIFEST (integrity of the
#      transfer, not proof of where the image came from) and refuses a
#      tarball that carries image tags. The source is also in beast-ark
#      (agents/ark/catalog.toml entry "basalt").
#   2. The #588 fix (upstream PR #632) as a local patch: every file
#      scripts/engines/patches/basalt-pr632-*.patch present in this checkout
#      must be a row of _ENG_BASALT_PATCHES_REVIEWED (name, the commit it is
#      for, the sha256 of its diff body) or the build refuses; the ones whose
#      row names the commit being built are applied after the checkout (git
#      apply --check first), and their names and sha256 go into the build
#      record and the history note. None for that commit = the reviewed pin
#      exactly (for v0.5.7, the measured INK-T2-STOCK binary's source).
#      ENGINE_BASALT_PATCHES=none builds the pin even when a patch is there.
#   3. The Python side: no venv; the server runs the env image's distro
#      python3, whose six server packages are pinned to exact versions in
#      scripts/engines/basalt/Dockerfile (an Ubuntu snapshot fixes the rest)
#      and re-checked in the built image here (_ENG_BASALT_PY_PINS).
#   4. Hardened serve (eng_basalt_launch): a no-NAT bridge (interface
#      ob-basalt0, so a host firewall rule can name it) plus --dns 127.0.0.1,
#      checked at every launch by a probe container in the same sandbox:
#      getaddrinfo of three public names, TCP to 1.1.1.1:443 and 8.8.8.8:53,
#      raw UDP DNS queries to the bridge gateway, 172.17.0.1 (docker0) and
#      1.1.1.1 on port 53, and TCP to the gateway's port 22 must ALL fail,
#      else no launch. That is what the probe tests, nothing more (other
#      host ports are the host firewall's job: ENGINES.md);
#      the port published on 127.0.0.1 only; read-only root, tree, weights
#      and key; no host home (HOME=/tmp); --cap-drop ALL; no-new-privileges;
#      a non-root uid; --pids-limit and --memory; /tmp noexec.
# Behind the gate like llama-server: the engine listens on INFERENCE_URL's
# port (loopback only, enforced), beast-gate / the router forward to it, and
# LLAMA_API_KEY reaches Basalt as a 0600 key file mounted read-only
# (--api-key-file), never on argv. No key = loopback-only and keyless, as a
# default llama-server.
#
# Pin: ENGINE_PIN_BASALT=<tag>@<40-hex commit>. Builds sit side by side in
# ~/.local/opt/basalt-<tag>[+<patch tag>]; ~/.local/opt/basalt links the
# active one, so a rollback is a relink (instant, offline). Each build dir
# holds OPENBEAST_BUILD (commit, patches and their diff-body hashes, env
# image id and layer identity, bin sha256). The env image each build records
# keeps its own tag, openbeast-basalt-env:img-<first 12 hex of its id>, so no
# later build can orphan it ("the env image" below).

eng_basalt_label()   { printf 'Basalt\n'; }
eng_basalt_hosts()   { printf 'rig\n'; }
eng_basalt_formats() { printf 'Basalt pack (.basalt: Inkling 2 Mini NVFP4-MX8), sm_120\n'; }

# version <TAB> commit. Add a row only after a review like the Strata report §15.
# v0.7.3 (2026-12-15): changelogs 0.6.0-0.7.3 read for flags we pass (only
# --parallel is gone, replaced by --max-running: _eng_basalt_slots_flag), the
# server's imports checked against the env image (distro Python; pypdf is
# imported only for a PDF upload), CUDA 13.0 still the floor; PR #632 is in it
# but inert on our serve, hence the port patch below. Validated live on the rig:
# docs/reports/BASALT_V073_UPGRADE-2026-12-15.md. The last row is `latest`.
_ENG_BASALT_REVIEWED_DEFAULT='v0.5.7	400b411c58031d064812ea21a259b2381acdaa3e
v0.7.3	fc721dec25adfb0ea7fb1dcbc2bd05c6508599af'
# The local patches a build may apply: file name <TAB> the commit it is written
# for <TAB> sha256 of its diff body (from the first "diff --git" line on; the
# comment header above it is not hashed). Add a row only after a review like
# the Strata report §16. A basalt-pr632-*.patch that is not a row here, or
# whose body hash differs, stops the build.
# A build applies only the rows written for its own commit (_eng_basalt_patches
# <commit>), so the patch for each reviewed version can sit here side by side.
_ENG_BASALT_PATCHES_REVIEWED_DEFAULT='basalt-pr632-55f9be17.patch	400b411c58031d064812ea21a259b2381acdaa3e	af15ee07ecddababe54b57ae68b78b0d526602156332333ae50ba3f36748c0cd
basalt-pr632-v073-fc721dec.patch	fc721dec25adfb0ea7fb1dcbc2bd05c6508599af	964036ba8051797fef007e5a772f33f0c5491c1f011beaf51f63e867c2b862b7'
# The server's Python packages, exact, as the measured image held them
# (Strata report §15.3, dpkg-query -W in ob-strata-env:2026-11-23).
_ENG_BASALT_PY_PINS='python3=3.12.3-0ubuntu2.1
python3-jinja2=3.1.2-1ubuntu1.3
python3-markupsafe=2.1.5-1build2
python3-regex=0.1.20221031-2build1
python3-psutil=5.9.8-2build2
python3-pil=10.2.0-1ubuntu1.5'
# The hardening values (eng_basalt_launch). Steady state of the measured
# serve, read with `docker stats` on 2026-11-24 during I_UP8k: 16 PIDs,
# 2.84 GiB. The limits leave 16x and ~11x of that; the load peak was not
# measured. Raised (never removed) through ENGINE_BASALT_PIDS / _MEMORY.
_ENG_BASALT_PIDS_DEFAULT=256
_ENG_BASALT_MEMORY_DEFAULT=32g
_ENG_BASALT_TMPFS='/tmp:rw,noexec,nosuid,nodev,size=8g'
_ENG_BASALT_NET='openbeast-basalt-net'
# The bridge's interface name: fixed, so a host firewall rule can deny it
# (`ufw insert 1 deny in on ob-basalt0`, docs/ENGINES.md). At most 15 chars.
_ENG_BASALT_BRIDGE='ob-basalt0'

_eng_basalt_reviewed() { printf '%s\n' "${OB_ENGINE_BASALT_REVIEWED:-$_ENG_BASALT_REVIEWED_DEFAULT}"; }
_eng_basalt_patches_reviewed() { printf '%s\n' "${OB_ENGINE_BASALT_PATCHES_REVIEWED:-$_ENG_BASALT_PATCHES_REVIEWED_DEFAULT}"; }
_eng_basalt_url()   { printf '%s\n' "${OB_ENGINE_BASALT_URL:-https://github.com/jesdga95/basalt.git}"; }
_eng_basalt_opt()   { printf '%s\n' "${OB_ENGINE_BASALT_OPT:-$HOME/.local/opt}"; }
_eng_basalt_docker() { "${OB_ENGINE_DOCKER:-docker}" "$@"; }
_eng_basalt_dir()   { printf '%s/basalt-%s\n' "$(_eng_basalt_opt)" "$1"; }
_eng_basalt_active() { printf '%s/basalt\n' "$(_eng_basalt_opt)"; }
_eng_basalt_profiles() { printf '%s\n' "${OB_ENGINE_BASALT_PROFILES:-$REPO_DIR/scripts/engines/basalt/profiles}"; }
_eng_basalt_dockerfile() { printf '%s\n' "$REPO_DIR/scripts/engines/basalt/Dockerfile"; }
_eng_basalt_patch_dir() { printf '%s\n' "${OB_ENGINE_BASALT_PATCH_DIR:-$REPO_DIR/scripts/engines/patches}"; }
_eng_basalt_cname() { ob_engine_container_name basalt; }
_eng_basalt_conf() { # <KEY> — env OPENBEAST_<KEY>, else openbeast.conf
  local v="OPENBEAST_$1"
  printf '%s\n' "${!v:-$(ob_engine_conf_get "$1")}"
}
# The env image's tag follows the Dockerfile's bytes: a changed Dockerfile is a new image.
_eng_basalt_image_tag() {
  printf 'openbeast-basalt-env:%s\n' "$(ob_engine_sha256 "$(_eng_basalt_dockerfile)" | cut -c1-12)"
}

# _eng_basalt_version_ok <v> — a Basalt release tag's shape (v0.5.7). Checked
# before a version names a directory (one that rm -rf may touch).
_eng_basalt_version_ok() {
  [[ "$1" =~ ^v[0-9]{1,6}(\.[0-9]{1,6}){1,3}$ ]] && return 0
  echo "'$1' is not a Basalt version (v<N>.<N>[.<N>[.<N>]]) — refusing" >&2
  return 1
}

# _eng_basalt_row <version|commit> — "version commit" of a reviewed row.
_eng_basalt_row() {
  _eng_basalt_reviewed | awk -F'\t' -v k="$1" '$1 == k || $2 == k {print $1, $2; exit}'
}

# _eng_basalt_build_get <dir> <KEY> — a field of a build's OPENBEAST_BUILD.
_eng_basalt_build_get() { ob_engine_manifest_get "$1/OPENBEAST_BUILD" "$2"; }

eng_basalt_installed() {
  local a v c p
  a="$(_eng_basalt_active)"
  [[ -L "$a" && -f "$a/OPENBEAST_BUILD" && -x "$a/bin/basalt" ]] || return 1
  v="$(_eng_basalt_build_get "$a" VERSION)"; c="$(_eng_basalt_build_get "$a" COMMIT)"
  p="$(_eng_basalt_build_get "$a" PATCH_TAG)"
  [[ -n "$v" && "$c" =~ ^[0-9a-f]{40}$ ]] || return 1
  printf '%s (%s%s)\n' "$v" "${c:0:12}" "${p:+, +$p}"
}

eng_basalt_latest() {
  local t; t="$(ob_engine_github_latest jesdga95/basalt)" || return 1
  printf '%s -\n' "$t"
}

# _eng_basalt_resolve <version> <digest> — sets _BV _BC from the reviewed
# table; --digest names an unreviewed commit explicitly, on the command line.
_eng_basalt_resolve() {
  local v="$1" dig="${2:-}" row
  _BV="" _BC=""
  if [[ -z "$v" || "$v" == latest ]]; then
    v="$(_eng_basalt_reviewed | tail -n1 | cut -f1)"
  fi
  _eng_basalt_version_ok "$v" || return 1
  row="$(_eng_basalt_row "$v")"
  if [[ -n "$row" ]]; then
    read -r _BV _BC <<< "$row"
    if [[ -n "$dig" && "$dig" != "$_BC" ]]; then
      echo "basalt $v is reviewed at ${_BC:0:12}; --digest ${dig:0:12} names another commit — refusing" >&2; return 1
    fi
    return 0
  fi
  if [[ "$dig" =~ ^[0-9a-f]{40}$ ]]; then
    _BV="$v" _BC="$dig"
    echo "WARNING: basalt $v is not in the reviewed table of scripts/engines/basalt.sh; building commit ${dig:0:12} because you named it." >&2
    return 0
  fi
  echo "basalt $v is not a reviewed version (reviewed: $(_eng_basalt_reviewed | cut -f1 | paste -sd' ' -)). Review it (the Strata report §15 is the template), add a row to _ENG_BASALT_REVIEWED in scripts/engines/basalt.sh, or name the commit: --digest <40-hex>." >&2
  return 1
}

# _eng_basalt_fetch <dest> <commit> <url> — a one-commit checkout, verified by id.
_eng_basalt_fetch() {
  local d="$1" c="$2" u="$3"
  [[ -d "$d/.git" ]] || git init -q "$d" || return 1
  git -C "$d" -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=60 fetch -q --depth 1 "$u" "$c" 2>/dev/null \
    || { echo "could not fetch ${c:0:12} from $u" >&2; return 1; }
  [[ "$(git -C "$d" rev-parse FETCH_HEAD)" == "$c" ]] || { echo "$u did not serve ${c:0:12} — refusing" >&2; return 1; }
  git -C "$d" checkout -q --detach "$c" || return 1
  [[ "$(git -C "$d" rev-parse HEAD)" == "$c" && -z "$(git -C "$d" status --porcelain)" ]]
}

# ── the #588 fix: the PR #632 patch hook ───────────────────────────────────
# _eng_basalt_patches [commit] — the patch files a build applies, sorted, one
# per line: scripts/engines/patches/basalt-pr632-*.patch when present, nothing
# under ENGINE_BASALT_PATCHES=none. With a commit, only the files whose
# reviewed row is written for that commit (a patch is written for one tree):
# v0.5.7 takes basalt-pr632-55f9be17.patch (upstream PR #632 head 55f9be17;
# review: docs/reports/STRATA_INKLING_5090-2026-11-23.md section 16), v0.7.3
# takes basalt-pr632-v073-fc721dec.patch (its port; review:
# docs/reports/BASALT_V073_UPGRADE-2026-12-15.md). A file in this checkout,
# never a download, and only one whose name and body hash are a row of
# _ENG_BASALT_PATCHES_REVIEWED: any other basalt-pr632-*.patch (an untracked
# file, an edit, another OB_ENGINE_BASALT_PATCH_DIR) stops the build, whatever
# commit it is for.
_eng_basalt_patches() {
  local mode f row want got commit="${1:-}"
  mode="$(_eng_basalt_conf ENGINE_BASALT_PATCHES)"
  [[ "${mode:-auto}" == none ]] && return 0
  [[ "${mode:-auto}" == auto ]] || { echo "ENGINE_BASALT_PATCHES='$mode' is not auto or none" >&2; return 1; }
  for f in "$(_eng_basalt_patch_dir)"/basalt-pr632-*.patch; do
    [[ -f "$f" ]] || continue
    row="$(_eng_basalt_patch_row "$(basename "$f")")"
    [[ -n "$row" ]] || { echo "patch $(basename "$f") is not in the reviewed patch table (_ENG_BASALT_PATCHES_REVIEWED in scripts/engines/basalt.sh) — refusing; review it (the Strata report §16 is the template) and add a row, or remove the file" >&2; return 1; }
    want="${row##*$'\t'}"; got="$(_eng_basalt_patch_body_sha "$f")"
    [[ "$got" == "$want" ]] || { echo "patch $(basename "$f"): diff body sha256 $got, the reviewed table pins $want — refusing" >&2; return 1; }
    [[ -z "$commit" || "$(cut -f2 <<< "$row")" == "$commit" ]] || continue
    printf '%s\n' "$f"
  done
  return 0
}

# _eng_basalt_patch_row <file name> — "name<TAB>commit<TAB>body sha256" of a reviewed patch.
_eng_basalt_patch_row() { _eng_basalt_patches_reviewed | awk -F'\t' -v n="$1" '$1 == n && NF == 3 {print; exit}'; }
# _eng_basalt_patch_body_sha <file> — sha256 of the diff body (the first "diff --git" line on).
_eng_basalt_patch_body_sha() {
  sed -n '/^diff --git/,$p' "$1" | { sha256sum 2>/dev/null || shasum -a 256; } | cut -d' ' -f1
}

# _eng_basalt_patch_tag <files...> — "pr632-<12 hex of their sha256s>", or empty.
_eng_basalt_patch_tag() {
  [[ $# -gt 0 ]] || return 0
  local f all=""
  for f in "$@"; do all+="$(ob_engine_sha256 "$f")"; done
  printf 'pr632-%s\n' "$(printf '%s' "$all" | { sha256sum 2>/dev/null || shasum -a 256; } | cut -c1-12)"
}

# _eng_basalt_apply <tree> <files...> — apply each patch, checked first. Sets
# _BP (record line: name=file sha256 ...) and _BPB (name=diff-body sha256 ...,
# the hash the reviewed table pins; the launch checks it).
_eng_basalt_apply() {
  local t="$1" f row head; shift
  _BP="" _BPB=""
  head="$(git -C "$t" rev-parse HEAD 2>/dev/null)" || { echo "$t is not a git checkout" >&2; return 1; }
  for f in "$@"; do
    row="$(_eng_basalt_patch_row "$(basename "$f")")"
    [[ -n "$row" ]] || { echo "patch $(basename "$f") is not in the reviewed patch table — refusing" >&2; return 1; }
    [[ "$(cut -f2 <<< "$row")" == "$head" ]] \
      || { echo "patch $(basename "$f") is reviewed for $(cut -f2 <<< "$row" | cut -c1-12), this tree is ${head:0:12} — refusing (a patch is written for one commit)" >&2; return 1; }
    [[ "$(_eng_basalt_patch_body_sha "$f")" == "${row##*$'\t'}" ]] \
      || { echo "patch $(basename "$f") does not hash as reviewed — refusing" >&2; return 1; }
    git -C "$t" apply --check "$f" 2>/dev/null \
      || { echo "patch $(basename "$f") does not apply to $(git -C "$t" rev-parse --short=12 HEAD) — refusing (a patch is written for one commit)" >&2; return 1; }
    git -C "$t" apply "$f" || return 1
    _BP+="$(basename "$f")=$(ob_engine_sha256 "$f") "
    _BPB+="$(basename "$f")=$(_eng_basalt_patch_body_sha "$f") "
    echo "applied $(basename "$f") (sha256 $(ob_engine_sha256 "$f" | cut -c1-12))"
  done
  _BP="${_BP% }" _BPB="${_BPB% }"
}

# ── the env image ──────────────────────────────────────────────────────────
# Its identity, and why a build's image survives the next build. Docker 29's
# containerd image store gives every `docker build` a NEW image id, even for
# a byte-identical build from cache (the id is the manifest digest, which
# carries build metadata), and `docker build -t` moves the tag to it. With
# one tag per Dockerfile, every online install used to orphan the image the
# previous build recorded: `docker image prune` could then remove it, and a
# rollback to that build fell back to a network reinstall (offline: none).
# So, three tags and one record:
#   openbeast-basalt-env:<12 hex of the Dockerfile sha256>   the Dockerfile's
#       image. Built only when no image of that tag holding the pinned
#       packages is here: an existing one is reused, never rebuilt or
#       re-tagged (`docker rmi` that tag to force a rebuild).
#   openbeast-basalt-env:img-<first 12 hex of the image id>   one per image a
#       build records (_eng_basalt_image_pin; the same scheme as the tag the
#       reference rig's image was given by hand). Nothing moves it.
#   IMAGE_LAYERS in OPENBEAST_BUILD: the sha256 of the image's rootfs layer
#       digests, in order (_eng_basalt_image_layers). Identical builds have
#       identical layers whatever their id: when a build's recorded id is
#       gone, _eng_basalt_image_resolve serves it with an openbeast-basalt-env
#       image of the same layers that still holds the pinned packages.
# Records made before IMAGE_LAYERS existed resolve by their id only; any
# install pins every recorded image still on the box (_eng_basalt_pin_builds).

# _eng_basalt_sha_stdin — sha256 of stdin, hex.
_eng_basalt_sha_stdin() { { sha256sum 2>/dev/null || shasum -a 256; } | cut -d' ' -f1; }

# _eng_basalt_image_pin_tag <image id> — the durable per-image tag.
_eng_basalt_image_pin_tag() {
  local h="${1#sha256:}"
  printf 'openbeast-basalt-env:img-%s\n' "${h:0:12}"
}

# _eng_basalt_image_pin <image id> — give that image its durable tag (idempotent).
_eng_basalt_image_pin() {
  local t
  [[ "$1" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "'$1' is not an image id" >&2; return 1; }
  t="$(_eng_basalt_image_pin_tag "$1")"
  [[ "$(_eng_basalt_docker image inspect --format '{{.Id}}' "$t" 2>/dev/null)" == "$1" ]] && return 0
  _eng_basalt_docker tag "$1" "$t" || { echo "could not tag $1 as $t" >&2; return 1; }
}

# _eng_basalt_image_layers <image> — sha256 of its rootfs layer digests (diff ids), in order.
_eng_basalt_image_layers() {
  local l
  l="$(_eng_basalt_docker image inspect --format '{{range .RootFS.Layers}}{{.}} {{end}}' "$1" 2>/dev/null)" || return 1
  [[ "$l" =~ ^(sha256:[0-9a-f]{64}\ ?)+$ ]] || return 1
  printf '%s' "$l" | _eng_basalt_sha_stdin
}

# _eng_basalt_pin_builds — the durable tag on every image a build under
# _eng_basalt_opt records and this box still has (records older than the tag).
_eng_basalt_pin_builds() {
  local d id
  for d in "$(_eng_basalt_opt)"/basalt-v*; do
    [[ -f "$d/OPENBEAST_BUILD" && ! -L "$d" ]] || continue
    id="$(_eng_basalt_build_get "$d" IMAGE_ID)"
    [[ "$id" =~ ^sha256:[0-9a-f]{64}$ ]] || continue
    _eng_basalt_docker image inspect "$id" >/dev/null 2>&1 || continue
    _eng_basalt_image_pin "$id" || true
  done
}

# _eng_basalt_image_resolve <build dir> — the env image id that build serves
# with: its recorded IMAGE_ID when this box has it, else an openbeast-basalt-env
# image whose layers are the record's IMAGE_LAYERS and which holds the pinned
# packages (then pinned). Prints the id; fails when there is none.
_eng_basalt_image_resolve() {
  local d="$1" id lay c
  id="$(_eng_basalt_build_get "$d" IMAGE_ID)"
  [[ "$id" =~ ^sha256:[0-9a-f]{64}$ ]] || return 1
  if _eng_basalt_docker image inspect "$id" >/dev/null 2>&1; then printf '%s\n' "$id"; return 0; fi
  lay="$(_eng_basalt_build_get "$d" IMAGE_LAYERS)"
  [[ "$lay" =~ ^[0-9a-f]{64}$ ]] || return 1
  while IFS= read -r c; do
    [[ "$c" =~ ^sha256:[0-9a-f]{64}$ ]] || continue
    [[ "$(_eng_basalt_image_layers "$c")" == "$lay" ]] || continue
    _eng_basalt_image_check "$c" 2>/dev/null || continue
    _eng_basalt_image_pin "$c" || return 1
    echo "the env image ${id:0:19} of $(basename "$d") is gone; ${c:0:19} has its layers ($(_eng_basalt_image_pin_tag "$c")) — serving with it" >&2
    printf '%s\n' "$c"
    return 0
  done < <(_eng_basalt_docker image ls --no-trunc --format '{{.ID}}' openbeast-basalt-env 2>/dev/null | sort -u)
  return 1
}

# _eng_basalt_image_check <image> — the server's packages are the pinned
# versions (the build record of the image, /usr/share/openbeast-basalt-env.dpkg).
_eng_basalt_image_check() {
  local img="$1" have want bad=""
  have="$(_eng_basalt_docker run --rm --network none --entrypoint cat "$img" /usr/share/openbeast-basalt-env.dpkg 2>/dev/null)" \
    || { echo "could not read the package list of $img" >&2; return 1; }
  while IFS= read -r want; do
    grep -qxF "$want" <<< "$have" || bad+=" $want"
  done <<< "$_ENG_BASALT_PY_PINS"
  [[ -z "$bad" ]] || { echo "the env image $img does not hold the pinned server packages:$bad — refusing" >&2; return 1; }
}

# _eng_basalt_image_build — the env image of this checkout's Dockerfile: the
# one already tagged for it when it holds the pinned packages (no build, no
# re-tag), else built (network: base pull + apt) and checked. Either way it
# gets its durable tag. Sets _BI (image id).
_eng_basalt_image_build() {
  local tag id
  tag="$(_eng_basalt_image_tag)"
  id="$(_eng_basalt_docker image inspect --format '{{.Id}}' "$tag" 2>/dev/null || true)"
  if [[ "$id" =~ ^sha256:[0-9a-f]{64}$ ]] && _eng_basalt_image_check "$id" 2>/dev/null; then
    _BI="$id"
    echo "env image $tag is here (${id:0:19}…): reused, not rebuilt"
    _eng_basalt_image_pin "$_BI"
    return
  fi
  ob_engine_offline && { echo "OFFLINE=true — cannot build $tag (it needs apt); stage it on a connected box (engine.sh stage basalt) and install --from DIR" >&2; return 1; }
  _eng_basalt_docker build -t "$tag" -f "$(_eng_basalt_dockerfile)" "$(dirname "$(_eng_basalt_dockerfile)")" \
    || { echo "docker build of $tag failed" >&2; return 1; }
  _BI="$(_eng_basalt_docker image inspect --format '{{.Id}}' "$tag")" || return 1
  _eng_basalt_image_check "$_BI" || return 1
  _eng_basalt_image_pin "$_BI"
}

# _eng_basalt_tar_untagged <tar> — the docker-save tarball names no image:
# stage saves by id, so a real one carries no RepoTags (manifest.json) and no
# image name annotation (index.json). A tarball that does would make
# `docker load` move those tags (openbeast-eval-host:…, nvidia/cuda:…) onto
# its own image — refused before anything is loaded.
_eng_basalt_tar_untagged() {
  python3 -I - "$1" <<'PY'
import json, sys, tarfile
names = []
try:
    with tarfile.open(sys.argv[1]) as t:
        for member in ("manifest.json", "index.json"):
            try:
                f = t.extractfile(member)
            except KeyError:
                continue
            if f is None:
                continue
            d = json.load(f)
            if member == "manifest.json":
                for e in d if isinstance(d, list) else []:
                    names += [str(x) for x in (e.get("RepoTags") or [])]
            else:
                for m in d.get("manifests") or []:
                    a = m.get("annotations") or {}
                    for k in ("io.containerd.image.name", "org.opencontainers.image.ref.name"):
                        if a.get(k):
                            names.append(str(a[k]))
except (OSError, tarfile.TarError, ValueError) as e:
    print(f"cannot read the image tarball {sys.argv[1]}: {e}", file=sys.stderr)
    sys.exit(1)
if names:
    print(f"the image tarball {sys.argv[1]} names images ({', '.join(sorted(set(names)))}); a staged Basalt env image is saved by id and names none — refusing (docker load would retag them)", file=sys.stderr)
    sys.exit(1)
PY
}

# _eng_basalt_image_load <tar> <sha256> <image id> — offline: the tarball is
# what the MANIFEST says (integrity of the transfer), names no image, and
# docker reads back that image id; then it is tagged with this checkout's env
# image tag and its own durable tag (img-<12 hex>), so `docker image prune`
# never sees it as dangling, not even after a later build moves the first
# tag. Sets _BI.
_eng_basalt_image_load() {
  local tar="$1" sum="$2" id="$3" got
  [[ "$(ob_engine_sha256 "$tar")" == "$sum" ]] || { echo "checksum mismatch: $tar" >&2; return 1; }
  _eng_basalt_tar_untagged "$tar" || return 1
  _eng_basalt_docker load -i "$tar" >/dev/null || { echo "docker load $tar failed" >&2; return 1; }
  got="$(_eng_basalt_docker image inspect --format '{{.Id}}' "$id" 2>/dev/null || true)"
  [[ "$got" == "$id" ]] || { echo "after docker load, image $id is not on this box — the tarball is not what its MANIFEST says" >&2; return 1; }
  _eng_basalt_docker tag "$id" "$(_eng_basalt_image_tag)" || { echo "could not tag $id as $(_eng_basalt_image_tag)" >&2; return 1; }
  _BI="$id"
  _eng_basalt_image_check "$_BI" || return 1
  _eng_basalt_image_pin "$_BI"
}

# _eng_basalt_compile <tree> <image> — the measured build (rig
# scripts/build-basalt.sh, Strata report §11.1): Inkling only, sm_120,
# Release, no network, unprivileged. Basalt writes bin/ into the tree.
_eng_basalt_compile() {
  local t="$1" img="$2" uid gid
  uid="$(id -u)"; gid="$(id -g)"
  # shellcheck disable=SC2016  # $(nproc) expands in the container
  _eng_basalt_docker run --rm --network none --user "$uid:$gid" --cap-drop ALL --security-opt no-new-privileges \
    -e HOME=/tmp -v "$t:/src" -w /src "$img" bash -c '
      set -e
      cmake -G Ninja -S /src -B /src/build -DCMAKE_BUILD_TYPE=Release -DBASALT_MODELS=inkling2 -DCMAKE_CUDA_ARCHITECTURES=120
      cmake --build /src/build -j "$(nproc)"
      nvcc --version | tail -n 2' \
    || { echo "the Basalt build failed (log above)" >&2; return 1; }
  [[ -x "$t/bin/basalt" ]] || { echo "the build left no bin/basalt" >&2; return 1; }
}

# install <version> <from-dir> <digest> — checkout + verify + patches + env
# image + offline compile. Sets ENG_RESULT_*.
eng_basalt_install() {
  local v="$1" from="$2" dig="$3" d tmp url m tag="" note
  local -a patches=()
  if [[ -n "$from" ]]; then
    m="$from/MANIFEST"
    [[ "$(ob_engine_manifest_get "$m" ENGINE)" == basalt && -d "$from/basalt.git" ]] \
      || { echo "$from is not a staged Basalt (made by: engine.sh stage basalt ...)" >&2; return 1; }
    # The version may come from the folder; the commit never does (maya.sh's rule).
    [[ -n "$v" ]] || v="$(ob_engine_manifest_get "$m" VERSION)"
  elif ob_engine_offline; then
    echo "OFFLINE=true — no download; stage Basalt on a connected box (engine.sh stage basalt --version V DIR) and install --from DIR" >&2
    return 1
  fi
  _eng_basalt_resolve "$v" "$dig" || return 1
  local plist
  plist="$(_eng_basalt_patches "$_BC")" || return 1   # an unreviewed patch stops the install here
  while IFS= read -r m; do [[ -n "$m" ]] && patches+=("$m"); done <<< "$plist"
  tag="$(_eng_basalt_patch_tag ${patches[@]+"${patches[@]}"})"
  d="$(_eng_basalt_dir "$_BV${tag:++$tag}")"
  tmp="$d.partial.$$"
  rm -rf "$tmp"; mkdir -p "$(dirname "$d")"
  if [[ -n "$from" ]]; then
    m="$from/MANIFEST"
    [[ "$(ob_engine_manifest_get "$m" COMMIT)" == "$_BC" ]] \
      || { echo "$m names commit $(ob_engine_manifest_get "$m" COMMIT), not $_BC — refusing" >&2; return 1; }
    url="file://$(cd "$from" && pwd)/basalt.git"
  else
    url="$(_eng_basalt_url)"
  fi
  _eng_basalt_fetch "$tmp" "$_BC" "$url" || { rm -rf "$tmp"; return 1; }
  _BP="" _BPB=""
  if [[ ${#patches[@]} -gt 0 ]]; then
    _eng_basalt_apply "$tmp" "${patches[@]}" || { rm -rf "$tmp"; return 1; }
  fi
  local dsha lay
  dsha="$(ob_engine_sha256 "$(_eng_basalt_dockerfile)")"
  # Every image an older build records keeps a tag before this install tags anything.
  _eng_basalt_pin_builds
  if [[ -n "$from" ]]; then
    local itar isum iid msha
    itar="$(ob_engine_manifest_get "$m" IMAGE_TAR)"; isum="$(ob_engine_manifest_get "$m" IMAGE_TAR_SHA256)"
    iid="$(ob_engine_manifest_get "$m" IMAGE_ID)"; msha="$(ob_engine_manifest_get "$m" DOCKERFILE_SHA256)"
    [[ "$itar" =~ ^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}\.tar$ && "$isum" =~ ^[0-9a-f]{64}$ && "$iid" =~ ^sha256:[0-9a-f]{64}$ ]] \
      || { echo "$m: IMAGE_TAR / IMAGE_TAR_SHA256 / IMAGE_ID are missing or not their shape" >&2; rm -rf "$tmp"; return 1; }
    # The staged image must come from THIS checkout's Dockerfile (the build record says so below).
    [[ "$msha" == "$dsha" ]] \
      || { echo "$m: the env image was staged from a Dockerfile with sha256 ${msha:-<none>}, this checkout's scripts/engines/basalt/Dockerfile is $dsha — refusing; stage again from this checkout (engine.sh stage basalt)" >&2; rm -rf "$tmp"; return 1; }
    [[ -f "$from/$itar" ]] || { echo "$m names $itar, which is not in $from" >&2; rm -rf "$tmp"; return 1; }
    _eng_basalt_image_load "$from/$itar" "$isum" "$iid" || { rm -rf "$tmp"; return 1; }
  else
    _eng_basalt_image_build || { rm -rf "$tmp"; return 1; }
  fi
  _eng_basalt_compile "$tmp" "$_BI" || { rm -rf "$tmp"; return 1; }
  lay="$(_eng_basalt_image_layers "$_BI" || true)"
  [[ -n "$lay" ]] || echo "WARNING: could not read the layers of $_BI: this build resolves its env image by id only" >&2
  printf 'VERSION=%s\nCOMMIT=%s\nPATCH_TAG=%s\nPATCHES=%s\nPATCH_BODIES=%s\nIMAGE_ID=%s\nIMAGE_LAYERS=%s\nBIN_SHA256=%s\nDOCKERFILE_SHA256=%s\nBUILT=%s\n' \
    "$_BV" "$_BC" "$tag" "$_BP" "$_BPB" "$_BI" "$lay" "$(ob_engine_sha256 "$tmp/bin/basalt")" \
    "$dsha" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$tmp/OPENBEAST_BUILD"
  if [[ -d "$d" ]] && _eng_basalt_running_from "$d"; then
    echo "Basalt $_BV is serving from $d — stop it first (./stop.sh), then reinstall" >&2
    rm -rf "$tmp"; return 1
  fi
  local old=""
  if [[ -e "$d" ]]; then old="$d.old.$$"; rm -rf "$old"; mv "$d" "$old" || { rm -rf "$tmp"; return 1; }; fi
  mv "$tmp" "$d" || { [[ -n "$old" ]] && mv "$old" "$d"; rm -rf "$tmp"; return 1; }
  ln -sfn "$d" "$(_eng_basalt_active)"
  [[ -n "$old" ]] && rm -rf "$old"
  note="image=$_BI bin=$(_eng_basalt_build_get "$d" BIN_SHA256 | cut -c1-12)${tag:+ patch=$tag}"
  ENG_RESULT_VERSION="$_BV"; ENG_RESULT_REF="$_BC"; ENG_RESULT_NOTE="$note"
  echo "Basalt $_BV (${_BC:0:12}${tag:+, +$tag}) built in $d; bin/basalt sha256 $(_eng_basalt_build_get "$d" BIN_SHA256 | cut -c1-16)…"
}

# _eng_basalt_running_from <dir> — this checkout's managed container serves that tree.
_eng_basalt_running_from() {
  local src
  src="$(_eng_basalt_docker inspect -f '{{range .Mounts}}{{if eq .Destination "/opt/basalt"}}{{.Source}}{{end}}{{end}}' "$(_eng_basalt_cname)" 2>/dev/null || true)"
  [[ -n "$src" && "$(cd "$src" 2>/dev/null && pwd -P)" == "$(cd "$1" 2>/dev/null && pwd -P)" ]]
}

# activate <version> <ref> [note] — relink a build still on disk at that
# commit whose env image is still here (by its id, or by its layers:
# _eng_basalt_image_resolve). Patched and unpatched builds of one
# version share the commit, so the choice is: the build whose PATCH_TAG is
# the one the history note names (patch=<tag>, written at install), else the
# one this checkout's reviewed patches would build now (DECISIONS-2026-11-24
# §11: Inkling on Basalt is served with #632), else the newest BUILT.
eng_basalt_activate() {
  local v="$1" ref="$2" note="${3:-}" d want="" best="" best_t="" t pl
  local -a cands=() ps=()
  _eng_basalt_version_ok "$v" || return 1
  for d in "$(_eng_basalt_dir "$v")" "$(_eng_basalt_dir "$v")"+*; do
    [[ -f "$d/OPENBEAST_BUILD" && -x "$d/bin/basalt" ]] || continue
    [[ "$(_eng_basalt_build_get "$d" COMMIT)" == "$ref" ]] || continue
    _eng_basalt_image_resolve "$d" >/dev/null || continue     # its id, else an image of its layers
    cands+=("$d")
  done
  [[ ${#cands[@]} -gt 0 ]] || return 1
  # The note is install's "image=… bin=… [patch=<tag>]" or activate's "relinked basalt-<v>[+<tag>]".
  if [[ "$note" =~ (patch=|\+)(pr632-[0-9a-f]{12})($|[[:space:]]) ]]; then
    want="${BASH_REMATCH[2]}"
  elif [[ "$note" == image=* || "$note" == "relinked basalt-"* ]]; then
    want="<none>"                  # a record of an unpatched build
  elif pl="$(_eng_basalt_patches "$ref" 2>/dev/null)"; then
    while IFS= read -r t; do [[ -n "$t" ]] && ps+=("$t"); done <<< "$pl"
    want="$(_eng_basalt_patch_tag ${ps[@]+"${ps[@]}"})"
    [[ -n "$want" ]] || want="<none>"
  fi
  for d in "${cands[@]}"; do
    t="$(_eng_basalt_build_get "$d" PATCH_TAG)"
    if [[ -n "$want" && ( "$t" == "$want" || ( "$want" == "<none>" && -z "$t" ) ) ]]; then best="$d"; break; fi
  done
  if [[ -z "$best" ]]; then       # no build with that patch state: the newest BUILT (ISO-8601 UTC sorts as text)
    for d in "${cands[@]}"; do
      t="$(_eng_basalt_build_get "$d" BUILT)"
      if [[ -z "$best" || "$t" > "$best_t" ]]; then best="$d" best_t="$t"; fi
    done
  fi
  ln -sfn "$best" "$(_eng_basalt_active)"
  ENG_RESULT_VERSION="$v"; ENG_RESULT_REF="$ref"; ENG_RESULT_NOTE="relinked $(basename "$best")"
  return 0
}

# stage <version> <dir> — a bare one-commit repo of the source, the env image
# (docker save, by id: the tarball names no image; install --from tags it)
# and a MANIFEST, for install --from on a closed box. The patches are not
# staged: they travel in the checkout (and must be its reviewed ones).
eng_basalt_stage() {
  local v="$1" dir="$2" t
  _eng_basalt_resolve "$v" "${ENG_STAGE_DIGEST:-}" || return 1
  mkdir -p "$dir"
  rm -rf "${dir:?}/basalt.git"; git init -q --bare "$dir/basalt.git"
  git -C "$dir/basalt.git" fetch -q --depth 1 "$(_eng_basalt_url)" "$_BC" || { echo "could not fetch basalt ${_BC:0:12}" >&2; return 1; }
  [[ "$(git -C "$dir/basalt.git" rev-parse FETCH_HEAD)" == "$_BC" ]] || { echo "the remote did not serve ${_BC:0:12}" >&2; return 1; }
  git -C "$dir/basalt.git" update-ref refs/heads/ob-stage "$_BC"
  _eng_basalt_image_build || return 1
  t="openbeast-basalt-env-$(_eng_basalt_image_tag | cut -d: -f2)-$(ob_engine_arch).tar"
  _eng_basalt_docker save -o "$dir/$t" "$_BI" || return 1
  printf 'ENGINE=basalt\nVERSION=%s\nCOMMIT=%s\nIMAGE_TAR=%s\nIMAGE_TAR_SHA256=%s\nIMAGE_ID=%s\nDOCKERFILE_SHA256=%s\nARCH=%s\n' \
    "$_BV" "$_BC" "$t" "$(ob_engine_sha256 "$dir/$t")" "$_BI" "$(ob_engine_sha256 "$(_eng_basalt_dockerfile)")" "$(ob_engine_arch)" \
    > "$dir/MANIFEST"
  echo "staged Basalt $_BV (${_BC:0:12}) and its env image in $dir — on the closed box: scripts/engine.sh install basalt --from $dir"
  echo "  the weights travel separately: the default pack is built, not fetched (scripts/engines/inkling-sc117-pack.sh, docs/INSTALL.md); the stock pack: scripts/fetch-weight.sh Inkling-2-Mini-NVFP4-MX8.basalt (or copy either, then verify-weights.sh --file … --deep)"
}

# ── profiles: scripts/engines/basalt/profiles/<name>.env (KEY=VALUE, parsed,
# never sourced). PACK names a file in WEIGHTS_DIR pinned in
# scripts/weights.registry (scripts/verify-weights.sh checks it). ─────────────
# Basalt's default profile since 2026-11-25 (Max, DECISIONS-2026-11-25 §7): SC117's abliterated pack, the RTX 5090
# default until 2026-12-14 and its rollback and speed profile since. The stock pack stays a profile
# (inkling2-mini-stock): the rollback before it.
_ENG_BASALT_PROFILE_DEFAULT=inkling2-mini-sc117
eng_basalt_default_profile() { printf '%s\n' "$_ENG_BASALT_PROFILE_DEFAULT"; }

_eng_basalt_profile_path() {
  local p="$1"
  [[ "$p" == */* ]] && { printf '%s\n' "$p"; return; }
  printf '%s/%s.env\n' "$(_eng_basalt_profiles)" "${p%.env}"
}
_eng_basalt_pf_get() { # <file> <KEY>
  local line
  line="$(grep -E "^$2=" "$1" 2>/dev/null | tail -n1 || true)"
  line="${line#*=}"; line="${line%\"}"; line="${line#\"}"
  printf '%s\n' "$line"
}

# _eng_basalt_registry_row <file> — "sha256 bytes" of a registry pin, or fail.
_eng_basalt_registry_row() {
  awk -F'\t' -v n="$1" '$0 !~ /^#/ && $3 == n && length($1) == 64 && $1 !~ /[^0-9a-f]/ && $2 ~ /^[0-9]+$/ {print $1, $2; f = 1; exit} END {exit !f}' \
    "$REPO_DIR/scripts/weights.registry"
}

# _eng_basalt_profile_load <profile> — a valid profile with pinned weights.
# Sets PF_PROFILE_NAME PF_PACK PF_SERVED_MODEL_NAME PF_PARALLEL PF_MAX_CONTEXT
# PF_KV PF_ANSWER_ROOM PF_AGENT_PROFILE PF_MEASURED_ROW PF_MEASURED_BUILD
# PF_PATCHES PF_PACK_SHA256 PF_PACK_BYTES.
_eng_basalt_profile_load() {
  local f k row
  f="$(_eng_basalt_profile_path "$1")"
  [[ -f "$f" ]] || { echo "no Basalt profile $f (ls $(_eng_basalt_profiles))" >&2; return 1; }
  while IFS= read -r k; do
    case "$k" in PACK|SERVED_MODEL_NAME|PARALLEL|MAX_CONTEXT|KV|ANSWER_ROOM|AGENT_PROFILE|MEASURED_ROW|MEASURED_BUILD|PATCHES) ;;
      *) echo "$f: unknown key '$k'" >&2; return 1 ;; esac
  done < <(sed -nE 's/^([A-Z][A-Z0-9_]*)=.*/\1/p' "$f")
  PF_PROFILE_NAME="$(basename "$f" .env)"
  PF_PACK="$(_eng_basalt_pf_get "$f" PACK)"
  PF_SERVED_MODEL_NAME="$(_eng_basalt_pf_get "$f" SERVED_MODEL_NAME)"
  PF_PARALLEL="$(_eng_basalt_pf_get "$f" PARALLEL)"
  PF_MAX_CONTEXT="$(_eng_basalt_pf_get "$f" MAX_CONTEXT)"
  PF_KV="$(_eng_basalt_pf_get "$f" KV)"
  PF_ANSWER_ROOM="$(_eng_basalt_pf_get "$f" ANSWER_ROOM)"
  PF_AGENT_PROFILE="$(_eng_basalt_pf_get "$f" AGENT_PROFILE)"
  PF_MEASURED_ROW="$(_eng_basalt_pf_get "$f" MEASURED_ROW)"
  PF_PATCHES="$(_eng_basalt_pf_get "$f" PATCHES)"
  PF_MEASURED_BUILD="$(_eng_basalt_pf_get "$f" MEASURED_BUILD)"
  [[ "$PF_PACK" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*\.basalt$ ]] || { echo "$f: PACK='$PF_PACK' is not a .basalt file name" >&2; return 1; }
  [[ "$PF_SERVED_MODEL_NAME" =~ ^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$ ]] || { echo "$f: SERVED_MODEL_NAME is required (letters, digits, . _ : -)" >&2; return 1; }
  [[ "$PF_PARALLEL" =~ ^[1-8]$ ]] || { echo "$f: PARALLEL must be 1-8" >&2; return 1; }
  [[ "$PF_MAX_CONTEXT" =~ ^[1-9][0-9]{3,6}$ ]] || { echo "$f: MAX_CONTEXT must be a token count" >&2; return 1; }
  [[ "$PF_KV" =~ ^(fp16|int8|fp8|nvfp4|q4_0|k8v4)$ ]] || { echo "$f: KV='$PF_KV' is not a Basalt --kv value" >&2; return 1; }
  [[ "$PF_ANSWER_ROOM" =~ ^(auto|[0-9]{1,6})$ ]] || { echo "$f: ANSWER_ROOM must be auto or a token count" >&2; return 1; }
  # PATCHES: the local patches the serving build must carry, exactly (file names, space-separated), or none.
  [[ "$PF_PATCHES" =~ ^(none|basalt-pr632-[A-Za-z0-9._-]+\.patch( basalt-pr632-[A-Za-z0-9._-]+\.patch)*)$ ]] \
    || { echo "$f: PATCHES is required: 'none' or the basalt-pr632-*.patch file names the build must carry" >&2; return 1; }
  # Every name must be a reviewed patch: a typo would otherwise drop out of
  # _eng_basalt_profile_patches_for silently.
  local n
  if [[ "$PF_PATCHES" != none ]]; then
    for n in $PF_PATCHES; do
      [[ -n "$(_eng_basalt_patch_row "$n")" ]] \
        || { echo "$f: PATCHES names '$n', which is not a row of the reviewed patch table (_ENG_BASALT_PATCHES_REVIEWED in scripts/engines/basalt.sh: $(_eng_basalt_patches_reviewed | cut -f1 | paste -sd' ' -)) — refusing" >&2; return 1; }
    done
  fi
  # MEASURED_BUILD: the Basalt build MEASURED_ROW ran on, <version>@<commit>
  # (that build carried no local patch), so the banner can say when the serve
  # is another build. Optional; empty = not stated.
  [[ -z "$PF_MEASURED_BUILD" || "$PF_MEASURED_BUILD" =~ ^v[0-9]{1,6}(\.[0-9]{1,6}){1,3}@[0-9a-f]{40}$ ]] \
    || { echo "$f: MEASURED_BUILD='$PF_MEASURED_BUILD' is not <version>@<40-hex commit>" >&2; return 1; }
  row="$(_eng_basalt_registry_row "$PF_PACK")" \
    || { echo "$f: $PF_PACK has no sha256 pin in scripts/weights.registry" >&2; return 1; }
  read -r PF_PACK_SHA256 PF_PACK_BYTES <<< "$row"
  [[ "$(ob_engine_host_class)" == rig ]] || { echo "Basalt profiles run on the rig (this host is a $(ob_engine_host_class))" >&2; return 1; }
}

eng_basalt_profile_check() { _eng_basalt_profile_load "$1"; }

# _eng_basalt_build_patches <build dir> — the patch file names a build carries,
# sorted, space-separated ("none" when it is the pin exactly).
_eng_basalt_build_patches() {
  local p n out=""
  p="$(_eng_basalt_build_get "$1" PATCHES)"
  for n in $p; do out+="${n%%=*}"$'\n'; done
  out="$(printf '%s' "$out" | sed '/^$/d' | sort | paste -sd' ' -)"
  printf '%s\n' "${out:-none}"
}
_eng_basalt_sorted_words() { tr ' ' '\n' <<< "$1" | sed '/^$/d' | sort | paste -sd' ' -; }

# _eng_basalt_build_patches_reviewed <build dir> — every patch the build
# records is the REVIEWED one, by hash, not just by name: its row is written
# for the build's commit, and the diff-body sha256 the build recorded
# (PATCH_BODIES) is the row's. A record from before PATCH_BODIES carries the
# whole file's sha256 only (PATCHES name=sha256): that must be the sha256 of
# this checkout's file of that name, whose body hashes as reviewed. So a
# stale build of an earlier, unreviewed revision of a patch (same name, other
# bytes) is refused.
_eng_basalt_build_patches_reviewed() {
  local d="$1" c rec bodies e n h row want b f x
  c="$(_eng_basalt_build_get "$d" COMMIT)"
  rec="$(_eng_basalt_build_get "$d" PATCHES)"
  bodies="$(_eng_basalt_build_get "$d" PATCH_BODIES)"
  for e in $rec; do
    n="${e%%=*}" h="${e#*=}"
    row="$(_eng_basalt_patch_row "$n")"
    [[ -n "$row" ]] || { echo "the active Basalt build carries $n, which is not in the reviewed patch table — refusing: reinstall (engine.sh install basalt) or roll back" >&2; return 1; }
    [[ "$(cut -f2 <<< "$row")" == "$c" ]] || { echo "the active Basalt build carries $n, reviewed for $(cut -f2 <<< "$row" | cut -c1-12), on commit ${c:0:12} — refusing" >&2; return 1; }
    want="${row##*$'\t'}" b=""
    for x in $bodies; do [[ "${x%%=*}" == "$n" ]] && b="${x#*=}"; done
    if [[ -n "$b" ]]; then
      [[ "$b" == "$want" ]] || { echo "the active Basalt build applied $n with diff-body sha256 ${b:0:16}…, the reviewed table pins ${want:0:16}… — refusing: that build is of another revision of the patch; reinstall (engine.sh install basalt)" >&2; return 1; }
      continue
    fi
    f="$(_eng_basalt_patch_dir)/$n"
    if [[ ! -f "$f" || "$(_eng_basalt_patch_body_sha "$f")" != "$want" || "$(ob_engine_sha256 "$f")" != "$h" ]]; then
      echo "the active Basalt build applied $n with sha256 ${h:0:16}…, which is not the reviewed file (scripts/engines/patches/$n, diff body ${want:0:16}…) — refusing: that build is of another revision of the patch; reinstall (engine.sh install basalt)" >&2
      return 1
    fi
  done
}

# _eng_basalt_profile_patches_for <commit> — of the loaded profile's PATCHES,
# the names whose reviewed row is written for that commit, sorted,
# space-separated; "none" when the profile says none. A profile lists the
# patch for every reviewed version (the v0.5.7 one and its v0.7.3 port), so
# one profile serves the new build and the rollback. Fails when the profile
# names patches and none is reviewed for this commit: a profile that asks for
# the #588 fix never serves a build that has none written for it.
_eng_basalt_profile_patches_for() {
  local c="$1" n out=""
  [[ "$PF_PATCHES" == none ]] && { printf 'none\n'; return 0; }
  for n in $PF_PATCHES; do
    [[ "$(_eng_basalt_patch_row "$n" | cut -f2)" == "$c" ]] && out+="$n"$'\n'
  done
  out="$(printf '%s' "$out" | sed '/^$/d' | sort | paste -sd' ' -)"
  [[ -n "$out" ]] || return 1
  printf '%s\n' "$out"
}

# _eng_basalt_version_ge <v> <min> — v0.7.3 >= v0.7.0, numerically, field by field.
_eng_basalt_version_ge() {
  local -a a b
  local i x y
  IFS=. read -r -a a <<< "${1#v}"; IFS=. read -r -a b <<< "${2#v}"
  for i in 0 1 2 3; do
    x="${a[i]:-0}"; y="${b[i]:-0}"
    [[ "$x" =~ ^[0-9]+$ && "$y" =~ ^[0-9]+$ ]] || return 1
    (( 10#$x > 10#$y )) && return 0
    (( 10#$x < 10#$y )) && return 1
  done
  return 0
}

# _eng_basalt_slots_flag <version> — the serve flag that takes the profile's
# PARALLEL: --parallel up to v0.6.x; --max-running from v0.7.0, which removed
# the slot flags (0.7.0 changelog, #1286: "--batch, --slots and the config's
# parallel are gone ... --max-running caps them"; v0.7.3 has no --parallel at
# all, and 0.7.2 made --max-running 1 the default on every model).
_eng_basalt_slots_flag() {
  if [[ -n "$1" ]] && _eng_basalt_version_ge "$1" v0.7.0; then printf -- '--max-running\n'; else printf -- '--parallel\n'; fi
}

_eng_basalt_weights_dir() {
  local w
  # shellcheck source=/dev/null
  w="$( (source "$REPO_DIR/scripts/lib/weights.sh" >/dev/null 2>&1; printf '%s' "${WEIGHTS_DIR:-}") || true )"
  printf '%s\n' "${w:-$REPO_DIR/weights}"
}

# profile_locate <profile> — SP_LOCATE_RC 0 when the pack is in WEIGHTS_DIR at
# its pinned size (the quick check; the sha256 is verify-weights.sh --deep).
eng_basalt_profile_locate() {
  local w sz
  SP_LOCATE_RC=3 SP_MODEL_DIR=""
  _eng_basalt_profile_load "$1" >/dev/null || return 0
  w="$(_eng_basalt_weights_dir)"
  [[ -f "$w/$PF_PACK" ]] || return 0
  sz="$(wc -c < "$w/$PF_PACK" 2>/dev/null | tr -d ' ')"
  [[ "$sz" == "$PF_PACK_BYTES" ]] || { echo "$w/$PF_PACK is $sz bytes, the registry pins $PF_PACK_BYTES — scripts/verify-weights.sh --file $PF_PACK --deep" >&2; return 0; }
  SP_LOCATE_RC=0 SP_MODEL_DIR="$w"
}

# ── the sandbox network, and the probe that checks it ──────────────────────
# _eng_basalt_net — a user bridge with no NAT (no route out) on the interface
# ob-basalt0; created once. An existing network of that name must be the same
# thing, or no launch. Sets _BGW (its gateway: the host, seen from inside).
_eng_basalt_net() {
  local n="$_ENG_BASALT_NET" masq br
  _BGW=""
  if ! _eng_basalt_docker network inspect "$n" >/dev/null 2>&1; then
    _eng_basalt_docker network create --driver bridge \
      -o com.docker.network.bridge.enable_ip_masquerade=false \
      -o com.docker.network.bridge.name="$_ENG_BASALT_BRIDGE" \
      --label openbeast.engine=basalt "$n" >/dev/null \
      || { echo "could not create the docker network $n" >&2; return 1; }
  fi
  masq="$(_eng_basalt_docker network inspect -f '{{index .Options "com.docker.network.bridge.enable_ip_masquerade"}}' "$n" 2>/dev/null || true)"
  [[ "$masq" == false ]] || { echo "docker network $n has NAT (enable_ip_masquerade=${masq:-default true}) — remove it (docker network rm $n) and launch again" >&2; return 1; }
  br="$(_eng_basalt_docker network inspect -f '{{index .Options "com.docker.network.bridge.name"}}' "$n" 2>/dev/null || true)"
  [[ "$br" == "$_ENG_BASALT_BRIDGE" ]] || { echo "docker network $n is on interface '${br:-docker-chosen}', not $_ENG_BASALT_BRIDGE (the name the host firewall rule denies) — remove it (docker network rm $n) and launch again" >&2; return 1; }
  _BGW="$(_eng_basalt_docker network inspect -f '{{range .IPAM.Config}}{{.Gateway}} {{end}}' "$n" 2>/dev/null | awk '{print $1}')"
  [[ "$_BGW" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || { echo "could not read the IPv4 gateway of docker network $n (got '$_BGW')" >&2; return 1; }
}

# The probe (python3 -I, stdlib; argv[1] = the network's gateway): every line
# must say FAIL for the launch to go on (_ENG_BASALT_PROBE_LINES of them).
#   dns   getaddrinfo of public names (Docker's embedded DNS, then --dns 127.0.0.1)
#   tcp   TCP out to public addresses, and to the host's sshd on the gateway
#   udp53 a raw DNS query for example.com straight to a resolver, bypassing
#         resolv.conf: the gateway, 172.17.0.1 (docker0, where a host resolver
#         for containers usually listens) and 1.1.1.1. Any reply = a channel out.
_ENG_BASALT_PROBE='import socket, struct, sys
socket.setdefaulttimeout(3)
gw = sys.argv[1]
for n in ("example.com", "huggingface.co", "github.com"):
    try:
        socket.getaddrinfo(n, 443)
        print("dns", n, "RESOLVED")
    except Exception as e:
        print("dns", n, "FAIL", type(e).__name__)
for h, p in (("1.1.1.1", 443), ("8.8.8.8", 53), (gw, 22)):
    try:
        socket.create_connection((h, p), 3).close()
        print("tcp", h, p, "CONNECTED")
    except Exception as e:
        print("tcp", h, p, "FAIL", type(e).__name__)
q = struct.pack(">HHHHHH", 0x4f42, 0x0100, 1, 0, 0, 0) + b"".join(bytes([len(x)]) + x for x in (b"example", b"com")) + b"\0" + struct.pack(">HH", 1, 1)
for h in (gw, "172.17.0.1", "1.1.1.1"):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((h, 53))
        s.send(q)
        s.recv(512)
        print("udp53", h, 53, "ANSWERED")
    except Exception as e:
        print("udp53", h, 53, "FAIL", type(e).__name__)
    finally:
        s.close()'
_ENG_BASALT_PROBE_LINES=9

# _eng_basalt_sandbox_args — the network and isolation flags the probe and the
# server share (so the probe proves the server's sandbox, not another one).
_eng_basalt_sandbox_args() {
  local uid gid pids mem
  uid="${OB_ENGINE_BASALT_UID:-$(id -u)}"; gid="${OB_ENGINE_BASALT_GID:-$(id -g)}"
  pids="$(_eng_basalt_conf ENGINE_BASALT_PIDS)"; pids="${pids:-$_ENG_BASALT_PIDS_DEFAULT}"
  mem="$(_eng_basalt_conf ENGINE_BASALT_MEMORY)"; mem="${mem:-$_ENG_BASALT_MEMORY_DEFAULT}"
  [[ "$uid" =~ ^[0-9]+$ && "$uid" != 0 && "$gid" =~ ^[0-9]+$ && "$gid" != 0 ]] \
    || { echo "Basalt runs as a non-root uid:gid (got $uid:$gid) — run the stack as a normal user" >&2; return 1; }
  [[ "$pids" =~ ^[1-9][0-9]{1,5}$ ]] || { echo "ENGINE_BASALT_PIDS='$pids' is not a limit (10-999999)" >&2; return 1; }
  [[ "$mem" =~ ^[1-9][0-9]{0,4}[mg]$ ]] || { echo "ENGINE_BASALT_MEMORY='$mem' is not a limit like 32g" >&2; return 1; }
  _BSB=(--network "$_ENG_BASALT_NET" --dns 127.0.0.1
    --read-only --tmpfs "$_ENG_BASALT_TMPFS"
    --user "$uid:$gid" --cap-drop ALL --security-opt no-new-privileges
    --pids-limit "$pids" --memory "$mem" --memory-swap "$mem"
    -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1)
}

# _eng_basalt_probe <image> <gateway> — 0 only when nothing resolves, nothing
# connects and no resolver answers a raw query.
_eng_basalt_probe() {
  local img="$1" gw="$2" out
  out="$(_eng_basalt_docker run --rm "${_BSB[@]}" --entrypoint python3 "$img" -I -c "$_ENG_BASALT_PROBE" "$gw" 2>&1)" \
    || { echo "the sandbox probe did not run: $out" >&2; return 1; }
  if grep -qE 'RESOLVED|CONNECTED|ANSWERED' <<< "$out" || [[ "$(grep -c ' FAIL ' <<< "$out")" -ne $_ENG_BASALT_PROBE_LINES ]]; then
    echo "REFUSING to serve: the Basalt sandbox is not closed (DNS, TCP or a raw DNS query reached out):" >&2
    printf '  %s\n' "$out" >&2
    grep -q '^udp53 .* ANSWERED' <<< "$out" \
      && echo "  a resolver answers on the bridge: deny the sandbox's interface on the host (sudo ufw insert 1 deny in on $_ENG_BASALT_BRIDGE; docs/ENGINES.md)" >&2
    return 1
  fi
  echo "sandbox probe: no DNS, no TCP out, no raw DNS answer ($(tr '\n' ';' <<< "$out" | sed 's/;$//'))"
}

# _eng_basalt_row_label <build dir> <served patches> — how the banner names the
# loaded profile's board row against the build that serves it. "row R" only
# when the build is the one R measured (MEASURED_BUILD, no patch); otherwise
# it says what R measured and what serves now, e.g.
#   profile of row INK-T2-SC117, measured on Basalt v0.5.7 (400b411c5803,
#   unpatched); now serving v0.7.3 (fc721dec25ad) + basalt-pr632-v073-fc721dec.patch
_eng_basalt_row_label() {
  local d="$1" sp="${2:-none}" mv mc bv bc now
  bv="$(_eng_basalt_build_get "$d" VERSION 2>/dev/null || true)"
  bc="$(_eng_basalt_build_get "$d" COMMIT 2>/dev/null || true)"
  now="${bv:-?} (${bc:0:12})"
  [[ "$sp" == none ]] || now+=" + $sp"
  if [[ -z "$PF_MEASURED_BUILD" ]]; then     # a profile that does not say which build its row ran
    if [[ "$sp" == none ]]; then printf 'row %s\n' "$PF_MEASURED_ROW"
    else printf "profile of row %s; now serving %s\n" "$PF_MEASURED_ROW" "$now"; fi
    return
  fi
  mv="${PF_MEASURED_BUILD%@*}" mc="${PF_MEASURED_BUILD#*@}"
  if [[ "$bc" == "$mc" && "$sp" == none ]]; then printf 'row %s\n' "$PF_MEASURED_ROW"; return; fi
  printf 'profile of row %s, measured on Basalt %s (%s, unpatched); now serving %s\n' \
    "$PF_MEASURED_ROW" "$mv" "${mc:0:12}" "$now"
}

# ── managed, single host ───────────────────────────────────────────────────
# launch — foreground. ENG_PRINT=1 prints the server's docker command only.
eng_basalt_launch() {
  local profile home img host port cname keyf="" w pin child rc=0 gpus bver served_patches=""
  profile="${OPENBEAST_ENGINE_PROFILE:-$(ob_engine_conf_get ENGINE_PROFILE)}"
  profile="${profile:-$(eng_basalt_default_profile)}"
  eng_basalt_profile_check "$profile" || return 1
  read -r host port < <(ob_engine_url_hostport "${INFERENCE_URL:-http://127.0.0.1:8080}")
  # Port 127.0.0.1 only: a remote client reaches the model through beast-gate.
  case "$host" in
    127.0.0.1|localhost) ;;
    *) echo "Basalt is published on 127.0.0.1 only; INFERENCE_URL names '$host' — use http://127.0.0.1:$port (remote clients go through beast-gate, EDGE_GATE=true)" >&2
       return 1 ;;
  esac
  # The build the link names, resolved: the mount must not move under a relink.
  home="$(_eng_basalt_active)"
  [[ -d "$home" ]] && home="$(cd "$home" && pwd -P)"
  img="$(_eng_basalt_build_get "$home" IMAGE_ID 2>/dev/null || true)"
  pin="$(ob_engine_conf_get ENGINE_PIN_BASALT)"
  w="$(_eng_basalt_weights_dir)"
  if [[ "${ENG_PRINT:-0}" != 1 ]]; then
    [[ -x "$home/bin/basalt" && "$img" =~ ^sha256:[0-9a-f]{64}$ ]] \
      || { echo "Basalt is not installed — scripts/engine.sh install basalt" >&2; return 1; }
    # The recorded env image, or one with its layers when that id is gone.
    img="$(_eng_basalt_image_resolve "$home")" \
      || { echo "the env image $(_eng_basalt_build_get "$home" IMAGE_ID | cut -c1-19)… of the active Basalt build is not on this box, and no openbeast-basalt-env image has its layers — reinstall (engine.sh install basalt, or --from a staged folder offline) or roll back" >&2; return 1; }
    if [[ -n "$pin" && "${pin#*@}" != "$(_eng_basalt_build_get "$home" COMMIT)" ]]; then
      echo "the active Basalt build is $(_eng_basalt_build_get "$home" COMMIT | cut -c1-12), the pin is ${pin#*@} — engine.sh install basalt --version ${pin%%@*} (or rollback)" >&2
      return 1
    fi
    # The profile names the build it serves: a patched build under a profile
    # of the unpatched pin (or the reverse) is another serve than the row it
    # names. Of the profile's PATCHES, the ones written for the build's commit
    # are what the build must carry, exactly.
    local bp bc
    bc="$(_eng_basalt_build_get "$home" COMMIT)"
    bp="$(_eng_basalt_build_patches "$home")"
    served_patches="$(_eng_basalt_profile_patches_for "$bc")" || {
      echo "the profile $PF_PROFILE_NAME serves PATCHES='$PF_PATCHES', and none of them is reviewed for the active build's commit ${bc:0:12} — refusing: install a reviewed version (engine.sh install basalt), roll back, or review a patch for this commit (the Strata report §16 is the template)" >&2
      return 1
    }
    if [[ "$bp" != "$served_patches" ]]; then
      echo "the active Basalt build carries patches '$bp', the profile $PF_PROFILE_NAME serves '$served_patches' on commit ${bc:0:12} (PATCHES='$PF_PATCHES') — refusing: reinstall (engine.sh install basalt; ENGINE_BASALT_PATCHES=none builds the pin), roll back, or use a profile that names this build" >&2
      return 1
    fi
    # The names match; the bytes must be the reviewed ones too.
    _eng_basalt_build_patches_reviewed "$home" || return 1
    eng_basalt_profile_locate "$profile"
    [[ $SP_LOCATE_RC -eq 0 ]] || { echo "the pack $PF_PACK is not in $w at its pinned size — scripts/fetch-weight.sh $PF_PACK" >&2; return 1; }
    local cc
    cc="$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -n1 | tr -d ' ')"
    [[ "$cc" == 12.0 ]] \
      || { echo "this Basalt build is sm_120 only (RTX 5090 class); this GPU reports compute capability '${cc:-none}'" >&2; return 1; }
  else
    img="${img:-openbeast-basalt-env:NOT-INSTALLED}"
  fi
  # The build's version picks the slots flag; with no build (a print before the
  # install), the pin's, else the newest reviewed.
  bver="$(_eng_basalt_build_get "$home" VERSION 2>/dev/null || true)"
  [[ -n "$bver" ]] || bver="${pin%%@*}"
  [[ -n "$bver" ]] || bver="$(_eng_basalt_reviewed | tail -n1 | cut -f1)"
  _eng_basalt_sandbox_args || return 1
  cname="$(_eng_basalt_cname)"
  gpus="$(_eng_basalt_conf ENGINE_BASALT_GPUS)"; gpus="${gpus:-device=0}"
  [[ "$gpus" =~ ^(all|device=[0-9]+)$ ]] || { echo "ENGINE_BASALT_GPUS='$gpus' is not 'device=N' or 'all'" >&2; return 1; }
  local -a CMD=(docker run --rm --init --name "$cname" --label "openbeast.engine=basalt" --label "openbeast.repo=$REPO_DIR"
    --gpus "$gpus" "${_BSB[@]}" -p "127.0.0.1:$port:$port"
    --ulimit memlock=-1 --shm-size 2g
    -v "$home:/opt/basalt:ro" -v "$w/$PF_PACK:/models/$PF_PACK:ro")
  if [[ -n "${LLAMA_API_KEY:-}" ]]; then
    keyf="${RUN_DIR:-$REPO_DIR/.run}/basalt-api-key"
    CMD+=(-v "$keyf:/run/basalt.key:ro")
  fi
  CMD+=(-w /opt/basalt "$img" /opt/basalt/bin/basalt serve --model "/models/$PF_PACK"
    --alias "$PF_SERVED_MODEL_NAME" --host 0.0.0.0 --port "$port"
    "$(_eng_basalt_slots_flag "$bver")" "$PF_PARALLEL" --max-context "$PF_MAX_CONTEXT" --kv "$PF_KV" --answer-room "$PF_ANSWER_ROOM")
  [[ -n "$keyf" ]] && CMD+=(--api-key-file /run/basalt.key)
  CMD[0]="${OB_ENGINE_DOCKER:-docker}"
  if [[ "${ENG_PRINT:-0}" == 1 ]]; then
    sp_print_cmd "${CMD[@]}" 2>/dev/null || { local a o=""; for a in "${CMD[@]}"; do o+="$(printf '%q' "$a") "; done; printf '%s\n' "${o% }"; }
    return 0
  fi
  _eng_basalt_net || return 1
  _eng_basalt_probe "$img" "$_BGW" || return 1
  if [[ -n "$keyf" ]]; then
    ( umask 077; mkdir -p "$(dirname "$keyf")"; printf '%s\n' "$LLAMA_API_KEY" > "$keyf.tmp"; mv -f "$keyf.tmp" "$keyf" )
  fi
  # A container of THIS checkout left by a SIGKILLed launcher holds the port
  # and the GPU: it is ours by name, so it goes.
  _eng_basalt_docker rm -f "$cname" >/dev/null 2>&1 || true
  local prow
  prow="$(_eng_basalt_row_label "$home" "$served_patches")"
  echo "Basalt $(eng_basalt_installed 2>/dev/null || echo '?'): $PF_PROFILE_NAME ($PF_SERVED_MODEL_NAME, $prow) on http://127.0.0.1:$port — container $cname"
  "${CMD[@]}" &
  child=$!
  trap '_eng_basalt_docker stop -t 30 "'"$cname"'" >/dev/null 2>&1 || true; wait '"$child"' 2>/dev/null; exit 143' TERM INT
  wait "$child" || rc=$?
  return "$rc"
}

# ready <url> — /health 200, status ok, the model loaded (serve/handler.py:415-421 at 400b411c;
# the same shape at the v0.7.3 pin, docs/reports/BASALT_V073_UPGRADE-2026-12-15.md §5).
eng_basalt_ready() {
  local body
  body="$(curl -fsS -m 3 "${1%/}/health" 2>/dev/null)" || return 1
  python3 -c 'import json,sys; d=json.loads(sys.argv[1]); sys.exit(0 if d.get("status") == "ok" and d.get("loaded") is True and d.get("service") == "basalt" else 1)' "$body" 2>/dev/null
}

# owns_port <pid> <port> — ours: the launcher is alive and its container runs.
eng_basalt_owns_port() {
  kill -0 "$1" 2>/dev/null || return 1
  [[ "$(_eng_basalt_docker inspect -f '{{.State.Running}}' "$(_eng_basalt_cname)" 2>/dev/null)" == true ]]
}

# stop — the managed container of THIS checkout (stop.sh). Idempotent.
eng_basalt_stop() {
  local c; c="$(_eng_basalt_cname)"
  if _eng_basalt_docker inspect "$c" >/dev/null 2>&1; then
    _eng_basalt_docker stop -t 30 "$c" >/dev/null 2>&1 && echo "Basalt container $c stopped."
  fi
  return 0
}
