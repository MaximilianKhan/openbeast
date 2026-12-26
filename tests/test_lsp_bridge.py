#!/usr/bin/env python3
"""scripts/lsp-bridge.sh (openbeast-lsp: Serena for OpenCode 2.x), offline.

  - install without --run changes nothing
  - install --run refuses a clone whose commit is not the pinned one
  - config --run writes Serena's own template with OpenBeast's keys: the
    tools interface (never the REPL, which runs model-written Python), the
    pinned read-only fixed tool set, no dashboard, project data outside the
    project; the template's list items under replaced keys are dropped
  - doctor reports the language servers it finds and is "ready" with Serena
  - offline: install --run refuses under OFFLINE=true and names --from;
    install --from DIR checks a `stage` bundle (pins, platform, every sha256,
    dependency wheels against uv.lock's hashes) before an --offline uv
    install, and refuses a bundle that fails any check
  - gopls is pinned to a release the eval hosts' go can build

Run: python3 -m pytest tests/test_lsp_bridge.py -q
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import tarfile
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


def _run(home, stub, repo, *args, extra=None, cwd=None):
    env = {"HOME": str(home), "PATH": "%s:/usr/bin:/bin" % stub}
    env.update(extra or {})
    r = subprocess.run(["bash", str(repo / "scripts" / "lsp-bridge.sh"), *args],
                       capture_output=True, text=True, env=env, timeout=120, cwd=cwd)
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


# --- offline install from a bundle (stage / install --from) ------------------

def _plat():
    m = platform.machine()
    return "%s-%s" % (platform.system().lower(), "arm64" if m == "aarch64" else m)


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _bundle(tmp, repo, *, plat=None, extra_wheel=False):
    """A bundle as `stage --run` writes it, its uv.lock made the pinned one."""
    d = tmp / "bundle"
    (d / "wheels").mkdir(parents=True)
    dep = b"dependency wheel bytes"
    own = b"serena wheel bytes"
    lock = ("version = 1\n[[package]]\nname = \"dep\"\nwheels = [{ hash = \"sha256:%s\" }]\n" % _sha(dep)).encode()
    (d / "uv.lock").write_bytes(lock)
    (d / "constraints.txt").write_text("dep==1.0\n")
    (d / "wheels" / "dep-1.0-py3-none-any.whl").write_bytes(dep)
    pins_path = repo / "scripts/lsp-bridge/pins.json"
    pins = json.loads(pins_path.read_text())
    pins["serena"]["uv_lock_sha256"] = _sha(lock)
    pins_path.write_text(json.dumps(pins))
    (d / "wheels" / ("serena_agent-%s-py3-none-any.whl" % pins["serena"]["version"])).write_bytes(own)
    if extra_wheel:
        (d / "wheels" / "evil-6.6-py3-none-any.whl").write_bytes(b"not in the lock")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = b"pyright"
        ti = tarfile.TarInfo("language_servers/static/PyrightServer/marker")
        ti.size = len(data)
        t.addfile(ti, io.BytesIO(data))
    (d / "language_servers.tar.gz").write_bytes(buf.getvalue())
    files = {}
    for root, _, names in os.walk(d):
        for n in names:
            f = os.path.join(root, n)
            files[os.path.relpath(f, d)] = _sha(open(f, "rb").read())
    (d / "MANIFEST.json").write_text(json.dumps({
        "commit": pins["serena"]["commit"], "uv_lock_sha256": _sha(lock),
        "platform": plat or _plat(), "python": pins["serena"]["python"] + ".9", "files": files}))
    return d


def _fake_uv(stub):
    log = stub.parent / "uv.log"
    (stub / "uv").write_text(
        "#!/bin/sh\n"
        "echo \"UV_OFFLINE=$UV_OFFLINE $*\" >> '%s'\n"
        "case \"$*\" in *'tool install'*) mkdir -p \"$UV_TOOL_BIN_DIR\"; printf '#!/bin/sh\\nexit 0\\n' > \"$UV_TOOL_BIN_DIR/serena\"; chmod +x \"$UV_TOOL_BIN_DIR/serena\" ;; esac\n"
        "exit 0\n" % log)
    (stub / "uv").chmod(0o755)
    return log


def test_install_run_refuses_the_network_when_offline(tmp_path):
    home, stub, repo = _env(tmp_path)
    log = _fake_uv(stub)
    (stub / "git").write_text("#!/bin/sh\necho git-called >> '%s'\nexit 1\n" % log)
    (stub / "git").chmod(0o755)
    rc, out = _run(home, stub, repo, "install", "--run",
                   extra={"UV": str(stub / "uv"), "OFFLINE": "true"})
    assert rc != 0 and "OFFLINE=true" in out and "install --from" in out and "stage" in out, out
    assert not log.exists() or "git-called" not in log.read_text()


def test_install_from_a_bundle_is_offline_and_checked(tmp_path):
    home, stub, repo = _env(tmp_path)
    log = _fake_uv(stub)
    d = _bundle(tmp_path, repo)
    rc, out = _run(home, stub, repo, "install", "--from", str(d))
    assert rc == 0 and "would: check the bundle" in out and not log.exists(), out
    rc, out = _run(home, stub, repo, "install", "--from", str(d), "--run",
                   extra={"UV": str(stub / "uv"), "OFFLINE": "true"})
    lsp = home / ".openbeast-client" / "lsp"
    assert "1 dependency wheels are uv.lock's" in out, out
    call = [ln for ln in log.read_text().splitlines() if "tool install" in ln][0]
    assert call.startswith("UV_OFFLINE=1 ") and "--offline" in call and "--no-index" in call, call
    assert "--find-links %s/wheels" % d in call and "serena-agent==" in call, call
    assert (lsp / "bin" / "serena").exists()
    pins = json.loads((repo / "scripts/lsp-bridge/pins.json").read_text())
    assert (lsp / "installed-commit").read_text().strip() == pins["serena"]["commit"]
    assert (lsp / "serena-home" / "language_servers" / "static" / "PyrightServer" / "marker").exists()
    assert "pre-fetch pyright" not in out                    # never npm from a bundle


def _refused(tmp_path, mutate, want):
    home, stub, repo = _env(tmp_path)
    log = _fake_uv(stub)
    d = _bundle(tmp_path, repo, **mutate.get("bundle", {}))
    if "after" in mutate:
        mutate["after"](d)
    rc, out = _run(home, stub, repo, "install", "--from", str(d), "--run", extra={"UV": str(stub / "uv")})
    assert rc != 0 and want in out, out
    assert not log.exists() or "tool install" not in log.read_text()
    assert not (home / ".openbeast-client" / "lsp" / "bin" / "serena").exists()


def test_install_from_refuses_a_wheel_the_lock_does_not_record(tmp_path):
    _refused(tmp_path, {"bundle": {"extra_wheel": True}}, "is not a file uv.lock records")


def test_install_from_refuses_a_file_changed_after_staging(tmp_path):
    def tamper(d):
        (d / "wheels" / "dep-1.0-py3-none-any.whl").write_bytes(b"changed")
    _refused(tmp_path, {"after": tamper}, "differs from MANIFEST.json")


def test_install_from_refuses_another_platforms_bundle(tmp_path):
    _refused(tmp_path, {"bundle": {"plat": "plan9-mips"}}, "made on plan9-mips")


def test_install_from_refuses_an_unlisted_file(tmp_path):
    def add(d):
        (d / "wheels" / "stray.whl").write_bytes(b"x")
    _refused(tmp_path, {"after": add}, "files not in MANIFEST.json")


def test_stage_to_a_relative_dir_writes_a_bundle_install_from_accepts(tmp_path):
    # stage runs `uv export` from inside the clone: a relative DIR must still
    # land in DIR, and the result must pass install --from's checks.
    home, stub, repo = _env(tmp_path)
    pins_path = repo / "scripts/lsp-bridge/pins.json"
    pins = json.loads(pins_path.read_text())
    dep = b"dependency wheel bytes"
    lock = "version = 1\nwheels = [{ hash = \"sha256:%s\" }]\n" % _sha(dep)
    pins["serena"]["uv_lock_sha256"] = _sha(lock.encode())
    pins_path.write_text(json.dumps(pins))
    (tmp_path / "upstream.lock").write_text(lock)
    (stub / "git").write_text(
        "#!/bin/sh\n"
        "case \"$1\" in clone) for a; do last=$a; done; mkdir -p \"$last\"; cp '%s' \"$last/uv.lock\" ;;\n"
        "  -C) echo %s ;; esac\n" % (tmp_path / "upstream.lock", pins["serena"]["commit"]))
    (stub / "git").chmod(0o755)
    (stub / "uv").write_text(
        "#!/bin/sh\n"
        "case \"$*\" in\n"
        "  export*) while [ $# -gt 0 ]; do [ \"$1\" = -o ] && echo 'dep==1.0' > \"$2\"; shift; done ;;\n"
        "  build*) while [ $# -gt 0 ]; do [ \"$1\" = --out-dir ] && echo own > \"$2/serena_agent-%s-py3-none-any.whl\"; shift; done ;;\n"
        "  *'pip download'*) while [ $# -gt 0 ]; do [ \"$1\" = -d ] && printf 'dependency wheel bytes' > \"$2/dep-1.0-py3-none-any.whl\"; shift; done ;;\n"
        "  *python_version*) echo %s.9 ;;\n"
        "esac\n" % (pins["serena"]["version"], pins["serena"]["python"]))
    (stub / "uv").chmod(0o755)
    work = tmp_path / "work"
    work.mkdir()
    rc, out = _run(home, stub, repo, "stage", "bundle", "--run", extra={"UV": str(stub / "uv")}, cwd=work)
    assert rc == 0 and "1 dependency wheels are uv.lock's" in out, out
    d = work / "bundle"
    assert (d / "constraints.txt").read_text().strip() == "dep==1.0"
    assert set(json.loads((d / "MANIFEST.json").read_text())["files"]) >= {
        "uv.lock", "constraints.txt", "wheels/dep-1.0-py3-none-any.whl"}


def test_doctor_names_the_offline_path_when_serena_is_missing(tmp_path):
    home, stub, repo = _env(tmp_path)
    rc, out = _run(home, stub, repo, "doctor", extra={"OFFLINE": "true", "UV": ""})
    assert rc != 0 and "install --from DIR --run" in out, out
    assert "not installable here, online or offline" in out, out


def test_gopls_is_pinned_to_a_release_the_eval_go_builds():
    pins = json.load(open(os.path.join(REPO, "scripts/lsp-bridge/pins.json")))
    go = pins["servers"]["go"]
    assert "@latest" not in go["linux"] and go["linux"].endswith("gopls@" + go["version"]), go
    lock = open(os.path.join(REPO, "evals/toolchains.lock")).read()
    have = {tuple(int(x) for x in v.split(".")) for v in re.findall(r"^go\s+\S+\s+(\d+\.\d+\.\d+)", lock, re.M)}
    need = tuple(int(x) for x in go["min_go"].split("."))
    assert have and all(need <= h for h in have), (need, have)


def _online_stubs(tmp_path, stub, repo, fail_export=False):
    """git and uv stubs for an online install --run: the clone carries a
    uv.lock (made the pinned one) recording one dependency wheel's hash."""
    pins_path = repo / "scripts/lsp-bridge/pins.json"
    pins = json.loads(pins_path.read_text())
    dep = b"dependency wheel bytes"
    lock = "version = 1\nwheels = [{ hash = \"sha256:%s\" }]\n" % _sha(dep)
    pins["serena"]["uv_lock_sha256"] = _sha(lock.encode())
    pins_path.write_text(json.dumps(pins))
    (tmp_path / "upstream.lock").write_text(lock)
    (stub / "git").write_text(
        "#!/bin/sh\n"
        "case \"$1\" in clone) for a; do last=$a; done; mkdir -p \"$last\"; cp '%s' \"$last/uv.lock\" ;;\n"
        "  -C) echo %s ;; esac\n" % (tmp_path / "upstream.lock", pins["serena"]["commit"]))
    (stub / "git").chmod(0o755)
    log = tmp_path / "uv.log"
    (stub / "uv").write_text(
        "#!/bin/sh\n"
        "echo \"UV_OFFLINE=$UV_OFFLINE $*\" >> '%s'\n"
        "case \"$*\" in\n"
        "  export*) %s while [ $# -gt 0 ]; do [ \"$1\" = -o ] && echo 'dep==1.0' > \"$2\"; shift; done ;;\n"
        "  build*) while [ $# -gt 0 ]; do [ \"$1\" = --out-dir ] && echo own > \"$2/serena_agent-%s-py3-none-any.whl\"; shift; done ;;\n"
        "  *'pip download'*) while [ $# -gt 0 ]; do [ \"$1\" = -d ] && printf 'dependency wheel bytes' > \"$2/dep-1.0-py3-none-any.whl\"; shift; done ;;\n"
        "  *python_version*) echo %s.9 ;;\n"
        "  *'tool install'*) mkdir -p \"$UV_TOOL_BIN_DIR\"; printf '#!/bin/sh\\nexit 0\\n' > \"$UV_TOOL_BIN_DIR/serena\"; chmod +x \"$UV_TOOL_BIN_DIR/serena\" ;;\n"
        "esac\n" % (log, "exit 1;" if fail_export else "", pins["serena"]["version"], pins["serena"]["python"]))
    (stub / "uv").chmod(0o755)
    return log, pins


def test_online_install_checks_every_dependency_against_the_lock_hashes(tmp_path):
    # U066-16: the online install used to export uv.lock --no-hashes as
    # constraints and let uv fetch the closure checked by version only. It
    # now downloads with pip --require-hashes, verifies the files as
    # install --from does, and installs from them with no index.
    home, stub, repo = _env(tmp_path)
    log, pins = _online_stubs(tmp_path, stub, repo)
    lsp = _fake_serena_install(home, tmp_path)     # Serena's python, for the config step
    (lsp / "bin" / "serena").unlink()
    tmpdir = tmp_path / "tmp"
    tmpdir.mkdir()
    rc, out = _run(home, stub, repo, "install", "--run",
                   extra={"UV": str(stub / "uv"), "TMPDIR": str(tmpdir)})
    assert rc == 0, out
    assert "1 dependency wheels are uv.lock's" in out and "hash-checked against uv.lock" in out, out
    calls = log.read_text().splitlines()
    dl = [c for c in calls if "pip download" in c][0]
    assert "--require-hashes" in dl, dl
    inst = [c for c in calls if "tool install" in c][0]
    assert inst.startswith("UV_OFFLINE=1 ") and "--no-index" in inst and "--find-links" in inst, inst
    assert (lsp / "bin" / "serena").exists()
    assert (lsp / "installed-commit").read_text().strip() == pins["serena"]["commit"]
    assert list(tmpdir.iterdir()) == [], list(tmpdir.iterdir())    # the clone and bundle are gone


def test_online_install_removes_its_clone_when_a_step_fails(tmp_path):
    home, stub, repo = _env(tmp_path)
    _online_stubs(tmp_path, stub, repo, fail_export=True)
    tmpdir = tmp_path / "tmp"
    tmpdir.mkdir()
    rc, out = _run(home, stub, repo, "install", "--run",
                   extra={"UV": str(stub / "uv"), "TMPDIR": str(tmpdir)})
    assert rc != 0 and "uv export failed" in out, out
    assert list(tmpdir.iterdir()) == [], list(tmpdir.iterdir())
    assert not (home / ".openbeast-client" / "lsp" / "bin" / "serena").exists()


def test_pyright_version_is_recorded():
    # U074-14: the language servers are pinned too, not only Serena.
    py = json.load(open(os.path.join(REPO, "scripts/lsp-bridge/pins.json")))["servers"]["python"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", py["version"]), py
    assert "offline" in py and "pinned_by" in py, py
