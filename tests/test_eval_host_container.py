"""The eval host container (evals/host/Containerfile, scripts/eval-host-container.sh).

No docker needed: a fake docker client records its argv. What is held here
is what makes the container a sound harness host: the image is built from
the pins only, the base is pinned by digest, nothing loosens the sandbox,
and secrets travel by variable NAME, never by value. The image itself is
validated on a Linux box with `eval-host-container.sh check` (eval-host.sh
check + evals/host/probe.py) and the prover (docs/MODEL_CAMPAIGN.md).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "eval-host-container.sh"
CF = ROOT / "evals" / "host" / "Containerfile"
BASH = "/bin/bash" if os.path.exists("/bin/bash") else shutil.which("bash")


def _inputs() -> list[str]:
    m = re.search(r"INPUTS=\((.*?)\)", SCRIPT.read_text(), re.S)
    assert m
    return m.group(1).split()


@pytest.fixture
def fake_docker(tmp_path):
    log = tmp_path / "argv.log"
    d = tmp_path / "docker"
    d.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> " + str(log) + "\nexit 0\n")
    d.chmod(0o755)
    return d, log


def _run(args, env_extra=None, docker=None):
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    env.pop("OPENBEAST_EVAL_IMAGE", None)
    if docker:
        env["DOCKER"] = str(docker)
    env.update(env_extra or {})
    return subprocess.run([BASH, str(SCRIPT), *args], capture_output=True, text=True,
                          env=env, stdin=subprocess.DEVNULL, timeout=60)


def test_every_build_input_exists_and_is_copied():
    copied = re.findall(r"^COPY\s+(\S+)\s+/src/(\S+)$", CF.read_text(), re.M)
    assert copied, "the Containerfile copies its inputs"
    for src, dst in copied:
        assert src == dst
        assert (ROOT / src).is_file(), src
    # the wrapper stages exactly what the Containerfile copies (plus itself)
    assert sorted(_inputs()) == sorted([s for s, _ in copied] + ["evals/host/Containerfile"])


def test_base_image_is_pinned_by_digest():
    m = re.search(r"^ARG BASE=(\S+)$", CF.read_text(), re.M)
    assert m and re.search(r"@sha256:[0-9a-f]{64}$", m.group(1))


def test_toolchains_come_from_the_repo_installer_and_no_distro_compiler():
    text = CF.read_text()
    assert "eval-host.sh setup --prefix" in text
    for pkg in ("golang", "rustc", "cargo", "python3 ", "zig"):
        assert not re.search(r"apt-get install[^;]*\b" + re.escape(pkg), text), pkg
    assert "OPENBEAST_EVAL_NO_PROVISION=1" in text
    assert re.search(r"^USER eval$", text, re.M), "the harness runs as a non-root user"


def test_tag_is_stable_and_follows_the_pins():
    a = _run(["tag"]).stdout.strip()
    b = _run(["tag"]).stdout.strip()
    assert a == b and re.fullmatch(r"openbeast-eval-host:[0-9a-f]{12}", a)
    assert _run(["tag"], {"OPENBEAST_EVAL_IMAGE": "x:y"}).stdout.strip() == "x:y"


def test_run_passes_key_names_never_values_and_loosens_nothing(fake_docker):
    docker, log = fake_docker
    secret = "sk-not-a-real-key-0123456789"
    r = _run(["run", "--pass", "MY_TOKEN", "--", "python3", "-V"],
             {"OPENBEAST_SPARK_API_KEY": secret, "MY_TOKEN": secret}, docker)
    assert r.returncode == 0, r.stderr
    runs = [ln for ln in log.read_text().splitlines() if ln.startswith("run ")]
    assert len(runs) == 1
    argv = runs[0]
    assert secret not in argv and secret not in r.stdout + r.stderr
    assert "-e OPENBEAST_SPARK_API_KEY" in argv and "-e MY_TOKEN" in argv
    for need in ("--network host", "--init", "--cap-drop ALL",
                 "--security-opt no-new-privileges", f"-v {ROOT.resolve()}:{ROOT.resolve()}"):
        assert need in argv, need
    for bad in ("--privileged", "seccomp=unconfined", "apparmor=unconfined", "--cap-add",
                "--pid host", "--userns host", "--user root", "docker.sock"):
        assert bad not in argv, bad
    assert argv.endswith("/opt/openbeast-eval/venv/bin/python -V")   # python3 maps to the eval venv


def test_bare_python_runs_the_eval_venv(fake_docker):
    docker, log = fake_docker
    r = _run(["run", "--", "python", "evals/profile.py", "--help"], docker=docker)
    assert r.returncode == 0, r.stderr
    argv = [ln for ln in log.read_text().splitlines() if ln.startswith("run ")][-1]
    assert argv.endswith("/opt/openbeast-eval/venv/bin/python evals/profile.py --help")


def test_pass_takes_a_name_only(fake_docker):
    docker, _log = fake_docker
    r = _run(["run", "--pass", "A=b", "--", "true"], docker=docker)
    assert r.returncode != 0 and "NAME" in r.stderr


def test_load_refuses_a_sha256_mismatch(tmp_path, fake_docker):
    docker, log = fake_docker
    f = tmp_path / "img.tar.gz"
    f.write_bytes(b"not an image")
    (tmp_path / "img.tar.gz.sha256").write_text("0" * 64 + "  img.tar.gz\n")
    r = _run(["load", str(f)], docker=docker)
    assert r.returncode != 0 and "SHA256 MISMATCH" in r.stderr
    assert not any(ln.startswith("load") for ln in log.read_text().splitlines())


def test_the_serving_basalt_build_is_mounted_read_only_for_provenance(tmp_path):
    """evals/run_eval.py records which Basalt build served (review of #439); inside the
    container it reads the build the one running Basalt container mounts, read-only."""
    build = tmp_path / "basalt-v0.7.3+pr632-0123456789ab"
    build.mkdir()
    (build / "OPENBEAST_BUILD").write_text("VERSION=v0.7.3\n")
    log = tmp_path / "argv.log"
    d = tmp_path / "docker"
    d.write_text(f"""#!/bin/sh
printf '%s\\n' "$*" >> {log}
case "$1" in
  ps) cat {tmp_path}/names 2>/dev/null ;;
  inspect) echo {build} ;;
esac
exit 0
""")
    d.chmod(0o755)
    mount = f"-v {build}:/run/openbeast-basalt-build:ro -e OPENBEAST_BASALT_BUILD_DIR=/run/openbeast-basalt-build"
    r = _run(["run", "--", "true"], docker=d)                      # no Basalt container: nothing added
    assert r.returncode == 0, r.stderr
    assert "openbeast-basalt-build" not in [ln for ln in log.read_text().splitlines() if ln.startswith("run ")][-1]
    (tmp_path / "names").write_text("openbeast-engine-basalt-0123\n")
    r = _run(["run", "--", "true"], docker=d)
    assert mount in [ln for ln in log.read_text().splitlines() if ln.startswith("run ")][-1]
    (tmp_path / "names").write_text("a\nb\n")                    # two: which one serves is unknown
    r = _run(["run", "--", "true"], docker=d)
    assert "openbeast-basalt-build" not in [ln for ln in log.read_text().splitlines() if ln.startswith("run ")][-1]


def test_help_is_the_header():
    r = _run(["--help"])
    assert r.returncode == 0 and "eval-host-container" in r.stdout and "OFFLINE" in r.stdout


@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck not installed")
def test_shellcheck_clean():
    r = subprocess.run(["shellcheck", "-x", "-P", "SCRIPTDIR", str(SCRIPT)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


# --- the foreign-harness container (xh) --------------------------------------------
def _xh(tmp_path, extra=(), env=None):
    (tmp_path / "hroot").mkdir(exist_ok=True)
    (tmp_path / "out").mkdir(exist_ok=True)
    r = _run(["xh-args", "--harness-root", str(tmp_path / "hroot"), "--out", str(tmp_path / "out"),
              *extra, "--", "python3", "-u", "evals/xharness/drive.py"], env, None)
    return r, r.stdout.splitlines()


def _mounts(argv):
    return [argv[i + 1] for i, x in enumerate(argv) if x == "-v"]


def test_xh_mounts_only_what_the_arm_needs_and_caps_memory(tmp_path):
    """docs/reports/LEFT-OFF-2026-12-20.md section 4: the weekend's rig XH container mounted
    the run tree read-write with no memory cap (host OOMs at 122 GB, 65 and 120 GB)."""
    r, argv = _xh(tmp_path, ["--network", "none"])
    assert r.returncode == 0, r.stderr
    repo = str(ROOT.resolve())
    hroot, out = str((tmp_path / "hroot").resolve()), str((tmp_path / "out").resolve())
    m = _mounts(argv)
    assert f"{repo}:{repo}:ro" in m                    # the grader reads it; nobody writes it
    assert f"{hroot}:{hroot}:ro" in m                  # a harness never rewrites its own install
    assert f"{out}:{out}" in m                         # the one writable host dir
    others = [x for x in m if x not in (f"{repo}:{repo}:ro", f"{hroot}:{hroot}:ro", f"{out}:{out}")]
    assert all(x.endswith(":ro") and ".git" in x for x in others), others   # a worktree's git dir only
    joined = " ".join(argv)
    for need in ("--network none", "--memory 48g", "--memory-swap 48g", "--pids-limit 8192",
                 "--cap-drop ALL", "--security-opt no-new-privileges", "--init",
                 "--label openbeast.eval-host=1"):
        assert need in joined, need
    for bad in ("--privileged", "unconfined", "--cap-add", "--pid host", "docker.sock",
                "openbeast-basalt-build", "--memory-swap -1"):
        assert bad not in joined, bad
    assert argv[-3:] == ["/opt/openbeast-eval/venv/bin/python", "-u", "evals/xharness/drive.py"]


def test_xh_memory_and_pids_follow_the_environment_and_are_checked(tmp_path):
    r, argv = _xh(tmp_path, env={"OPENBEAST_XH_MEMORY": "64g", "OPENBEAST_XH_PIDS": "4096"})
    j = " ".join(argv)
    assert "--memory 64g" in j and "--memory-swap 64g" in j and "--pids-limit 4096" in j
    assert "--network host" in j                        # the default
    r, _ = _xh(tmp_path, env={"OPENBEAST_XH_MEMORY": "unlimited"})
    assert r.returncode != 0 and "OPENBEAST_XH_MEMORY" in r.stderr


def test_xh_refuses_dirs_inside_the_checkout_and_odd_mounts(tmp_path):
    (tmp_path / "hroot").mkdir()
    r = _run(["xh-args", "--harness-root", str(tmp_path / "hroot"), "--out", str(ROOT / "evals"),
              "--", "true"])
    assert r.returncode != 0 and "outside the checkout" in r.stderr
    r = _run(["xh-args", "--harness-root", str(ROOT / "evals"), "--out", str(tmp_path), "--", "true"])
    assert r.returncode != 0 and "outside the checkout" in r.stderr
    r, _ = _xh(tmp_path, ["--mount", "relative:/x"])
    assert r.returncode != 0 and "--mount" in r.stderr
    r, argv = _xh(tmp_path, ["--mount", "/srv/sock:/srv/sock"])
    assert r.returncode == 0 and "/srv/sock:/srv/sock" in _mounts(argv)


def test_xh_refuses_a_read_write_mount_that_reexposes_the_checkout(tmp_path):
    """U066-28: a read-write --mount (or --out) that is the checkout, inside it, above it
    or the git common dir would undo the :ro checkout mount. Read-only is fine."""
    repo = ROOT.resolve()
    bad = [f"{repo}:/w", f"{repo / 'evals'}:/w", f"{repo.parent}:/w"]
    link = tmp_path / "via-link"
    link.symlink_to(repo)
    bad.append(f"{link}:/w")                              # resolved with cd -P first
    leaf = tmp_path / "leaf-link"
    leaf.symlink_to(repo / "evals" / "README.md")
    bad.append(f"{leaf}:/w")                              # a symlinked file too
    common = subprocess.run(["git", "-C", str(repo), "rev-parse", "--path-format=absolute",
                             "--git-common-dir"], capture_output=True, text=True).stdout.strip()
    if common and Path(common).is_dir():
        bad.append(f"{Path(common).resolve()}:/g")
    for m in bad:
        r, _ = _xh(tmp_path, ["--mount", m])
        assert r.returncode != 0 and "read-only (:ro)" in r.stderr, (m, r.stderr)
        r, argv = _xh(tmp_path, ["--mount", m + ":ro"])
        assert r.returncode == 0 and m + ":ro" in _mounts(argv), (m, r.stderr)
    for m in (f"{repo}/../x:/w", "/srv/a:/w/.."):
        r, _ = _xh(tmp_path, ["--mount", m])
        assert r.returncode != 0 and ". or .." in r.stderr, m
    (tmp_path / "hroot").mkdir(exist_ok=True)
    r = _run(["xh-args", "--harness-root", str(tmp_path / "hroot"), "--out", str(repo.parent),
              "--", "true"])
    assert r.returncode != 0 and "--out" in r.stderr


def _mini_checkout(tmp_path) -> Path:
    """A checkout holding only the wrapper (OPENBEAST_EVAL_IMAGE skips the tag hash)."""
    repo = tmp_path / "repo"
    (repo / "scripts" / "lib").mkdir(parents=True)
    shutil.copy(SCRIPT, repo / "scripts" / SCRIPT.name)
    shutil.copy(ROOT / "scripts" / "lib" / "usage.sh", repo / "scripts" / "lib" / "usage.sh")
    return repo.resolve()


def test_run_hides_the_stack_secrets_but_not_the_eval_lock(tmp_path, fake_docker):
    """X03-2: `run` mounts the checkout read-write, so openbeast.conf and the .run/
    credentials would be readable by a measured agent. Each gets /dev/null bound
    read-only over it; the rest of .run (eval-arm.lock, which the host's den reads)
    stays visible, and .run itself is never covered."""
    docker, log = fake_docker
    repo = _mini_checkout(tmp_path)
    secrets = ["openbeast.conf", ".env", ".env.local", ".run/edge-local.token",
               ".run/chat-local.token", ".run/artifact-raw.key", ".run/tool-audit.key",
               ".run/den/opencode.password", "alt-run/hydra-local.token"]
    plain = [".run/eval-arm.lock", ".run/stack.log", ".run/clients.json", "alt-run/eval-arm.lock"]
    for rel in secrets + plain:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text("s3cret\n")
    r = subprocess.run([BASH, str(repo / "scripts" / SCRIPT.name), "run", "--", "true"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60,
                       env={**{k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")},
                            "DOCKER": str(docker), "OPENBEAST_EVAL_IMAGE": "x:y",
                            "OPENBEAST_RUN_DIR": str(repo / "alt-run")})
    assert r.returncode == 0, r.stderr
    argv = [ln for ln in log.read_text().splitlines() if ln.startswith("run ")][-1]
    for rel in secrets:
        assert f"-v /dev/null:{repo / rel}:ro" in argv, rel
    for rel in plain:
        assert str(repo / rel) not in argv, rel
    assert f"{repo}/.run " not in argv + " " and "tmpfs" not in argv
    assert f"-v {repo}:{repo}" in argv


def test_run_without_secrets_adds_no_overlay(tmp_path, fake_docker):
    docker, log = fake_docker
    repo = _mini_checkout(tmp_path)
    r = subprocess.run([BASH, str(repo / "scripts" / SCRIPT.name), "run", "--", "true"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60,
                       env={**os.environ, "DOCKER": str(docker), "OPENBEAST_EVAL_IMAGE": "x:y"})
    assert r.returncode == 0, r.stderr
    assert "/dev/null" not in log.read_text()


PROBE = ROOT / "evals" / "host" / "probe.py"


def test_probe_missing_prefix_is_a_fail_line_not_a_traceback(tmp_path):
    """U037-17: outside the image (or with a wrong OPENBEAST_EVAL_PREFIX) the
    probe reports the prefix and exits 1."""
    missing = tmp_path / "no-such-prefix"
    r = subprocess.run([sys.executable, str(PROBE)], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "OPENBEAST_EVAL_PREFIX": str(missing)},
                       stdin=subprocess.DEVNULL, check=False)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "Traceback" not in r.stderr
    assert f"FAIL  prefix exists: {missing}" in r.stdout
    assert "probe: 1 FAILED: prefix exists" in r.stdout


def test_probe_confine_covers_shared_tmp_shm_and_unix_sockets():
    """U037-16: the confine probe asserts no write to /tmp or /dev/shm outside
    the solution's dir and no abstract AF_UNIX connect; a pathname AF_UNIX
    connect is reported as the by-design 'allowed', with no daemon socket to reach."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("eval_host_probe", PROBE)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    assert {"write_tmp": "denied", "write_shm": "denied", "unix_abstract": "denied"}.items() \
        <= probe.WANT.items()
    assert probe.INFO == {"unix_path": "allowed"}
    for k in (*probe.WANT, *probe.INFO):
        assert f't("{k}"' in probe.SOL
    assert "/var/run/docker.sock" in probe.DAEMON_SOCKETS


def _landlock_abi() -> int:
    import importlib
    import sys as _s
    _s.path.insert(0, str(ROOT / "evals"))
    try:
        return importlib.import_module("vlib")._landlock_abi()
    except Exception:       # noqa: BLE001 - not Linux, or no landlock
        return 0


@pytest.mark.skipif(not sys.platform.startswith("linux") or _landlock_abi() < 6,
                    reason="needs Linux landlock ABI >= 6 (the eval host's kernel)")
def test_probe_confine_runs_green_on_a_landlock_host(capsys):
    """The confine lines themselves, on a host that has the harness's sandbox:
    every WANT line ok, and the probe cleans up after itself."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("eval_host_probe_run", PROBE)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    probe.BAD.clear()
    probe.confine()
    out = capsys.readouterr().out
    assert probe.BAD == [], out
    assert "info  confine unix_path:" in out
    tag = str(os.getpid())
    assert not os.path.exists(f"/tmp/probe-confine-{tag}")
    assert not os.path.exists(f"/dev/shm/probe-confine-{tag}")
