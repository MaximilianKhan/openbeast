#!/usr/bin/env python3
"""scripts/lsp-bridge.sh (openbeast-lsp: Serena for OpenCode 2.x), offline.

  - install without --run changes nothing
  - install --run refuses a clone whose commit is not the pinned one
  - config --run writes Serena's own template with OpenBeast's keys: the
    tools interface (never the REPL, which runs model-written Python), the
    pinned read-only fixed tool set, no dashboard, project data outside the
    project; the template's list items under replaced keys are dropped
  - doctor reports the language servers it finds and is "ready" with Serena
  - gopls is pinned to a release the eval hosts' go can build

Run: python3 -m pytest tests/test_lsp_bridge.py -q
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TEMPLATE = """\
language_backend: LSP

agent_interface: REPL

gui_log_window: False
web_dashboard: True
web_dashboard_open_on_launch:
log_level: 20
fixed_tools: []
base_modes:
  - interactive
  - editing
default_modes:
default_max_tool_answer_chars: 150000
project_serena_folder_location: "$projectDir/.serena"
excluded_tools: []
"""


def _env(tmp):
    home = tmp / "home"
    home.mkdir()
    stub = tmp / "bin"
    stub.mkdir()
    repo = tmp / "repo"
    for rel in ("scripts/lsp-bridge.sh", "scripts/lsp-bridge/pins.json"):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(os.path.join(REPO, rel), repo / rel)
    return home, stub, repo


def _run(home, stub, repo, *args, extra=None):
    env = {"HOME": str(home), "PATH": "%s:/usr/bin:/bin" % stub}
    env.update(extra or {})
    r = subprocess.run(["bash", str(repo / "scripts" / "lsp-bridge.sh"), *args],
                       capture_output=True, text=True, env=env, timeout=120)
    return r.returncode, r.stdout + r.stderr


def _fake_serena_install(home, tmp):
    lsp = home / ".openbeast-client" / "lsp"
    pkg = tmp / "pkg" / "serena" / "resources"
    pkg.mkdir(parents=True)
    (pkg.parent / "__init__.py").write_text("")
    (pkg / "serena_config.template.yml").write_text(TEMPLATE)
    py = lsp / "tools" / "serena-agent" / "bin" / "python"
    py.parent.mkdir(parents=True)
    py.write_text("#!/bin/sh\nPYTHONPATH='%s' exec '%s' \"$@\"\n" % (tmp / "pkg", sys.executable))
    py.chmod(0o755)
    (lsp / "bin").mkdir(parents=True)
    (lsp / "bin" / "serena").write_text("#!/bin/sh\nexit 0\n")
    (lsp / "bin" / "serena").chmod(0o755)
    return lsp


def test_install_dry_run_changes_nothing(tmp_path):
    home, stub, repo = _env(tmp_path)
    rc, out = _run(home, stub, repo, "install")
    assert rc == 0 and "would:" in out and "dry run" in out, out
    assert not (home / ".openbeast-client").exists()


def test_install_refuses_a_moved_tag(tmp_path):
    home, stub, repo = _env(tmp_path)
    (stub / "uv").write_text("#!/bin/sh\nexit 0\n")
    (stub / "git").write_text(
        "#!/bin/sh\n"
        "case \"$*\" in *clone*) for d; do :; done; mkdir -p \"$d\"; echo lock > \"$d/uv.lock\" ;;\n"
        "  *rev-parse*) echo 0000000000000000000000000000000000000000 ;; esac\nexit 0\n")
    for t in ("uv", "git"):
        (stub / t).chmod(0o755)
    rc, out = _run(home, stub, repo, "install", "--run", extra={"UV": str(stub / "uv")})
    assert rc != 0 and "moved tag" in out, out
    assert not (home / ".openbeast-client" / "lsp" / "bin" / "serena").exists()


def test_config_is_read_only_tools_without_dashboard(tmp_path):
    home, stub, repo = _env(tmp_path)
    lsp = _fake_serena_install(home, tmp_path)
    rc, out = _run(home, stub, repo, "config", "--run")
    assert rc == 0, out
    cfg = (lsp / "serena-home" / "serena_config.yml").read_text()
    pins = json.loads((repo / "scripts/lsp-bridge/pins.json").read_text())
    assert "agent_interface: tools" in cfg and "REPL" not in cfg.split("agent_interface:")[1].splitlines()[0]
    assert "web_dashboard: False" in cfg and "web_dashboard_open_on_launch: False" in cfg
    assert "fixed_tools: %s" % json.dumps(pins["fixed_tools"]) in cfg
    assert "  - editing" not in cfg and "base_modes: []" in cfg
    assert '%s/$projectFolderName/.serena"' % (lsp / "projects") in cfg
    assert "excluded_tools: []" in cfg                       # untouched keys stay
    for t in pins["fixed_tools"]:
        assert not t.startswith(("replace", "insert", "create", "delete", "execute", "write", "rename"))


def test_doctor_is_ready_with_serena_and_names_servers(tmp_path):
    home, stub, repo = _env(tmp_path)
    _fake_serena_install(home, tmp_path)
    _run(home, stub, repo, "config", "--run")
    for b in ("gopls", "rust-analyzer", "clangd"):
        (stub / b).write_text("#!/bin/sh\nexit 0\n")
        (stub / b).chmod(0o755)
    rc, out = _run(home, stub, repo, "doctor")
    assert rc == 0 and out.rstrip().endswith("ready"), out
    assert "go: gopls" in out and "rust: rust-analyzer" in out and "cpp: clangd" in out
    assert "zig: no zig" in out


def test_gopls_is_pinned_to_a_release_the_eval_go_builds():
    pins = json.load(open(os.path.join(REPO, "scripts/lsp-bridge/pins.json")))
    go = pins["servers"]["go"]
    assert "@latest" not in go["linux"] and go["linux"].endswith("gopls@" + go["version"]), go
    lock = open(os.path.join(REPO, "evals/toolchains.lock")).read()
    have = {tuple(int(x) for x in v.split(".")) for v in re.findall(r"^go\s+\S+\s+(\d+\.\d+\.\d+)", lock, re.M)}
    need = tuple(int(x) for x in go["min_go"].split("."))
    assert have and all(need <= h for h in have), (need, have)
