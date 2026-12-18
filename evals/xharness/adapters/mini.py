"""mini-swe-agent (SWE-agent's minimal bash-only loop), pinned in pins.json.

Two modes, one per arm:
  tool  mini.yaml + LitellmModel: native tool calls, one `bash` tool (v2's default)
  text  mini_textbased.yaml + LitellmTextbasedModel: one fenced
        ```mswea_bash_command block a reply, no tools field in the request

Settings that make it comparable to a runner arm:
  agent.step_limit = the arm's turns (the relay refuses turn max_iter+1 anyway)
  agent.cost_limit = 0 (no cost model for a local engine), agent class
  "default" (no confirmations), environment.cwd = /tmp (the runner's workdir),
  environment.timeout = 120 s (agents/tools.py bash's default)
  model_name openai/<served id> at the relay, drop_params, cost tracking off
Offline: MSWEA_CONFIGURED (no first-run wizard), a private global config dir,
LITELLM_LOCAL_MODEL_COST_MAP (litellm does not fetch its price map), HF and
telemetry off. The prompt is mini's own, unchanged: the row measures mini.
"""
from __future__ import annotations

import json
import os

from . import DUMMY_KEY, Adapter, LaunchSpec, UnitCtx


class MiniAdapter(Adapter):
    harness = "mini-swe-agent"

    def __init__(self, mode: str = "tool"):
        if mode not in ("tool", "text"):
            raise ValueError(mode)
        self.mode = mode
        self.name = f"mini_{mode}"

    def python(self, root: str) -> str:
        return os.path.join(self.install_dir(root), "venv", "bin", "python")

    def problem(self, root: str) -> str | None:
        py = self.python(root)
        if not os.path.isfile(py):
            return f"no venv at {os.path.dirname(os.path.dirname(py))} (evals/xharness/README.md, Install)"
        site = os.path.join(self.install_dir(root), "venv", "lib")
        ver = None
        for d, _, files in os.walk(site):
            if os.path.basename(d) == "minisweagent" and "__init__.py" in files:
                with open(os.path.join(d, "__init__.py")) as f:
                    for ln in f:
                        if ln.startswith("__version__"):
                            ver = ln.split("=", 1)[1].strip().strip("\"'")
                break
        if ver != self.pin()["version"]:
            return f"mini-swe-agent {ver} installed, {self.pin()['version']} pinned"
        return None

    def build(self, ctx: UnitCtx) -> LaunchSpec:
        base_cfg = "mini.yaml" if self.mode == "tool" else "mini_textbased.yaml"
        model_class = "litellm" if self.mode == "tool" else "litellm_textbased"
        overrides = {
            "agent": {"agent_class": "default", "step_limit": int(ctx.max_iter), "cost_limit": 0,
                      "wall_time_limit_seconds": 0,
                      "output_path": os.path.join(ctx.harness_out, "trajectory.json")},
            "model": {"model_class": model_class, "model_name": f"openai/{ctx.served_model}",
                      "cost_tracking": "ignore_errors",
                      "model_kwargs": {"api_base": ctx.relay_url, "api_key": DUMMY_KEY,
                                       "drop_params": True}},
            "environment": {"environment_class": "local", "cwd": ctx.workdir,
                            "timeout": int(ctx.bash_timeout_s)},
        }
        cfg = os.path.join(ctx.state_dir, "xharness-mini.yaml")
        with open(cfg, "w") as f:           # JSON is YAML
            json.dump(overrides, f, indent=1)
        argv = [self.python(ctx.harness_root), "-I", "-m", "minisweagent.run.mini",
                "-c", base_cfg, "-c", cfg, "-t", ctx.task_text,
                "-o", os.path.join(ctx.harness_out, "trajectory.json")]
        env = {
            "MSWEA_CONFIGURED": "true", "MSWEA_SILENT_STARTUP": "1",
            "MSWEA_GLOBAL_CONFIG_DIR": os.path.join(ctx.state_dir, "mswea"),
            "MSWEA_COST_TRACKING": "ignore_errors",
            "LITELLM_LOCAL_MODEL_COST_MAP": "True", "LITELLM_TELEMETRY": "False",
            "HF_HUB_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1", "DO_NOT_TRACK": "1",
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
            "OPENAI_API_KEY": DUMMY_KEY,
        }
        return LaunchSpec(argv=argv, env=env, cwd=ctx.workdir,
                          read_roots=[self.install_dir(ctx.harness_root)],
                          write_deny_roots=[self.install_dir(ctx.harness_root)],
                          notes={"config": base_cfg, "model_class": model_class})

    def end_state(self, ctx: UnitCtx, exit_code: int | None) -> dict:
        try:
            with open(os.path.join(ctx.harness_out, "trajectory.json")) as f:
                info = json.load(f).get("info") or {}
        except (OSError, ValueError):
            return {}
        return {"exit_status": info.get("exit_status"),
                "api_calls": (info.get("model_stats") or {}).get("api_calls")}
