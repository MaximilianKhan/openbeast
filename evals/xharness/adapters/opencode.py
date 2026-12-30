"""OpenCode, headless: `opencode run --standalone --format json --auto`.

The binary is the one OpenBeast deploys (pins.json). The adapter writes a
private config (OPENCODE_CONFIG, private HOME and XDG dirs, so the operator's
own config, auth and sessions are never read) with:

  * one openai-compatible provider at the relay (dummy key), the served model
    as both `model` and `small_model`, limit.context = the serve's window and
    limit.output = the arm's cap (the relay overwrites max_tokens anyway);
  * update off, sharing off, no MCP servers: the row measures OpenCode's
    built-in tools, not openbeast-tools;
  * permissions: everything allowed (headless), except webfetch, websearch,
    browser and question (a question would wait for a human forever);
  * --standalone: a private server, never the background service a
    workstation may already run; --title given, so no title request;
    --archived keeps the session out of lists.

OPENCODE_DISABLE_AUTOUPDATE / OPENCODE_DISABLE_MODELS_FETCH keep it from
fetching models.dev or an update (the seal denies the network anyway; a
denied fetch shows up in harness.stderr).

ripgrep: OpenCode's grep and glob tools need `rg`. It looks on PATH, then in
its own bin dir ($XDG_CACHE_HOME/opencode/bin/rg), and otherwise downloads
ripgrep 15.1.0 from github.com (refused offline: 3 canary hits and failed
grep calls in XH_OPENCODE_Q4, the eval image has no rg). When the harness
root holds the pinned rg (pins.json "ripgrep": the very tarball OpenCode
would fetch, checked against OpenCode's own sha256), the adapter copies it
into that private bin dir, so the tool works as on a connected machine. It
is NOT put on PATH: the agent's shell sees what the runner's shell sees.
"""
from __future__ import annotations

import json
import os
import shutil

from . import DUMMY_KEY, Adapter, LaunchSpec, UnitCtx, pin_problem, pins, sha256_file


class OpenCodeAdapter(Adapter):
    harness = "opencode"
    name = "opencode"
    mode = "run-json"
    positional_prompt = True

    def binary(self, root: str) -> str:
        return os.path.join(self.install_dir(root), "bin", "opencode")

    def problem(self, root: str) -> str | None:
        b = self.binary(root)
        if not os.path.isfile(b):
            return f"no binary at {b} (evals/xharness/README.md, Install)"
        return pin_problem(b, self.pin(), "the pinned build")

    def identity(self, root: str) -> dict:
        d = super().identity(root)
        b = self.binary(root)
        if os.path.isfile(b):
            d["sha256"] = sha256_file(b)
        rg = self.ripgrep(root)
        d["ripgrep"] = {"version": pins()["ripgrep"]["version"], "sha256": sha256_file(rg)} if rg else None
        return d

    def config(self, ctx: UnitCtx) -> dict:
        return {
            "$schema": "https://opencode.ai/config.json",
            "autoupdate": False, "share": "disabled",
            "model": f"relay/{ctx.served_model}", "small_model": f"relay/{ctx.served_model}",
            "provider": {"relay": {
                "npm": "@ai-sdk/openai-compatible", "name": "relay",
                "options": {"baseURL": ctx.relay_url, "apiKey": DUMMY_KEY},
                "models": {ctx.served_model: {"name": ctx.served_model,
                                              "limit": {"context": int(ctx.context_window),
                                                        "output": int(ctx.cap)}}}}},
            "mcp": {}, "instructions": [],
            "permission": {"*": "allow", "webfetch": "deny", "websearch": "deny",
                           "browser": "deny", "question": "deny"},
        }

    def ripgrep(self, root: str) -> str | None:
        """The pinned rg under the harness root, or None (absent or not the pin)."""
        pin = pins().get("ripgrep") or {}
        p = os.path.join(root, f"ripgrep-{pin.get('version')}", "rg")
        if pin and os.path.isfile(p) and pin_problem(p, pin) is None:
            return p
        return None

    def place_ripgrep(self, ctx: UnitCtx) -> str | None:
        """Copy the pinned rg to OpenCode's own bin dir in the private XDG cache."""
        rg = self.ripgrep(ctx.harness_root)
        if not rg:
            return None
        d = os.path.join(ctx.state_dir, "xdg", "cache", "opencode", "bin")
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, "rg")
        shutil.copyfile(rg, dst)
        os.chmod(dst, 0o755)
        return dst

    def build(self, ctx: UnitCtx) -> LaunchSpec:
        rg = self.place_ripgrep(ctx)
        cfg = os.path.join(ctx.state_dir, "opencode.json")
        with open(cfg, "w") as f:
            json.dump(self.config(ctx), f, indent=1)
        argv = [self.binary(ctx.harness_root), "run", "--standalone", "--format", "json", "--auto",
                "--archived", "--title", f"xh {ctx.uid}", "--model", f"relay/{ctx.served_model}",
                ctx.task_text]       # no "--" before it: see adapters/omp.py build() (U053-12)
        env = {"OPENCODE_CONFIG": cfg, "OPENCODE_DISABLE_AUTOUPDATE": "1",
               "OPENCODE_DISABLE_MODELS_FETCH": "1", "OPENCODE_DISABLE_LSP_DOWNLOAD": "1",
               "OPENCODE_DISABLE_SHARE": "1", "DO_NOT_TRACK": "1"}
        return LaunchSpec(argv=argv, env=env, cwd=ctx.workdir,
                          read_roots=[self.install_dir(ctx.harness_root)],
                          write_deny_roots=[self.install_dir(ctx.harness_root)],
                          notes={"config": cfg, "ripgrep": rg})

    def end_state(self, ctx: UnitCtx, exit_code: int | None) -> dict:
        """The last NDJSON event types OpenCode printed (stdout), best effort."""
        p = os.path.join(ctx.unit_dir, "harness.stdout")
        kinds: dict = {}
        last = None
        malformed = 0
        try:
            with open(p, errors="replace") as f:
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
                        last = t
        except OSError:
            return {}
        return {**({"malformed": malformed} if malformed else {}), "exit_code": exit_code, "events": kinds, "last_event": last}
