#!/usr/bin/env python3
"""openbeast-client's rig registry: several named rigs, one active.

Driven by scripts/client.sh (`rigs`, `use`, `rig …`, `refresh-config`) and by
scripts/setup-client.sh (`adopt-env`). docs/SPARK_HYDRA.md § F2 and
docs/BEAST_SLOT.md § Several rigs describe the user side.

  registry   ${XDG_CONFIG_HOME:-~/.config}/openbeast/rigs.json   (0600)
             names, hosts, URLs, the PATH of each rig's key file, the pinned
             default model and the last beast-slot answer. Never a key.
  keys       one 0600 file per rig. An existing file is referenced where it
             is (e.g. ~/.config/openbeast/spark-hydra-gate.key); keys given
             to `rig add --api-key-stdin` go to …/openbeast/rigs/<name>.key.
  active     ~/.openbeast-client.env (sourced by client.sh) and the
             openbeast-tools MCP entry in opencode.json follow the ACTIVE rig:
             sub-agents and web_search use it.
  opencode   one provider per rig, `openbeast-<name>`, so a session can pick
             any rig's model, plus `openbeast-rig`, an alias of the active
             rig (the id every earlier install and doc uses).
  soul       opencode's `instructions` list gets the same system prompt Open
             WebUI uses on the rigs (system-prompt.md + system-prompt-tools.md,
             scripts/configure-webui.sh) plus a short client note, COPIED to
             ~/.openbeast-client/prompts/ so a moved checkout cannot break it.
             Entries pointing elsewhere are the user's and never touched.

Keys never travel on argv and are never printed: they are read from their
files (or stdin) and written only into 0600 files, each replaced atomically.
Python 3.9-compatible (a Mac's fallback python3 may be old); stdlib only.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import datetime
import getpass
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

try:
    import fcntl
except ImportError:          # not POSIX: no lock, as before
    fcntl = None

HOME = os.path.expanduser("~")
CFG_HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
OB_DIR = os.path.join(CFG_HOME, "openbeast")
REGISTRY = os.path.join(OB_DIR, "rigs.json")
KEY_DIR = os.path.join(OB_DIR, "rigs")
ENV_FILE = os.path.join(HOME, ".openbeast-client.env")
CLIENT_DIR = os.path.join(HOME, ".openbeast-client")
SOUL_DIR = os.path.join(CLIENT_DIR, "prompts")
OC_CONFIG = os.path.join(CFG_HOME, "opencode", "opencode.json")
# OpenCode 2.x keeps TUI-only settings and TUI plugins in cli.json beside it.
CLI_CONFIG = os.path.join(CFG_HOME, "opencode", "cli.json")
LOCK = os.path.join(OB_DIR, ".lock")
AS_LOG = os.path.join(CLIENT_DIR, "autosync.log")
AS_NOTICE = os.path.join(CLIENT_DIR, "autosync.notice")
AS_LOG_MAX = 1024 * 1024
REPO = os.environ.get("OB_REPO") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROBE_T = float(os.environ.get("OB_PROBE_TIMEOUT") or 4)
ALIAS = "openbeast-rig"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
# Keys this module owns in the env file; anything else there is kept as is.
ENV_OWNED = ("OPENBEAST_RIG", "OPENBEAST_AGENT_INFERENCE_URL", "OPENBEAST_SLOT_URL",
             "SEARXNG_URL", "OPENBEAST_API_KEY", "OPENAI_API_KEY")


def say(msg=""):
    print(msg, flush=True)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tilde(p):
    return ("~" + p[len(HOME):]) if p and HOME and p.startswith(HOME + os.sep) else p


# ---- files ------------------------------------------------------------------

def _write_private(path, text, mode=0o600):
    """Atomic replace, private from the first byte; a symlinked target stays one."""
    real = os.path.realpath(path)
    os.makedirs(os.path.dirname(real), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(real) + ".", dir=os.path.dirname(real))
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, real)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _mkdir_private(d):
    os.makedirs(d, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass


def read_env(path=ENV_FILE):
    """KEY='value' lines as written by setup-client.sh (POSIX single quotes)."""
    out, order = {}, []
    if not os.path.exists(path):
        return out, order
    for line in open(path):
        s = line.rstrip("\n")
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", s)
        if not m:
            order.append((None, s))
            continue
        k, v = m.group(1), m.group(2)
        try:
            parts = shlex.split(v) if v else [""]
            val = parts[0] if parts else ""
        except ValueError:
            val = v
        out[k] = val
        order.append((k, s))
    return out, order


def _q(v):
    return "'" + v.replace("'", "'\\''") + "'"


def load_registry():
    if not os.path.exists(REGISTRY):
        return None
    with open(REGISTRY) as f:
        reg = json.load(f)
    reg.setdefault("version", 1)
    reg.setdefault("rigs", {})
    return reg


def save_registry(reg):
    _mkdir_private(OB_DIR)
    _write_private(REGISTRY, json.dumps(reg, indent=2, sort_keys=True) + "\n")


def key_status(rig):
    """("ok", key) · ("none", "") no key file configured · ("unreadable", "")
    a key file is configured but cannot be read (moved, permissions, an
    unmounted volume) or is empty. Sync must tell the last two apart: "none"
    means the rig has no key, "unreadable" means we do not know it right now
    and must leave whatever key opencode already has alone."""
    if rig.get("_key"):                     # legacy sync only: in memory, never saved
        return "ok", rig["_key"]
    p = rig.get("key_file") or ""
    if not p:
        return "none", ""
    try:
        with open(os.path.expanduser(p)) as f:
            k = f.read().strip()
    except OSError:
        return "unreadable", ""
    return ("ok", k) if k else ("unreadable", "")


def read_key(rig):
    return key_status(rig)[1]


def _key_files():
    out = []
    for d in (OB_DIR, KEY_DIR):
        try:
            for n in sorted(os.listdir(d)):
                if n.endswith(".key"):
                    out.append(os.path.join(d, n))
        except OSError:
            pass
    return out


def _find_key_file(key):
    for p in _key_files():
        try:
            if open(p).read().strip() == key:
                return p
        except OSError:
            pass
    return ""


def store_key(name, key):
    """Write a key to …/openbeast/rigs/<name>.key (0600). Returns the path."""
    _mkdir_private(OB_DIR)
    _mkdir_private(KEY_DIR)
    path = os.path.join(KEY_DIR, name + ".key")
    _write_private(path, key + "\n")
    return path


# ---- naming / urls -----------------------------------------------------------

def _sanitize(s):
    s = re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")[:32]
    return s or "rig"


def host_of(url):
    m = re.match(r"^https?://\[?([^\]/:]+)", url or "")
    return m.group(1) if m else ""


def name_for(host, key_file=""):
    """spark-hydra-gate.key -> 'spark-hydra'; else the host's first label."""
    if key_file:
        stem = os.path.basename(key_file)[:-4]
        stem = re.sub(r"-(gate|device|key)$", "", stem)
        if stem:
            return _sanitize(stem)
    if re.match(r"^\d+(\.\d+){3}$", host or ""):
        return _sanitize(host)
    return _sanitize((host or "rig").split(".")[0])


def urls_for(host, search):
    u = {"inference_url": "https://%s:8443/v1" % host, "slot_url": "https://%s:8444/api/slot" % host}
    if search == "rig":
        u["search_url"] = "https://%s:8889" % host
    elif search == "local":
        u["search_url"] = "http://127.0.0.1:8888"
    else:
        u["search_url"] = ""
    return u


def _unique_name(reg, base):
    n, i = base, 2
    while n in reg["rigs"] or n == "rig":
        n = "%s-%d" % (base, i)
        i += 1
    return n


def rig_from_env(env):
    url = env.get("OPENBEAST_AGENT_INFERENCE_URL", "")
    host = host_of(url)
    sx = env.get("SEARXNG_URL", "")
    if not sx:
        search = "none"
    elif re.match(r"^https?://(127\.0\.0\.1|localhost)[:/]", sx):
        search = "local"
    else:
        search = "rig"
    return {"host": host, "inference_url": url, "slot_url": env.get("OPENBEAST_SLOT_URL", ""),
            "search": search, "search_url": sx, "key_file": "", "default_model": "",
            "model_pinned": False, "added": _now()}


# ---- tailnet ------------------------------------------------------------------

def tailnet_beast(ts_bin):
    """FQDN of a peer named 'beast' on OUR tailnet owned by THIS user, else ''.
    Same rule as setup-client.sh's auto-detect: another user's or a tagged
    node is never registered unasked."""
    if not ts_bin:
        return ""
    try:
        r = subprocess.run([ts_bin, "status", "--json"], capture_output=True, text=True, timeout=8)
        d = json.loads(r.stdout)
    except Exception:
        return ""
    self_ = d.get("Self") or {}
    me = (self_.get("DNSName") or "").rstrip(".")
    suffix = me.partition(".")[2] or (d.get("MagicDNSSuffix") or "").strip(".")
    for p in (d.get("Peer") or {}).values():
        dns = (p.get("DNSName") or "").rstrip(".")
        name, _, rest = dns.partition(".")
        if (name == "beast" and suffix and rest == suffix
                and self_.get("UserID") is not None and p.get("UserID") == self_.get("UserID")):
            return dns
    return ""


# ---- probing --------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a 3xx. urllib's default handler copies add_header()
    headers onto the redirected request, cross-host and https→http included,
    so a rig URL answering `302 Location: http://elsewhere/` would hand the
    device key to elsewhere (as extensions/dashboard/dashboard.py learned).
    A redirect reads as no answer."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _get(url, key="", timeout=None):
    """(status, parsed-json-or-None). Status 0 = nothing answered (a redirect
    included: it is never followed)."""
    if not url:
        return 0, None
    req = urllib.request.Request(url)
    if key and key != "not-needed":
        req.add_unredirected_header("Authorization", "Bearer " + key)
    try:
        r = _OPENER.open(req, timeout=timeout or PROBE_T)
        code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            return 0, None
        code, raw = e.code, b""
    except Exception:
        return 0, None
    try:
        return code, json.loads(raw)
    except Exception:
        return code, None


def _ctx(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def probe(rig, key):
    """What the rig says right now: beast-slot (public) + /v1/models (keyed)."""
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs = ex.submit(_get, rig.get("slot_url"))
        fm = ex.submit(_get, (rig.get("inference_url") or "").rstrip("/") + "/models", key)
        slot_code, slot = fs.result()
        models_code, models = fm.result()
    if not (slot_code == 200 and isinstance(slot, dict) and "beast_slot" in slot
            and all(isinstance(slot.get(k, {}), dict) for k in ("model", "slots"))
            and isinstance(slot.get("backend", ""), str)):
        slot = None
    ids, first = [], {}
    if models_code == 200 and isinstance(models, dict) and isinstance(models.get("data"), list):
        data = [m for m in (models.get("data") or []) if isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"].strip()]
        ids = [m["id"] for m in data]
        first = data[0] if data else {}
    backend = (slot.get("backend") or "llama") if slot else None
    sm = (slot or {}).get("model") or {}
    if not ids and isinstance(sm.get("id"), str) and sm["id"]:
        ids = [sm["id"]]
    seen = backend if slot else (rig.get("last") or {}).get("backend")
    if seen in (None, "llama") and ids:
        ids = ids[:1]          # llama-server serves one model, whatever the id
    n_ctx = _ctx(first.get("max_model_len")) or _ctx(sm.get("ctx"))
    if not n_ctx and models_code == 200:
        base = (rig.get("inference_url") or "").rstrip("/")
        root = base[:-3] if base.endswith("/v1") else base
        for path, pick in (("/props", lambda d: d["default_generation_settings"]["n_ctx"]),
                           ("/health", lambda d: d["context_length"])):
            try:
                n_ctx = _ctx(pick(_get(root + path, key)[1]))
            except Exception:
                n_ctx = None
            if n_ctx:
                break
    s = (slot or {}).get("slots") or {}
    return {
        "reachable": bool(slot_code or models_code),
        "slot_code": slot_code, "models_code": models_code,
        "slot": slot, "ids": ids, "ctx": n_ctx, "backend": backend,
        "healthy": (slot.get("healthy") if slot else (models_code == 200)),
        "busy": s.get("busy"), "total": s.get("total"),
        "auth": (slot or {}).get("auth"),
    }


def remember(rig, p):
    """Cache what a successful probe learned; move the default with the rig
    unless the user pinned one."""
    if not p["ids"]:
        return
    prev = rig.get("last") or {}
    rig["last"] = {"at": _now(), "model": p["ids"][0], "ids": p["ids"], "ctx": p["ctx"],
                   "backend": _backend(rig, p), "slots": p["total"],
                   "auth": p["auth"] if p["slot"] is not None else prev.get("auth")}
    g = gate_default(p["slot"]) if p["slot"] is not None else prev.get("gate_max_tokens")
    if g is not None:
        rig["last"]["gate_max_tokens"] = g
    if not rig.get("model_pinned"):
        rig["default_model"] = p["ids"][0]
    retire(rig, prev.get("ids") or [], p["ids"])


# A model id the rig stopped serving stays in opencode's catalog for a while,
# as an alias row whose `id` (what opencode sends) is the model served now.
# opencode remembers the model of every session and seeds a new session from
# the last one, so dropping the row outright left every session, old and new,
# on "Model unavailable … not available in this session's location" after a
# switch (2026-12-20: DeepSeek-V4.1-Flash-1214 to 1214-DERISKED).
RETIRED_DAYS = 30
RETIRED_MAX = 6


def retire(rig, old_ids, new_ids):
    """Record the ids that left (old_ids minus new_ids) as retired, all pointing
    at new_ids[0]; drop retired ids that are served again, older than
    RETIRED_DAYS, or beyond the newest RETIRED_MAX."""
    if not new_ids:
        return
    now = _now()
    ret = {k: dict(v) for k, v in (rig.get("retired") or {}).items()
           if isinstance(v, dict) and k not in new_ids}
    for i in old_ids:
        if i not in new_ids:
            ret[i] = {"since": now}
    cutoff = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(days=RETIRED_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    keep = sorted((k for k in ret if str(ret[k].get("since", "")) >= cutoff),
                  key=lambda k: ret[k]["since"], reverse=True)[:RETIRED_MAX]
    ret = {k: dict(ret[k], to=new_ids[0]) for k in keep}
    if ret:
        rig["retired"] = ret
    else:
        rig.pop("retired", None)


def gate_default(slot):
    """The reply cap the rig's gate gives a request that names none, from
    beast-slot `admission.max_tokens_default`: a positive int, 0 when the gate
    publishes its admission block without one (off, or a rig older than the
    field), None when there is no gate block at all."""
    adm = (slot or {}).get("admission")
    if not isinstance(adm, dict):
        return None
    v = adm.get("max_tokens_default")
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def _backend(rig, p):
    """The backend the probe saw, or (beast-slot did not answer: a 503 while
    the rig restarts, a timeout) the one it saw last. Treating "no answer"
    as llama gave a TensorFold rig the checkout's 18 llama rows."""
    if p["slot"] is not None:
        return p["backend"]
    return (rig.get("last") or {}).get("backend")


def state_of(p):
    if not p["reachable"]:
        return "offline"
    if p["models_code"] in (401, 403):
        return "key-rejected"
    if p["models_code"] in (502, 504):
        return "down"
    if p["models_code"] == 503:
        return "loading"
    if p["slot"] is not None and not p["slot"].get("healthy"):
        return "unhealthy"
    if p["models_code"] == 200:
        return "healthy"
    return "http-%s" % (p["models_code"] or p["slot_code"])


# ---- opencode ----------------------------------------------------------------------

def static_catalog():
    try:
        with open(os.path.join(REPO, "opencode.json")) as f:
            m = json.load(f)["provider"]["llama-cpp"]["models"]
        return dict(m) if m else {}
    except Exception:
        return {}


def default_model(rig, static):
    if rig.get("default_model"):
        return rig["default_model"]
    last = rig.get("last") or {}
    if last.get("model"):
        return last["model"]
    return next(iter(static), "default")


def catalog(name, rig, static, live_now):
    """Model rows for one rig. A llama rig serves any id (llama-server ignores
    it), so it carries the checkout's catalog plus a live row. Any other
    backend (TensorFold, vLLM, hydra) gets exactly the ids it serves: a
    llama alias there is a 404 or silently the same model."""
    last = rig.get("last") or {}
    backend = last.get("backend")
    rows = copy.deepcopy(static) if backend in (None, "llama") else {}
    ids = last.get("ids") or ([last["model"]] if last.get("model") else [])
    for i in ids:
        row = dict(rows.get(i) or {})
        row["name"] = "%s  [%s %s]" % (i, "live on" if live_now else "last seen on", name)
        if last.get("ctx") and i == last.get("model"):
            row["limit"] = limit_for(rig, last["ctx"])
        if backend == "tensorfold" and i == "DeepSeek-V4.1-Flash-1214-DERISKED-FP8":
            row["attachment"] = True
            row["modalities"] = {"input": ["text", "image"], "output": ["text"]}
        rows[i] = row
    dm = default_model(rig, static)
    if dm not in rows:
        rows[dm] = {"name": "%s  [%s]" % (dm, name)}
    # retired ids (retire()): opencode sends the row's `id`, the served model
    for old, r in sorted((rig.get("retired") or {}).items()):
        to = (r or {}).get("to")
        if old in rows or to not in rows:
            continue
        row = {"id": to, "name": "%s  [no longer on %s: sends %s]" % (old, name, to)}
        if rows[to].get("limit"):
            row["limit"] = dict(rows[to]["limit"])
        rows[old] = row
    return rows


def limit_for(rig, ctx):
    """opencode's `limit: {context, output}` (both required by its schema).
    context is the per-conversation window the rig reports (beast-slot
    model.ctx — NOT capacity.ctx_total, which is one KV pool shared by every
    slot). output defaults to 32768: thinking is on by default on the rigs and
    opencode has no reasoning-tail recovery, so it gets more headroom than the
    runner's AGENT_MAX_TOKENS. Per rig: `openbeast-client output-limit N [rig]`
    (or `rig add <name> --output-limit N`)."""
    out = rig.get("output_limit")
    if not (isinstance(out, int) and out > 0):
        out = 32768
    return {"context": ctx, "output": min(out, ctx)}


def _mcp_entry(cfg):
    mcp = cfg.get("mcp") or {}
    servers = mcp.get("servers")
    if isinstance(servers, dict) and isinstance(servers.get("openbeast-tools"), dict):
        return servers["openbeast-tools"]
    if isinstance(mcp.get("openbeast-tools"), dict):
        return mcp["openbeast-tools"]
    return None


# ---- soul: the WebUI system prompt, for opencode -----------------------------------
#
# Open WebUI on the rigs runs with system-prompt.md (the soul) followed by
# system-prompt-tools.md (the tool conventions) — scripts/configure-webui.sh.
# opencode gets the same two files through its `instructions` setting (an
# array of paths, URLs or globs; absolute and ~/ paths verified on opencode
# 2.2.0 and 2.3.0), followed by CLIENT_NOTE, which corrects the two things the
# tools file says that are WebUI-only. Both source files are owner-maintained
# and only ever COPIED here, never edited.
#
# Copied, not referenced in the checkout: an in-place install's checkout can
# be moved or deleted, and opencode silently skips a missing instruction file.
# The copies live under ~/.openbeast-client/ (removed by --uninstall) and are
# refreshed by every sync (setup, use, rig add/remove, refresh-config, update).

SOUL_SOURCES = ("system-prompt.md", "system-prompt-tools.md")
CLIENT_NOTE_NAME = "opencode-client.md"
CLIENT_NOTE = """\
## OpenBeast client mode (opencode)

You are running in opencode on the user's own machine. The model runs on an
OpenBeast rig; every tool runs HERE, on this machine.

- The arsenal described above is served by the `openbeast-tools` MCP server,
  so its tools carry that prefix in this session: `openbeast-tools_read_file`,
  `openbeast-tools_edit_file`, `openbeast-tools_write_file`,
  `openbeast-tools_bash`, `openbeast-tools_grep`, `openbeast-tools_web_search`,
  `openbeast-tools_fetch`, `openbeast-tools_start_agent`,
  `openbeast-tools_skill`, `openbeast-tools_start_skill_agent`, and the rest.
  opencode's own built-in tools are also available.
- When the `openbeast-lsp` server is present, its tools are language-server
  lookups for Python, Go, C, C++, Rust and Zig (read-only):
  `openbeast-lsp_find_symbol`, `openbeast-lsp_find_referencing_symbols`,
  `openbeast-lsp_find_declaration`, `openbeast-lsp_get_symbols_overview`,
  `openbeast-lsp_get_diagnostics_for_file` and the rest. Prefer them over
  grep for "where is this defined / used" and for type errors before running
  a build; paths are relative to the project root.
- "Where files go" above describes the Open WebUI chat workspace. It does not
  exist here: there is no `.manifest.jsonl`, and a relative path is resolved
  against the tool server's working directory, which need not be the project
  you are working in. Pass absolute paths; the working directory is in the
  environment block of this prompt.
- The OpenBeast skills come from `openbeast-tools_skill`. opencode's own
  `skill` tool, if present, is a different catalog.
"""

# opencode releases that accept `instructions` in the schema but never load
# it (2.0.25: its instruction plugin reads AGENTS.md only; measured
# 2026-11-17 against a stub provider). 2.2.0 and 2.3.0 load it; 1.x does.
_INSTRUCTIONS_IGNORED = ((2, 0), (2, 1))


def _is_ours(entry):
    if not isinstance(entry, str):
        return False
    p = os.path.realpath(os.path.expanduser(entry))
    return p.startswith(os.path.realpath(SOUL_DIR) + os.sep)


def soul_files(repo=None):
    """Copy the soul (and the tool guide + client note) into SOUL_DIR; return
    the paths opencode should load, in order. A source missing from this
    checkout keeps the copy an earlier sync made; with neither, it is left out.
    Files are rewritten only when their content changed (opencode watches
    instruction files and announces every change to a running session)."""
    repo = repo or REPO
    out = []
    items = [(n, os.path.join(repo, n)) for n in SOUL_SOURCES] + [(CLIENT_NOTE_NAME, None)]
    for name, src in items:
        dest = os.path.join(SOUL_DIR, name)
        if src is None:
            text = CLIENT_NOTE
        else:
            try:
                with open(src) as f:
                    text = f.read()
            except OSError:
                text = None
        if text is not None:
            try:
                with open(dest) as f:
                    same = f.read() == text
            except OSError:
                same = False
            if not same:
                _mkdir_private(CLIENT_DIR)
                _mkdir_private(SOUL_DIR)
                _write_private(dest, text, 0o644)
        if os.path.isfile(dest):
            out.append(dest)
    # The soul is the point; a tool guide or note on its own is not.
    if not out or os.path.basename(out[0]) != SOUL_SOURCES[0]:
        return []
    return out


def apply_soul(cfg, files):
    """Put `files` at the front of cfg["instructions"]; every entry that is
    not ours stays, in its order. Returns 'unchanged', 'updated' or a reason
    the file was left alone."""
    cur = cfg.get("instructions")
    if cur is not None and not isinstance(cur, list):
        return "skipped: 'instructions' in opencode.json is not a list"
    cur = list(cur or [])
    want = list(files) + [e for e in cur if not _is_ours(e)]
    if want == cur:
        return "unchanged"
    if want:
        cfg["instructions"] = want
    else:
        cfg.pop("instructions", None)
    return "updated"


def remove_soul(cfg):
    """Drop our entries only. Returns how many were removed."""
    cur = cfg.get("instructions")
    if not isinstance(cur, list):
        return 0
    keep = [e for e in cur if not _is_ours(e)]
    n = len(cur) - len(keep)
    if n:
        if keep:
            cfg["instructions"] = keep
        else:
            del cfg["instructions"]
    return n


# ---- tok/s in the sidebar and the prompt footer (an OpenCode 2.x TUI plugin) ----
# OpenCode prints tok/s only in each reply's own footer line (its session.tps
# setting); its sidebar and prompt footer show context and cost, never speed.
# scripts/opencode/openbeast-tps is a TUI plugin that adds both. It is copied
# out of the checkout (a background TUI may not read ~/Documents on macOS) and
# listed in cli.json, OpenCode's file for TUI-only plugins. docs/BEAST_SLOT.md.
TPS_PLUGIN_SRC = os.path.join("scripts", "opencode", "openbeast-tps")
TPS_PLUGIN_FILES = ("tui.tsx", "tps.js")
TPS_PLUGIN_DIR = os.path.join(CLIENT_DIR, "opencode-plugins", "openbeast-tps")


def _same_plugin_entry(e):
    p = e if isinstance(e, str) else (e.get("package") if isinstance(e, dict) else None)
    if not isinstance(p, str):
        return False
    if p.startswith("file://"):
        p = p[len("file://"):]
    return os.path.realpath(os.path.expanduser(p)) == os.path.realpath(TPS_PLUGIN_DIR)


# ---- openbeast-lsp: language servers as MCP tools (Serena, read-only) ----------------
#
# OpenCode 2.x runs no language servers, so definitions, references and
# diagnostics reach the model only as MCP tools. scripts/lsp-bridge.sh installs
# a pinned Serena into LSP_HOME with a read-only fixed tool set and no
# dashboard (docs/LSP_BRIDGE.md); every sync then keeps one MCP entry,
# `openbeast-lsp`, next to openbeast-tools. Ours is recognised by its command
# path; a user's own `openbeast-lsp` entry is never touched. Uninstalled
# (no binary) -> our entry is removed.

LSP_HOME = os.path.join(CLIENT_DIR, "lsp")
LSP_KEY = "openbeast-lsp"
LSP_PATH_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin",
                 os.path.join(HOME, "go", "bin"), os.path.join(HOME, ".cargo", "bin"),
                 os.path.join(HOME, ".local", "bin"))


def _lsp_entry():
    serena = os.path.join(LSP_HOME, "bin", "serena")
    home = os.path.join(LSP_HOME, "serena-home")
    if not (os.access(serena, os.X_OK) and os.path.isfile(os.path.join(home, "serena_config.yml"))):
        return None
    path = [os.path.join(LSP_HOME, "bin")] + [d for d in LSP_PATH_DIRS if os.path.isdir(d)]
    return {"type": "local",
            "command": [serena, "start-mcp-server", "--context", "ide", "--project-from-cwd",
                        "--enable-web-dashboard", "false", "--open-web-dashboard", "false",
                        "--mode", "no-onboarding"],
            "environment": {"SERENA_HOME": home, "PATH": ":".join(path)},
            "codemode": False}


def sync_lsp_entry(cfg):
    """Keep the managed openbeast-lsp MCP entry in step with the install.
    Returns 'added', 'updated', 'unchanged', 'removed', None (nothing to do)
    or why it did nothing."""
    mcp = cfg.get("mcp")
    if mcp is None:
        mcp = cfg["mcp"] = {}
    if not isinstance(mcp, dict):
        return "skipped: opencode.json's mcp is not an object"
    box = mcp.get("servers") if isinstance(mcp.get("servers"), dict) else mcp
    cur = box.get(LSP_KEY)
    ours = (isinstance(cur, dict) and isinstance(cur.get("command"), list) and cur["command"]
            and str(cur["command"][0]).startswith(LSP_HOME + os.sep))
    want = _lsp_entry()
    if cur is not None and not ours:
        return "skipped: %s in opencode.json is not ours (left alone)" % LSP_KEY
    if want is None:
        if ours:
            del box[LSP_KEY]
            return "removed"
        return None
    if cur == want:
        return "unchanged"
    box[LSP_KEY] = want
    return "updated" if cur else "added"


def sync_tps_plugin(repo=None, path=None):
    """Copy the plugin into TPS_PLUGIN_DIR (only files whose content changed)
    and list it in cli.json's "plugins". Everything else in cli.json is the
    user's: a cli.json that is not a JSON object with a list (or no) "plugins"
    is left alone. Returns 'unchanged', 'updated', or why it did nothing."""
    repo = repo or REPO
    path = path or CLI_CONFIG
    have = 0
    for name in TPS_PLUGIN_FILES:
        src, dest = os.path.join(repo, TPS_PLUGIN_SRC, name), os.path.join(TPS_PLUGIN_DIR, name)
        try:
            with open(src) as f:
                text = f.read()
        except OSError:
            text = None
        if text is not None:
            try:
                with open(dest) as f:
                    same = f.read() == text
            except OSError:
                same = False
            if not same:
                _mkdir_private(CLIENT_DIR)
                os.makedirs(TPS_PLUGIN_DIR, exist_ok=True)
                _write_private(dest, text, 0o644)
        have += os.path.isfile(dest)
    if have < len(TPS_PLUGIN_FILES):
        return "skipped: the plugin files are missing from this checkout"
    cfg = {}
    if os.path.exists(path):
        try:
            with open(path) as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            return "skipped: %s is not plain JSON (comments?)" % _tilde(path)
        if not isinstance(cfg, dict):
            return "skipped: %s is not a JSON object" % _tilde(path)
    plugins = cfg.get("plugins")
    if plugins is None:
        plugins = []
    elif not isinstance(plugins, list):
        return "skipped: 'plugins' in %s is not a list" % _tilde(path)
    if any(_same_plugin_entry(e) for e in plugins):
        return "unchanged"
    cfg["plugins"] = plugins + [TPS_PLUGIN_DIR]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = (os.stat(path).st_mode & 0o777) if os.path.exists(path) else 0o644
    _write_private(path, json.dumps(cfg, indent=2) + "\n", mode)
    return "updated"


def opencode_version(binary="opencode"):
    try:
        out = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return None
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", out or "")
    return tuple(int(x) for x in m.groups()) if m else None


def soul_warning(version):
    if version and version[:2] in _INSTRUCTIONS_IGNORED:
        return ("opencode %s ignores the `instructions` setting, so sessions do NOT load the soul yet"
                " (loaded from 2.2.0). Upgrade: brew upgrade opencode (or opencode upgrade),"
                " then opencode service restart" % ".".join(map(str, version)))
    return ""


def _same_url(a, b):
    return bool(a) and bool(b) and a.rstrip("/") == b.rstrip("/")


def _opts(prev, rig, key):
    """A provider's options for `rig`. A real apiKey already there is never
    replaced by "not-needed" while the provider still points at the same rig
    (the key file unreadable, or no key file registered); pointed at another
    rig, the old key is that rig's and goes."""
    prev = dict(prev or {})
    base = rig.get("inference_url", "")
    cur = prev.get("apiKey")
    if key:
        api = key
    elif isinstance(cur, str) and cur and cur != "not-needed" and _same_url(prev.get("baseURL"), base):
        api = cur
    else:
        api = "not-needed"
    prev.update({"baseURL": base, "apiKey": api})
    return prev


def _save_oc(path, cfg):
    real = os.path.realpath(path)
    _write_private(real, json.dumps(cfg, indent=2) + "\n", os.stat(real).st_mode & 0o777)


def sync_opencode(reg, live, switched=False, path=None, legacy=False):
    """Rewrite our providers, the alias, the MCP entry's env and the default
    model. Everything else in the file is the user's and left alone."""
    path = path or OC_CONFIG
    if not os.path.exists(path):
        say("  ! no opencode config at %s — run scripts/setup-client.sh" % path)
        return None
    try:
        with open(path) as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        say("  ! could not parse %s (%s) — left untouched (comments/JSONC are not supported)" % (path, e))
        return None
    if not isinstance(cfg, dict):
        say("  ! %s is not a JSON object — left untouched" % path)
        return None
    static = static_catalog()
    provs = cfg.setdefault("provider", {})
    active = reg.get("active")
    want_ids, notes, any_key = {ALIAS}, [], False
    for name in sorted(reg["rigs"]):
        rig = reg["rigs"][name]
        kst, key = key_status(rig)
        rows = catalog(name, rig, static, name in live)
        any_key = any_key or bool(key)
        if kst == "unreadable":
            say("  ! the key file of rig '%s' (%s) cannot be read — its opencode provider keeps the key"
                " it has; fix the file or: openbeast-client rig add %s --api-key-stdin" % (
                    name, _tilde(rig.get("key_file")), name))
        if name == active:
            p = dict(provs.get(ALIAS) or {})
            p.update({"npm": "@ai-sdk/openai-compatible",
                      "name": "OpenBeast rig (active: %s, %s)" % (name, rig.get("host", "")),
                      "options": _opts(p.get("options"), rig, key), "models": rows})
            provs[ALIAS] = p
        if legacy:
            continue
        pid = "openbeast-" + name
        if kst == "unreadable":
            if pid in provs:
                want_ids.add(pid)           # untouched, key and all
            continue
        if not key and (rig.get("last") or {}).get("auth") not in ("open", "none"):
            notes.append(name)
            continue
        p = dict(provs.get(pid) or {})
        p.update({"npm": "@ai-sdk/openai-compatible",
                  "name": "OpenBeast %s (%s)" % (name, rig.get("host", "")),
                  "options": _opts(p.get("options"), rig, key), "models": rows})
        provs[pid] = p
        want_ids.add(pid)
    for pid in ([] if legacy else list(provs)):
        if (pid.startswith("openbeast-") and pid not in want_ids
                and str((provs[pid] or {}).get("name", "")).startswith("OpenBeast ")):
            del provs[pid]
    # The tool arsenal follows the active rig (sub-agents, web_search).
    arig = reg["rigs"].get(active) or {}
    akst, akey = key_status(arig)
    entry = None if legacy else _mcp_entry(cfg)
    if entry is not None and arig:
        env = entry.setdefault("environment", {})
        same = _same_url(env.get("OPENBEAST_AGENT_INFERENCE_URL"), arig.get("inference_url"))
        env["OPENBEAST_AGENT_INFERENCE_URL"] = arig.get("inference_url", "")
        if arig.get("search_url"):
            env["SEARXNG_URL"] = arig["search_url"]
        else:
            env.pop("SEARXNG_URL", None)
        if akey:
            env["OPENBEAST_API_KEY"] = akey
        elif akst == "unreadable" and same:
            pass                            # keep the key it has: we cannot read the file right now
        else:
            env.pop("OPENBEAST_API_KEY", None)
    elif arig and not legacy:
        say("  ! opencode.json has no openbeast-tools MCP entry — run scripts/setup-client.sh")
    # Default model: ours follows the active rig; a user's own choice stays.
    amodels = (provs.get(ALIAS) or {}).get("models") or {}
    want = ALIAS + "/" + default_model(arig, static) if arig else None
    for k in ("model", "small_model"):
        cur = cfg.get(k)
        if not want or (cur is not None and not isinstance(cur, str)):
            continue
        cur = cur or ""
        if not cur:
            cfg[k] = want
        elif cur.startswith(ALIAS + "/"):
            # the alias follows the live rig; a row that no longer exists is fixed
            if switched or active in live or cur.split("/", 1)[1] not in amodels:
                cfg[k] = want
        elif cur.startswith("openbeast-") and switched:
            cfg[k] = want                   # `use` means: default to that rig
    # The soul rides along with every sync (setup, use, rig add/remove,
    # refresh-config, update), so a pulled checkout's prompt reaches opencode.
    soul, souls, tps, lsp = None, [], None, None
    if not legacy:
        souls = soul_files()
        soul = apply_soul(cfg, souls)
        tps = sync_tps_plugin()
        lsp = sync_lsp_entry(cfg)
    real = os.path.realpath(path)
    mode = 0o600 if (any_key or akey) else (os.stat(real).st_mode & 0o777)
    try:
        prev = open(real).read()
        _write_private(real + ".openbeast-prev", prev)       # one rolling backup
    except OSError:
        pass
    _write_private(real, json.dumps(cfg, indent=2) + "\n", mode)
    return {"providers": sorted(want_ids), "nokey": notes, "default": cfg.get("model"),
            "rows": len(amodels), "soul": soul, "souls": souls, "tps": tps, "lsp": lsp}


# ---- env ----------------------------------------------------------------------------

def write_env(reg):
    rig = reg["rigs"][reg["active"]]
    old, order = read_env()
    kst, key = key_status(rig)
    if (not key and kst == "unreadable" and old.get("OPENBEAST_API_KEY")
            and _same_url(old.get("OPENBEAST_AGENT_INFERENCE_URL"), rig.get("inference_url"))):
        key = old["OPENBEAST_API_KEY"]      # the file is unreadable right now; keep what works
    lines = ["# OpenBeast client mode — written by setup-client.sh / `openbeast-client use`.",
             "# Sourced by scripts/client.sh; OpenCode gets its copy via the",
             "# environment block in opencode.json. The ACTIVE rig is below; every",
             "# registered rig is in %s." % _tilde(REGISTRY),
             "OPENBEAST_RIG=" + _q(reg["active"]),
             "OPENBEAST_AGENT_INFERENCE_URL=" + _q(rig.get("inference_url", "")),
             "OPENBEAST_SLOT_URL=" + _q(rig.get("slot_url", ""))]
    if rig.get("search_url"):
        lines.append("SEARXNG_URL=" + _q(rig["search_url"]))
    if key:
        lines += ["OPENBEAST_API_KEY=" + _q(key), "OPENAI_API_KEY=" + _q(key)]
    else:
        lines.append("# No device key for this rig: openbeast-client rig add %s --api-key-stdin" % reg["active"])
    for k, raw in order:
        if k and k not in ENV_OWNED:
            lines.append(raw)               # e.g. OPENBEAST_SEARXNG_SECRET, user additions
    _write_private(ENV_FILE, "\n".join(lines) + "\n")


# ---- registry lifecycle ------------------------------------------------------------

def migrate(ts_bin="", quiet=False):
    """First run: turn today's single-rig env file into a registry of one,
    and register this user's own tailnet peer 'beast' (keyless) if seen."""
    reg = load_registry()
    if reg is not None:
        return reg
    env, _ = read_env()
    if not env.get("OPENBEAST_AGENT_INFERENCE_URL"):
        return None
    reg = {"version": 1, "rigs": {}, "active": None}
    rig = rig_from_env(env)
    key = env.get("OPENBEAST_API_KEY", "")
    kf = _find_key_file(key) if key else ""
    name = _unique_name(reg, env.get("OPENBEAST_RIG") or name_for(rig["host"], kf))
    if key and not kf:
        kf = store_key(name, key)
    rig["key_file"] = kf
    reg["rigs"][name] = rig
    reg["active"] = name
    _detect_beast(reg, ts_bin)
    save_registry(reg)
    if not quiet:
        say("  ok migrated the single-rig install into the rig registry: '%s' (%s)%s" % (
            name, rig["host"], ", key " + _tilde(kf) if kf else ""))
        if "beast" in reg["rigs"] and name != "beast":
            say("  ok registered tailnet peer 'beast' (%s) — no key yet: "
                "openbeast-client rig add beast --api-key-stdin" % reg["rigs"]["beast"]["host"])
    return reg


def _detect_beast(reg, ts_bin):
    fqdn = tailnet_beast(ts_bin)
    if not fqdn or "beast" in reg["rigs"]:
        return False
    if any(r.get("host", "").lower() == fqdn.lower() for r in reg["rigs"].values()):
        return False
    rig = {"host": fqdn, "search": "rig", "key_file": "", "default_model": "",
           "model_pinned": False, "added": _now(), "detected": "tailnet peer 'beast'"}
    rig.update(urls_for(fqdn, "rig"))
    reg["rigs"]["beast"] = rig
    return True


def ensure(ts_bin=""):
    reg = migrate(ts_bin)
    if reg is None:
        say("  x no rig registered and no ~/.openbeast-client.env — install first:")
        say("      scripts/setup-client.sh --host <rig-fqdn> --api-key-stdin < <key file>")
        sys.exit(1)
    return reg


def _read_stdin_key():
    if sys.stdin.isatty():
        k = getpass.getpass("Rig API key (input hidden): ")
    else:
        k = sys.stdin.readline()
    k = k.strip()
    if any(ord(c) < 32 for c in k):
        raise SystemExit("  x the key contains a control character — refusing")
    return k


# ---- commands ----------------------------------------------------------------------

def cmd_migrate(a):
    reg = migrate(a.ts_bin, quiet=a.quiet)
    return 0 if reg is not None or not os.path.exists(ENV_FILE) else 1


def cmd_adopt_env(a):
    """setup-client.sh just wrote the env file for one rig: make that rig the
    active one in the registry (adding it, or updating the same host's)."""
    env, _ = read_env()
    if not env.get("OPENBEAST_AGENT_INFERENCE_URL"):
        return 0
    reg = load_registry() or {"version": 1, "rigs": {}, "active": None}
    new = rig_from_env(env)
    key = env.get("OPENBEAST_API_KEY", "")
    name = a.name
    if not name:
        same = [n for n, r in reg["rigs"].items() if r.get("host", "").lower() == new["host"].lower()]
        name = same[0] if same else None
    kf = _find_key_file(key) if key else ""
    if not name:
        name = _unique_name(reg, name_for(new["host"], kf))
    if not NAME_RE.match(name) or name == "rig":
        say("  x invalid rig name '%s' (a-z 0-9 -, not 'rig')" % name)
        return 2
    old = reg["rigs"].get(name) or {}
    if key and not kf:
        kf = store_key(name, key)
    new["key_file"] = kf
    for k in ("default_model", "model_pinned", "last", "added", "detected"):
        if k in old:
            new[k] = old[k]
    reg["rigs"][name] = new
    reg["active"] = name
    _detect_beast(reg, a.ts_bin)
    save_registry(reg)
    write_env(reg)
    say("  ok rig registry: '%s' (%s) is the active rig%s" % (
        name, new["host"], " — %d registered" % len(reg["rigs"]) if len(reg["rigs"]) > 1 else ""))
    return 0


def _safe_probe(rig):
    try:
        return probe(rig, read_key(rig))
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, KeyError):
        return dict(reachable=False, slot_code=0, models_code=0, slot=None, ids=[],
                    ctx=None, backend=None, healthy=False, busy=None, total=None, auth=None)


def _probe_all(reg, only=None, cached=None):
    names = [n for n in sorted(reg["rigs"]) if only is None or n in only]
    with ThreadPoolExecutor(max_workers=max(1, len(names))) as ex:
        cached = cached or {}
        futs = {n: ex.submit(_safe_probe, reg["rigs"][n]) for n in names if n not in cached}
        return {n: cached[n] if n in cached else futs[n].result() for n in names}


def cmd_list(a):
    reg = ensure(a.ts_bin)
    probes = {} if a.no_probe else _probe_all(reg)
    for n, p in probes.items():
        if p["reachable"]:
            remember(reg["rigs"][n], p)
    save_registry(reg)
    if a.json:
        out = {"active": reg["active"], "rigs": {}}
        for n, r in reg["rigs"].items():
            p = probes.get(n)
            out["rigs"][n] = {"host": r.get("host"), "key": bool(read_key(r)),
                              "key_file": r.get("key_file") or None,
                              "default_model": default_model(r, {}),
                              "state": state_of(p) if p else None,
                              "slots": [p["busy"], p["total"]] if p and p["total"] else None,
                              "backend": (r.get("last") or {}).get("backend")}
        print(json.dumps(out, indent=2))
        return 0
    say("  %-1s %-14s %-30s %-12s %-24s %-6s %s" % ("", "RIG", "HOST", "STATE", "MODEL", "SLOTS", "KEY"))
    for n in sorted(reg["rigs"]):
        r = reg["rigs"][n]
        p = probes.get(n)
        st = state_of(p) if p else "-"
        slots = "%s/%s" % (p["busy"] if p["busy"] is not None else "?", p["total"]) if p and p["total"] else "-"
        kst = key_status(r)[0]
        key = _tilde(r.get("key_file")) if kst == "ok" else (
            "UNREADABLE " + _tilde(r.get("key_file")) if kst == "unreadable" else
            "open rig" if (r.get("last") or {}).get("auth") in ("open", "none") else "NONE")
        model = default_model(r, {}) if (r.get("default_model") or r.get("last")) else "?"
        say("  %-1s %-14s %-30s %-12s %-24s %-6s %s" % (
            "*" if n == reg["active"] else "", n, r.get("host", ""), st, model, slots, key))
    missing = [n for n in reg["rigs"] if not read_key(reg["rigs"][n])
               and (reg["rigs"][n].get("last") or {}).get("auth") not in ("open", "none")]
    say("")
    say("  * = active (env file, tools, opencode's openbeast-rig/…). Switch: openbeast-client use <rig>")
    for n in missing:
        say("  ! %s has no device key: openbeast-client rig add %s --api-key-stdin < <key file>" % (n, n))
    return 0


def cmd_active(a):
    reg = migrate(a.ts_bin, quiet=True)
    if not reg or not reg.get("active"):
        return 1
    r = reg["rigs"].get(reg["active"]) or {}
    print("%s|%s|%d" % (reg["active"], r.get("host", ""), len(reg["rigs"])))
    env, _ = read_env()
    url = env.get("OPENBEAST_AGENT_INFERENCE_URL", "")
    if url and r.get("inference_url") and url.rstrip("/") != r["inference_url"].rstrip("/"):
        print("! the env file points at %s, the registry's active rig at %s — "
              "run: openbeast-client use %s" % (url, r["inference_url"], reg["active"]))
    return 0


def _report_soul(state, files):
    if state is None:
        return
    if state.startswith("skipped"):
        say("  ! soul not wired — %s" % state[len("skipped: "):])
    elif files:
        say("  ok opencode instructions: %s (%s)" % (
            ", ".join(os.path.basename(f) for f in files), _tilde(SOUL_DIR)))
    else:
        say("  ! soul not wired — no system-prompt.md in %s" % REPO)


def _report_sync(res):
    if not res:
        return
    say("  ok opencode: providers %s; default %s" % (", ".join(res["providers"]), res["default"]))
    _report_soul(res.get("soul"), res.get("souls") or [])
    t = res.get("tps")
    if t in ("unchanged", "updated"):
        say("  ok opencode tok/s: sidebar + prompt footer plugin (%s, listed in %s)" % (_tilde(TPS_PLUGIN_DIR), _tilde(CLI_CONFIG)))
    elif t:
        say("  ! opencode tok/s plugin %s" % t)
    lsp = res.get("lsp")
    if lsp in ("added", "updated", "unchanged"):
        say("  ok opencode language servers: %s MCP entry (Serena, read-only; %s)" % (LSP_KEY, _tilde(LSP_HOME)))
    elif lsp == "removed":
        say("  ok opencode language servers: %s entry removed (Serena no longer installed)" % LSP_KEY)
    elif lsp:
        say("  ! opencode language servers: %s" % lsp)
    for n in res["nokey"]:
        say("  - no provider for '%s' (no device key yet): openbeast-client rig add %s --api-key-stdin" % (n, n))


def cmd_use(a):
    reg = ensure(a.ts_bin)
    name = a.rig
    if name not in reg["rigs"]:
        say("  x no rig named '%s'. Registered: %s" % (name, ", ".join(sorted(reg["rigs"])) or "none"))
        say("    add one: openbeast-client rig add %s --host <fqdn> --api-key-stdin" % name)
        return 2
    rig = reg["rigs"][name]
    prev = reg.get("active")
    key = read_key(rig)
    # Every rig at once (parallel): the target decides, the others refresh
    # their own providers' rows while we are at it.
    probes = _probe_all(reg)
    p = probes[name]
    st = state_of(p)
    if st != "healthy" and not a.force:
        if st == "offline":
            say("  x '%s' is not reachable: nothing answers at %s or %s" % (
                name, rig.get("inference_url"), rig.get("slot_url")))
            say("    (rig powered off, off the tailnet, or the stack not published)")
        elif st == "key-rejected":
            say("  x '%s' %s the device key (HTTP %s from /v1/models)" % (
                name, "requires" if not key else "rejected", p["models_code"]))
            say("    %s: openbeast-client rig add %s --api-key-stdin < <key file>" % (
                "add one" if not key else "rotated or revoked? enroll again on the rig, then", name))
        else:
            say("  x '%s' answers but is not serving (%s)" % (name, st))
        say("  active rig unchanged: %s. To switch anyway: openbeast-client use %s --force" % (prev, name))
        return 1
    live = set()
    for n, q in probes.items():
        if q["reachable"] and q["ids"]:
            remember(reg["rigs"][n], q)
            live.add(n)
    reg["active"] = name
    res = sync_opencode(reg, live, switched=True)
    write_env(reg)
    save_registry(reg)
    say("  ok active rig: %s (%s)%s" % (name, rig.get("host"), "" if prev == name else " — was %s" % prev))
    if p["reachable"] and p["ids"]:
        say("  ok serving %s%s, slots %s/%s" % (
            p["ids"][0], " at %d ctx" % p["ctx"] if p["ctx"] else "",
            p["busy"] if p["busy"] is not None else "?", p["total"] or "?"))
    elif st != "healthy":
        say("  ! switched with --force while '%s' is %s: requests fail until it is up." % (name, st))
        if prev and prev != name:
            say("    back: openbeast-client use %s" % prev)
    if not key:
        say("  ! %s for '%s': openbeast-client rig add %s --api-key-stdin" % (
            "the device key file cannot be read" if key_status(rig)[0] == "unreadable"
            else "no device key registered", name, name))
    _report_sync(res)
    say("  ok env file %s (0600). A running opencode picks the change up from its config"
        " dir; if a session does not: opencode reload" % _tilde(ENV_FILE))
    return 0


def _alias_rows(path=None):
    """The model ids and context limits opencode currently shows for the active rig."""
    try:
        with open(path or OC_CONFIG) as f:
            rows = json.load(f)["provider"][ALIAS]["models"]
        return {k: ((v or {}).get("limit") or {}).get("context") for k, v in rows.items()}
    except Exception:
        return None


def changed(rig, p, rows):
    """True when the active rig serves something opencode does not show: other
    model ids, another context window for the served model, another backend,
    or a different number of rows than a sync would write (a TensorFold rig
    once left with the 18 llama rows is repaired). A probe that learned
    nothing (rig offline, loading, key rejected) is never a change."""
    if not (p["reachable"] and p["ids"]):
        return False
    if rows is None or set(p["ids"]) - set(rows):
        return True
    if p["ctx"] and rows.get(p["ids"][0]) != p["ctx"]:
        return True
    last = rig.get("last") or {}
    backend = _backend(rig, p)
    if backend != last.get("backend"):
        return True
    sim = dict(rig, last=dict(last, ids=p["ids"], model=p["ids"][0], ctx=p["ctx"], backend=backend))
    if not rig.get("model_pinned"):
        sim["default_model"] = p["ids"][0]
    if len(rows) != len(catalog("rig", sim, static_catalog(), True)):
        return True
    return last.get("ids") != p["ids"] or last.get("ctx") != p["ctx"]


def _cap_log(path=None, limit=AS_LOG_MAX, keep=128 * 1024):
    """autosync.log past `limit`: keep its last `keep` bytes. In place (the
    job's stdout/stderr are this file, opened O_APPEND by launchd/systemd,
    so later lines land at the new end)."""
    path = path or AS_LOG
    try:
        if os.path.getsize(path) <= limit:
            return
        with open(path, "r+b") as f:
            f.seek(-keep, os.SEEK_END)
            tail = f.read()
            nl = tail.find(b"\n")
            tail = tail[nl + 1:] if nl >= 0 else tail
            f.seek(0)
            f.write(b"[log truncated past %d bytes]\n" % limit + tail)
            f.truncate()
    except OSError:
        pass


def _notice(msg, every=3600):
    """One line for autosync's log, at most once an `every` seconds per
    message: the job runs every 30 s and must not fill the log with it."""
    try:
        with open(AS_NOTICE) as f:
            same = f.read() == msg
        fresh = same and (datetime.datetime.now().timestamp() - os.path.getmtime(AS_NOTICE)) < every
    except OSError:
        fresh = False
    if fresh:
        return
    say("%s autosync: %s" % (_now(), msg))
    try:
        _mkdir_private(CLIENT_DIR)
        _write_private(AS_NOTICE, msg)
    except OSError:
        pass


def _clear_notice():
    try:
        os.unlink(AS_NOTICE)
    except OSError:
        pass


def _autosync_ready(a):
    """--if-changed preflight: None to go on, else the exit code. A missing
    registry, a missing or unparseable (JSONC) opencode.json are not news
    every 30 s: one line an hour, no write, exit 0."""
    reg = migrate(a.ts_bin, quiet=True)
    if reg is None:
        _notice("no rig registry — install client mode first (scripts/setup-client.sh)")
        return None, 0
    if not os.path.exists(OC_CONFIG):
        _notice("no opencode config at %s — skipped (run scripts/setup-client.sh)" % OC_CONFIG)
        return None, 0
    try:
        with open(OC_CONFIG) as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as e:
        _notice("%s is not plain JSON (%s) — skipped; comments (JSONC) are not supported" % (
            OC_CONFIG, str(e).split(":")[0]))
        return None, 0
    _clear_notice()
    return reg, None


def _relocate_in_place_client():
    """Move a client that still runs from its checkout to its own copy.

    scripts/client.sh `update` does this itself. This is the bridge for the
    one update that cannot: on a client installed before the copy existed,
    `openbeast-client update` is the OLD client.sh, read by bash before its
    own `git pull` replaced it, and the first new code it runs is this file
    (its catalog sync). So the sync asks the checkout's NEW client.sh to
    relocate; that script decides (it moves only the client opencode really
    runs from this checkout, never one with uncommitted changes or installed
    with --in-place). Skipped when the caller is a client.sh that relocates
    by itself, and when this is already a copy under ~/.openbeast-client
    (which is also where autosync's snapshot lives)."""
    if os.environ.get("OB_CLIENT_RELOCATES"):
        return
    repo = os.path.realpath(REPO)
    home = os.path.realpath(os.path.join(os.path.expanduser("~"), ".openbeast-client"))
    if repo == home or repo.startswith(home + os.sep):
        return
    cli = os.path.join(repo, "scripts", "client.sh")
    if not (os.path.isfile(cli) and os.path.isfile(os.path.join(repo, "scripts", "lib", "client_copy.sh"))):
        return
    try:
        subprocess.run(["bash", cli, "relocate", "--auto"], timeout=120, check=False,
                       env=dict(os.environ, OB_CLIENT_RELOCATES="1"))
    except (OSError, subprocess.SubprocessError):
        pass


def cmd_sync(a):
    rc = _cmd_sync(a)
    if not getattr(a, "if_changed", False):
        _relocate_in_place_client()
    return rc


def _cmd_sync(a):
    if getattr(a, "if_changed", False):
        _cap_log()
        reg, rc = _autosync_ready(a)
        if reg is None:
            return rc
    else:
        reg = ensure(a.ts_bin)
    cached = {}
    if getattr(a, "if_changed", False):
        # autosync (openbeast-client autosync): probe only the active rig; a full
        # sync only when the rig switched models (e.g. beastglm / beastds on the
        # Sparks), so a 30 s timer costs two small GETs and no file writes.
        act = reg.get("active")
        rig = reg["rigs"].get(act)
        if not rig:
            return 0
        p = cached[act] = _safe_probe(rig)
        if not changed(rig, p, _alias_rows()):
            return 0
        say("%s autosync: rig %s now serves %s%s" % (_now(), act, ", ".join(p["ids"]),
                                                       " at %d ctx" % p["ctx"] if p["ctx"] else ""))
    probes = _probe_all(reg, cached=cached)
    live = set()
    for n, p in probes.items():
        if p["reachable"] and p["ids"]:
            remember(reg["rigs"][n], p)
            live.add(n)
    res = sync_opencode(reg, live)
    save_registry(reg)
    if res is None:
        return 0
    _report_live(reg, live, res)
    _report_sync(res)
    return 0


def _report_live(reg, live, res):
    say("  ok opencode catalog refreshed: %d models" % res["rows"])
    one = len(reg["rigs"]) == 1
    for n in sorted(reg["rigs"]):
        r = reg["rigs"][n]
        label = "rig" if one else "rig %s%s" % (n, " (active)" if n == reg["active"] else "")
        if n in live:
            last = r.get("last") or {}
            say("  ok %s is serving '%s'%s — pinned as the default" % (
                label, last.get("model"), " at %d ctx" % last["ctx"] if last.get("ctx") else ""))
        else:
            say("  ! %s unreachable — catalog kept from %s" % (
                label, "its last answer" if r.get("last") else "the checkout"))


def cmd_sync_legacy(a):
    rc = _cmd_sync_legacy(a)
    _relocate_in_place_client()
    return rc


def _cmd_sync_legacy(a):
    """refresh-config for a config with no registry behind it: only the
    openbeast-rig provider's rows and the default, from that provider's own
    baseURL/key. Reads and writes nothing but the opencode file."""
    path = a.oc or OC_CONFIG
    if not os.path.exists(path):
        say("  ! no opencode config at %s — run scripts/setup-client.sh" % path)
        return 0
    if not static_catalog():
        say("  ! could not read the checkout's opencode.json — catalog unchanged")
        return 0
    prov = (json.load(open(path)).get("provider") or {}).get(ALIAS)
    if prov is None:
        say("  ! opencode.json has no 'openbeast-rig' provider — run scripts/setup-client.sh")
        return 0
    opts = prov.get("options") or {}
    base = opts.get("baseURL", "")
    rig = {"host": host_of(base), "inference_url": base,
           "slot_url": os.environ.get("OPENBEAST_SLOT_URL", ""), "_key": opts.get("apiKey") or ""}
    reg = {"rigs": {"rig": rig}, "active": "rig"}
    p = probe(rig, read_key(rig)) if base else None
    live = set()
    if p and p["reachable"] and p["ids"]:
        remember(rig, p)
        live.add("rig")
    res = sync_opencode(reg, live, path=path, legacy=True)
    if res:
        _report_live(reg, live, res)
    return 0


def cmd_soul(a):
    """setup-client.sh step 5 (and `status --check`): wire, check or remove
    the soul in opencode.json without touching anything else in it."""
    path = a.oc or OC_CONFIG
    if not os.path.exists(path):
        say("  ! no opencode config at %s — run scripts/setup-client.sh" % path)
        return 1
    try:
        with open(path) as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        say("  ! could not parse %s (%s) — left untouched" % (path, e))
        return 1
    if a.check:
        cur = cfg.get("instructions")
        ours = [e for e in cur if _is_ours(e)] if isinstance(cur, list) else []
        if not ours or not all(os.path.isfile(os.path.expanduser(e)) for e in ours):
            say("! opencode does not load the OpenBeast soul — run: openbeast-client refresh-config")
            return 1
        warn = soul_warning(opencode_version())
        if warn:
            say("! " + warn)
            return 3
        say("opencode loads the OpenBeast soul (%s)" % ", ".join(os.path.basename(e) for e in ours))
        return 0
    if a.remove:
        n = remove_soul(cfg)
        if n:
            _save_oc(path, cfg)
        say("  ok opencode instructions: removed %d of ours" % n)
        return 0
    files = soul_files()
    state = apply_soul(cfg, files)
    if state == "updated":
        _save_oc(path, cfg)
    _report_soul(state, files)
    warn = soul_warning(opencode_version()) if files else ""
    if warn:
        say("  ! " + warn)
    return 0


def cmd_add(a):
    reg = load_registry() or migrate(a.ts_bin, quiet=True) or {"version": 1, "rigs": {}, "active": None}
    name = a.name
    if not NAME_RE.match(name) or name == "rig":
        say("  x invalid rig name '%s' (lowercase a-z 0-9 -, max 32, not 'rig')" % name)
        return 2
    rig = reg["rigs"].get(name)
    if rig is None:
        if not a.host:
            say("  x new rig '%s' needs --host <tailnet fqdn>" % name)
            return 2
        rig = {"added": _now(), "key_file": "", "default_model": "", "model_pinned": False}
    if a.host or a.search:
        host = a.host or rig.get("host")
        search = a.search or rig.get("search") or "rig"
        rig.update({"host": host, "search": search})
        rig.update(urls_for(host, search))
    if a.key_file:
        p = os.path.abspath(os.path.expanduser(a.key_file))
        if not os.path.isfile(p):
            say("  x no key file at %s" % p)
            return 2
        if os.stat(p).st_mode & 0o077:
            os.chmod(p, 0o600)
            say("  ok tightened %s to 0600" % _tilde(p))
        rig["key_file"] = p
    elif a.api_key_stdin:
        k = _read_stdin_key()
        if k:
            rig["key_file"] = store_key(name, k)
        else:
            rig["key_file"] = ""
    # beast-chat / beast-den (scripts/lib/client_chat.py): the console URL,
    # two SEPARATE device keys and the ssh target for `den attach`.
    rc = _add_chat_fields(a, name, rig)
    if rc:
        return rc
    if a.output_limit is not None:
        if a.output_limit > 0:
            rig["output_limit"] = a.output_limit
        else:
            rig.pop("output_limit", None)          # 0 = back to the default
    if a.model:
        rig["default_model"], rig["model_pinned"] = a.model, True
    elif a.unpin_model:
        rig["model_pinned"] = False
    reg["rigs"][name] = rig
    if not reg.get("active"):
        reg["active"] = name
    p = None if a.no_probe else probe(rig, read_key(rig))
    if p and p["reachable"]:
        remember(rig, p)
    save_registry(reg)
    say("  ok rig '%s' (%s)%s; key %s" % (
        name, rig.get("host"), " — active" if reg["active"] == name else "",
        _tilde(rig["key_file"]) + " (0600)" if read_key(rig) else "none"))
    if p:
        say("  %s %s: %s" % ("ok" if state_of(p) == "healthy" else "!", name, state_of(p)))
    if os.path.exists(OC_CONFIG):
        live = {name} if p and p["reachable"] else set()
        _report_sync(sync_opencode(reg, live))
    if reg["active"] == name and os.path.exists(ENV_FILE):
        write_env(reg)
    if reg["active"] != name:
        say("  switch to it: openbeast-client use %s" % name)
    return 0


def _scoped_key_file(name, rig, field, path, from_stdin, suffix):
    """Point rig[field] at a 0600 key file for a beast-chat / beast-den scope.
    Refuses the rig's own inference key: one stolen file must never carry
    both inference and a write scope (docs/BEAST_DEN.md, The client CLI)."""
    if path:
        p = os.path.abspath(os.path.expanduser(path))
        if not os.path.isfile(p):
            say("  x no key file at %s" % p)
            return 2
        try:
            key = open(p).read().strip()
        except OSError:
            say("  x cannot read %s" % p)
            return 2
    elif from_stdin:
        key = _read_stdin_key()
        if not key:
            rig.pop(field, None)
            say("  ok %s cleared for '%s'" % (field, name))
            return 0
        p = ""
    else:
        return 0
    inference = read_key(rig)
    if key and inference and key == inference:
        say("  x that is the rig's INFERENCE key — enroll a separate device for this scope "
            "(scripts/clients.sh enroll <id> --scope %s on the rig)" % suffix)
        return 2
    if p and p == os.path.abspath(os.path.expanduser(rig.get("key_file") or "")):
        say("  x %s is the rig's inference key file — use a separate file" % _tilde(p))
        return 2
    if not p:
        _mkdir_private(OB_DIR)
        _mkdir_private(KEY_DIR)
        p = os.path.join(KEY_DIR, "%s.%s.key" % (name, suffix))
        _write_private(p, key + "\n")
    elif os.stat(p).st_mode & 0o077:
        os.chmod(p, 0o600)
        say("  ok tightened %s to 0600" % _tilde(p))
    rig[field] = p
    say("  ok %s for '%s': %s (0600)" % (field, name, _tilde(p)))
    return 0


def _add_chat_fields(a, name, rig):
    if sum(1 for f in (a.api_key_stdin, a.chat_key_stdin, a.den_key_stdin) if f) > 1:
        say("  x only one --*-key-stdin per call (stdin holds one key)")
        return 2
    if a.chat_url is not None:
        u = a.chat_url.strip()
        if u in ("", "none", "default"):
            rig.pop("chat_url", None)
        else:
            from urllib.parse import urlparse
            pu = urlparse(u)
            if not pu.hostname or not (pu.scheme == "https" or (
                    pu.scheme == "http" and pu.hostname in ("127.0.0.1", "localhost", "::1"))):
                say("  x --chat-url must be https://, or http:// to 127.0.0.1 (a LAN ssh -L forward)")
                return 2
            rig["chat_url"] = u.rstrip("/")
    if a.ssh is not None:
        t = a.ssh.strip()
        if t and not re.match(r"^[A-Za-z0-9._@-][A-Za-z0-9._@:-]{0,127}$", t):
            say("  x --ssh takes a host alias from ~/.ssh/config (letters, digits, . _ @ : -)")
            return 2
        if t:
            rig["ssh"] = t
        else:
            rig.pop("ssh", None)
    if a.den_repo is not None:
        d = a.den_repo.strip()
        if d and (not re.match(r"^[A-Za-z0-9._/~-]{1,200}$", d) or ".." in d.split("/")):
            say("  x --den-repo takes a plain path on the rig (default: openbeast, under the ssh login's home)")
            return 2
        if d:
            rig["den_repo"] = d
        else:
            rig.pop("den_repo", None)
    for field, path, stdin_flag, suffix in (
            ("chat_key_file", a.chat_key_file, a.chat_key_stdin, "chat"),
            ("den_key_file", a.den_key_file, a.den_key_stdin, "den")):
        rc = _scoped_key_file(name, rig, field, path, stdin_flag, suffix)
        if rc:
            return rc
    return 0


def _n(v):
    return "{:,}".format(v)


def limits_of(name, rig, p):
    """One rig's token limits as a client meets them (a dict; cmd_limits
    prints it). `output` is what opencode sends on every call for this rig
    (limit_for); `gate_default` is what a request with NO cap gets."""
    last = rig.get("last") or {}
    ctx = (p or {}).get("ctx") or last.get("ctx")
    seen = bool(p and p.get("slot") is not None)
    if seen:
        gate = gate_default(p["slot"])
    else:
        gate = last.get("gate_max_tokens")
    out = limit_for(rig, ctx)["output"] if ctx else (
        rig["output_limit"] if isinstance(rig.get("output_limit"), int) and rig["output_limit"] > 0 else 32768)
    return {"rig": name, "model": default_model(rig, {}) if (rig.get("default_model") or last) else None,
            "state": state_of(p) if p else None, "context": ctx, "output": out,
            "output_is_default": not (isinstance(rig.get("output_limit"), int) and rig["output_limit"] > 0),
            "gate_default": gate, "gate_seen": seen or gate is not None}


def cmd_limits(a):
    reg = ensure(a.ts_bin)
    names = sorted(reg["rigs"])
    if a.rig:
        if a.rig not in reg["rigs"]:
            say("  x no rig '%s' (openbeast-client rigs)" % a.rig)
            return 2
        names = [a.rig]
    probes = {} if a.no_probe else _probe_all(reg, only=names)
    for n, p in probes.items():
        if p["reachable"]:
            remember(reg["rigs"][n], p)
    save_registry(reg)
    rows = [limits_of(n, reg["rigs"][n], probes.get(n)) for n in names]
    if a.json:
        print(json.dumps({"active": reg["active"], "rigs": {r["rig"]: r for r in rows}}, indent=2))
        return 0
    for r in rows:
        say("  %s%s  %s%s" % (r["rig"], " *" if r["rig"] == reg["active"] else "", r["model"] or "?",
                             "  (%s)" % r["state"] if r["state"] else ""))
        say("    %-26s %s" % ("context window",
                              "%s tokens per conversation" % _n(r["context"]) if r["context"] else "unknown (rig not reached yet)"))
        say("    %-26s %s tokens per model call%s" % (
            "reply cap, opencode", _n(r["output"]), " (the default)" if r["output_is_default"] else " (set here)"))
        g = r["gate_default"]
        say("    %-26s %s" % ("reply cap, none sent", (
            "%s tokens: the rig's gate adds it" % _n(g) if g else
            "the engine's own default (the gate adds none, or the rig predates the field)" if g == 0 else
            "the engine's own default (this rig has no gate)" if r["gate_seen"] else
            "unknown until the rig answers")))
        say("")
    say("  A reply cap is per model call, not per conversation, and the model's reasoning")
    say("  counts against it. A reply that hits it ends with finish_reason \"length\".")
    say("  opencode always sends its cap, so the gate's default never applies to it.")
    say("  Change it:  openbeast-client output-limit <tokens|default> [rig]")
    say("  A script of your own: send max_tokens in the request; the gate never changes it.")
    return 0


def cmd_output_limit(a):
    reg = ensure(a.ts_bin)
    name = a.rig or reg.get("active")
    if not name or name not in reg["rigs"]:
        say("  x no rig '%s' (openbeast-client rigs)" % (name or ""))
        return 2
    rig = reg["rigs"][name]
    raw = a.value.strip().lower().replace(",", "").replace("_", "")
    if raw in ("default", "0"):
        rig.pop("output_limit", None)
    else:
        mult = 1024 if raw.endswith("k") else 1
        num = raw[:-1] if mult != 1 else raw
        if not num.isdigit() or int(num) * mult < 256:
            say("  x '%s' is not a token count (a whole number of at least 256, '16k', or 'default')" % a.value)
            return 2
        rig["output_limit"] = int(num) * mult
    p = None if a.no_probe else probe(rig, read_key(rig))
    if p and p["reachable"]:
        remember(rig, p)
    save_registry(reg)
    r = limits_of(name, rig, p)
    say("  ok %s: opencode asks for up to %s tokens per model call%s" % (
        name, _n(r["output"]), " (the default)" if r["output_is_default"] else ""))
    want = rig.get("output_limit")
    if want and r["context"] and want > r["context"]:
        say("  ! %s is more than the model's %s-token window: capped to it" % (_n(want), _n(r["context"])))
    if os.path.exists(OC_CONFIG):
        live = {name} if p and p["reachable"] else set()
        _report_sync(sync_opencode(reg, live))
        say("  restart opencode (or start a new session) to pick it up")
    return 0


def cmd_remove(a):
    reg = ensure(a.ts_bin)
    if a.name not in reg["rigs"]:
        say("  x no rig named '%s'" % a.name)
        return 2
    if a.name == reg["active"]:
        say("  x '%s' is the active rig — switch first: openbeast-client use <other>" % a.name)
        return 1
    r = reg["rigs"].pop(a.name)
    save_registry(reg)
    if os.path.exists(OC_CONFIG):
        _report_sync(sync_opencode(reg, set()))
    # Every key file the rig owned stays on disk: the inference key and the
    # write-scoped chat/den keys alike. Name them all, and say that deleting a
    # file does not revoke the device on the rig.
    keys = [r[k] for k in ("key_file", "chat_key_file", "den_key_file") if r.get(k)]
    say("  ok removed rig '%s'" % a.name)
    if keys:
        say("     its key file%s stay%s on this machine (delete %s yourself):"
            % (("s", "", "them") if len(keys) > 1 else ("", "s", "it")))
        for k in keys:
            say("       %s" % _tilde(k))
        say("     the device stays enrolled on the rig until revoked there:"
            " ./scripts/clients.sh revoke <device-id>")
    return 0


def cmd_detect(a):
    reg = ensure(a.ts_bin)
    if _detect_beast(reg, a.ts_bin):
        save_registry(reg)
        say("  ok registered tailnet peer 'beast' (%s) — no key yet: "
            "openbeast-client rig add beast --api-key-stdin" % reg["rigs"]["beast"]["host"])
    else:
        say("  - nothing new: no unregistered peer named 'beast' owned by you on this tailnet")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="openbeast-client", description=__doc__.split("\n")[0])
    ap.add_argument("--ts-bin", default=os.environ.get("OB_TS_BIN", ""))
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("migrate")
    s.add_argument("--quiet", action="store_true")
    s.set_defaults(fn=cmd_migrate)
    s = sub.add_parser("adopt-env")
    s.add_argument("--name")
    s.set_defaults(fn=cmd_adopt_env)
    s = sub.add_parser("list")
    s.add_argument("--json", action="store_true")
    s.add_argument("--no-probe", action="store_true")
    s.set_defaults(fn=cmd_list)
    sub.add_parser("active").set_defaults(fn=cmd_active)
    s = sub.add_parser("use")
    s.add_argument("rig")
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_use)
    s = sub.add_parser("sync")
    s.add_argument("--if-changed", action="store_true",
                   help="probe the active rig; sync only when its served models or context changed")
    s.set_defaults(fn=cmd_sync)
    s = sub.add_parser("sync-legacy")
    s.add_argument("--oc")
    s.set_defaults(fn=cmd_sync_legacy)
    s = sub.add_parser("soul")
    s.add_argument("--oc")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--remove", action="store_true")
    g.add_argument("--check", action="store_true")
    s.set_defaults(fn=cmd_soul)
    s = sub.add_parser("add")
    s.add_argument("name")
    s.add_argument("--host")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--api-key-stdin", action="store_true")
    g.add_argument("--key-file")
    s.add_argument("--search", choices=("rig", "local", "none"))
    g2 = s.add_mutually_exclusive_group()
    g2.add_argument("--model")
    g2.add_argument("--unpin-model", action="store_true")
    s.add_argument("--output-limit", type=int, help="opencode limit.output for this rig's models")
    s.add_argument("--no-probe", action="store_true")
    # beast-chat / beast-den from the laptop (scripts/lib/client_chat.py).
    s.add_argument("--chat-url", help="the rig's beast-chat URL (default https://<host>:8445; none = default)")
    g3 = s.add_mutually_exclusive_group()
    g3.add_argument("--chat-key-file", help="a 0600 file holding a chat-scoped device key")
    g3.add_argument("--chat-key-stdin", action="store_true")
    g4 = s.add_mutually_exclusive_group()
    g4.add_argument("--den-key-file", help="a 0600 file holding a den-read (or den) device key")
    g4.add_argument("--den-key-stdin", action="store_true")
    s.add_argument("--ssh", help="ssh host alias for `den attach` (empty clears it)")
    s.add_argument("--den-repo", help="the checkout on the rig holding scripts/den.sh (default openbeast)")
    s.set_defaults(fn=cmd_add)
    s = sub.add_parser("remove")
    s.add_argument("name")
    s.set_defaults(fn=cmd_remove)
    sub.add_parser("detect").set_defaults(fn=cmd_detect)
    s = sub.add_parser("limits")
    s.add_argument("rig", nargs="?")
    s.add_argument("--json", action="store_true")
    s.add_argument("--no-probe", action="store_true")
    s.set_defaults(fn=cmd_limits)
    s = sub.add_parser("output-limit")
    s.add_argument("value")
    s.add_argument("rig", nargs="?")
    s.add_argument("--no-probe", action="store_true")
    s.set_defaults(fn=cmd_output_limit)
    a = ap.parse_args(argv)
    if a.cmd == "active" or (a.cmd == "soul" and getattr(a, "check", False)):
        return a.fn(a)
    # load → save of rigs.json / opencode.json / the env file under one lock,
    # shared with beast-apps (agents/apps/ocfg.py): two writers (a 30 s
    # autosync and a `use`, or an `apps.sh enable`) never drop each other's
    # change. autosync does not wait: a busy lock means someone is syncing.
    with _lock(wait=not getattr(a, "if_changed", False)) as got:
        if not got:
            return 0
        return a.fn(a)


@contextlib.contextmanager
def _lock(wait=True):
    if fcntl is None:
        yield True
        return
    fd = None
    try:
        _mkdir_private(OB_DIR)
        fd = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if not wait:
                raise
            # beast-apps holds this lock through a whole enable / refresh /
            # upgrade (registry lookups, a server's tools/list, an npm
            # install of up to 10 min): say why we stop instead of hanging
            # silently, then wait.
            print("waiting for another openbeast / beast-apps config write to finish "
                  f"(lock {LOCK})...", file=sys.stderr, flush=True)
            fcntl.flock(fd, fcntl.LOCK_EX)
    except BlockingIOError:
        os.close(fd)
        yield False
        return
    except OSError:
        if fd is not None:
            os.close(fd)
        fd = None                   # cannot lock (read-only home): carry on as before
    try:
        yield True
    finally:
        if fd is not None:
            os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
