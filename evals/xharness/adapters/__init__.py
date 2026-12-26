"""Adapters: one per outside harness. An adapter turns a unit (task text,
relay URL, budgets) into a launch spec: argv, env, cwd and the dirs the seal
must let it read. The driver owns everything else (setup, relay, seal, wall,
sweep, grade), so an adapter never sees the real endpoint or its key.

Install layout under --harness-root (evals/xharness/README.md, Install):
  mini-swe-agent-<v>/venv/      a private venv (never the eval venv)
  opencode-<v>/bin/opencode     the pinned binary
  omp-<v>/bin/omp               the pinned binary (signature-checked download); one dir per
                                pinned version (pins.json "omp" 19.7.1, "omp198" 19.8.14)
Pins: evals/xharness/pins.json.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
from dataclasses import dataclass, field

PINS_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pins.json")

#: Every harness gets this key instead of the real one (the relay adds the
#: real bearer key upstream; the relay ignores whatever the harness sends).
DUMMY_KEY = "relay-holds-the-key"


def pins() -> dict:
    with open(PINS_PATH) as f:
        return json.load(f)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def platform_key(plat: str | None = None, machine: str | None = None) -> str:
    """This host's key in a pins.json sha256 map: darwin-arm64, linux-x64, ..."""
    plat = plat or sys.platform
    machine = (machine or platform.machine()).lower()
    os_key = "darwin" if plat == "darwin" else "linux" if plat.startswith("linux") else plat
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64" if machine in ("x86_64", "amd64") else machine
    return f"{os_key}-{arch}"


def pin_problem(path: str, pin: dict, what: str = "the pinned release") -> str | None:
    """Why the file at `path` is not this platform's pinned build (None: it is).
    Only this host's key counts: another platform's binary is refused here,
    where it would otherwise pass the check and fail at exec inside a sealed
    unit (review U053-10)."""
    key = platform_key()
    want = (pin.get("sha256") or {}).get(key)
    if not want:
        return f"no pinned build for {key} (pins.json)"
    got = sha256_file(path)
    if got != want:
        return f"{path} sha256 {got[:12]} is not {what} for {key}"
    return None


@dataclass
class UnitCtx:
    uid: str
    task_text: str
    relay_url: str              # http://127.0.0.1:<port>/v1
    served_model: str
    max_iter: int
    wall_s: float
    cap: int
    thinking: str | None
    workdir: str                # the harness's cwd for the task (/tmp, as the runner)
    state_dir: str              # per-unit HOME / config / caches
    unit_dir: str               # per-unit logs (relay.jsonl, stdout); the harness never writes here
    harness_out: str            # where the harness writes its own files (trajectory,
                                # session); copied to <unit_dir>/harness/ after the run
    harness_root: str
    context_window: int = 262144
    bash_timeout_s: int = 120   # agents/tools.py bash() default


@dataclass
class LaunchSpec:
    argv: list
    env: dict
    cwd: str
    read_roots: list = field(default_factory=list)      # seal allow-backs
    write_deny_roots: list = field(default_factory=list)
    notes: dict = field(default_factory=dict)


class Adapter:
    name = "base"
    harness = "base"
    mode = None
    #: True when the task text is a bare positional argument after the options
    #: (omp, opencode): a text that starts with "-" could be read as a flag, so
    #: drive.py refuses such a unit before the run.
    positional_prompt = False

    def pin(self) -> dict:
        return pins()[self.harness]

    def install_dir(self, root: str) -> str:
        return os.path.join(root, f"{self.harness}-{self.pin()['version']}")

    def problem(self, root: str) -> str | None:
        """Why this adapter cannot run from `root` (None: it can)."""
        raise NotImplementedError

    def identity(self, root: str) -> dict:
        return {"external": self.harness, "version": self.pin()["version"], "mode": self.mode}

    def build(self, ctx: UnitCtx) -> LaunchSpec:
        raise NotImplementedError

    def end_state(self, ctx: UnitCtx, exit_code: int | None) -> dict:
        """What the harness itself said about how the run ended (best effort)."""
        return {}


def registry() -> dict:
    from .mini import MiniAdapter
    from .omp import OmpAdapter
    from .opencode import OpenCodeAdapter
    return {"mini_tool": MiniAdapter("tool"), "mini_text": MiniAdapter("text"),
            "opencode": OpenCodeAdapter(), "omp": OmpAdapter("omp"), "omp198": OmpAdapter("omp198")}
