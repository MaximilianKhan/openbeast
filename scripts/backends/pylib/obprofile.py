#!/usr/bin/env python3
"""Per-model serving profiles: scripts/backends/models/<name>.env.

A profile is DATA. It is parsed here — never `source`d, never eval'd — with
the same grammar as spark.env / openbeast.conf (KEY=VALUE per line, one layer
of matching quotes stripped, `# comment` after an unquoted value ignored),
but stricter: an unknown key, a repeated key, or a line that is not
KEY=VALUE is an error, not a silent skip. A typo in a model profile must not
quietly serve a different model than the one you meant.

Every per-model fact the Spark launchers need lives in a profile, so nothing
in the launchers is wired to a particular model. See models/TEMPLATE.env.

CLI (used by the launchers and model-fetch.sh):
    obprofile.py check   <name|path> [--backend vllm|tensorfold]
    obprofile.py resolve <name|path> [--backend B]   # NUL-separated KEY\\0VALUE\\0 pairs
    obprofile.py show    <name|path>                 # human summary
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = HERE.parent / "models"
DATA = HERE.parent / "data"

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
PARSER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
LINE_RE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")
MAX_SPARKS = 8                                   # a cluster is 1..8 DGX Sparks, one GPU (TP rank) each
TP_SIZES = tuple(str(n) for n in range(1, MAX_SPARKS + 1))

# key -> one-line meaning (also the allow list)
KEYS = {
    "BACKEND": "vllm | tensorfold",
    "SOURCE": ("Hugging Face repo id (owner/name) or a local directory: absolute, or ~/... (under the home of "
               "the account on each node, expanded there when the profile is loaded)"),
    "REVISION": "full 40-hex commit SHA of SOURCE (required for a Hugging Face SOURCE)",
    "SERVED_MODEL_NAME": "the model id /v1/models lists and clients send",
    "TENSOR_PARALLEL_SIZE": "1..8 — one rank per Spark (1 = one Spark, 2 = a pair; default 2)",
    "MAX_MODEL_LEN": "context window in tokens (empty = the engine's default from config.json)",
    "DTYPE": "vLLM --dtype: auto | bfloat16 | float16 | float32",
    "QUANTIZATION": "vLLM --quantization (empty = from the checkpoint's quantization_config)",
    "TOOL_CALL_PARSER": "vLLM --tool-call-parser (empty = no tool calling)",
    "REASONING_PARSER": "vLLM --reasoning-parser (empty = reasoning stays in content)",
    "CHAT_TEMPLATE": "vLLM --chat-template: a file, relative to this profile or absolute",
    "TRUST_REMOTE_CODE": "true runs Python shipped in the model repo (default false)",
    "TRUST_REMOTE_CODE_ACK": "must equal REVISION for TRUST_REMOTE_CODE=true",
    "GPU_MEMORY_UTILIZATION": "vLLM fraction of the 128 GB unified pool (default 0.80)",
    "MAX_NUM_SEQS": "vLLM concurrent sequences (= the rig's INFERENCE_SLOTS)",
    "SPECULATIVE_CONFIG": "vLLM --speculative-config JSON object",
    "EXTRA_ARGS": "JSON array of extra engine arguments (allow-listed flags; others need EXTRA_ARGS_ACK)",
    "EXTRA_ARGS_ACK": "must equal REVISION to pass EXTRA_ARGS flags outside the allow list",
    "TENSORFOLD_PARALLEL": "TensorFold --parallel: auto | N",
    "TENSORFOLD_KV_CACHE": "native TensorFold --kv-cache: bf16 | fp8 (empty = the engine's default, bf16; the container "
                           "engine refuses it)",
    "TENSORFOLD_MEMORY_RESERVE_GIB": "native TensorFold TENSORFOLD_MEMORY_RESERVE_GIB: GiB the CUDA startup keeps free "
                                     "(empty = the engine's default; the container engine refuses it)",
    "TENSORFOLD_REQUIRES": "native TensorFold release this profile was planned for (e.g. 1.2.10): the launcher "
                           "refuses another binary",
    "TENSORFOLD_RANK_ENV": "native TensorFold per-family engine variables set on every rank, a JSON object such as "
                           "{\"TF_GLM_DENSE_BITS\":\"4\"} (allow-listed names and values: RANK_ENV_ALLOW)",
    "DRAFTER_SOURCE": "TensorFold draft model repo id (fetched and pinned like SOURCE)",
    "DRAFTER_REVISION": "full 40-hex commit SHA of DRAFTER_SOURCE",
    "FETCH_INCLUDE": "JSON array of globs model-fetch downloads (default: everything)",
    "FETCH_EXCLUDE": "JSON array of globs model-fetch skips (added to the pickle/GGUF defaults)",
}
BOOL_TRUE = {"true", "yes", "1", "on"}
BOOL_FALSE = {"false", "no", "0", "off", ""}
# EXTRA_ARGS policy. A deny list of spellings cannot work: vLLM's
# FlexibleArgumentParser turns "_" into "-" and argparse accepts any
# unambiguous prefix, so "--trust_remote_code" and "--trust-remote" are
# --trust-remote-code. The policy is therefore an ALLOW list per engine
# (data/<engine>.json extra_args_allow: flags that only tune performance,
# scheduling or logging, checked against the flags that exist at the
# vendored commit); every other flag needs EXTRA_ARGS_ACK=<REVISION>; and the
# extra_args_never list (secrets, pins, launcher-owned topology, code-import
# hooks) is refused even then. Names are compared after "_"→"-" and
# lowercasing, and a name that is a PREFIX of a never-listed flag counts as
# that flag. Short options ("-tp", "-O") are refused: their long form is
# unambiguous, their short form is not.
NEVER_WHY = {
    "trust-remote-code": "use TRUST_REMOTE_CODE (+ the ACK) so the decision is explicit and pinned",
    "api-key": "a key on argv is visible in ps and docker inspect; the launcher passes VLLM_API_KEY by environment",
    "hf-token": "a token on argv is visible in ps and docker inspect",
    "revision": "use REVISION", "tokenizer-revision": "use REVISION", "code-revision": "use REVISION",
    "tokenizer": "the tokenizer comes from the pinned SOURCE", "config": "a YAML file of arbitrary arguments",
    "api-key-file": "native TensorFold: rank 0 serves with spark.env TENSORFOLD_API_KEY_FILE",
    "kv-cache": "native TensorFold: use the TENSORFOLD_KV_CACHE profile key (bf16 | fp8)",
    "memory-reserve-gib": "native TensorFold: use the TENSORFOLD_MEMORY_RESERVE_GIB profile key",
    "kv-dtype": "the 0.x Python engine's flag, which native TensorFold refuses: use TENSORFOLD_KV_CACHE "
                "(or TENSORFOLD_ENGINE=container)",
}
VLLM_ONLY = ("DTYPE", "QUANTIZATION", "TOOL_CALL_PARSER", "REASONING_PARSER", "CHAT_TEMPLATE",
             "TRUST_REMOTE_CODE", "GPU_MEMORY_UTILIZATION", "MAX_NUM_SEQS", "SPECULATIVE_CONFIG")
TF_ONLY = ("TENSORFOLD_PARALLEL", "DRAFTER_SOURCE", "DRAFTER_REVISION", "TENSORFOLD_KV_CACHE",
           "TENSORFOLD_MEMORY_RESERVE_GIB", "TENSORFOLD_REQUIRES", "TENSORFOLD_RANK_ENV")
# TENSORFOLD_RANK_ENV: the per-family engine variables a profile may set on every native rank, as
# name -> (the model_type that reads it, the values it takes). An allow list, like EXTRA_ARGS': the
# launcher owns the placement variables (TF_GLM_RANK / _WORLD, NCCL_*), and a typo'd name would be
# ignored by the engine without a word. spark-node.sh refuses a name whose model_type is not the
# checkpoint's. A new knob is one line here plus its recipe key (pylib/recipe.py FAMILY_ENV_KEYS) and
# the engine family's "env" entry in data/recipe-engines.json.
RANK_ENV_ALLOW: dict[str, tuple[str, tuple[str, ...]]] = {
    # native 1.2.10 renders GLM-5.3-Flash's dense linears at these bits (empty = bf16, the engine's
    # default): docs/reports/GLM_SERVING_WINDOW-2026-11-23.md (4 = 82.36 GiB vs 87.69, 42.2 vs 30.7 tok/s)
    "TF_GLM_DENSE_BITS": ("glm5_next", ("4", "6", "8", "16")),
}
# Files model-fetch never downloads unless FETCH_INCLUDE names them: pickled
# weights execute code on load, and GGUF/ONNX/"original" copies are dead weight
# for a safetensors engine.
DEFAULT_EXCLUDE = ["*.bin", "*.pt", "*.pth", "*.ckpt", "*.pkl", "*.pickle", "*.gguf", "*.onnx",
                   "*.onnx_data", "original/*", "*.msgpack", "*.h5"]


class ProfileError(ValueError):
    pass


@dataclass
class Profile:
    name: str
    path: Path
    values: dict[str, str]
    extra_args: list[str] = field(default_factory=list)
    fetch_include: list[str] = field(default_factory=list)
    fetch_exclude: list[str] = field(default_factory=list)
    speculative: dict | None = None
    rank_env: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def get(self, key: str, default: str = "") -> str:
        return self.values.get(key, "") or default

    @property
    def backend(self) -> str:
        return self.get("BACKEND")

    @property
    def source_raw(self) -> str:
        """SOURCE as the profile writes it (a ~/ local directory unexpanded): what a lock records."""
        return self.get("SOURCE")

    @property
    def source(self) -> str:
        """SOURCE as this node reads it: a ~/ local directory expanded to this account's home, so a
        committed profile names no login and serves on every node whatever its account is called."""
        return expand_home(self.source_raw)

    @property
    def is_hf(self) -> bool:
        return bool(REPO_RE.match(self.source_raw))

    @property
    def lock_path(self) -> Path:
        return self.path.with_suffix(".lock")

    @property
    def trust_remote_code(self) -> bool:
        return self.get("TRUST_REMOTE_CODE").lower() in BOOL_TRUE

    @property
    def chat_template_path(self) -> Path | None:
        ct = self.get("CHAT_TEMPLATE")
        if not ct:
            return None
        p = Path(os.path.expanduser(ct))
        return p if p.is_absolute() else (self.path.parent / p).resolve()


def expand_home(path: str) -> str:
    """A leading ~/ to this account's home ($HOME); anything else unchanged (~user/ is refused by validate)."""
    return os.path.expanduser(path) if path.startswith("~/") else path


def _unquote(raw: str) -> str:
    """spark.env / conf grammar: one layer of matching quotes, else strip a trailing `# comment`."""
    v = raw.strip()
    if v.startswith("#"):
        return ""                               # KEY=   # comment  → empty
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    if v and v[0] in "\"'":
        # an opening quote with trailing comment after the closing one: "x"  # note
        q = v[0]
        end = v.find(q, 1)
        if end > 0 and v[end + 1:].strip().startswith("#"):
            return v[1:end]
        raise ProfileError(f"unbalanced quote in value {raw.strip()!r}")
    v = re.sub(r"\s+#.*$", "", v)
    return v.strip()


def parse_text(text: str, where: str = "profile") -> dict[str, str]:
    out: dict[str, str] = {}
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("export "):
            raise ProfileError(f"{where}:{n}: 'export' is shell, and a profile is data — write KEY=VALUE")
        m = LINE_RE.match(s)
        if not m:
            raise ProfileError(f"{where}:{n}: not KEY=VALUE: {s[:60]!r}")
        key, raw = m.group(1), m.group(2)
        if key not in KEYS:
            raise ProfileError(f"{where}:{n}: unknown key {key} (known: {', '.join(sorted(KEYS))})")
        if key in out:
            raise ProfileError(f"{where}:{n}: {key} is set twice — which one did you mean?")
        value = _unquote(raw)
        if any(ord(c) < 32 for c in value):
            raise ProfileError(f"{where}:{n}: {key} contains a control character")
        out[key] = value
    return out


def locate(spec: str, models_dir: Path = MODELS) -> Path:
    if "/" in spec or spec.endswith(".env"):
        p = Path(os.path.expanduser(spec))
        if not p.is_file():
            raise ProfileError(f"profile file {spec} does not exist")
        return p.resolve()
    if not NAME_RE.match(spec) or spec == "TEMPLATE":
        raise ProfileError(f"profile name {spec!r}: letters, digits, . _ - (and not TEMPLATE); or pass a path")
    p = models_dir / f"{spec}.env"
    if not p.is_file():
        have = sorted(x.stem for x in models_dir.glob("*.env") if x.stem != "TEMPLATE") if models_dir.is_dir() else []
        raise ProfileError(f"no profile {p} (have: {', '.join(have) or 'none'}; start from {models_dir}/TEMPLATE.env "
                           f"or `model-inspect.sh <repo@sha> --write-profile {spec}`)")
    return p.resolve()


def _json_list(p: Profile, key: str) -> list[str]:
    raw = p.get(key)
    if not raw:
        return []
    try:
        v = json.loads(raw)
    except ValueError as e:
        raise ProfileError(f"{key} must be a JSON array of strings, e.g. [\"--enable-prefix-caching\"] ({e})") from None
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise ProfileError(f"{key} must be a JSON array of strings")
    if any(any(ord(c) < 32 for c in x) for x in v):
        raise ProfileError(f"{key} contains a control character")
    return v


def _vllm_names() -> dict:
    return _engine_data("vllm")


def _engine_data(engine: str) -> dict:
    try:
        return json.loads((DATA / f"{engine}.json").read_text())
    except (OSError, ValueError):
        return {}


def _norm_flag(token: str) -> str:
    return token.split("=", 1)[0].lstrip("-").replace("_", "-").lower()


def tensorfold_engine() -> str:
    """native | container: spark.env TENSORFOLD_ENGINE as the launcher passes it (native when unset, its
    default). Anything else counts as native, the stricter policy; spark-node.sh refuses it anyway."""
    return "container" if os.environ.get("TENSORFOLD_ENGINE", "").strip() == "container" else "native"


def check_extra_args(args: list[str], engine: str, rev: str, ack: str) -> tuple[list[str], list[str]]:
    """(errors, warnings) for EXTRA_ARGS under the engine's vendored policy."""
    data = _engine_data(engine)
    pol = data
    if engine == "tensorfold" and tensorfold_engine() == "native":
        pol = data.get("native") or {}                     # native's own launcher-owned flags are never
    allow = set(pol.get("extra_args_allow") or [])        # empty when data is missing: fail closed
    never = set(pol.get("extra_args_never") or [])
    known = set(data.get("serve_flags") or [])
    acked = bool(rev) and ack == rev
    errs: list[str] = []
    warns: list[str] = []
    for tok in args:
        if not tok.startswith("-") or re.match(r"^-\d", tok):
            continue                                       # a value (or a negative number)
        if not tok.startswith("--"):
            errs.append(f"EXTRA_ARGS: short option {tok!r} — use the long form (a short flag's meaning "
                        "cannot be checked)")
            continue
        name = _norm_flag(tok)
        base = name[3:] if name.startswith("no-") else name
        hit = next((n for n in sorted(never) if n in (name, base) or n.startswith(name) or n.startswith(base)),
                   None)
        if not name or hit:
            why = NEVER_WHY.get(hit or "", "a profile key, the launcher or spark.env owns it, or it imports "
                                           "code / names a file, repo or secret")
            errs.append(f"EXTRA_ARGS may not contain {tok.split('=', 1)[0]} (= --{hit}): {why}")
            continue
        if name in allow or (name.startswith("no-") and base in allow):
            continue
        abbrev = [k for k in sorted(known) if k.startswith(name) and k != name]
        if acked:
            warns.append(f"EXTRA_ARGS {tok.split('=', 1)[0]} is outside the allow list — accepted because "
                         "EXTRA_ARGS_ACK equals REVISION")
            continue
        what = (f"an abbreviation of --{abbrev[0]}" if abbrev and name not in known
                else "not a known flag at the vendored commit" if name not in known and base not in known
                else "not on the allow list")
        where = "native.extra_args_allow" if pol is not data else "extra_args_allow"
        errs.append(f"EXTRA_ARGS {tok.split('=', 1)[0]} is {what} (data/{engine}.json {where}). "
                    f"If you have checked what it does, set EXTRA_ARGS_ACK={rev or '<REVISION>'}")
    return errs, warns



def _unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    """json object_pairs_hook: refuse a repeated key. json.loads keeps the last one silently,
    so {"TF_GLM_DENSE_BITS":"4","TF_GLM_DENSE_BITS":"16"} would pass review as 4 and serve 16."""
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate key {k!r}")
        out[k] = v
    return out

def validate(p: Profile, backend: str | None = None) -> Profile:
    errs: list[str] = []

    def err(msg: str) -> None:
        errs.append(msg)

    b = p.backend
    if b not in ("vllm", "tensorfold"):
        err(f"BACKEND={b!r} — vllm or tensorfold")
    elif backend and b != backend:
        err(f"this is a {b} profile; the {backend} launcher cannot serve it")
    src = p.source_raw
    if not src:
        err("SOURCE is not set (a Hugging Face repo id or a local directory: absolute or ~/...)")
    elif src.startswith(("/", "~/")):
        if src.startswith("~/") and (len(src) == 2 or any(seg in ("", ".", "..") for seg in src[2:].rstrip("/").split("/"))):
            err(f"SOURCE={src!r}: a ~/ local directory names a folder under the home, with no empty, . or .. segment")
    elif src.startswith("~"):
        err(f"SOURCE={src!r}: only ~/ (this account's home on each node) expands; ~user/ names one login, "
            "write the absolute path or ~/...")
    elif not REPO_RE.match(src):
        err(f"SOURCE={src!r} is neither owner/name nor a local path (absolute or ~/...; a relative path is ambiguous)")
    rev = p.get("REVISION")
    if p.is_hf and not rev:
        err("REVISION is not set — pin the commit (a branch or tag can be re-pointed under you): "
            "model-inspect.sh prints it, or GET https://huggingface.co/api/models/<repo>/revision/main → .sha")
    if rev and not SHA_RE.match(rev):
        err(f"REVISION={rev!r} is not a full 40-hex commit SHA — branches and tags ('main', 'v1.0') can move; "
            "use the commit, lowercase")
    name = p.get("SERVED_MODEL_NAME")
    if not name:
        err("SERVED_MODEL_NAME is not set (the id /v1/models will list, e.g. 'org-model-nvfp4')")
    elif len(name) > 200:
        err("SERVED_MODEL_NAME is longer than 200 characters")
    tp = p.get("TENSOR_PARALLEL_SIZE", "2")
    if tp not in TP_SIZES:
        err(f"TENSOR_PARALLEL_SIZE={tp!r} — 1..{MAX_SPARKS} (one rank per Spark)")
    for key in ("MAX_MODEL_LEN", "MAX_NUM_SEQS"):
        if p.get(key) and not re.match(r"^[1-9][0-9]*$", p.get(key)):
            err(f"{key}={p.get(key)!r} is not a positive integer")
    gmu = p.get("GPU_MEMORY_UTILIZATION")
    if gmu:
        try:
            f = float(gmu)
            if not 0.05 <= f <= 0.95:
                raise ValueError
        except ValueError:
            err(f"GPU_MEMORY_UTILIZATION={gmu!r} — a fraction between 0.05 and 0.95 of the unified pool "
                "(the OS and page cache live in the same 128 GB)")
    dtype = p.get("DTYPE")
    if dtype and dtype not in ("auto", "bfloat16", "float16", "float32", "half", "float"):
        err(f"DTYPE={dtype!r} — auto | bfloat16 | float16 | float32")
    names = _vllm_names()
    commit = (names.get("_provenance") or {}).get("commit", "?")[:12]
    for key, listed in (("TOOL_CALL_PARSER", "tool_parsers"), ("REASONING_PARSER", "reasoning_parsers"),
                        ("QUANTIZATION", "quantization_methods")):
        val = p.get(key)
        if not val:
            continue
        if not PARSER_RE.match(val):
            err(f"{key}={val!r} has characters no vLLM name has")
        elif names and val not in names.get(listed, []):
            p.warnings.append(f"{key}={val} is not registered in vLLM @{commit} (data/vllm.json) — fine only if "
                              "your image is newer; the server will refuse to start otherwise")
    if p.trust_remote_code:
        ack = p.get("TRUST_REMOTE_CODE_ACK")
        if not rev:
            err("TRUST_REMOTE_CODE=true needs a REVISION: the acknowledgement is bound to the exact code you read")
        elif ack != rev:
            err("TRUST_REMOTE_CODE=true executes Python shipped in the model repo, with the container's access to "
                "the GPU, the model files and the network. Read the repo's *.py at REVISION, then set "
                f"TRUST_REMOTE_CODE_ACK={rev} (the same SHA, so a revision bump voids it)")
    elif p.get("TRUST_REMOTE_CODE").lower() not in BOOL_FALSE:
        err(f"TRUST_REMOTE_CODE={p.get('TRUST_REMOTE_CODE')!r} — true or false")
    ct = p.chat_template_path
    if ct is not None and not ct.is_file():
        err(f"CHAT_TEMPLATE {ct} does not exist")
    if p.get("SPECULATIVE_CONFIG"):
        try:
            p.speculative = json.loads(p.get("SPECULATIVE_CONFIG"))
            if not isinstance(p.speculative, dict):
                raise ValueError("not an object")
        except ValueError as e:
            err(f"SPECULATIVE_CONFIG must be a JSON object ({e})")
        else:
            # A separate draft model is another checkpoint vLLM downloads: pin it like SOURCE.
            dm, drev = p.speculative.get("model"), p.speculative.get("revision")
            if dm is not None and not (isinstance(drev, str) and SHA_RE.match(drev)):
                err("SPECULATIVE_CONFIG names a draft \"model\" without a full 40-hex \"revision\" — the draft "
                    "is another checkpoint and a branch can be re-pointed; add \"revision\": \"<commit sha>\"")
            for bad in ("code_revision", "trust_remote_code"):
                if bad in p.speculative:
                    err(f"SPECULATIVE_CONFIG may not set {bad!r}")
    par = p.get("TENSORFOLD_PARALLEL")
    if par and not re.match(r"^(auto|[1-9][0-9]*)$", par):
        err(f"TENSORFOLD_PARALLEL={par!r} — auto or a positive integer")
    kvc = p.get("TENSORFOLD_KV_CACHE")
    if kvc and kvc not in ("bf16", "fp8"):
        err(f"TENSORFOLD_KV_CACHE={kvc!r} — bf16 or fp8 (native TensorFold's --kv-cache choices)")
    mres = p.get("TENSORFOLD_MEMORY_RESERVE_GIB")
    if mres:
        try:
            if not 0 < float(mres) <= 64:
                raise ValueError
        except ValueError:
            err(f"TENSORFOLD_MEMORY_RESERVE_GIB={mres!r} — a GiB amount above 0 and at most 64")
    renv = p.get("TENSORFOLD_RANK_ENV")
    if renv:
        try:
            obj = json.loads(renv, object_pairs_hook=_unique_pairs)
            if not isinstance(obj, dict) or not obj or not all(isinstance(v, str) for v in obj.values()):
                raise ValueError("not a non-empty object of strings")
        except ValueError as e:
            err(f"TENSORFOLD_RANK_ENV must be a JSON object of strings, e.g. {{\"TF_GLM_DENSE_BITS\":\"4\"}} ({e})")
        else:
            for k, v in obj.items():
                if k not in RANK_ENV_ALLOW:
                    err(f"TENSORFOLD_RANK_ENV: {k!r} is not an allowed rank variable (allowed: "
                        f"{', '.join(sorted(RANK_ENV_ALLOW))})")
                elif v not in RANK_ENV_ALLOW[k][1]:
                    err(f"TENSORFOLD_RANK_ENV: {k}={v!r} — one of {', '.join(RANK_ENV_ALLOW[k][1])}")
                else:
                    p.rank_env[k] = v
    treq = p.get("TENSORFOLD_REQUIRES")
    if treq and not re.match(r"^[0-9]+\.[0-9]+\.[0-9]+$", treq):
        err(f"TENSORFOLD_REQUIRES={treq!r} — a release version such as 1.2.10")
    dsrc, drev = p.get("DRAFTER_SOURCE"), p.get("DRAFTER_REVISION")
    if dsrc and not REPO_RE.match(dsrc):
        err(f"DRAFTER_SOURCE={dsrc!r} is not owner/name")
    if dsrc and not SHA_RE.match(drev):
        err("DRAFTER_REVISION must be the draft model's full 40-hex commit SHA")
    if drev and not dsrc:
        err("DRAFTER_REVISION without DRAFTER_SOURCE")
    if b == "tensorfold":
        for key in VLLM_ONLY:
            if p.get(key) and not (key == "TRUST_REMOTE_CODE" and not p.trust_remote_code):
                err(f"{key} is a vLLM setting; TensorFold has no equivalent (it parses tools and reasoning itself "
                    "and has no chat-template override) — remove it from a tensorfold profile")
    elif b == "vllm":
        for key in TF_ONLY:
            if p.get(key):
                err(f"{key} is a TensorFold setting — remove it from a vllm profile")
    try:
        p.extra_args = _json_list(p, "EXTRA_ARGS")
        p.fetch_include = _json_list(p, "FETCH_INCLUDE")
        p.fetch_exclude = _json_list(p, "FETCH_EXCLUDE")
    except ProfileError as e:
        err(str(e))
    if b in ("vllm", "tensorfold") and p.extra_args:
        xe, xw = check_extra_args(p.extra_args, b, rev, p.get("EXTRA_ARGS_ACK"))
        for e in xe:
            err(e)
        p.warnings.extend(xw)
    if errs:
        raise ProfileError("\n".join(f"{p.path.name}: {e}" for e in errs))
    return p


def load(spec: str, backend: str | None = None, models_dir: Path = MODELS) -> Profile:
    path = locate(spec, models_dir)
    values = parse_text(path.read_text(), str(path.name))
    name = path.stem
    if not NAME_RE.match(name):
        raise ProfileError(f"profile file name {path.name}: the stem must be letters, digits, . _ -")
    return validate(Profile(name=name, path=path, values=values), backend)


def resolved_pairs(p: Profile) -> list[tuple[str, str]]:
    out = [("PROFILE_NAME", p.name), ("PROFILE_PATH", str(p.path)), ("PROFILE_LOCK", str(p.lock_path)),
           ("PROFILE_IS_HF", "1" if p.is_hf else "0")]
    for key in KEYS:
        if key in ("EXTRA_ARGS", "FETCH_INCLUDE", "FETCH_EXCLUDE", "CHAT_TEMPLATE", "TENSOR_PARALLEL_SIZE",
                   "TRUST_REMOTE_CODE"):          # emitted normalised below
            continue
        out.append((key, p.source if key == "SOURCE" else p.get(key)))
    out.append(("TENSOR_PARALLEL_SIZE", p.get("TENSOR_PARALLEL_SIZE", "2")))
    out.append(("TRUST_REMOTE_CODE", "true" if p.trust_remote_code else "false"))
    ct = p.chat_template_path
    out.append(("CHAT_TEMPLATE", str(ct) if ct else ""))
    for a in p.extra_args:
        out.append(("EXTRA_ARG", a))
    # TENSORFOLD_RANK_ENV is emitted as is above (the container engine refuses it by name) and, parsed,
    # as RANK_ENV "<model_type>:<NAME>=<value>": spark-node.sh checks the model_type against the checkpoint's
    for k, v in sorted(p.rank_env.items()):
        out.append(("RANK_ENV", f"{RANK_ENV_ALLOW[k][0]}:{k}={v}"))
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Validate / resolve an OpenBeast model profile")
    ap.add_argument("cmd", choices=("check", "resolve", "show"))
    ap.add_argument("profile")
    ap.add_argument("--backend", choices=("vllm", "tensorfold"))
    ap.add_argument("--models-dir", type=Path, default=Path(os.environ.get("OPENBEAST_PROFILES_DIR") or MODELS))
    a = ap.parse_args(argv)
    try:
        p = load(a.profile, a.backend, a.models_dir)
    except ProfileError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    for w in p.warnings:
        print(f"Warning: {w}", file=sys.stderr)
    if a.cmd == "resolve":
        buf = sys.stdout.buffer
        for k, v in resolved_pairs(p):
            buf.write(k.encode() + b"\0" + v.encode() + b"\0")
        buf.flush()
    elif a.cmd == "show":
        for k, v in resolved_pairs(p):
            print(f"{k:24} {v}")
    else:
        print(f"OK {p.path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
