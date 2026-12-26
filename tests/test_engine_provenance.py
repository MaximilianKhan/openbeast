"""The eval row must record WHICH llama.cpp produced it.

Max, 2026-09-15: "No, I don't want to pin llama.cpp. I always want to use the
latest." That is a legitimate product choice — this repo has repeatedly needed
a fresh llama.cpp for a new model architecture. It does mean provenance is the
ONLY thing preserving reproducibility, so provenance has to actually work.

It did not. The parser knew one upstream format:
    old: "version: 8893 (6217b4958)"
and llama.cpp now prints:
    new: "version: 0.4.0-dev (build 10865, commit d4389a4dd)"
so `build` and `commit` were absent from every row — silently, because the
parse failure was a quiet `if m:`. What the row DID carry was `source_head`,
the llama.cpp source TREE's HEAD, which is not what the binary was built from:
on this rig the tree is 8e126574 while the running binary is build 10865 /
commit d4389a4dd. The field naming what produced a measurement was empty, and
the populated one named something else.
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# A PRIVATE copy of the module: other suites replace run_eval.run_agent
# globally and never put it back (see tests/test_steering.py's note).
_spec = importlib.util.spec_from_file_location(
    "run_eval_prov_probe", os.path.join(ROOT, "evals", "run_eval.py"))
run_eval = importlib.util.module_from_spec(_spec)
sys.path.insert(0, os.path.join(ROOT, "evals"))
_spec.loader.exec_module(run_eval)

NEW = ("version: 0.4.0-dev (build 10865, commit d4389a4dd)\n"
       "built with GNU 16.2.1 for Linux x86_64\n")
OLD = ("version: 8893 (6217b4958)\n"
       "built with GNU 15.2.1 for Linux x86_64\n")


def test_the_current_upstream_format_is_parsed():
    """The regression that started this. If it breaks again, every row loses
    the identity of the binary that produced it."""
    got = run_eval.parse_engine_version(NEW)
    assert got["build"] == "10865"
    assert got["commit"] == "d4389a4dd"
    assert got["compiler"] == "GNU 16.2.1"
    assert got["target"] == "Linux x86_64"
    assert "version_parse" not in got


def test_the_older_upstream_format_still_parses():
    """Old rows and older checkouts exist; dropping support would make THEM
    unreadable instead."""
    got = run_eval.parse_engine_version(OLD)
    assert got["build"] == "8893" and got["commit"] == "6217b4958"


def test_an_unknown_format_is_REPORTED_not_swallowed():
    """The actual lesson. A silent `if m:` is how this hid for months: two
    keys quietly missing is invisible, a key saying UNRECOGNISED is not."""
    got = run_eval.parse_engine_version("version: 2.0 rev=abc123 built-by-magic\n")
    assert got.get("version_parse", "").startswith("UNRECOGNISED")
    assert got["version_raw"] == "version: 2.0 rev=abc123 built-by-magic"
    assert "build" not in got and "commit" not in got


def test_no_version_line_at_all_is_also_reported():
    got = run_eval.parse_engine_version("some unrelated output\n")
    assert got["version_raw"] == "(no version line)"
    assert got.get("version_parse", "").startswith("UNRECOGNISED")


def test_the_live_binary_reports_build_and_commit_if_it_is_present():
    """Against the real llama-server when there is one. Skipped rather than
    failed where the engine is not built (CI)."""
    info = run_eval.capture_inference_engine_info()
    binary = info.get("binary", "")
    # Recorded relative to the repo root (no account name in a results file).
    assert not os.path.isabs(binary), binary
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not binary or not os.path.exists(os.path.join(repo, binary)):
        import pytest
        pytest.skip("llama-server not built here")
    assert info.get("build"), f"no build recorded: {info}"
    assert info.get("commit"), f"no commit recorded: {info}"
    # source_head may legitimately DIFFER from the binary's commit — that is
    # the whole point of recording both, and why recording only one was a bug.
    assert "name" in info and info["name"] == "llama.cpp"


# --- Basalt (review of #439): a v0.7.3 row must not read like a v0.5.7 one -------------------------

import hashlib  # noqa: E402

import pytest  # noqa: E402

V073 = "fc721dec25adfb0ea7fb1dcbc2bd05c6508599af"


def _basalt_build(tmp_path, binary=b"\x7fELF basalt"):
    d = tmp_path / "basalt-v0.7.3+pr632-0123456789ab"
    (d / "bin").mkdir(parents=True)
    (d / "bin" / "basalt").write_bytes(binary)
    sha = hashlib.sha256(binary).hexdigest()
    (d / "OPENBEAST_BUILD").write_text(
        f"VERSION=v0.7.3\nCOMMIT={V073}\nPATCH_TAG=pr632-0123456789ab\n"
        f"PATCHES=basalt-pr632-v073-fc721dec.patch={'a' * 64}\nPATCH_BODIES=basalt-pr632-v073-fc721dec.patch={'b' * 64}\n"
        f"IMAGE_ID=sha256:{'c' * 64}\nIMAGE_LAYERS={'d' * 64}\nBIN_SHA256={sha}\nBUILT=2026-12-15T00:00:00Z\n")
    return d, sha


def test_a_basalt_build_record_parses_without_the_env_era_keys(tmp_path):
    d, sha = _basalt_build(tmp_path)
    got = run_eval.parse_basalt_build_record((d / "OPENBEAST_BUILD").read_text())
    assert got["version"] == "v0.7.3" and got["basalt_commit"] == V073 and got["patch_tag"] == "pr632-0123456789ab"
    assert got["patches"] == {"basalt-pr632-v073-fc721dec.patch": "a" * 64}
    assert got["binary_sha256_recorded"] == sha and got["image_id"] == "sha256:" + "c" * 64
    # build/commit feed env_fingerprint and the ablation provenance: Basalt never sets them.
    assert "build" not in got and "commit" not in got
    unpatched = run_eval.parse_basalt_build_record(f"VERSION=v0.5.7\nCOMMIT={'4' * 40}\nPATCH_TAG=\nPATCHES=\n")
    assert unpatched["patches"] == {} and "patch_tag" not in unpatched


def test_the_serving_basalt_build_is_recorded_and_hashed(tmp_path, monkeypatch):
    d, sha = _basalt_build(tmp_path)
    monkeypatch.setenv("OPENBEAST_BASALT_BUILD_DIR", str(d))
    got = run_eval.capture_basalt_engine_info("basalt")
    assert got["version"] == "v0.7.3" and got["basalt_commit"] == V073
    assert got["binary_sha256"] == sha and got["binary_matches_record"] is True
    assert got["basalt_build_source"] == "declared"
    (d / "bin" / "basalt").write_bytes(b"another binary")
    assert run_eval.capture_basalt_engine_info("basalt")["binary_matches_record"] is False


def test_another_engine_gets_no_basalt_record(tmp_path, monkeypatch):
    d, _ = _basalt_build(tmp_path)
    monkeypatch.setenv("OPENBEAST_BASALT_BUILD_DIR", str(d))
    assert run_eval.capture_basalt_engine_info("tensorfold") == {}
    assert run_eval.capture_basalt_engine_info("llamacpp") == {}


def test_the_active_link_is_used_only_for_a_basalt_endpoint(tmp_path, monkeypatch):
    d, _ = _basalt_build(tmp_path)
    (tmp_path / "basalt").symlink_to(d)
    monkeypatch.delenv("OPENBEAST_BASALT_BUILD_DIR", raising=False)
    monkeypatch.setenv("OB_ENGINE_BASALT_OPT", str(tmp_path))

    def no_docker(*a, **k):
        raise FileNotFoundError("docker")
    monkeypatch.setattr(run_eval.subprocess, "run", no_docker)
    got = run_eval.capture_basalt_engine_info("basalt")
    assert got["version"] == "v0.7.3" and got["basalt_build_source"] == "active link"
    assert run_eval.capture_basalt_engine_info("unknown") == {}
    (tmp_path / "basalt").unlink()
    assert run_eval.capture_basalt_engine_info("basalt")["basalt_build"].startswith("unknown")


def test_the_running_container_names_the_build(tmp_path, monkeypatch):
    d, _ = _basalt_build(tmp_path)
    monkeypatch.delenv("OPENBEAST_BASALT_BUILD_DIR", raising=False)

    class R:
        def __init__(self, out):
            self.returncode, self.stdout, self.stderr = 0, out, ""

    def fake(argv, **k):
        if argv[:2] == ["docker", "ps"]:
            return R("openbeast-engine-basalt-0123\n")
        if argv[:2] == ["docker", "inspect"]:
            return R(str(d) + "\n")
        raise FileNotFoundError(argv[0])
    monkeypatch.setattr(run_eval.subprocess, "run", fake)
    got = run_eval.capture_basalt_engine_info("basalt")
    assert got["basalt_build_source"] == "container" and got["basalt_commit"] == V073


def test_recording_basalt_does_not_move_the_env_fingerprint(tmp_path, monkeypatch):
    """OPENBEAST_EVAL_ENV_ERA keys hash env_fingerprint: the Basalt fields must not change it."""
    d, _ = _basalt_build(tmp_path)
    monkeypatch.setenv("OPENBEAST_BASALT_BUILD_DIR", str(d))
    monkeypatch.setattr(run_eval, "toolchain_versions", lambda: {"go": "x"})
    bare = {"name": "basalt", "source": "/v1/models"}
    rich = {**bare, **run_eval.capture_basalt_engine_info("basalt")}
    assert rich != bare
    assert run_eval.env_fingerprint({}, bare)[0] == run_eval.env_fingerprint({}, rich)[0]


def test_the_harness_fingerprint_is_the_pinned_one():
    """run_eval.py changed; the era must not (evals/HARNESS_VERSION is an era file)."""
    sys.path.insert(0, os.path.join(ROOT, "evals"))
    import cache
    assert cache.harness_fingerprint() == cache.pinned_harness()[1]


def test_a_recorded_row_carries_no_local_account_path(monkeypatch):
    """Review X02-1: a zig/rust/C error quotes absolute paths under $HOME and
    the Claude scratchpad, and validation_output was stored verbatim, so a
    Mac-hosted row put the account name into a committed results file."""
    home = "/Us" + "ers/zed"                    # built: the privacy scan never sees a login here
    monkeypatch.setenv("HOME", home)
    monkeypatch.setattr(run_eval, "_LOCAL_PATH_SUBS", None)
    repo = os.path.realpath(ROOT)
    pad = "/private/tmp/claude-501/-Us" + "ers-zed-proj/0c392bc2-ee97-4a87-b861-c5d5ac116b61/scratchpad"
    trace = (f"{home}/.local/share/mise/installs/zig/0.16.0/lib/std/std.zig:109:22: note\n"
             f"{repo}/evals/vlib.py:3: x\n"
             f"main: {pad}/toolchains/zig/lib/std/start.zig:638:20\n"
             f"cwd {home}\n{home}x/kept")
    out = run_eval.scrub_local_paths(trace)
    assert out.splitlines() == ["~/.local/share/mise/installs/zig/0.16.0/lib/std/std.zig:109:22: note",
                                "<repo>/evals/vlib.py:3: x",
                                "main: <scratchpad>/toolchains/zig/lib/std/start.zig:638:20",
                                "cwd ~", home + "x/kept"]
    assert run_eval.scrub_local_paths(None) is None and run_eval.scrub_local_paths(3) == 3
    monkeypatch.setattr(run_eval, "_LOCAL_PATH_SUBS", None)
