"""beast-den's offline install of tmux and xterm.js from the ark (D10):
scripts/den/install_deps.py, its pins (scripts/den/deps.lock.json) and its
shell entry (scripts/den/install-deps.sh). docs/BEAST_DEN_DEPS.md.

The verification logic is the load-bearing part: nothing is opened before its
sha256 matches the pin, an ark drive whose ark.lock disagrees is refused, and
extraction refuses paths and links that leave the tree. Synthetic tarballs
with synthetic pins drive it here; the real pins are checked against the ark
catalog and VENDOR.lock. Two checks use the real tarballs, both named by
the pins (never a hardcoded version), so a pin bump keeps them meaningful:
the xterm.js vendor tree re-derives when OB_DEN_DEPS_SRC names a folder
holding the pinned xterm tarballs, and a real tmux build (minutes of CPU)
runs only when OB_DEN_DEPS_BUILD=1 is set too and that folder holds the
three pinned source tarballs (libevent, ncurses, tmux).
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
MOD = REPO / "scripts" / "den" / "install_deps.py"
SH = REPO / "scripts" / "den" / "install-deps.sh"
PINS = REPO / "scripts" / "den" / "deps.lock.json"
VENDOR = REPO / "agents" / "chat_ui" / "vendor" / "xterm"

sys.dont_write_bytecode = True
_spec = importlib.util.spec_from_file_location("den_install_deps", MOD)
dd = importlib.util.module_from_spec(_spec)
sys.modules["den_install_deps"] = dd
_spec.loader.exec_module(dd)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def make_tgz(path: Path, members: dict, links: dict | None = None) -> bytes:
    """members: name -> bytes; links: name -> symlink target."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in members.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            ti.mode = 0o644
            tf.addfile(ti, io.BytesIO(data))
        for name, target in (links or {}).items():
            ti = tarfile.TarInfo(name)
            ti.type = tarfile.SYMTYPE
            ti.linkname = target
            tf.addfile(ti)
    raw = buf.getvalue()
    path.write_bytes(raw)
    return raw


@pytest.fixture
def world(tmp_path):
    """A flat source folder with fake tmux-trio tarballs and pins for them."""
    src = tmp_path / "src"
    src.mkdir()
    pins = {}
    for name, ver, top in (("libevent", "2.1.13", "libevent-2.1.13-stable"),
                           ("ncurses", "6.6", "ncurses-6.6"), ("tmux", "3.8", "tmux-3.8")):
        fn = f"{top}.tar.gz"
        raw = make_tgz(src / fn, {f"{top}/configure": b"#!/bin/sh\nexit 0\n", f"{top}/README": name.encode()})
        pins[name] = {"name": name, "version": ver, "file": fn, "sha256": sha(raw), "topdir": top}
    return src, pins


# ── the real pins ────────────────────────────────────────────────────────────
def test_pins_load_and_are_well_formed():
    pins = dd.load_pins()
    assert set(pins) == {"libevent", "ncurses", "tmux", "xterm-js", "xterm-addon-fit"}
    for p in pins.values():
        assert re.fullmatch(r"[0-9a-f]{64}", p["sha256"])


def test_pins_agree_with_the_ark_catalog():
    text = (REPO / "agents" / "ark" / "catalog.toml").read_text()
    pins = dd.load_pins()
    for name, p in pins.items():
        block = re.search(r'\[\[entry\]\]\nname = "%s"\n(.*?)\n\[\[artifact\]\]\nentry = "%s"\n(.*?)(?:\n\n|\Z)'
                          % (re.escape(name), re.escape(name)), text, re.S)
        assert block, name
        entry, art = block.group(1), block.group(2)
        assert f'version = "{p["version"]}"' in entry, name
        m = re.search(r'sha256 = "([0-9a-f]*)"', art)
        if name == "ncurses":
            # TOFU in the catalog; the pin is the cross-check the catalog names.
            assert m.group(1) == ""
            assert p["sha256"] in entry
        else:
            assert m.group(1) == p["sha256"], name
        url = re.search(r'url = "([^"]+)"', art).group(1)
        assert url.rsplit("/", 1)[-1].replace("{version}", p["version"]) == p["file"], name


def test_pins_agree_with_vendor_lock():
    lock = json.loads((VENDOR / "VENDOR.lock").read_text())
    pins = dd.load_pins()
    by_vendor = {p["vendor"]: p for p in pins.values() if p.get("vendor")}
    assert {pkg["name"] for pkg in lock["packages"]} == set(by_vendor)
    for pkg in lock["packages"]:
        p = by_vendor[pkg["name"]]
        assert pkg["tarball_sha256"] == p["sha256"] and pkg["version"] == p["version"]
        assert pkg["tarball"].rsplit("/", 1)[-1] == p["file"]


def test_bad_pins_file_refused(tmp_path):
    bad = tmp_path / "p.json"
    bad.write_text(json.dumps({"packages": [{"name": "x", "version": "1", "file": "../x.tgz",
                                             "sha256": "0" * 64}]}))
    with pytest.raises(dd.DepsError):
        dd.load_pins(str(bad))
    bad.write_text(json.dumps({"packages": [{"name": "x", "version": "1", "file": "x.tgz",
                                             "sha256": "ABC"}]}))
    with pytest.raises(dd.DepsError):
        dd.load_pins(str(bad))


# ── verification ─────────────────────────────────────────────────────────────
def test_verify_flat_folder(world):
    src, pins = world
    got = dd.verify(str(src), dd.TMUX_PARTS, pins)
    assert set(got) == set(dd.TMUX_PARTS)


def test_verify_ark_layout_and_lock(tmp_path, world):
    flat, pins = world
    drive = tmp_path / "drive"
    lock = {"schema": 1, "items": {}}
    for n, p in pins.items():
        d = drive / "files" / n / dd.slug(p["version"]) / "any"
        d.mkdir(parents=True)
        shutil.copy(flat / p["file"], d / p["file"])
        rel = f"files/{n}/{p['version']}/any/{p['file']}"
        lock["items"][f"file:{n}"] = {"files": [{"path": rel, "sha256": p["sha256"]}]}
    (drive / "ark.lock").write_text(json.dumps(lock))
    got = dd.verify(str(drive), dd.TMUX_PARTS, pins)
    assert "/files/tmux/3.8/any/" in got["tmux"]
    # the drive's lock disagrees with the pin → refused, even though the file
    # itself matches the pin
    lock["items"]["file:tmux"]["files"][0]["sha256"] = "f" * 64
    (drive / "ark.lock").write_text(json.dumps(lock))
    with pytest.raises(dd.DepsError, match="disagree"):
        dd.verify(str(drive), ("tmux",), pins)
    (drive / "ark.lock").write_text("{not json")
    with pytest.raises(dd.DepsError, match="ark lock"):
        dd.verify(str(drive), ("tmux",), pins)


def test_verify_notes_a_tarball_the_ark_lock_does_not_list(tmp_path, world, capsys):
    """The pin still proves the bytes, so it is a note, not a refusal."""
    src, pins = world
    (src / "ark.lock").write_text(json.dumps({"schema": 1, "items": {}}))
    assert dd.verify_one(str(src), pins["tmux"]).endswith(pins["tmux"]["file"])
    assert "not listed in" in capsys.readouterr().out
    (src / "ark.lock").unlink()
    dd.verify_one(str(src), pins["tmux"])
    assert "not listed in" not in capsys.readouterr().out


def test_verify_refuses_a_corrupt_tarball(world):
    src, pins = world
    p = src / pins["tmux"]["file"]
    p.write_bytes(p.read_bytes() + b"x")
    with pytest.raises(dd.DepsError, match="CORRUPT"):
        dd.verify(str(src), ("tmux",), pins)


def test_verify_reports_every_missing_part(world):
    src, pins = world
    (src / pins["tmux"]["file"]).unlink()
    (src / pins["ncurses"]["file"]).unlink()
    with pytest.raises(dd.DepsError) as e:
        dd.verify(str(src), dd.TMUX_PARTS, pins)
    assert "tmux" in str(e.value) and "ncurses" in str(e.value)
    assert "ark.sh fetch" in str(e.value)


def test_verify_picks_the_matching_copy(world, tmp_path):
    """A stale copy elsewhere on the stick does not hide a good one."""
    src, pins = world
    sub = src / "old"
    sub.mkdir()
    (sub / pins["tmux"]["file"]).write_bytes(b"stale")
    assert dd.verify_one(str(src), pins["tmux"]).endswith(pins["tmux"]["file"])


def test_nothing_is_extracted_before_verification(world, tmp_path, monkeypatch):
    src, pins = world
    (src / pins["tmux"]["file"]).write_bytes(b"tampered")
    opened = []
    monkeypatch.setattr(dd, "safe_extract", lambda *a, **k: opened.append(a))
    with pytest.raises(dd.DepsError):
        dd.build_tmux(str(src), str(tmp_path / "opt"), str(tmp_path / "bin"), 1, False, False,
                      pins, "linux", "aarch64", workdir=str(tmp_path / "w"))
    assert opened == []
    assert not (tmp_path / "opt").exists()


# ── extraction ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", ["/etc/passwd", "tmux-3.8/../../evil", "other-top/file",
                                  "./evil", "./other-top/file", "."])
def test_extract_refuses_escaping_paths(tmp_path, name):
    tb = tmp_path / "t.tgz"
    make_tgz(tb, {"tmux-3.8/ok": b"1", name: b"2"})
    with pytest.raises(dd.DepsError):
        dd.safe_extract(str(tb), str(tmp_path / "out"), "tmux-3.8")
    assert not (tmp_path / "out" / "tmux-3.8" / "ok").exists()     # all or nothing


@pytest.mark.parametrize("target", ["/etc/passwd", "../../../outside"])
def test_extract_refuses_links_leaving_the_tree(tmp_path, target):
    tb = tmp_path / "t.tgz"
    make_tgz(tb, {"tmux-3.8/ok": b"1"}, links={"tmux-3.8/link": target})
    with pytest.raises(dd.DepsError, match="leaves the tree"):
        dd.safe_extract(str(tb), str(tmp_path / "out"), "tmux-3.8")


def test_extract_allows_dot_slash_members_under_the_topdir(tmp_path):
    """GNU tar's `tar czf x.tgz ./tmux-3.8` writes "./" and "./tmux-3.8/…"."""
    tb = tmp_path / "t.tgz"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for d in ("./", "./tmux-3.8"):
            ti = tarfile.TarInfo(d)
            ti.type = tarfile.DIRTYPE
            ti.mode = 0o755
            tf.addfile(ti)
        ti = tarfile.TarInfo("./tmux-3.8/ok")
        ti.size = 1
        tf.addfile(ti, io.BytesIO(b"1"))
    tb.write_bytes(buf.getvalue())
    root = dd.safe_extract(str(tb), str(tmp_path / "out"), "tmux-3.8")
    assert (Path(root) / "ok").read_bytes() == b"1"


def test_extract_allows_links_inside_the_tree(tmp_path):
    tb = tmp_path / "t.tgz"
    make_tgz(tb, {"tmux-3.8/a/real": b"1"}, links={"tmux-3.8/b": "a/real"})
    root = dd.safe_extract(str(tb), str(tmp_path / "out"), "tmux-3.8")
    assert (Path(root) / "a" / "real").read_bytes() == b"1"


# ── the build plan ───────────────────────────────────────────────────────────
def test_build_steps_linux_and_darwin(tmp_path):
    pins = dd.load_pins()
    lin = dd.build_steps(pins, "/opt/x", "/w/src", "linux", 4)
    mac = dd.build_steps(pins, "/opt/x", "/w/src", "darwin", 4)
    assert [s["part"] for s in lin] == ["libevent", "ncurses", "tmux"]
    tm_lin, tm_mac = lin[-1], mac[-1]
    for flag in ("--disable-utf8proc", "--disable-jemalloc"):
        assert flag in tm_mac["cmds"][0] and flag not in tm_lin["cmds"][0]
    assert tm_lin["cmds"][0][1] == "--prefix=/opt/x/tmux-3.8"
    le = lin[0]["cmds"][0]
    assert "--disable-openssl" in le and "--disable-shared" in le
    # macOS: never trust a newer SDK's pipe2/dup3 (weak import, NULL at run time)
    assert "ac_cv_func_pipe2=no" in mac[0]["cmds"][0] and "ac_cv_func_pipe2=no" not in le
    nc = lin[1]["cmds"][0]
    assert "--enable-widec" in nc and "--without-shared" in nc
    assert any(a.startswith("--with-default-terminfo-dir=/opt/x/ncurses-6.6/") for a in nc)
    env = tm_lin["env"]
    assert env["LIBTINFOW_LIBS"].endswith("-lncursesw") and "-levent_core" in env["LIBEVENT_CORE_LIBS"]
    assert all(c[0] in ("./configure", "make") for s in lin for c in s["cmds"])


def test_build_env_drops_proxies_and_stray_flags(monkeypatch):
    monkeypatch.setenv("https_proxy", "http://192.0.2.1:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://192.0.2.1:3128")
    monkeypatch.setenv("LDFLAGS", "-L/usr/local/lib")
    env = dd.build_env({"CPPFLAGS": "-I/ours"})
    assert "https_proxy" not in env and "HTTP_PROXY" not in env
    assert "LDFLAGS" not in env and env["CPPFLAGS"] == "-I/ours" and env["LC_ALL"] == "C"


def test_unsupported_host_refused(world, tmp_path):
    src, pins = world
    with pytest.raises(dd.DepsError, match="not a host"):
        dd.build_tmux(str(src), str(tmp_path), str(tmp_path), 1, False, True, pins, "freebsd", "amd64")


def test_dry_run_runs_nothing(world, tmp_path, monkeypatch):
    src, pins = world
    ran = []
    monkeypatch.setattr(dd.subprocess, "run", lambda *a, **k: ran.append(a))
    assert dd.build_tmux(str(src), str(tmp_path / "opt"), str(tmp_path / "bin"), 2, False, True,
                         pins, "linux", "x86_64") == 0
    assert ran == [] and not (tmp_path / "opt").exists() and not (tmp_path / "bin").exists()


def test_build_with_fake_toolchain(world, tmp_path, monkeypatch):
    """The whole flow, with configure/make replaced by a recorder and a fake
    tmux binary written by 'make install': receipt, link, version check."""
    src, pins = world
    calls, smoke = [], []
    prefix = tmp_path / "opt"

    def fake_run(cmd, cwd=None, env=None, stdout=None, stderr=None, **kw):
        if cmd[-1] == "-V":
            return subprocess.CompletedProcess(cmd, 0, stdout="tmux 3.8\n", stderr="")
        if "-S" in cmd:                       # the smoke test's throwaway server
            smoke.append(cmd[cmd.index("-f") + 2])
            return subprocess.CompletedProcess(cmd, 0, stdout="smoke\n", stderr="")
        calls.append((Path(cwd).name, cmd[0], env.get("LIBEVENT_CORE_LIBS", "")))
        if cmd == ["make", "install"] and Path(cwd).name == "tmux-3.8":
            b = prefix / "tmux-3.8" / "bin"
            b.mkdir(parents=True)
            (b / "tmux").write_text("#!/bin/sh\necho tmux 3.8\n")
            (b / "tmux").chmod(0o755)
        if cmd == ["make", "install"]:
            (prefix / Path(cwd).name.replace("-stable", "")).mkdir(parents=True, exist_ok=True)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(dd.subprocess, "run", fake_run)
    monkeypatch.setattr(dd.shutil, "which", lambda t: "/usr/bin/" + t)
    rc = dd.build_tmux(str(src), str(prefix), str(tmp_path / "bin"), 2, False, False,
                       pins, "linux", "aarch64", workdir=str(tmp_path / "w"))
    assert rc == 0
    assert [c[0] for c in calls] == ["libevent-2.1.13-stable"] * 3 + ["ncurses-6.6"] * 3 + ["tmux-3.8"] * 3
    link = tmp_path / "bin" / "tmux"
    assert link.is_symlink() and os.readlink(link) == str(prefix / "tmux-3.8" / "bin" / "tmux")
    assert smoke == ["new-session", "list-sessions", "kill-server"]
    receipt = json.loads((prefix / "tmux-3.8" / dd.RECEIPT).read_text())
    assert receipt["built_from"]["tmux"]["sha256"] == pins["tmux"]["sha256"]
    # a second run finds the built binary and only relinks
    calls.clear()
    assert dd.build_tmux(str(src), str(prefix), str(tmp_path / "bin"), 2, False, False,
                         pins, "linux", "aarch64") == 0
    assert calls == []


def test_a_binary_that_cannot_start_a_server_fails_the_build(world, tmp_path, monkeypatch):
    """The macOS weak-import crash: it links, reports its version, and
    segfaults on new-session. The build must fail and leave nothing."""
    src, pins = world
    prefix = tmp_path / "opt"

    def fake_run(cmd, cwd=None, **kw):
        if cmd[-1] == "-V":
            return subprocess.CompletedProcess(cmd, 0, stdout="tmux 3.8\n", stderr="")
        if "-S" in cmd:
            return subprocess.CompletedProcess(cmd, -11, stdout="", stderr="")
        if cmd == ["make", "install"]:
            (prefix / Path(cwd).name.replace("-stable", "")).mkdir(parents=True, exist_ok=True)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(dd.subprocess, "run", fake_run)
    monkeypatch.setattr(dd.shutil, "which", lambda t: "/usr/bin/" + t)
    with pytest.raises(dd.DepsError, match="cannot start a server"):
        dd.build_tmux(str(src), str(prefix), str(tmp_path / "bin"), 1, False, False,
                      pins, "darwin", "arm64", workdir=str(tmp_path / "w"))
    assert not any(prefix.iterdir()) and not (tmp_path / "bin" / "tmux").exists()


def test_failed_build_removes_what_it_created(world, tmp_path, monkeypatch):
    src, pins = world
    prefix = tmp_path / "opt"

    def fake_run(cmd, cwd=None, **kw):
        if Path(cwd).name == "ncurses-6.6" and cmd[0] == "make":
            return subprocess.CompletedProcess(cmd, 2)
        if cmd == ["make", "install"]:
            (prefix / Path(cwd).name.replace("-stable", "")).mkdir(parents=True, exist_ok=True)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(dd.subprocess, "run", fake_run)
    monkeypatch.setattr(dd.shutil, "which", lambda t: "/usr/bin/" + t)
    with pytest.raises(dd.DepsError, match="ncurses"):
        dd.build_tmux(str(src), str(prefix), str(tmp_path / "bin"), 1, False, False,
                      pins, "linux", "aarch64", workdir=str(tmp_path / "w"))
    assert not (prefix / "libevent-2.1.13").exists() and not (tmp_path / "bin" / "tmux").exists()


def test_existing_prefix_needs_force(world, tmp_path, monkeypatch):
    src, pins = world
    (tmp_path / "opt" / "libevent-2.1.13").mkdir(parents=True)
    monkeypatch.setattr(dd.shutil, "which", lambda t: "/usr/bin/" + t)
    with pytest.raises(dd.DepsError, match="--force"):
        dd.build_tmux(str(src), str(tmp_path / "opt"), str(tmp_path / "bin"), 1, False, False,
                      pins, "linux", "aarch64", workdir=str(tmp_path / "w"))
    assert (tmp_path / "opt" / "libevent-2.1.13").exists()       # not removed: it was not ours


def test_link_refuses_a_regular_file(tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "tmux").write_text("someone else's")
    with pytest.raises(dd.DepsError, match="regular file"):
        dd.link_tmux("/x/tmux", str(tmp_path / "bin"), force=False)
    assert dd.link_tmux("/x/tmux", str(tmp_path / "bin"), force=True).endswith("tmux")


def test_missing_build_tools(world, tmp_path, monkeypatch):
    src, pins = world
    monkeypatch.setattr(dd.shutil, "which", lambda t: None)
    with pytest.raises(dd.DepsError, match="build-essential"):
        dd.build_tmux(str(src), str(tmp_path), str(tmp_path), 1, False, False, pins, "linux", "x86_64")


# ── xterm ────────────────────────────────────────────────────────────────────
@pytest.fixture
def xworld(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    vend = tmp_path / "vendor"
    vend.mkdir()
    js, lic = b"console.log('xterm');\n", b"MIT\n"
    fit = b"/* fit */\n"
    raw1 = make_tgz(src / "xterm-6.0.0.tgz", {"package/lib/xterm.js": js, "package/LICENSE": lic})
    raw2 = make_tgz(src / "addon-fit-0.11.0.tgz", {"package/lib/addon-fit.js": fit})
    pins = {"xterm-js": {"name": "xterm-js", "version": "6.0.0", "file": "xterm-6.0.0.tgz",
                         "sha256": sha(raw1), "vendor": "@xterm/xterm"},
            "xterm-addon-fit": {"name": "xterm-addon-fit", "version": "0.11.0", "file": "addon-fit-0.11.0.tgz",
                                "sha256": sha(raw2), "vendor": "@xterm/addon-fit"}}
    lock = {"packages": [
        {"name": "@xterm/xterm", "version": "6.0.0", "tarball_sha256": sha(raw1),
         "files": {"xterm.js": {"from": "package/lib/xterm.js", "sha256": sha(js)},
                   "LICENSE.xterm": {"from": "package/LICENSE", "sha256": sha(lic)}}},
        {"name": "@xterm/addon-fit", "version": "0.11.0", "tarball_sha256": sha(raw2),
         "files": {"addon-fit.js": {"from": "package/lib/addon-fit.js", "sha256": sha(fit)}}}]}
    (vend / "VENDOR.lock").write_text(json.dumps(lock))
    return src, vend, pins, lock


def test_xterm_reports_then_restores(xworld):
    src, vend, pins, _ = xworld
    assert dd.xterm(str(src), str(vend), False, pins) == 1         # nothing vendored yet
    assert not (vend / "xterm.js").exists()
    assert dd.xterm(str(src), str(vend), True, pins) == 0
    assert (vend / "xterm.js").read_bytes() == b"console.log('xterm');\n"
    (vend / "xterm.js").write_bytes(b"tampered")
    assert dd.xterm(str(src), str(vend), False, pins) == 1
    assert dd.xterm(str(src), str(vend), True, pins) == 0
    assert dd.xterm(str(src), str(vend), False, pins) == 0


def test_xterm_refuses_a_member_that_does_not_match_vendor_lock(xworld):
    src, vend, pins, lock = xworld
    lock["packages"][0]["files"]["xterm.js"]["sha256"] = "0" * 64
    (vend / "VENDOR.lock").write_text(json.dumps(lock))
    with pytest.raises(dd.DepsError, match="VENDOR.lock says"):
        dd.xterm(str(src), str(vend), True, pins)
    assert not (vend / "xterm.js").exists()


def test_xterm_refuses_lock_drift_and_bad_names(xworld):
    src, vend, pins, lock = xworld
    bad = json.loads(json.dumps(lock))
    bad["packages"][1]["tarball_sha256"] = "0" * 64
    (vend / "VENDOR.lock").write_text(json.dumps(bad))
    with pytest.raises(dd.DepsError, match="disagree"):
        dd.xterm(str(src), str(vend), True, pins)
    bad = json.loads(json.dumps(lock))
    bad["packages"][1]["files"] = {"../addon-fit.js": bad["packages"][1]["files"]["addon-fit.js"]}
    (vend / "VENDOR.lock").write_text(json.dumps(bad))
    with pytest.raises(dd.DepsError, match="bare name"):
        dd.xterm(str(src), str(vend), True, pins)


def test_xterm_checks_the_tarball_before_reading_it(xworld):
    src, vend, pins, _ = xworld
    (src / "xterm-6.0.0.tgz").write_bytes(b"not the pinned bytes")
    with pytest.raises(dd.DepsError, match="CORRUPT"):
        dd.xterm(str(src), str(vend), True, pins)


# ── the entry points ─────────────────────────────────────────────────────────
def test_module_imports_no_network_library():
    src = MOD.read_text()
    imports = set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", src, re.M))
    for bad in ("socket", "urllib", "urllib.request", "http", "http.client", "ssl", "ftplib", "requests"):
        assert bad not in imports, bad
    assert "curl" not in src and "wget" not in src


def test_shell_entry_help_and_usage(tmp_path):
    p = subprocess.run(["bash", str(SH), "--help"], capture_output=True, text=True, timeout=30)
    assert p.returncode == 0 and "install-deps.sh tmux" in p.stdout
    p = subprocess.run(["bash", str(SH)], capture_output=True, text=True, timeout=30)
    assert p.returncode == 2
    p = subprocess.run(["bash", str(SH), "verify", "--from", str(tmp_path / "nope")],
                       capture_output=True, text=True, timeout=30)
    assert p.returncode == 2
    p = subprocess.run(["bash", str(SH), "verify", "--from", str(tmp_path)],
                       capture_output=True, text=True, timeout=30)
    assert p.returncode == 1 and "is not under" in p.stderr
    assert subprocess.run(["bash", "-n", str(SH)]).returncode == 0
    body = SH.read_text()
    assert not re.search(r"\b(mapfile|readarray|declare\s+-A)\b", body)


def test_real_xterm_tarballs_if_present():
    """With OB_DEN_DEPS_SRC holding the real npm tarballs, the committed
    vendor directory re-derives byte for byte."""
    src = os.environ.get("OB_DEN_DEPS_SRC")
    pins = dd.load_pins()
    files = [pins[n]["file"] for n in dd.XTERM_PARTS]
    if not src or not all(os.path.isfile(os.path.join(src, f)) for f in files):
        pytest.skip(f"OB_DEN_DEPS_SRC not set (or it lacks one of {', '.join(files)})")
    assert dd.xterm(src, str(VENDOR), False, pins) == 0


@pytest.mark.skipif(not os.environ.get("OB_DEN_DEPS_BUILD"),
                    reason="a real tmux build takes minutes: set OB_DEN_DEPS_BUILD=1 and OB_DEN_DEPS_SRC")
def test_real_build(tmp_path):
    src = os.environ["OB_DEN_DEPS_SRC"]
    rc = dd.main(["tmux", "--from", src, "--prefix", str(tmp_path / "opt"), "--bindir", str(tmp_path / "bin")])
    assert rc == 0
    out = subprocess.run([str(tmp_path / "bin" / "tmux"), "-V"], capture_output=True, text=True)
    assert out.stdout.strip() == f"tmux {dd.load_pins()['tmux']['version']}"
