#!/bin/bash
# llama-serving: serve.sh, its siblings (run.sh, serve-instinct-scorer.sh,
# measure-vram.sh, the MTP profilers) and the weight check they share.
# Hermetic, like test_scripts.sh §8b: every case runs a throwaway copy of the
# scripts with stub binaries (llama-server, llama-cli, nvidia-smi, curl,
# gpu-lease.sh). Nothing here reads this box's GPU or weights, binds a port
# the stack uses, or touches a real openbeast.conf. GNU userland (stat -c,
# truncate) — run it where the stack runs (Linux).
#
# Every case is a finding of the 2026-11 llama-serving review; the comment
# above it names which.
set -uo pipefail
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PASS=0; FAIL=0
pass() { echo "  ✓ $1"; PASS=$((PASS + 1)); }
fail() { echo "  ✗ $1"; FAIL=$((FAIL + 1)); }
# shellcheck source=lib/portable.sh
source "$REPO_DIR/tests/lib/portable.sh"
SCRATCHES=(); PIDS=()
cleanup() {
  local d p
  for p in ${PIDS[@]+"${PIDS[@]}"}; do _is_pid "$p" && { kill "$p" 2>/dev/null; wait "$p" 2>/dev/null; }; done
  for d in "${SCRATCHES[@]}"; do rm -rf "$d"; done
  return 0
}
trap cleanup EXIT
_mk() { local d; d="$(mktemp -d)"; SCRATCHES+=("$d"); printf '%s' "$d"; }

# --- the serve.sh rig: a copy of serve.sh + lib, a stub llama-server that
# records its argv ($SV/argv) and environment ($SV/env), a stub nvidia-smi
# that reports the cards in $SV/gpus.
SV="$(_mk)"
mkdir -p "$SV/scripts/lib" "$SV/llama.cpp/build/bin" "$SV/weights" "$SV/bin" "$SV/home"
cp "$REPO_DIR/scripts/serve.sh" "$REPO_DIR/scripts/run.sh" "$SV/scripts/"
cp "$REPO_DIR"/scripts/lib/*.sh "$SV/scripts/lib/"
printf 'SEARXNG_SECRET=x\n' > "$SV/openbeast.conf"
: > "$SV/scripts/weights.registry"
cat > "$SV/llama.cpp/build/bin/llama-server" <<SH
#!/bin/bash
if [[ " \$* " == *" --help "* ]]; then cat "$SV/help.txt" 2>/dev/null; exit 0; fi
printf '%s\n' "\$@" > "$SV/argv"
env > "$SV/env"
SH
cat > "$SV/llama.cpp/build/bin/llama-cli" <<SH
#!/bin/bash
printf '%s\n' "\$@" > "$SV/cli-argv"
env > "$SV/cli-env"
SH
cat > "$SV/bin/nvidia-smi" <<SH
#!/bin/bash
[[ -s "$SV/gpus" ]] || exit 1
case "\$*" in
  *memory.total*) cat "$SV/gpus" ;;
  *name*)         sed 's/.*/Stub GPU/' "$SV/gpus" ;;
esac
exit 0
SH
# tailscale answers "not here" unless a case says otherwise: serve.sh asks it
# for the tailnet name (the :8443 origin), and the host's own must not leak in.
printf '#!/bin/bash\nexit 1\n' > "$SV/bin/tailscale"
chmod +x "$SV/llama.cpp/build/bin/llama-server" "$SV/llama.cpp/build/bin/llama-cli" "$SV/bin/nvidia-smi" "$SV/bin/tailscale"
printf 'usage: llama-server\n-cram, --cache-ram N   set the maximum cache size in MiB (default: 8192)\n' > "$SV/help.txt"
: > "$SV/gpus"
# _pin <file> [bytes] — a registry row for weights/<file> (its real size by default),
# in the six-field form with the licence column; verify-weights.sh below keeps
# the old five-field form, which every reader must still accept.
_pin() {
  local b="${2:-$(stat -L -c%s "$SV/weights/$1")}"
  printf '%s\t%s\t%s\torg/repo\t-\tapache-2.0 + AUP https://example.invalid/aup\n' "$(printf '0%.0s' {1..64})" "$b" "$1" >> "$SV/scripts/weights.registry"
}
# _serve [ENV=val...] -- <serve.sh args>  -> SV_OUT, SV_RC
_serve() {
  local envs=()
  while [[ "$1" != "--" ]]; do envs+=("$1"); shift; done; shift
  rm -f "$SV/argv" "$SV/env"; SV_RC=0
  SV_OUT="$(env -i HOME="$SV/home" PATH="$SV/bin:/usr/bin:/bin" ${envs[@]+"${envs[@]}"} \
    bash "$SV/scripts/serve.sh" "$@" 2>&1)" || SV_RC=$?
}
_sv_arg() { awk -v f="$1" 'p {print; exit} $0 == f {p = 1}' "$SV/argv" 2>/dev/null || true; }
_launched() { [[ -s "$SV/argv" ]]; }
# _run [ENV=val...] <cmd...>  -> RUN_OUT, RUN_RC (run.sh and the run-*.sh presets)
_run() { rm -f "$SV/cli-argv" "$SV/cli-env"; RUN_RC=0
  RUN_OUT="$(env -i HOME="$SV/home" PATH="$SV/bin:/usr/bin:/bin" "$@" 2>&1)" || RUN_RC=$?; }

echo ""
echo "weights behind a symlink (stat without -L):"
head -c 4096 /dev/zero > "$SV/weights/blob-4096"
ln -s "$SV/weights/blob-4096" "$SV/weights/linked.gguf"
_pin linked.gguf 4096
_serve OPENBEAST_WEIGHT_ENFORCE=strict -- -m "$SV/weights/linked.gguf" -c 8192
if [[ $SV_RC -eq 0 ]] && _launched && [[ "$SV_OUT" != *"registry pins"* ]]; then
  pass "a symlinked, correctly pinned weight launches under WEIGHT_ENFORCE=strict"
else
  fail "symlinked pinned weight under strict (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
fi
# The context scaler must see the size of what the link points at.
truncate -s 19535701408 "$SV/weights/big-blob"
ln -s "$SV/weights/big-blob" "$SV/weights/big-linked.gguf"
cp --sparse=always "$SV/weights/big-blob" "$SV/weights/big-real.gguf" 2>/dev/null \
  || truncate -s 19535701408 "$SV/weights/big-real.gguf"
printf '24564\n' > "$SV/gpus"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/big-real.gguf" -c 262144;   _c_real="$(_sv_arg -c)"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/big-linked.gguf" -c 262144; _c_link="$(_sv_arg -c)"
: > "$SV/gpus"
if [[ -n "$_c_real" && "$_c_real" == "$_c_link" && "$_c_real" -lt 262144 ]]; then
  pass "…and the context scaler budgets a symlinked weight at its real size (-c $_c_link)"
else
  fail "context for a symlinked 19.5 GB weight on a 24 GB card: -c '$_c_link', the same file unlinked: -c '$_c_real'"
fi
# verify-weights.sh is the operator's size check on the same files.
VW="$(_mk)"; mkdir -p "$VW/scripts/lib" "$VW/weights"
cp "$REPO_DIR/scripts/verify-weights.sh" "$VW/scripts/"; cp "$REPO_DIR"/scripts/lib/*.sh "$VW/scripts/lib/"
head -c 4096 /dev/zero > "$VW/blob"; ln -s "$VW/blob" "$VW/weights/linked.gguf"
printf '%s\t4096\tlinked.gguf\torg/repo\t-\n' "$(printf '0%.0s' {1..64})" > "$VW/scripts/weights.registry"
_vw_rc=0; _vw_out="$(env -i HOME="$VW" PATH=/usr/bin:/bin OPENBEAST_WEIGHTS_DIR="$VW/weights" bash "$VW/scripts/verify-weights.sh" 2>&1)" || _vw_rc=$?
[[ $_vw_rc -eq 0 && "$_vw_out" != *FAIL* ]] && pass "verify-weights.sh passes a symlinked weight of the pinned size" \
  || fail "verify-weights.sh on a symlinked weight (rc=$_vw_rc): $(tr '\n' ' ' <<< "$_vw_out")"

echo ""
echo "the whole weight set is checked (split shards, --mmproj, -md):"
for _i in 1 2 3; do head -c 2048 /dev/zero > "$SV/weights/Big-0000${_i}-of-00003.gguf"; done
_pin Big-00001-of-00003.gguf; _pin Big-00002-of-00003.gguf 9999; _pin Big-00003-of-00003.gguf
_serve OPENBEAST_WEIGHT_ENFORCE=strict -- -m "$SV/weights/Big-00001-of-00003.gguf" -c 8192
if [[ $SV_RC -eq 3 ]] && ! _launched && [[ "$SV_OUT" == *"Big-00002-of-00003.gguf' is 2048 bytes, registry pins 9999"* ]]; then
  pass "strict refuses (exit 3) when shard 2 of a split GGUF has the wrong size"
else
  fail "a wrong-size shard 2 under strict (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
fi
head -c 100 /dev/zero > "$SV/weights/proj.gguf"; _pin proj.gguf 101
head -c 4096 /dev/zero > "$SV/weights/main.gguf"; _pin main.gguf
_serve OPENBEAST_WEIGHT_ENFORCE=strict -- -m "$SV/weights/main.gguf" -c 8192 --mmproj "$SV/weights/proj.gguf"
[[ $SV_RC -eq 3 ]] && ! _launched && [[ "$SV_OUT" == *"'proj.gguf' is 100 bytes"* ]] \
  && pass "…and a wrong-size --mmproj" || fail "a wrong-size --mmproj under strict (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
head -c 100 /dev/zero > "$SV/weights/draft.gguf"
_serve OPENBEAST_WEIGHT_ENFORCE=strict -- -m "$SV/weights/main.gguf" -c 8192 -md "$SV/weights/draft.gguf"
[[ $SV_RC -eq 3 ]] && ! _launched && [[ "$SV_OUT" == *"'draft.gguf' is NOT in scripts/weights.registry"* ]] \
  && pass "…and an unpinned -md draft model" || fail "an unpinned -md under strict (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
head -c 100 /dev/zero > "$SV/weights/pending.gguf"
printf 'PENDING\t0\tpending.gguf\torg/repo\t-\n' >> "$SV/scripts/weights.registry"
_serve OPENBEAST_WEIGHT_ENFORCE=strict -- -m "$SV/weights/main.gguf" -c 8192 --mmproj "$SV/weights/pending.gguf"
[[ $SV_RC -eq 3 ]] && ! _launched && [[ "$SV_OUT" == *"'pending.gguf' is pinned PENDING"* ]] \
  && pass "…and a PENDING row (nothing to check the file against)" || fail "a PENDING-pinned file under strict (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
_pin Big-00002-of-00003.gguf   # the right size; first matching row wins, so rebuild
grep -v $'\tBig-00002-of-00003.gguf\t' "$SV/scripts/weights.registry" > "$SV/reg.tmp"; mv "$SV/reg.tmp" "$SV/scripts/weights.registry"; _pin Big-00002-of-00003.gguf
_pin draft.gguf; grep -v $'\tproj.gguf\t' "$SV/scripts/weights.registry" > "$SV/reg.tmp"; mv "$SV/reg.tmp" "$SV/scripts/weights.registry"; _pin proj.gguf
_serve OPENBEAST_WEIGHT_ENFORCE=strict -- -m "$SV/weights/Big-00001-of-00003.gguf" -c 8192 --mmproj "$SV/weights/proj.gguf" -md "$SV/weights/draft.gguf"
[[ $SV_RC -eq 0 ]] && _launched && pass "…a fully pinned set (3 shards, mmproj, draft) launches under strict (control)" \
  || fail "a fully pinned weight set was refused (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
_serve OPENBEAST_WEIGHT_ENFORCE=warn -- -m "$SV/weights/main.gguf" -c 8192 --mmproj "$SV/weights/pending.gguf"
[[ $SV_RC -eq 0 ]] && _launched && [[ "$SV_OUT" == *"WARNING: weight 'pending.gguf' is pinned PENDING"* ]] \
  && pass "…and warn mode warns about the extra file but launches" || fail "warn mode on a PENDING mmproj (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
# The scaler counts every shard: three 6 GiB shards cost what one 18 GiB file does.
for _i in 1 2 3; do truncate -s 6442450944 "$SV/weights/Six-0000${_i}-of-00003.gguf"; done
truncate -s 19327352832 "$SV/weights/Eighteen.gguf"
printf '24564\n' > "$SV/gpus"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/Six-00001-of-00003.gguf" -c 262144; _c_split="$(_sv_arg -c)"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/Eighteen.gguf" -c 262144;          _c_one="$(_sv_arg -c)"
[[ -n "$_c_one" && "$_c_split" == "$_c_one" ]] && pass "the context scaler sums the shards of a split GGUF (-c $_c_split)" \
  || fail "split GGUF context: -c '$_c_split', one file of the same total: -c '$_c_one'"
# With expert weights kept in host RAM the GGUF size says nothing about VRAM:
# no scaling and no false "can't hold this model's weights".
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/Six-00001-of-00003.gguf" -c 262144 --n-cpu-moe 35
[[ "$(_sv_arg -c)" == "262144" && "$SV_OUT" != *"can't hold this model"* && "$SV_OUT" == *"host RAM"* ]] \
  && pass "…and leaves -c alone (with a note) when --n-cpu-moe keeps weights in host RAM" \
  || fail "--n-cpu-moe launch was context-scaled: -c '$(_sv_arg -c)' :: $(grep -i context <<< "$SV_OUT" | tr '\n' ' ')"
: > "$SV/gpus"

echo ""
echo "host prompt cache vs the stack's memory scope:"
_pcm() { ( source "$REPO_DIR/scripts/lib/hardware.sh"; ob_prompt_cache_mb "$@" ); }
# 122 GB rig (127,926,272 kB), MEM_LIMIT_PCT 75 -> 93,696 MiB scope.
if [[ "$(_pcm 127926272)" == "43724" && "$(_pcm 127926272 75 0)" == "43724" \
      && "$(_pcm 127926272 75 66560)" == "18944" && "$(_pcm 127926272 75 94208)" == "0" ]]; then
  pass "ob_prompt_cache_mb: host-resident weights come out of the scope first (none: unchanged 35%)"
else
  fail "ob_prompt_cache_mb with host weights: none $(_pcm 127926272 75 0) (43724), 65 GiB $(_pcm 127926272 75 66560) (18944), 92 GiB $(_pcm 127926272 75 94208) (0)"
fi
# serve.sh e2e: a CPU-offloaded weight set as big as this host's scope gets no
# auto cache (the server default), a GPU-resident one keeps the auto size.
_memkb="$(awk '/^MemTotal:/ {print $2; exit}' /proc/meminfo)"
truncate -s $(( _memkb * 1024 * 3 / 4 )) "$SV/weights/Huge.gguf"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/Huge.gguf" -c 8192 --n-cpu-moe 35 --load-mode none
_pc_cpu="$(_sv_arg --cache-ram)"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/Huge.gguf" -c 8192
_pc_gpu="$(_sv_arg --cache-ram)"
_auto="$(_pcm "$_memkb")"; [[ "$_auto" == "0" ]] && _auto=""
if [[ -z "$_pc_cpu" && "$_pc_gpu" == "$_auto" ]]; then
  pass "serve.sh: no auto --cache-ram beside host-resident weights that fill the scope (GPU-resident: ${_pc_gpu:-none})"
else
  fail "auto --cache-ram: CPU-offloaded '$_pc_cpu' (want none), GPU-resident '$_pc_gpu' (want '$_auto')"
fi
rm -f "$SV/weights/Huge.gguf"
# Review U067-18: an -ot that names no CPU buffer keeps nothing in host RAM;
# a CPU one does, and a declared OB_HOST_RESIDENT_MIB is what the cache's
# budget subtracts (not the whole file).
truncate -s $(( _memkb * 1024 * 3 / 4 )) "$SV/weights/Huge.gguf"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/Huge.gguf" -c 8192 -ot 'exps=CUDA0'
_pc_gpuot="$(_sv_arg --cache-ram)"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/Huge.gguf" -c 8192 -ot 'blk\.1\.=CUDA0,exps=CPU'
_pc_cpuot="$(_sv_arg --cache-ram)"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/Huge.gguf" -c 8192 --override-tensor=exps=CPU
_pc_cpuot2="$(_sv_arg --cache-ram)"
_serve OPENBEAST_WEIGHT_ENFORCE=off OB_HOST_RESIDENT_MIB=1024 -- -m "$SV/weights/Huge.gguf" -c 8192 -ot 'per_layer_token_embd=CPU'
_pc_decl="$(_sv_arg --cache-ram)"
_want_decl="$(_pcm "$_memkb" 75 1024)"; [[ "$_want_decl" == "0" ]] && _want_decl=""
if [[ "$_pc_gpuot" == "$_auto" && -z "$_pc_cpuot" && -z "$_pc_cpuot2" && "$_pc_decl" == "$_want_decl" ]]; then
  pass "serve.sh: -ot to a GPU buffer is not host-resident, a CPU one is (in a list too), and OB_HOST_RESIDENT_MIB sets the share"
else
  fail "-ot host-resident detection: GPU-only '$_pc_gpuot' (want '$_auto'), CPU '$_pc_cpuot' / '$_pc_cpuot2' (want none), declared 1024 '$_pc_decl' (want '$_want_decl')"
fi
rm -f "$SV/weights/Huge.gguf"
# With the host share declared the context scaler runs again, on the rest of
# the file; undeclared, an -ot=CPU launch keeps its measured -c.
truncate -s 33102024960 "$SV/weights/Mix.gguf"
printf '24564\n' > "$SV/gpus"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/Mix.gguf" -c 262144 -ot 'per_layer_token_embd=CPU'
_c_undecl="$(_sv_arg -c)"
_serve OPENBEAST_WEIGHT_ENFORCE=off OB_HOST_RESIDENT_MIB=11000 -- -m "$SV/weights/Mix.gguf" -c 262144 -ot 'per_layer_token_embd=CPU'
_c_decl="$(_sv_arg -c)"
_c_want="$( source "$REPO_DIR/scripts/lib/hardware.sh"; ob_scale_context 262144 24564 $(( (33102024960 + 1048575) / 1048576 - 11000 )) )"
printf '32607\n' > "$SV/gpus"
_serve OPENBEAST_WEIGHT_ENFORCE=off OB_HOST_RESIDENT_MIB=11000 -- -m "$SV/weights/Mix.gguf" -c 262144 -ot 'per_layer_token_embd=CPU'
_c_ref="$(_sv_arg -c)"
: > "$SV/gpus"
if [[ "$_c_undecl" == "262144" && -n "$_c_decl" && "$_c_decl" == "$_c_want" && "$_c_decl" -lt 262144 && "$_c_ref" == "262144" ]]; then
  pass "…a declared share re-enables context scaling on a 24 GB card (-c $_c_decl), the reference card keeps 262144"
else
  fail "declared host share and -c: undeclared '$_c_undecl' (262144), declared on 24 GB '$_c_decl' (want '$_c_want'), on the 5090 '$_c_ref' (262144)"
fi
# On the 122 GB reference rig the 5090 default's prompt cache is the same
# whether the whole 33.1 GB file or the declared 11000 MiB is subtracted.
[[ "$(_pcm 127926272 75 31569)" == "$(_pcm 127926272 75 11000)" && "$(_pcm 127926272 75 11000)" == "43724" ]] \
  && pass "…and on the 122 GB rig the 5090 default's --cache-ram is unchanged by its declaration (43724 MiB)" \
  || fail "rig cache: whole file $(_pcm 127926272 75 31569), declared $(_pcm 127926272 75 11000) (both 43724)"

echo ""
echo "KV cache types, K and V apart (review U067-19):"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/main.gguf" -c 8192 -ctk q8_0 -ctv q4_0
_kv1="$(_sv_arg -ctk)/$(_sv_arg -ctv)"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/main.gguf" -c 8192 -ctk f16
_kv2="$(_sv_arg -ctk)/$(_sv_arg -ctv)"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/main.gguf" -c 8192 -ctv q8_0
_kv3="$(_sv_arg -ctk)/$(_sv_arg -ctv)"
_serve OPENBEAST_WEIGHT_ENFORCE=off -- -m "$SV/weights/main.gguf" -c 8192
_kv4="$(_sv_arg -ctk)/$(_sv_arg -ctv)"
_n_ctk="$(grep -cx -- -ctk "$SV/argv")"
if [[ "$_kv1" == "q8_0/q4_0" && "$_kv2" == "f16/f16" && "$_kv3" == "q8_0/q8_0" && "$_kv4" == "q4_0/q4_0" && "$_n_ctk" == 1 ]]; then
  pass "serve.sh: -ctk q8_0 -ctv q4_0 stays asymmetric; one side alone sets both; neither = q4_0"
else
  fail "serve.sh KV types: '$_kv1' (q8_0/q4_0), '$_kv2' (f16/f16), '$_kv3' (q8_0/q8_0), '$_kv4' (q4_0/q4_0), -ctk x$_n_ctk"
fi
_run bash "$SV/scripts/run.sh" -m "$SV/weights/main.gguf" -c 8192 -ctk q8_0 -ctv q4_0
_rkv="$(awk 'p {print; exit} $0 == "-ctk" {p = 1}' "$SV/cli-argv")/$(awk 'p {print; exit} $0 == "-ctv" {p = 1}' "$SV/cli-argv")"
[[ "$_rkv" == "q8_0/q4_0" ]] && pass "…and run.sh the same" || fail "run.sh KV types: '$_rkv' (q8_0/q4_0)"

echo ""
echo "the 5090 default's launch (serve-qwen4-35b-a3b-abl-mix33g.sh), pinned:"
# serve.sh's argv for the default, minus the host-dependent --cache-ram, is
# exactly the measured launch's: a change to serve.sh's parser must not move it.
cp "$REPO_DIR/scripts/serve-qwen4-35b-a3b-abl-mix33g.sh" "$REPO_DIR/scripts/run-qwen4-35b-a3b-abl-mix33g.sh" "$SV/scripts/"
cp "$REPO_DIR/scripts/lib/weights.sh" "$SV/scripts/lib/"
truncate -s 33102024960 "$SV/weights/Qwen4-35B-A3B-abliterated-Mix-33G.gguf"
printf '32607\n' > "$SV/gpus"
rm -f "$SV/argv"; SV_RC=0
SV_OUT="$(env -i HOME="$SV/home" PATH="$SV/bin:/usr/bin:/bin" OPENBEAST_WEIGHTS_DIR="$SV/weights" OPENBEAST_WEIGHT_ENFORCE=off \
  OPENBEAST_PROMPT_CACHE_RAM_MB=0 bash "$SV/scripts/serve-qwen4-35b-a3b-abl-mix33g.sh" 2>&1)" || SV_RC=$?
: > "$SV/gpus"
_q4_want="-m
$SV/weights/Qwen4-35B-A3B-abliterated-Mix-33G.gguf
-a
qwen4-35b-a3b-abliterated-mix-33g
-ngl
99
-c
262144
-np
1
--kv-unified
-ctk
f16
-ctv
f16
--metrics
--host
127.0.0.1
--port
8080
-ub
128
--jinja
--load-mode
mmap
--lazy-mode
on
-ot
per_layer_token_embd=CPU
--temp
1.0
--top-p
0.95
--top-k
20
--min-p
0.0
--spec-type
draft-mtp
--spec-draft-n-max
2"
if [[ $SV_RC -eq 0 && "$(cat "$SV/argv" 2>/dev/null)" == "$_q4_want" ]]; then
  pass "serve-qwen4-35b-a3b-abl-mix33g.sh hands llama-server the measured launch, byte for byte (f16 K and V, -ub 128, -c 262144)"
else
  fail "the 5090 default's argv moved (rc=$SV_RC): $(diff <(printf '%s\n' "$_q4_want") "$SV/argv" 2>&1 | tr '\n' ' ')"
fi

echo ""
echo "run-*.sh presets mirror their serve-*.sh twins (review U067-21 / U066-27):"
# Every run-X.sh with a serve-X.sh twin loads the same weight at the same -c.
_twin_bad=""; _twins=0
for _r in "$REPO_DIR"/scripts/run-*.sh; do
  _s="$REPO_DIR/scripts/serve-${_r##*/run-}"
  [[ -f "$_s" ]] || continue
  _twins=$((_twins + 1))
  _rm="$(grep -oE '\$WEIGHTS_DIR/[^"]+' "$_r" | head -1)"; _sm="$(grep -oE '\$WEIGHTS_DIR/[^"]+' "$_s" | head -1)"
  _rc_="$(grep -oE '^  -c [0-9]+' "$_r" | head -1)";    _sc_="$(grep -oE '^  -c [0-9]+' "$_s" | head -1)"
  [[ -n "$_rm" && "$_rm" == "$_sm" && -n "$_rc_" && "$_rc_" == "$_sc_" ]] || _twin_bad="$_twin_bad ${_r##*/}($_rm $_rc_ vs $_sm $_sc_)"
done
[[ $_twins -ge 5 && -z "$_twin_bad" ]] && pass "$_twins run/serve pairs load the same weight at the same -c" \
  || fail "run/serve twins drifted ($_twins pairs):$_twin_bad"
# The 5090 default's preset: every serve flag except the server-only ones.
_flags() { sed -n '/^exec /,/"\$@"/p' "$1" | grep -E '^  -' | sed 's/ *\\$//' | grep -vE '^  (-a|-np) '; }
_q4r="$REPO_DIR/scripts/run-qwen4-35b-a3b-abl-mix33g.sh"; _q4s="$REPO_DIR/scripts/serve-qwen4-35b-a3b-abl-mix33g.sh"
if [[ -x "$_q4r" && -n "$(_flags "$_q4s")" && "$(_flags "$_q4r")" == "$(_flags "$_q4s")" ]]; then
  pass "run-qwen4-35b-a3b-abl-mix33g.sh passes every flag of the 5090 default's serve script but -a / -np"
else
  fail "run-qwen4 vs serve-qwen4 flags: $(diff <(_flags "$_q4s") <(_flags "$_q4r") 2>&1 | tr '\n' ' ')"
fi
_run OPENBEAST_WEIGHTS_DIR="$SV/weights" OPENBEAST_WEIGHT_ENFORCE=off bash "$SV/scripts/run-qwen4-35b-a3b-abl-mix33g.sh"
_rq="$(tr '\n' ' ' < "$SV/cli-argv" 2>/dev/null)"
[[ "$_rq" == *"-c 262144 -ctk f16 -ctv f16 --conversation -ub 128 "* && "$_rq" == *"-ot per_layer_token_embd=CPU"* ]] \
  && pass "…and run.sh hands llama-cli f16 K and V, -ub 128 and the CPU embedding table" \
  || fail "run-qwen4 llama-cli argv: $_rq"
rm -f "$SV/weights/Mix.gguf" "$SV/weights/Qwen4-35B-A3B-abliterated-Mix-33G.gguf"

echo ""
echo "the global REASONING override and OB_PIN_REASONING (review U067-17):"
# A conf's REASONING / REASONING_BUDGET land after the script's own flags (last
# flag wins) for the primary; a helper that exports OB_PIN_REASONING=1 (the
# fast-boot bridge) keeps its own --reasoning off.
_serve OPENBEAST_REASONING=on OPENBEAST_REASONING_BUDGET=512 -- -m "$SV/weights/main.gguf" -c 8192 --reasoning off
_rs_plain="$(grep -c -- '^--reasoning$' "$SV/argv" 2>/dev/null)/$(tail -n 3 "$SV/argv" 2>/dev/null | tr '\n' ' ')"
_serve OB_PIN_REASONING=1 OPENBEAST_REASONING=on OPENBEAST_REASONING_BUDGET=512 -- -m "$SV/weights/main.gguf" -c 8192 --reasoning off
_rs_pin="$(grep -c -- '^--reasoning$' "$SV/argv" 2>/dev/null)/$(_sv_arg --reasoning)/$(grep -c -- '^--reasoning-budget$' "$SV/argv" 2>/dev/null)"
_rs_pin_out="$SV_OUT"
cp "$REPO_DIR/scripts/serve-bootstrap.sh" "$SV/scripts/"
cp "$SV/weights/main.gguf" "$SV/weights/Qwen3-0.6B-Q8_0.gguf"
rm -f "$SV/argv"
env -i HOME="$SV/home" PATH="$SV/bin:/usr/bin:/bin" OPENBEAST_WEIGHTS_DIR="$SV/weights" OPENBEAST_WEIGHT_ENFORCE=off \
  OPENBEAST_REASONING=on bash "$SV/scripts/serve-bootstrap.sh" >/dev/null 2>&1 || true
_rs_boot="$(grep -c -- '^--reasoning$' "$SV/argv" 2>/dev/null)/$(_sv_arg --reasoning)"
rm -f "$SV/weights/Qwen3-0.6B-Q8_0.gguf" "$SV/scripts/serve-bootstrap.sh"
if [[ "$_rs_plain" == "2/on --reasoning-budget 512 " && "$_rs_pin" == "1/off/0" \
      && "$_rs_pin_out" == *"pinned by this serve script"* && "$_rs_boot" == "1/off" ]]; then
  pass "REASONING overrides a script's --reasoning; OB_PIN_REASONING=1 (serve-bootstrap.sh) keeps it"
else
  fail "reasoning override: plain '$_rs_plain' (2/on --reasoning-budget 512), pinned '$_rs_pin' (1/off/0), bootstrap '$_rs_boot' (1/off)"
fi

echo ""
echo "keyless llama-server on a network bind:"
_serve OPENBEAST_BIND=192.0.2.10 -- -m "$SV/weights/main.gguf" -c 8192
if [[ $SV_RC -eq 3 ]] && ! _launched && [[ "$SV_OUT" == *"ALLOW_OPEN_INFERENCE"* ]]; then
  pass "BIND_HOST=192.0.2.10 with no LLAMA_API_KEY is refused (exit 3), naming ALLOW_OPEN_INFERENCE"
else
  fail "keyless non-loopback bind (rc=$SV_RC, launched=$(_launched && echo yes || echo no)): $(tr '\n' ' ' <<< "$SV_OUT")"
fi
_serve -- -m "$SV/weights/main.gguf" -c 8192 --host 0.0.0.0
[[ $SV_RC -eq 3 ]] && ! _launched && pass "…so is --host 0.0.0.0 on the command line (the effective host is judged)" \
  || fail "keyless --host 0.0.0.0 (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
_serve OPENBEAST_BIND=192.0.2.10 OPENBEAST_ALLOW_OPEN_INFERENCE=true -- -m "$SV/weights/main.gguf" -c 8192
[[ $SV_RC -eq 0 && "$(_sv_arg --host)" == "192.0.2.10" ]] && pass "…ALLOW_OPEN_INFERENCE=true acknowledges it and launches" \
  || fail "ALLOW_OPEN_INFERENCE=true (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
_serve OPENBEAST_BIND=192.0.2.10 OPENBEAST_API_KEY=k1 -- -m "$SV/weights/main.gguf" -c 8192
[[ $SV_RC -eq 0 && "$(_sv_arg --host)" == "192.0.2.10" ]] && pass "…and a keyed server on the same bind launches (control)" \
  || fail "keyed non-loopback bind (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
_serve -- -m "$SV/weights/main.gguf" -c 8192
[[ $SV_RC -eq 0 && "$(_sv_arg --host)" == "127.0.0.1" ]] && pass "…as does the keyless loopback default (control)" \
  || fail "keyless loopback default (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
# 2026-11-16 review: a raw :8443 mount made while LLAMA_API_KEY was set
# persists; a keyless restart behind it put the GPU on the whole tailnet.
cat > "$SV/bin/tailscale" <<SH
#!/bin/bash
[[ "\$*" == "serve status --json" && -s "$SV/ts-serve" ]] || exit 1
cat "$SV/ts-serve"
SH
chmod +x "$SV/bin/tailscale"
printf '{"Web":{"rig:8443":{"Handlers":{"/":{"Proxy":"http://127.0.0.1:8080"}}}}}' > "$SV/ts-serve"
_serve -- -m "$SV/weights/main.gguf" -c 8192
if [[ $SV_RC -eq 3 ]] && ! _launched && [[ "$SV_OUT" == *":8443"* && "$SV_OUT" == *"ALLOW_OPEN_INFERENCE"* ]]; then
  pass "a keyless loopback llama-server behind a persisted raw :8443 mount is refused (exit 3)"
else
  fail "keyless behind raw :8443 (rc=$SV_RC, launched=$(_launched && echo yes || echo no)): $(tr '\n' ' ' <<< "$SV_OUT")"
fi
_serve OPENBEAST_API_KEY=k1 -- -m "$SV/weights/main.gguf" -c 8192
[[ $SV_RC -eq 0 ]] && _launched && pass "…a keyed one behind the same mount launches (control)" \
  || fail "keyed behind raw :8443 (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
_serve OPENBEAST_ALLOW_OPEN_INFERENCE=true -- -m "$SV/weights/main.gguf" -c 8192
[[ $SV_RC -eq 0 ]] && _launched && pass "…and ALLOW_OPEN_INFERENCE=true acknowledges it" \
  || fail "ALLOW_OPEN_INFERENCE=true behind raw :8443 (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
printf '{"Web":{"rig:8443":{"Handlers":{"/":{"Proxy":"http://127.0.0.1:8090"}}}}}' > "$SV/ts-serve"
_serve -- -m "$SV/weights/main.gguf" -c 8192
[[ $SV_RC -eq 0 ]] && _launched && pass "…while :8443 → beast-gate leaves the keyless loopback server alone (control)" \
  || fail "keyless behind a gate mount (rc=$SV_RC): $(tr '\n' ' ' <<< "$SV_OUT")"
# (The serve key above has no dotted name, so conf.sh caches no tailnet name
# that would leak into the CORS cases below; drop any cache all the same.)
printf '#!/bin/bash\nexit 1\n' > "$SV/bin/tailscale"; rm -f "$SV/ts-serve" "$SV/.run/webui-tailnet-name"

echo ""
echo "browser origins (keyless loopback llama-server):"
_serve -- -m "$SV/weights/main.gguf" -c 8192
if grep -qx 'LLAMA_ARG_CORS_ORIGINS=localhost' "$SV/env" 2>/dev/null; then
  pass "llama-server only reflects localhost origins by default (LLAMA_ARG_CORS_ORIGINS=localhost)"
else
  fail "llama-server started with CORS '$(grep '^LLAMA_ARG_CORS_ORIGINS=' "$SV/env" 2>/dev/null)' (want localhost)"
fi
_serve LLAMA_ARG_CORS_ORIGINS=https://ui.example -- -m "$SV/weights/main.gguf" -c 8192
grep -qx 'LLAMA_ARG_CORS_ORIGINS=https://ui.example' "$SV/env" 2>/dev/null \
  && pass "…an operator's own LLAMA_ARG_CORS_ORIGINS stands" \
  || fail "LLAMA_ARG_CORS_ORIGINS override lost: $(grep '^LLAMA_ARG_CORS' "$SV/env" 2>/dev/null)"
# llama.cpp v1.0.0's DNS-rebinding guard (#32098) refuses a loopback request
# whose Host is not loopback or an allowed origin's host, and Tailscale Serve
# keeps the client's Host. With the tailnet name known, the raw :8443 mount's
# origin must be the allowed one, or every remote client gets a 403.
cat > "$SV/bin/tailscale" <<SH
#!/bin/bash
echo "\$*" >> "$SV/ts-calls"
[[ "\$1 \$2" == "status --json" ]] && { echo '{"Self": {"DNSName": "beast.tail123.ts.net."}}'; exit 0; }
exit 1
SH
chmod +x "$SV/bin/tailscale"; : > "$SV/ts-calls"
_serve -- -m "$SV/weights/main.gguf" -c 8192
grep -qx 'LLAMA_ARG_CORS_ORIGINS=https://beast.tail123.ts.net:8443' "$SV/env" 2>/dev/null \
  && pass "…with a tailnet name, the :8443 mount's origin is allowed (llama.cpp v1.0.0 Host guard)" \
  || fail "tailnet origin not allowed: $(grep '^LLAMA_ARG_CORS' "$SV/env" 2>/dev/null) :: $(tr '\n' ' ' <<< "$SV_OUT" | tail -c 300)"
# conf.sh already looked the name up when serve.sh sourced it; serve.sh
# reuses it (a stalled tailscaled cost each lookup up to 2 x `timeout 3`).
[[ "$(grep -c '^status --json' "$SV/ts-calls")" == 1 ]] \
  && pass "…and tailscale is asked for it once per launch, not again by serve.sh" \
  || fail "tailscale asked $(grep -c '^status --json' "$SV/ts-calls") times: $(tr '\n' ';' < "$SV/ts-calls")"
_serve LLAMA_ARG_CORS_ORIGINS=https://ui.example -- -m "$SV/weights/main.gguf" -c 8192
grep -qx 'LLAMA_ARG_CORS_ORIGINS=https://ui.example' "$SV/env" 2>/dev/null \
  && pass "…and an operator's own value still wins over the tailnet name" \
  || fail "tailnet name overrode LLAMA_ARG_CORS_ORIGINS: $(grep '^LLAMA_ARG_CORS' "$SV/env" 2>/dev/null)"
# The name is cached in the run dir; later cases expect no tailnet.
printf '#!/bin/bash\nexit 1\n' > "$SV/bin/tailscale"; rm -f "$SV/.run/webui-tailnet-name"

echo ""
echo "run.sh (interactive llama-cli):"
_run bash "$SV/scripts/run.sh" -m "$SV/weights/main.gguf" -c 8192
grep -q "^LD_LIBRARY_PATH=$SV/llama.cpp/build/bin" "$SV/cli-env" 2>/dev/null \
  && pass "run.sh resolves llama-cli's shared libs next to the binary (LD_LIBRARY_PATH), as serve.sh does" \
  || fail "run.sh LD_LIBRARY_PATH: '$(grep '^LD_LIBRARY_PATH=' "$SV/cli-env" 2>/dev/null)'"
head -c 10 /dev/zero > "$SV/weights/short.gguf"; _pin short.gguf 11
_run OPENBEAST_WEIGHT_ENFORCE=strict bash "$SV/scripts/run.sh" -m "$SV/weights/short.gguf" -c 8192
[[ $RUN_RC -eq 3 && ! -e "$SV/cli-argv" ]] && pass "…and WEIGHT_ENFORCE=strict refuses a wrong-size weight there too (exit 3)" \
  || fail "run.sh under strict with a wrong-size weight (rc=$RUN_RC): $(tr '\n' ' ' <<< "$RUN_OUT")"

echo ""
echo "serve-instinct-scorer.sh pass-through arguments:"
IS="$(_mk)"; mkdir -p "$IS/scripts/lib" "$IS/run"
cp "$REPO_DIR/scripts/serve-instinct-scorer.sh" "$IS/scripts/"; cp "$REPO_DIR"/scripts/lib/*.sh "$IS/scripts/lib/"
printf '#!/bin/bash\nprintf "%%s\\n" "$@" > "%s/serve-argv"\nenv > "%s/serve-env"\n' "$IS" "$IS" > "$IS/scripts/serve.sh"
chmod +x "$IS/scripts/serve.sh"
head -c 100 /dev/zero > "$IS/model.gguf"
_is_port="$(_free_port)"   # OS-assigned, never a guess that may be taken
_scorer() { rm -f "$IS/serve-argv" "$IS/serve-env"; IS_RC=0
  IS_OUT="$(env -i HOME="$IS" PATH=/usr/bin:/bin INSTINCT_SCORER_MODEL="$IS/model.gguf" INSTINCT_RUN_DIR="$IS/run" \
    INSTINCT_SCORER_PORT="$_is_port" bash "$IS/scripts/serve-instinct-scorer.sh" "$@" 2>&1)" || IS_RC=$?; }
_scorer --host 0.0.0.0
[[ $IS_RC -eq 2 && ! -e "$IS/serve-argv" ]] && pass "--host 0.0.0.0 is refused, as the header promises (a non-loopback host)" \
  || fail "scorer --host 0.0.0.0 (rc=$IS_RC, launched=$([[ -e "$IS/serve-argv" ]] && echo yes || echo no)): $IS_OUT"
_scorer -p 8080
[[ $IS_RC -eq 2 && ! -e "$IS/serve-argv" ]] && pass "…so is -p 8080 (it would skip the port checks)" \
  || fail "scorer -p 8080 (rc=$IS_RC): $IS_OUT"
_scorer --port=8080
[[ $IS_RC -eq 2 && ! -e "$IS/serve-argv" ]] && pass "…and --port=8080" || fail "scorer --port=8080 (rc=$IS_RC): $IS_OUT"
_scorer
if [[ $IS_RC -eq 0 && "$(awk 'p {print; exit} $0 == "--host" {p = 1}' "$IS/serve-argv" 2>/dev/null)" == "127.0.0.1" ]]; then
  pass "…and a plain start launches on loopback (control)"
else
  fail "scorer plain start (rc=$IS_RC): $IS_OUT"
fi
_pc_is="$(grep '^OPENBEAST_PROMPT_CACHE_RAM_MB=' "$IS/serve-env" 2>/dev/null | cut -d= -f2)"
[[ "$_pc_is" =~ ^[0-9]+$ && "$_pc_is" -gt 0 && "$_pc_is" -le 2048 ]] \
  && pass "the scorer sizes its own host prompt cache (${_pc_is} MiB), not 35% of RAM beside the primary's" \
  || fail "scorer prompt cache: OPENBEAST_PROMPT_CACHE_RAM_MB='$_pc_is'"

echo ""
echo "measure-vram.sh:"
MV="$(_mk)"; mkdir -p "$MV/scripts/lib" "$MV/bin"
cp "$REPO_DIR/scripts/measure-vram.sh" "$MV/scripts/"; cp "$REPO_DIR"/scripts/lib/*.sh "$MV/scripts/lib/"
printf 'SEARXNG_SECRET=x\n' > "$MV/openbeast.conf"
printf '#!/bin/bash\n[[ "$1" == check ]] && { echo "held by this caller"; exit 0; }\nexit 0\n' > "$MV/scripts/gpu-lease.sh"
# The card reads 20,000 MiB at idle and 31,000 while the "server" is busy
# with a completion ($MV/loaded): the peak only a loaded phase can see.
cat > "$MV/bin/nvidia-smi" <<SH
#!/bin/bash
case "\$*" in
  *memory.total*) echo 32607 ;;
  *memory.used*)  if [[ -e "$MV/loaded" ]]; then echo 31000; else echo 20000; fi ;;
esac
exit 0
SH
# The "serve script": records its argv, then serves /health on the host and
# port it was told (like serve.sh would) and logs the context it allocated.
# POST /tokenize answers 50 tokens a paragraph; POST /completion records the
# request ($MV/load-req.json), holds "loaded" for 1.5 s and answers.
cat > "$MV/scripts/serve-fake.sh" <<SH
#!/bin/bash
printf '%s\n' "\$@" > "$MV/serve-argv"
host=127.0.0.1; port=8080
while [[ \$# -gt 0 ]]; do case "\$1" in --host) host="\$2"; shift 2 ;; --port|-p) port="\$2"; shift 2 ;; *) shift ;; esac; done
echo "llama_context: n_ctx         = 57344"
exec python3 -c '
import http.server, json, os, sys, time
mv = sys.argv[3]
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"{\"status\":\"ok\"}")
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/tokenize":
            out = {"tokens": [0] * 50}
        else:
            open(os.path.join(mv, "load-req.json"), "wb").write(body)
            open(os.path.join(mv, "loaded"), "w").close()
            time.sleep(1.5)
            os.remove(os.path.join(mv, "loaded"))
            out = {"content": "x", "timings": {"prompt_n": 51600}}
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(out).encode())
    def log_message(self, *a): pass
http.server.HTTPServer((sys.argv[1], int(sys.argv[2])), H).serve_forever()
' "\$host" "\$port" "$MV"
SH
chmod +x "$MV/scripts/gpu-lease.sh" "$MV/bin/nvidia-smi" "$MV/scripts/serve-fake.sh"
_mv_port="$(_free_port)"
# measure-vram.sh runs under `timeout` with PATH=$MV/bin:/usr/bin:/bin; a
# perl stand-in there where /usr/bin:/bin has none (stock macOS).
ob_timeout_shim "$MV/bin" /usr/bin:/bin
_mv() { MV_RC=0; MV_OUT="$(env -i HOME="$MV" PATH="$MV/bin:/usr/bin:/bin" OPENBEAST_MEASURE_PORT="$_mv_port" "$@" \
  timeout 60 bash "$MV/scripts/measure-vram.sh" serve-fake.sh 2>&1)" || MV_RC=$?; }
_mv OPENBEAST_BIND=192.0.2.10
_mv_host="$(awk 'p {print; exit} $0 == "--host" {p = 1}' "$MV/serve-argv" 2>/dev/null)"
if [[ $MV_RC -eq 0 && "$_mv_host" == "127.0.0.1" ]]; then
  pass "with BIND_HOST=192.0.2.10 the measured server is put on loopback and seen healthy"
else
  fail "measure-vram with BIND_HOST=192.0.2.10 (rc=$MV_RC, --host '$_mv_host'): $(tail -5 <<< "$MV_OUT" | tr '\n' ' ')"
fi
[[ "$MV_OUT" == *"RESULT"*"ctx=57344"* ]] && pass "…and the RESULT line names the context actually allocated (ctx=57344)" \
  || fail "RESULT line without the served context: $(grep RESULT <<< "$MV_OUT")"
# Review U066-11: the verdict is judged on the peak under a long prompt, not
# on the idle card. Idle 20,000 MiB would read OK; loaded 31,000 is TIGHT.
_mv_res="$(grep '^RESULT' <<< "$MV_OUT")"
if [[ "$_mv_res" == *"used= 31000 MiB"* && "$_mv_res" == *"idle= 20000 MiB"* && "$_mv_res" == *"[TIGHT"* ]]; then
  pass "…and the verdict is judged on the loaded peak (31,000 MiB, TIGHT), with the idle peak beside it"
else
  fail "loaded-phase verdict: $_mv_res"
fi
_mv_chars="$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["prompt"]))' "$MV/load-req.json" 2>/dev/null)"
_mv_reps="$(( 57344 * 90 / 100 / 50 ))"
if [[ -n "$_mv_chars" && "$_mv_chars" -gt 0 && $(( _mv_chars % _mv_reps )) -eq 0 ]] \
   && python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d["cache_prompt"] is False and d["n_predict"] > 0 else 1)' "$MV/load-req.json"; then
  pass "…the loaded prompt is sized from the server's tokenizer to 90% of n_ctx ($_mv_reps paragraphs), uncached"
else
  fail "loaded prompt: $_mv_chars chars, want a multiple of $_mv_reps paragraphs: $(head -c 200 "$MV/load-req.json" 2>/dev/null)"
fi
rm -f "$MV/load-req.json"
_mv OPENBEAST_MEASURE_LOAD=0
_mv_res="$(grep '^RESULT' <<< "$MV_OUT")"
if [[ $MV_RC -eq 0 && "$_mv_res" == *"used= 20000 MiB"* && "$_mv_res" == *"[IDLE ONLY"* && "$_mv_res" != *"[OK]"* && ! -e "$MV/load-req.json" ]]; then
  pass "…OPENBEAST_MEASURE_LOAD=0 measures idle only and never calls that OK"
else
  fail "OPENBEAST_MEASURE_LOAD=0 (rc=$MV_RC): $_mv_res"
fi
_mv OPENBEAST_VRAM_CAP_MIB=30720
[[ "$(grep '^RESULT' <<< "$MV_OUT")" == *"[OVER CAP (31000 > 30720"* ]] \
  && pass "…and OPENBEAST_VRAM_CAP_MIB=30720 (the 30-of-32 GB rule) flags a loaded peak over it" \
  || fail "cap verdict: $(grep '^RESULT' <<< "$MV_OUT")"
# The stack's server on a specific (non-default loopback) address must still
# be found by the pre-flight probe.
python3 -c '
import http.server, os, sys, threading
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"{\"status\":\"ok\"}")
    def log_message(self, *a): pass
threading.Timer(30, lambda: os._exit(0)).start()   # never outlives the case
http.server.HTTPServer(("127.0.0.2", int(sys.argv[1])), H).serve_forever()
' "$_mv_port" & _squat=$!; PIDS+=("$_squat")
sleep 1
rm -f "$MV/serve-argv"
_mv OPENBEAST_BIND=127.0.0.2
kill "$_squat" 2>/dev/null; wait "$_squat" 2>/dev/null
[[ $MV_RC -eq 4 && ! -e "$MV/serve-argv" ]] && pass "…a server already on BIND_HOST=127.0.0.2:<port> is refused before anything launches" \
  || fail "measure-vram missed the stack's server on 127.0.0.2 (rc=$MV_RC): $(tail -3 <<< "$MV_OUT" | tr '\n' ' ')"

echo ""
echo "MTP profilers:"
# One rig per profiler: stub llama-server (records env, marks itself up),
# stub curl (answers /health from that mark, records chat requests and their
# -K config), stub gpu-lease.sh / stop.sh / nvidia-smi.
for _prof in profile-qwen38-uncensored-mtp.sh:: profile-heretic-v2-mtp.sh:q5:heretic-v2-mtp-q5 profile-fable-fusion-mtp.sh:q5:fable-fusion-mtp-q5; do
  IFS=: read -r _p _arg _res <<< "$_prof"
  [[ -n "$_res" ]] || _res=qwen38-uncensored-mtp
  PR="$(_mk)"; mkdir -p "$PR/scripts/lib" "$PR/llama.cpp/build/bin" "$PR/weights" "$PR/bin" "$PR/.run"
  cp "$REPO_DIR/scripts/$_p" "$REPO_DIR/scripts/profile-mtp.sh" "$REPO_DIR"/scripts/serve-qwen38-27b-uncensored-mtp-q5.sh \
     "$REPO_DIR"/scripts/serve-heretic-v2-27b-mtp-q5.sh "$REPO_DIR"/scripts/serve-fable-fusion-27b-mtp-q5.sh "$PR/scripts/"
  cp "$REPO_DIR"/scripts/lib/*.sh "$PR/scripts/lib/"
  for _w in Qwen3.8-27B-Uncensored-Q5_K_M.gguf Qwen3.6-27B-uncensored-heretic-v2-Native-MTP-Preserved-Q5_K_M.gguf \
            Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-MTP-Q5_K_M.gguf; do : > "$PR/weights/$_w"; done
  cat > "$PR/llama.cpp/build/bin/llama-server" <<SH
#!/bin/bash
env > "$PR/ls-env"; printf '%s\n' "\$@" > "$PR/ls-argv"
touch "$PR/up"; trap 'rm -f "$PR/up"; exit 0' TERM
echo "eval time = 1 ms / 2 tokens (0.5 ms per token, 123.4 tokens per second)"
while :; do sleep 0.2; done
SH
  cat > "$PR/bin/curl" <<SH
#!/bin/bash
args="\$*"
if [[ "\$args" == *"/health"* ]]; then
  [[ -e "$PR/up" ]] || exit 7
  [[ "\$args" == *" -o "* ]] || echo '{"status":"ok"}'
  exit 0
fi
printf '%s\n' "\$@" >> "$PR/curl-argv"
for a in "\$@"; do [[ "\$a" == "-K" || "\$a" == "--config" ]] && cat >> "$PR/curl-config"; done
exit 0
SH
  printf '#!/bin/bash\ncase "$1" in check) echo "%s"; exit "$(cat %s/lease-rc 2>/dev/null || echo 0)" ;; esac\nexit 0\n' \
    "held by job x" "$PR" > "$PR/scripts/gpu-lease.sh"
  printf '#!/bin/bash\nexit 0\n' > "$PR/stop.sh"
  printf '#!/bin/bash\necho 20000\n' > "$PR/bin/nvidia-smi"
  chmod +x "$PR/llama.cpp/build/bin/llama-server" "$PR/bin/curl" "$PR/scripts/gpu-lease.sh" "$PR/stop.sh" "$PR/bin/nvidia-smi"
  ob_timeout_shim "$PR/bin" /usr/bin:/bin
  _prof_run() { PR_RC=0; PR_OUT="$(cd "$PR" && env -i HOME="$PR" PATH="$PR/bin:/usr/bin:/bin" \
      OPENBEAST_WEIGHTS_DIR="$PR/weights" SWEEP_CTX=8192 "$@" timeout 60 bash "$PR/scripts/$_p" ${_arg:+"$_arg"} 2>&1)" || PR_RC=$?; }
  # Lease held by another job: refused, and the last sweep's results survive.
  echo "n=4  decode=123.7 tok/s  (the shipped tuning's evidence)" > "$PR/.run/$_res-results.txt"
  echo 4 > "$PR/lease-rc"
  _prof_run
  if [[ $PR_RC -eq 4 && "$(cat "$PR/.run/$_res-results.txt")" == *"shipped tuning"* ]]; then
    pass "$_p: refused under someone else's GPU lease without erasing the previous results"
  else
    fail "$_p under a foreign lease (rc=$PR_RC): results now '$(cat "$PR/.run/$_res-results.txt")'"
  fi
  # A run (lease wraps us): the sweep server is keyed, and so are its requests.
  echo 0 > "$PR/lease-rc"
  _prof_run SWEEP_N=4
  _ls_key="$(grep '^LLAMA_API_KEY=' "$PR/ls-env" 2>/dev/null | cut -d= -f2-)"
  if [[ $PR_RC -eq 0 && ${#_ls_key} -ge 32 ]] && grep -qF "Bearer $_ls_key" "$PR/curl-config" 2>/dev/null \
     && ! grep -qF "$_ls_key" "$PR/curl-argv" "$PR/ls-argv" 2>/dev/null; then
    pass "$_p: the sweep's llama-server requires a per-run key, presented off argv"
  else
    fail "$_p sweep auth (rc=$PR_RC, key len ${#_ls_key}): config '$(cat "$PR/curl-config" 2>/dev/null | head -2 | sed 's/Bearer .*/Bearer …/')' :: $(tail -3 <<< "$PR_OUT" | tr '\n' ' ')"
  fi
  # The launch is the serve script's own (review U066-26): its weight and its
  # flags, the sweep's -c / n-max / alias / -np, and the --spec-* flags only
  # off the baseline.
  case "$_p" in
    profile-qwen38-*)       _srv=serve-qwen38-27b-uncensored-mtp-q5.sh ;;
    profile-heretic-v2-*)   _srv=serve-heretic-v2-27b-mtp-q5.sh ;;
    profile-fable-fusion-*) _srv=serve-fable-fusion-27b-mtp-q5.sh ;;
  esac
  _w="$(grep -oE '\$WEIGHTS_DIR/[^"]+' "$PR/scripts/$_srv" | head -1)"; _w="$PR/weights/${_w#\$WEIGHTS_DIR/}"
  _la="$(tr '\n' ' ' < "$PR/ls-argv" 2>/dev/null)"
  _ok=1
  [[ " $_la" == *" -m $_w "* && "$_la" == *"-a sweep "* && "$_la" == *"-c 8192 -np 1 "* \
     && "$_la" == *"--spec-type draft-mtp --spec-draft-n-max 4 "* && "$_la" == *"--spec-draft-p-min 0.0 "* \
     && "$(grep -cx -- --spec-draft-n-max "$PR/ls-argv")" == 1 && "$(grep -cx -- -np "$PR/ls-argv")" == 1 \
     && "$(grep -cx -- -c "$PR/ls-argv")" == 1 ]] || _ok=0
  case "$_srv" in serve-heretic-v2-*|serve-fable-fusion-*)
    [[ "$_la" == *"-fa on "* && "$_la" == *"-ctkd q4_0 "* && "$_la" == *"-ngld 99 "* ]] || _ok=0 ;;
  esac
  _prof_run SWEEP_N=none
  grep -q -- '--spec' "$PR/ls-argv" 2>/dev/null && _ok=0
  [[ $PR_RC -eq 0 ]] || _ok=0
  [[ $_ok -eq 1 ]] && pass "$_p: sweeps $_srv's own launch (weight, flags), the baseline without --spec-*" \
    || fail "$_p launch argv (rc=$PR_RC): $_la / baseline: $(tr '\n' ' ' < "$PR/ls-argv" 2>/dev/null)"
done
echo ""
echo "serve.sh under bash 3.2 (macOS /bin/bash, the mac host class):"
# Under set -u, bash < 4.4 calls "${a[@]}" of an EMPTY array unbound, and a
# serve script with no passthrough flags (serve-gemma-4-31b-q5.sh: -m -a -c)
# leaves EXTRA_ARGS empty; with no -a, ALIAS_ARGS too. Every expansion of an
# array that can be empty must be the ${a[@]+"${a[@]}"} form.
_bare="$(grep -nE '"\$\{(EXTRA_ARGS|ALIAS_ARGS|PROMPT_CACHE_ARGS|REASONING_ARGS)\[@\]\}"' "$REPO_DIR/scripts/serve.sh" \
         | grep -vE '\$\{(EXTRA_ARGS|ALIAS_ARGS|PROMPT_CACHE_ARGS|REASONING_ARGS)\[@\]\+' || true)"
[[ -z "$_bare" ]] && pass "serve.sh expands every possibly-empty array with the \${a[@]+…} guard" \
  || fail "unguarded empty-array expansions in serve.sh: $_bare"
if [[ -x /bin/bash ]] && /bin/bash -c '(( BASH_VERSINFO[0] < 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] < 4) ))'; then
  rm -f "$SV/argv"; SV_RC=0
  SV_OUT="$(env -i HOME="$SV/home" PATH="$SV/bin:/usr/bin:/bin" /bin/bash "$SV/scripts/serve.sh" \
            -m "$SV/weights/linked.gguf" -c 8192 2>&1)" || SV_RC=$?
  if [[ $SV_RC -eq 0 ]] && _launched; then
    pass "…and /bin/bash $(/bin/bash -c 'echo $BASH_VERSION') launches a serve with no -a and no extra flags"
  else
    fail "/bin/bash serve.sh with no extra flags (rc=$SV_RC): $(tail -n 3 <<< "$SV_OUT" | tr '\n' ' ')"
  fi
fi

echo ""
echo "========================================"
echo "llama-serving: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
