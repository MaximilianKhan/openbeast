"""omp (oh-my-pi), headless and locked offline: `omp -p --mode json`.

The binary is a signature-checked release (pins.json). Everything omp keeps
lives under the private HOME (~/.omp): the adapter writes
~/.omp/agent/models.yml (one openai-completions provider at the relay, dummy
key) and ~/.omp/agent/config.yml with every networked or second-model feature
off. The seal denies the network beyond loopback anyway; these settings keep
omp from trying where a switch exists. Measured 2026-12-16 with the loopback
canary: omp 19.7.1 still makes 8 outbound attempts at startup with every
switch below set (registry.npmjs.org, the catalog.stencil.so model catalog,
which is a hard-coded URL with no setting, and six built-in providers'
discovery hosts). All are refused (canary 403; the seal denies a direct
connect) and the run goes on, so they cost nothing but are recorded per unit
(xharness.canary_hits). omp 19.8.14 (adapter omp198) makes 7: the npm
registry lookup is gone, the rest are the same.

  models.offline          auxiliary roles stay on the relay's model
  startup.checkUpdate, update.auto          no update check
  fetch.enabled, web_search.enabled, providers.webKeyless   no web tools
  dev.autoqa              no QA reports (on by default upstream)
  telemetry.otlpExportEnabled, memories, memory.backend, advisor,
  display.stepSummaries, ttsr, lsp, skills  off
  disabledProviders       no implicit discovery of local engines on the
                          usual ports (it would probe :8080 and others)

Flags: --no-tools --tools bash,read,write,edit (the minimal set: no task /
subagent tool, no MCP, LSP, extensions or memory), --no-title, --no-session,
--no-rules, --no-context-files, --no-skills, --no-extensions, --no-lsp,
--no-pty, --offline, --auto-approve, --allow-home (omp's guard against
working in the home directory: the private HOME is the unit's own state
dir, so the guard protects nothing here), --thinking off (omp's own switch;
the relay sets the arm's enable_thinking and drops omp's reasoning_effort),
-p --mode json (headless, NDJSON events on stdout) and --cwd (the task's
workdir). The task text is the last argument, with no "--" before it (see
build()).
The model is declared `reasoning: false` with explicit compat flags, so omp
sends no thinking probes (which would be extra completions) and no
fingerprinting beyond GETs the relay answers 404. omp has no turn limit;
the relay's turn budget and the driver's wall are the limits. Compaction is
omp's default (on): its summary requests are model replies and count as turns.
"""
from __future__ import annotations

import json
import os

from . import DUMMY_KEY, Adapter, LaunchSpec, UnitCtx, pin_problem, pins, sha256_file

TOOLS = "bash,read,write,edit"

SETTINGS = {
    "models": {"offline": True},
    "startup": {"checkUpdate": False},
    "update": {"auto": False},
    "fetch": {"enabled": False},
    "web_search": {"enabled": False},
    "providers": {"webKeyless": False},
    "dev": {"autoqa": False},
    "telemetry": {"otlpExportEnabled": False},
    "memories": {"enabled": False},
    "memory": {"backend": "off"},
    "advisor": {"enabled": False},
    "display": {"stepSummaries": False},
    "ttsr": {"enabled": False},
    "lsp": {"enabled": False},
    "skills": {"enabled": False},
    "async": {"printWake": False},
    "edit": {"mode": "replace"},
    "disabledProviders": ["ollama", "lm-studio", "llama.cpp", "apple-foundation-models"],
    "tools": {"approvalMode": "yolo"},
}


class OmpAdapter(Adapter):
    """`pin_key` picks the pins.json entry: "omp" is 19.7.1 (the rows made before
    2026-12-24), "omp198" is 19.8.14, the first pinned release with upstream's fix of
    the length-stop counter (PR #23962, our report #23861). Same flags, settings and
    install layout (<root>/omp-<version>/bin/omp); a different version is a different row."""
    harness = "omp"
    mode = "print-json"
    positional_prompt = True

    def __init__(self, pin_key: str = "omp"):
        self.pin_key = pin_key
        self.name = pin_key

    def pin(self) -> dict:
        return pins()[self.pin_key]

    def binary(self, root: str) -> str:
        return os.path.join(self.install_dir(root), "bin", "omp")

    def problem(self, root: str) -> str | None:
        b = self.binary(root)
        if not os.path.isfile(b):
            return f"no binary at {b} (evals/xharness/README.md, Install)"
        return pin_problem(b, self.pin())

    def identity(self, root: str) -> dict:
        d = super().identity(root)
        b = self.binary(root)
        if os.path.isfile(b):
            d["sha256"] = sha256_file(b)
        d["tools"] = TOOLS
        return d

    def models_yml(self, ctx: UnitCtx) -> dict:
        return {"providers": {"relay": {
            "baseUrl": ctx.relay_url, "api": "openai-completions", "apiKey": DUMMY_KEY,
            "models": [{"id": ctx.served_model, "name": ctx.served_model, "reasoning": False,
                        "input": ["text"], "contextWindow": int(ctx.context_window),
                        "maxTokens": int(ctx.cap),
                        "compat": {"maxTokensField": "max_tokens", "supportsDeveloperRole": False,
                                   "supportsStore": False, "supportsUsageInStreaming": True}}]}}}

    def build(self, ctx: UnitCtx) -> LaunchSpec:
        agent = os.path.join(ctx.state_dir, "home", ".omp", "agent")
        os.makedirs(agent, exist_ok=True)
        with open(os.path.join(agent, "models.yml"), "w") as f:      # JSON is YAML
            json.dump(self.models_yml(ctx), f, indent=1)
        cfg = dict(SETTINGS, modelRoles={"default": f"relay/{ctx.served_model}"})
        with open(os.path.join(agent, "config.yml"), "w") as f:
            json.dump(cfg, f, indent=1)
        argv = [self.binary(ctx.harness_root), "-p", "--mode", "json",
                "--model", f"relay/{ctx.served_model}", "--thinking", "off", "--offline",
                "--no-tools", "--tools", TOOLS, "--no-lsp", "--no-extensions", "--no-skills",
                "--no-rules", "--no-context-files", "--no-title", "--no-session", "--no-pty",
                "--auto-approve", "--allow-home", "--cwd", ctx.workdir, ctx.task_text]
        # No "--" before the task text (review U053-12): whether omp's parser
        # takes it as the end of options, or passes it on as the prompt, cannot
        # be confirmed offline for both pinned builds, and an argv change would
        # change what every omp row launched. No v5 task text starts with "-";
        # drive.py refuses such a unit before the run (positional_prompt)
        # rather than let the harness read it as a flag.
        env = {"PI_NO_TITLE": "1", "PI_AUTO_QA": "0", "OTEL_SDK_DISABLED": "true",
               "PI_EDIT_VARIANT": "replace", "PI_NO_PTY": "1", "DO_NOT_TRACK": "1"}
        return LaunchSpec(argv=argv, env=env, cwd=ctx.workdir,
                          read_roots=[self.install_dir(ctx.harness_root)],
                          write_deny_roots=[self.install_dir(ctx.harness_root)],
                          notes={"agent_dir": agent, "tools": TOOLS})

    def end_state(self, ctx: UnitCtx, exit_code: int | None) -> dict:
        """omp's exit code and the last assistant stopReason it printed."""
        stop, kinds = None, {}
        malformed = 0
        try:
            with open(os.path.join(ctx.unit_dir, "harness.stdout"), errors="replace") as f:
                for ln in f:
                    try:
                        ev = json.loads(ln)
                    except (ValueError, RecursionError):
                        ev = None
                    t = ev.get("type") if isinstance(ev, dict) else None
                    if not isinstance(t, str) or not t:
                        malformed += 1
                        continue
                    if t:
                        kinds[t] = kinds.get(t, 0) + 1
                    if t == "message_end":
                        m = ev.get("message")
                        if not isinstance(m, dict):
                            malformed += 1
                            continue
                        if m.get("role") == "assistant" and isinstance(m.get("stopReason"), str):
                            stop = m.get("stopReason") or stop
        except OSError:
            return {}
        return {**({"malformed": malformed} if malformed else {}), "exit_code": exit_code, "stop_reason": stop, "events": kinds}
