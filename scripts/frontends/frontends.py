#!/usr/bin/env python3
"""Config generators for the terminal agents that can stand next to OpenCode
on an OpenBeast client: Goose, Qwen Code, omp (oh-my-pi) and Aider.

Driven by scripts/frontends/<name>.sh (install / configure / run / verify /
phone-home); docs/FRONTENDS.md is the user guide and the comparison.

What `configure` does, for every frontend:

  1. Reads the rig the client already uses: ~/.openbeast-client.env (written
     by scripts/setup-client.sh) and the active rig in the registry
     (scripts/lib/client_rigs.py), or --base-url / --slot-url / --key-file.
  2. Asks the rig what it serves: beast-slot (/api/slot, public) for the model
     id, its per-conversation context (model.ctx, never capacity.ctx_total)
     and the gate's default reply cap; /v1/models with the device key.
  3. Writes an ISOLATED config home for that frontend (default
     ~/.openbeast-client/frontends/<name>/): the user's own ~/.config/goose,
     ~/.qwen, ~/.omp or ~/.aider.conf.yml is never read or written.
  4. Points the frontend at beast-gate with the device key, and at the
     OpenBeast MCP tool server (agents/mcp_server.py from the client's copy)
     where the frontend speaks MCP, so tools run on this machine, like
     OpenCode's.
  5. Turns off every phone-home switch the frontend has (PHONE_HOME below,
     each with its source) — usage statistics, update checks, model-catalog
     downloads — so a run on an offline client makes no outbound call except
     to the rig.

The device key is never written into a frontend's config. Two small scripts
in the config home read it at run time: key.sh (prints it; from --key-file,
else the active rig's key file, else OPENBEAST_API_KEY in the env file) and
mcp-openbeast.sh (starts the tool server with it in its environment).

Stdlib only, Python 3.9+. Every YAML file is written as JSON (YAML 1.2 is a
superset of JSON), so no YAML library is needed.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import stat
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HOME = os.path.expanduser("~")
CFG_HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
ENV_FILE = os.path.join(HOME, ".openbeast-client.env")
CLIENT_DIR = os.path.join(HOME, ".openbeast-client")
REGISTRY = os.path.join(CFG_HOME, "openbeast", "rigs.json")
FRONTENDS = ("goose", "qwen-code", "omp", "aider")
DEFAULT_OUTPUT = 32768        # same default as client_rigs.limit_for (opencode)

# ── pinned versions (scripts/frontends/<name>.sh installs exactly these) ─────
PINS = {
    "goose": {"version": "1.63.0", "kind": "github-release",
              "repo": "aaif-goose/goose",
              "sha256": {
                  "aarch64-apple-darwin": "3214239bc516c2b4ce91b9362d3d9cc39368e61e0aafe841e8182244abf5761e",
                  "x86_64-apple-darwin": "0d8f91cfcd2401536cecd824b6219c64c9ba580830bbfaa58418e838336eee8c",
                  "aarch64-unknown-linux-gnu": "d60d2370e79d35cc60232c83f35f30a6e80798a9ba19a9f9f64f4c231225464c",
                  "x86_64-unknown-linux-gnu": "0d05907fc27413e74c9b1cde6d53a3756aeffac6f2ceca17eb161e7030a4ea6e",
              }},
    # npm verifies the tarball against this integrity; it has no dependencies
    # (one bundled file) and no install scripts.
    "qwen-code": {"version": "0.30.0", "kind": "npm", "package": "@qwen-code/qwen-code",
                  "tarball": "https://registry.npmjs.org/@qwen-code/qwen-code/-/qwen-code-0.30.0.tgz",
                  "integrity": "sha512-Q4nzPvIajCGvWpoXv89EpanrYPMfZVcjnCwe7969O+rsWZ2lFKNgUZY1jSCzmIkIu3iVORA6LuBu3JKiYIJhqQ=="},
    # The sha256s are the ones omp's signed build manifest lists for 19.7.0
    # (build 20261215-203217-3f8bb10); omp's own scripts/install.sh checks the
    # manifest signature, we pin the result.
    "omp": {"version": "19.7.0", "kind": "binary",
            "url": "https://dl.stencil.so/builds/omp/20261215-203217-3f8bb10/omp-{target}",
            "sha256": {
                "darwin-arm64": "f392147ef836de1982375d83b3449bf394fcadef0f5b849c008e660e17aea6ab",
                "darwin-x64": "991ef3092f50100ccf9d70f42f01a52cd5f5b6f33e0cb5caf0b3a5451dabbe2a",
                "linux-arm64": "00f305e4c1f233ff96893ed0c2483a00caa2b73277da087e3d6284c4c9372435",
                "linux-x64": "105989583211dddb13a9c56c0e671f380e33f15ab7f7e4a04250e7eaa441a216",
            }},
    "aider": {"version": "0.86.2", "kind": "uv-tool", "package": "aider-chat", "python": "3.12"},
}

# ── phone-home switches, per frontend, with where each was found ─────────────
# "how" is what configure/run set. "residual" is what no switch stops.
PHONE_HOME = {
    "goose": [
        {"what": "PostHog usage telemetry (us.i.posthog.com)", "default": "off until opted in",
         "how": "config GOOSE_TELEMETRY_ENABLED: false; env GOOSE_TELEMETRY_OFF=1",
         "source": "crates/goose/src/posthog.rs (is_telemetry_enabled: opt-in)"},
        {"what": "model catalog download (models.dev/api.json) at every start", "default": "on",
         "how": "no switch. Offline it fails at once and goose logs a warning; configure --airgap "
                "routes it to a closed loopback proxy (NO_PROXY = the rig) when the network is up",
         "source": "crates/goose/src/model_catalog.rs (initialize, called from goose-cli main.rs); "
                   "observed: CONNECT models.dev:443 in one `goose run`"},
        {"what": "self-update (`goose update`)", "default": "manual only",
         "how": "never run it; install.sh pins the release",
         "source": "crates/goose-cli/src/commands/update.rs"},
        {"what": "keyring access for secrets", "default": "system keyring",
         "how": "env GOOSE_DISABLE_KEYRING=1 (the key comes from key.sh, never stored)",
         "source": "documentation/docs/guides/environment-variables.md"},
    ],
    "qwen-code": [
        {"what": "usage statistics (Alibaba RUM, gb4w8c3ygj-default-sea.rum.aliyuncs.com)",
         "default": "ON", "how": "settings privacy.usageStatisticsEnabled: false",
         "source": "packages/core/src/telemetry/qwen-logger/qwen-logger.ts; docs/users/configuration/settings.md"},
        {"what": "models.dev catalog refresh (every 24 h)", "default": "ON",
         "how": "settings model.catalogRefresh: false; env QWEN_CODE_MODELS_DEV_REFRESH=off",
         "source": "docs/users/configuration/settings.md (model.catalogRefresh)"},
        {"what": "update check + auto-install on start (npm registry)", "default": "ON",
         "how": "settings general.enableAutoUpdate: false",
         "source": "packages/cli/src/ui/utils/updateCheck.ts, handleAutoUpdate.ts"},
        {"what": "OpenTelemetry export", "default": "off", "how": "settings telemetry.enabled: false",
         "source": "docs/users/configuration/settings.md (telemetry.*)"},
        {"what": "API preconnect (only for default DashScope URLs)", "default": "on, skipped for custom baseUrl",
         "how": "env QWEN_CODE_DISABLE_PRECONNECT=1", "source": "packages/cli/src/utils/apiPreconnect.ts"},
        {"what": "feedback dialog", "default": "ON", "how": "settings ui.enableUserFeedback: false",
         "source": "docs/users/configuration/settings.md"},
    ],
    "omp": [
        {"what": "version check (build.stencil.so)", "default": "ON",
         "how": "config startup.checkUpdate: false; update.auto: false",
         "source": "site/src/routes/docs/pages/privacy.mdx"},
        {"what": "model catalog (catalog.stencil.so/models.json.zstd)", "default": "ON",
         "how": "config disabledProviders lists every hosted provider; models.offline: true; "
                "configure --airgap for the closed loopback proxy as for goose",
         "source": "privacy.mdx ('Model metadata requests')"},
        {"what": "keyless third-party web search / fetch (Parallel, Exa, Jina, ...)", "default": "ON",
         "how": "providers.webKeyless: false; providers.fetch: local; tools.approval.web_search: deny",
         "source": "privacy.mdx"},
        {"what": "auto-QA bug reports (qa.omp.sh)", "default": "consent prompt",
         "how": "dev.autoqa: false; env PI_AUTO_QA=0", "source": "privacy.mdx"},
        {"what": "plugin marketplace update check", "default": "notify",
         "how": "marketplace.autoUpdate: off", "source": "privacy.mdx"},
        {"what": "OBSERVED with all of the above set (omp 19.7.0, one -p run, logging proxy): "
                 "registry.npmjs.org, catalog.stencil.so, coding-intl.dashscope.aliyuncs.com, "
                 "hyper.charm.land, api.commandcode.ai, api.kilo.ai, api.venice.ai, zenmux.ai",
         "default": "ON", "how": "no switch found: configure sets the closed loopback proxy for omp by "
                                 "default (--no-airgap to drop it)",
         "source": "this spike: scripts/frontends + a CONNECT-recording proxy"},
        {"what": "credentials in the environment (HF_TOKEN, OPENAI_API_KEY, ~100 names) select "
                 "hosted providers", "default": "ON",
         "how": "frontend.sh starts every frontend from a scrubbed environment (env -i + allowlist); "
                "run/oneshot always pass --model openbeast/<id>",
         "source": "packages/ai + packages/catalog env-key tables; observed on this spike"},
        {"what": "install id ~/.omp/install-id (sent only to providers that want device headers)",
         "default": "created on first run", "how": "harmless for an openai-completions provider",
         "source": "privacy.mdx; docs/install-id.md"},
    ],
    "aider": [
        {"what": "analytics (PostHog + Mixpanel)", "default": "asks to opt in",
         "how": "config analytics-disable: true (permanent); analytics: false",
         "source": "aider/analytics.py"},
        {"what": "version check (pypi.org/pypi/aider-chat/json)", "default": "ON",
         "how": "config check-update: false; show-release-notes: false", "source": "aider/versioncheck.py, aider/main.py"},
        {"what": "litellm model-price map (raw.githubusercontent.com)", "default": "ON when a model is unknown",
         "how": "a model-metadata file naming the rig's model (aider/models.py returns before fetching); "
                "env LITELLM_LOCAL_MODEL_COST_MAP=True for litellm itself",
         "source": "aider/models.py (ModelInfoManager.get_model_from_cached_json_db)"},
        {"what": "OpenRouter model list", "default": "only for openrouter/ models",
         "how": "not used (model is openai/<id>)", "source": "aider/openrouter.py"},
    ],
}


# ── rig discovery ─────────────────────────────────────────────────────────────

def read_env(path):
    out = {}
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return out
    for ln in lines:
        if "=" not in ln or ln.lstrip().startswith("#"):
            continue
        k, v = ln.split("=", 1)
        try:
            parts = shlex.split(v)
            out[k.strip()] = parts[0] if parts else ""
        except ValueError:
            out[k.strip()] = v
    return out


def active_key_file():
    try:
        reg = json.load(open(REGISTRY))
        rig = (reg.get("rigs") or {}).get(reg.get("active") or "") or {}
        p = os.path.expanduser(rig.get("key_file") or "")
        return p if p and os.path.isfile(p) else ""
    except (OSError, ValueError):
        return ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect must never carry the device key elsewhere (client_rigs.py)."""

    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def http_json(url, key="", timeout=5.0):
    """(status, json-or-None); 0 = nothing answered."""
    if not url:
        return 0, None
    req = urllib.request.Request(url)
    if key:
        req.add_unredirected_header("Authorization", "Bearer " + key)
    try:
        r = _OPENER.open(req, timeout=timeout)
        code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        return (0 if 300 <= e.code < 400 else e.code), None
    except Exception:
        return 0, None
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, None


def load_key(key_file, env):
    if key_file:
        try:
            return open(key_file).read().strip()
        except OSError:
            return ""
    return env.get("OPENBEAST_API_KEY", "")


def probe(base_url, slot_url, key):
    """What the rig serves. Never fails: a rig that is down gives a config
    built from --model / --ctx (or the defaults), and says so."""
    sc, slot = http_json(slot_url)
    mc, models = http_json(base_url.rstrip("/") + "/models", key)
    slot = slot if isinstance(slot, dict) and "beast_slot" in slot else None
    ids = []
    ctx = None
    if mc == 200 and isinstance(models, dict):
        for m in models.get("data") or []:
            if isinstance(m, dict) and m.get("id"):
                ids.append(m["id"])
                if ctx is None and isinstance(m.get("max_model_len"), int):
                    ctx = m["max_model_len"]
    sm = (slot or {}).get("model") or {}
    if not ids and sm.get("id"):
        ids = [sm["id"]]
    if isinstance(sm.get("ctx"), int) and sm["ctx"] > 0:
        ctx = sm["ctx"]                      # per-conversation window
    gate = ((slot or {}).get("admission") or {}).get("max_tokens_default")
    return {"slot_code": sc, "models_code": mc, "ids": ids, "ctx": ctx,
            "auth": (slot or {}).get("auth"), "gate_max_tokens": gate if isinstance(gate, int) else None}


# ── shared helpers ────────────────────────────────────────────────────────────

def _write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _jdump(obj):
    return json.dumps(obj, indent=2) + "\n"


def _q(s):
    return shlex.quote(str(s))


def helper_scripts(home, rig, mcp_python, repo, spill):
    """key.sh and mcp-openbeast.sh: the only places the key is read."""
    key_src = rig["key_file"]
    env_file = rig["env_file"]
    key_sh = "#!/bin/sh\n# Prints the OpenBeast device key (written by scripts/frontends/frontends.py).\n"
    if key_src:
        key_sh += "exec cat %s\n" % _q(key_src)
    else:
        key_sh += ("[ -r %s ] && . %s\nprintf '%%s' \"${OPENBEAST_API_KEY:-}\"\n" % (_q(env_file), _q(env_file)))
    _write(os.path.join(home, "key.sh"), key_sh, 0o700)
    mcp = ["#!/bin/sh",
           "# The OpenBeast tool server for this frontend: tools run on THIS machine.",
           "OPENBEAST_AGENT_INFERENCE_URL=%s; export OPENBEAST_AGENT_INFERENCE_URL" % _q(rig["base_url"])]
    if rig.get("searxng_url"):
        mcp.append("SEARXNG_URL=%s; export SEARXNG_URL" % _q(rig["searxng_url"]))
    mcp.append('OPENBEAST_API_KEY="$(%s)"; export OPENBEAST_API_KEY' % _q(os.path.join(home, "key.sh")))
    # --airgap's closed proxy is for the frontend's own phone-home calls, not
    # for the tools: fetch / web_search decide offline-ness themselves
    # (beast-island), so the sentinel proxy is dropped here.
    mcp.append('case "${HTTPS_PROXY:-}" in %s) unset HTTPS_PROXY HTTP_PROXY https_proxy http_proxy ;; esac'
               % AIRGAP_PROXY)
    if spill:
        mcp.append("OPENBEAST_MCP_SPILL=${OPENBEAST_MCP_SPILL:-1}; export OPENBEAST_MCP_SPILL")
    mcp.append("exec %s %s \"$@\"" % (_q(mcp_python), _q(os.path.join(repo, "agents", "mcp_server.py"))))
    _write(os.path.join(home, "mcp-openbeast.sh"), "\n".join(mcp) + "\n", 0o700)


AIRGAP_PROXY = "http://127.0.0.1:9"
# omp 19.7.0 with every documented switch off still opened 8 outbound
# connections in one headless run (recorded through a logging proxy:
# registry.npmjs.org, catalog.stencil.so, and six hosted providers' model
# lists), so its config home gets the closed proxy unless --no-airgap.
AIRGAP_BY_DEFAULT = {"omp"}


def offline_env(rig_host):
    """Env every frontend runs with: a closed loopback proxy for anything that
    is not the rig, so a fetch with no off switch fails at once instead of
    leaving the machine. Port 9 (discard) is closed on a normal host."""
    no_proxy = ",".join(x for x in (rig_host, "localhost", "127.0.0.1", "::1") if x)
    return {"HTTPS_PROXY": AIRGAP_PROXY, "HTTP_PROXY": AIRGAP_PROXY,
            "https_proxy": AIRGAP_PROXY, "http_proxy": AIRGAP_PROXY,
            "NO_PROXY": no_proxy, "no_proxy": no_proxy}


# ── per-frontend writers ──────────────────────────────────────────────────────
# Each returns {"files": [...], "env": {...}, "notes": [...]}; env is what
# `run` exports (never the key itself: run.sh asks key.sh).

def gen_goose(home, rig, model, ctx, out_tokens, mcp):
    root = os.path.join(home, "goose-root")
    cfgdir = os.path.join(root, "config")
    prov = {
        "name": "openbeast", "engine": "openai", "display_name": "OpenBeast rig",
        "description": "beast-gate on the OpenBeast rig (device key)",
        "base_url": rig["base_url"].rstrip("/") + "/chat/completions",
        "models": [{"name": model, "context_limit": ctx}],
        "supports_streaming": True,
        "requires_auth": bool(rig["has_key"]),
    }
    if rig["has_key"]:
        prov["auth"] = {"command": os.path.join(home, "key.sh"), "args": [],
                        "refresh_interval": 0, "timeout_seconds": 10}
    cfg = {
        "GOOSE_PROVIDER": "openbeast",
        "GOOSE_MODEL": model,
        "GOOSE_TELEMETRY_ENABLED": False,
        "GOOSE_MODE": "auto",
        "GOOSE_MAX_TOKENS": out_tokens,
        "GOOSE_CONTEXT_LIMIT": ctx,
        "extensions": {},
    }
    if mcp:
        cfg["extensions"]["openbeast-tools"] = {
            "type": "stdio", "name": "openbeast-tools", "display_name": "OpenBeast tools",
            "enabled": True, "bundled": False, "timeout": 600,
            "cmd": os.path.join(home, "mcp-openbeast.sh"), "args": [], "envs": {}, "env_keys": [],
        }
    _write(os.path.join(cfgdir, "custom_providers", "openbeast.json"), _jdump(prov))
    _write(os.path.join(cfgdir, "config.yaml"), _jdump(cfg))
    return {"files": [os.path.join(cfgdir, "config.yaml"),
                      os.path.join(cfgdir, "custom_providers", "openbeast.json")],
            "env": {"GOOSE_PATH_ROOT": root, "GOOSE_TELEMETRY_OFF": "1",
                    "GOOSE_DISABLE_KEYRING": "1"},
            "notes": ["goose's own `developer` extension (shell, editor) is not enabled here: "
                      "tools come from openbeast-tools. Add it with `goose configure` under "
                      "GOOSE_PATH_ROOT if you want both."]}


def gen_qwen(home, rig, model, ctx, out_tokens, mcp):
    qhome = os.path.join(home, "qwen-home")
    settings = {
        "$version": 4,
        "security": {"auth": {"selectedType": "openai"}},
        "model": {"name": model, "catalogRefresh": False},
        "modelProviders": {"openai": [{
            "id": model, "name": model + " (OpenBeast rig)",
            "baseUrl": rig["base_url"], "envKey": "OPENBEAST_API_KEY",
            "generationConfig": {"contextWindowSize": ctx,
                                 "samplingParams": {"max_tokens": out_tokens}},
        }]},
        "privacy": {"usageStatisticsEnabled": False},
        "telemetry": {"enabled": False},
        "general": {"enableAutoUpdate": False},
        "ui": {"enableUserFeedback": False},
    }
    if mcp:
        settings["mcpServers"] = {"openbeast-tools": {
            "command": os.path.join(home, "mcp-openbeast.sh"), "args": [],
            "timeout": 600000, "trust": True,
            # Qwen Code defers MCP tools behind its tool_search + tool_call
            # bridge by default (seen on 0.30.0: the model was offered only
            # those two). A local model should see our tools directly.
            "alwaysLoadTools": True,
            "description": "OpenBeast tool server (tools run on this machine)"}}
    _write(os.path.join(qhome, "settings.json"), _jdump(settings))
    return {"files": [os.path.join(qhome, "settings.json")],
            "env": {"QWEN_HOME": qhome, "QWEN_CODE_MODELS_DEV_REFRESH": "off",
                    "QWEN_CODE_DISABLE_PRECONNECT": "1"},
            "key_env": "OPENBEAST_API_KEY",
            "notes": []}


# Every hosted provider omp knows, hidden so it never fetches their rosters.
OMP_HOSTED = ["huggingface", "anthropic", "openai", "google", "gemini", "openrouter", "xai", "groq",
              "mistral", "deepseek", "cerebras", "fireworks", "together", "zai",
              "github-copilot", "opencode", "codex", "vertex", "bedrock", "azure"]


def gen_omp(home, rig, model, ctx, out_tokens, mcp):
    adir = os.path.join(home, "omp-agent")
    config = {
        "startup": {"checkUpdate": False},
        "update": {"auto": False},
        "marketplace": {"autoUpdate": "off"},
        "models": {"offline": True},
        "providers": {"webKeyless": False, "fetch": "local"},
        "dev": {"autoqa": False},
        "tools": {"approval": {"web_search": "deny", "browser": "deny", "github": "deny"}},
        "disabledProviders": OMP_HOSTED,
        # omp waits 250 ms for MCP servers to list their tools, then starts
        # without them; the Python tool server needs longer (0.30 s+ cold).
        # mcp.shared (default true) hosts servers in a background daemon; a
        # headless run under a loopback-only sandbox hung there (0 requests in
        # 4 min), so each omp process runs its own tool server.
        "mcp": {"startupTimeoutMs": 20000, "shared": False},
    }
    models = {"providers": {"openbeast": {
        "baseUrl": rig["base_url"], "api": "openai-completions",
        **({"apiKey": "OPENBEAST_API_KEY", "authHeader": True} if rig["has_key"] else {"auth": "none"}),
        # reasoning + compat stop omp's first-use thinking probe (seen: 7
        # requests of 1,024 tokens each, "What is 17 times 23?", before the
        # task) — on a one-slot rig those queue ahead of the user's turn.
        "models": [{"id": model, "name": model + " (OpenBeast rig)",
                    "contextWindow": ctx, "maxTokens": out_tokens, "reasoning": True,
                    "compat": {"thinkingFormat": "qwen-chat-template",
                               "reasoningContentField": "reasoning_content"}}],
    }}}
    files = [os.path.join(adir, "config.yml"), os.path.join(adir, "models.yml")]
    _write(files[0], _jdump(config))
    _write(files[1], _jdump(models))
    if mcp:
        files.append(os.path.join(adir, "mcp.json"))
        _write(files[-1], _jdump({"mcpServers": {"openbeast-tools": {
            "command": os.path.join(home, "mcp-openbeast.sh"), "args": []}}}))
    return {"files": files,
            "env": {"PI_CODING_AGENT_DIR": adir, "PI_AUTO_QA": "0"},
            "key_env": "OPENBEAST_API_KEY",
            "default_args": ["--model", "openbeast/" + model, "--offline"],
            "notes": ["omp still creates ~/.omp/install-id (a random UUID); it is sent only to "
                      "providers that want device headers, never to an openai-completions one."]}


def gen_aider(home, rig, model, ctx, out_tokens, mcp):
    meta = {"openai/" + model: {"max_input_tokens": ctx, "max_output_tokens": out_tokens,
                                "max_tokens": out_tokens, "input_cost_per_token": 0.0,
                                "output_cost_per_token": 0.0, "litellm_provider": "openai",
                                "mode": "chat"}}
    meta_path = os.path.join(home, "aider", "model-metadata.json")
    conf = {
        "model": "openai/" + model,
        "openai-api-base": rig["base_url"],
        "model-metadata-file": meta_path,
        "analytics-disable": True,
        "analytics": False,
        "check-update": False,
        "show-release-notes": False,
        "show-model-warnings": False,
        "auto-commits": False,
        "gitignore": False,
    }
    conf_path = os.path.join(home, "aider", "aider.conf.yml")
    _write(meta_path, _jdump(meta))
    _write(conf_path, _jdump(conf))
    return {"files": [conf_path, meta_path],
            "env": {"LITELLM_LOCAL_MODEL_COST_MAP": "True", "AIDER_ANALYTICS": "false"},
            "key_env": "OPENAI_API_KEY",
            "default_args": ["--config", conf_path],
            "notes": ["Aider speaks no MCP and makes no native tool calls: it edits files from "
                      "fenced blocks in the reply and runs nothing unless asked "
                      "(/run, --test-cmd). OpenBeast's tool server is not used."]}


GEN = {"goose": gen_goose, "qwen-code": gen_qwen, "omp": gen_omp, "aider": gen_aider}
MCP_CAPABLE = {"goose": True, "qwen-code": True, "omp": True, "aider": False}


# ── commands ──────────────────────────────────────────────────────────────────

def resolve_rig(a):
    env_file = a.env_file or ENV_FILE
    env = read_env(env_file)
    base = a.base_url or env.get("OPENBEAST_AGENT_INFERENCE_URL", "")
    slot = a.slot_url or env.get("OPENBEAST_SLOT_URL", "")
    if not base:
        raise SystemExit("no rig: run scripts/setup-client.sh first, or pass --base-url "
                         "(and --slot-url, --key-file)")
    key_file = os.path.abspath(os.path.expanduser(a.key_file)) if a.key_file else active_key_file()
    if key_file and a.key_file and not os.path.isfile(key_file):
        raise SystemExit("key file not found: " + key_file)
    key = load_key(key_file, env)
    host = urllib.request.urlparse(base).hostname or ""
    return {"base_url": base, "slot_url": slot, "key_file": key_file, "env_file": env_file,
            "has_key": bool(key), "host": host, "searxng_url": env.get("SEARXNG_URL", "")}, key


def cmd_configure(a):
    rig, key = resolve_rig(a)
    p = probe(rig["base_url"], rig["slot_url"], key)
    model = a.model or (p["ids"][0] if p["ids"] else "")
    if not model:
        raise SystemExit("the rig did not name a model (beast-slot HTTP %s, /v1/models HTTP %s); "
                         "pass --model ID --ctx N to configure offline" % (p["slot_code"], p["models_code"]))
    if p["models_code"] in (401, 403):
        print("  ! the rig refused this device key on /v1/models (HTTP %s)" % p["models_code"], file=sys.stderr)
    ctx = a.ctx or p["ctx"] or 131072
    out_tokens = a.output_limit or p["gate_max_tokens"] or DEFAULT_OUTPUT
    out_tokens = min(out_tokens, ctx)
    home = os.path.abspath(os.path.expanduser(a.home or os.path.join(CLIENT_DIR, "frontends", a.name)))
    os.makedirs(home, mode=0o700, exist_ok=True)
    mcp = MCP_CAPABLE[a.name] and not a.no_mcp
    mcp_python = a.mcp_python or os.path.join(CLIENT_DIR, "venv", "bin", "python3")
    repo = a.repo or (os.path.join(CLIENT_DIR, "repo") if os.path.isdir(os.path.join(CLIENT_DIR, "repo")) else REPO)
    helper_scripts(home, rig, mcp_python, repo, a.spill)
    res = GEN[a.name](home, rig, model, ctx, out_tokens, mcp)
    env = dict(res["env"])
    airgap = a.airgap or (a.name in AIRGAP_BY_DEFAULT and not a.no_airgap)
    if airgap:
        env.update(offline_env(rig["host"]))
    state = {"frontend": a.name, "version": PINS[a.name]["version"], "model": model, "ctx": ctx,
             "output_limit": out_tokens, "base_url": rig["base_url"], "slot_url": rig["slot_url"],
             "auth": p["auth"], "mcp": mcp, "spill": bool(a.spill and mcp), "airgap": airgap, "files": res["files"],
             "env": env, "key_env": res.get("key_env", ""), "default_args": res.get("default_args", []),
             "probe": {"slot_http": p["slot_code"], "models_http": p["models_code"]},
             "notes": res["notes"]}
    _write(os.path.join(home, "frontend.json"), _jdump(state))
    # run-env.sh: what `<name>.sh run` sources before exec'ing the frontend.
    lines = ["# sourced by scripts/frontends/<name>.sh run (written by frontends.py)"]
    for k, v in sorted(env.items()):
        lines.append("%s=%s; export %s" % (k, _q(v), k))
    if state["key_env"]:
        lines.append('%s="$(%s)"; export %s' % (state["key_env"], _q(os.path.join(home, "key.sh")), state["key_env"]))
    _write(os.path.join(home, "run-env.sh"), "\n".join(lines) + "\n", 0o600)
    if a.json:
        print(json.dumps(state, indent=2))
    else:
        print("  ✓ %s configured in %s" % (a.name, home))
        print("    model %s · context %s · reply cap %s · MCP %s · rig auth %s"
              % (model, ctx, out_tokens, "openbeast-tools" if mcp else "none", p["auth"] or "unknown"))
        for n in res["notes"]:
            print("    note: " + n)
    return 0


def cmd_phone_home(a):
    rows = PHONE_HOME[a.name]
    if a.json:
        print(json.dumps(rows, indent=2))
        return 0
    print("%s %s — every outbound call we know of, and how it is turned off:" % (a.name, PINS[a.name]["version"]))
    for r in rows:
        print("  - %s\n      default: %s\n      off: %s\n      source: %s"
              % (r["what"], r["default"], r["how"], r["source"]))
    return 0


def cmd_pins(a):
    print(json.dumps(PINS if not a.name else PINS[a.name], indent=2))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="OpenBeast frontend config generators")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("configure", help="write an isolated config home for one frontend")
    c.add_argument("name", choices=FRONTENDS)
    c.add_argument("--home", help="config home (default ~/.openbeast-client/frontends/<name>)")
    c.add_argument("--env-file", help="client env file (default ~/.openbeast-client.env)")
    c.add_argument("--base-url", help="inference URL, e.g. https://rig.tailnet.example:8443/v1")
    c.add_argument("--slot-url", help="beast-slot URL, e.g. https://rig.tailnet.example:8444/api/slot")
    c.add_argument("--key-file", help="device key file (never pass a key on the command line)")
    c.add_argument("--model", help="model id (default: what the rig serves)")
    c.add_argument("--ctx", type=int, help="context window (default: beast-slot model.ctx)")
    c.add_argument("--output-limit", type=int, help="reply cap (default: the gate's, else 32768)")
    c.add_argument("--mcp-python", help="python with the mcp module (default: the client venv)")
    c.add_argument("--repo", help="OpenBeast checkout holding agents/mcp_server.py (default: the client copy)")
    c.add_argument("--no-mcp", action="store_true", help="do not wire the OpenBeast tool server")
    c.add_argument("--spill", action="store_true",
                   help="turn on OPENBEAST_MCP_SPILL for this frontend's tool server")
    c.add_argument("--airgap", action="store_true",
                   help="also route the frontend's other HTTP(S) through a closed loopback proxy "
                        "(NO_PROXY = the rig), for calls that have no off switch; shell commands "
                        "the frontend runs inherit it")
    c.add_argument("--no-airgap", action="store_true",
                   help="omp only: do not set the closed proxy it gets by default")
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_configure)
    p = sub.add_parser("phone-home", help="list the frontend's outbound calls and their switches")
    p.add_argument("name", choices=FRONTENDS)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_phone_home)
    q = sub.add_parser("pins", help="print the pinned versions")
    q.add_argument("name", nargs="?", choices=FRONTENDS)
    q.set_defaults(func=cmd_pins)
    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
