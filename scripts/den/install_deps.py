"""beast-den's host software from the ark, with the network off.

Run through scripts/den/install-deps.sh (it picks a python >= 3.9 and runs
this with -I). docs/BEAST_DEN_DEPS.md is the runbook.

    verify --from DIR                 hash every pinned tarball; nothing else
    plan   --from DIR                 print the tmux build, run nothing
    tmux   --from DIR [--prefix P] [--bindir B] [--jobs N] [--force]
                                      build libevent, ncurses and tmux from the
                                      pinned source tarballs into P (default
                                      ~/.local/opt) and link B/tmux (default
                                      ~/.local/bin), where the den finds it
    xterm  --from DIR [--vendor-dir D] [--write]
                                      re-derive the vendored xterm.js files
                                      from the pinned npm tarballs and compare
                                      them with VENDOR.lock and D; --write
                                      restores a missing or different file

DIR is an ark drive (files/<entry>/<version>/any/<tarball>) or any directory
holding the tarballs. Every tarball must match scripts/den/deps.lock.json
BEFORE it is opened; on an ark drive its ark.lock must agree with the pin
too (a tarball ark.lock does not list is noted, and trusted on the pin). Extraction refuses absolute paths, `..`, links leaving the tree and
device files. Nothing here opens a socket: the module imports no network
library, and the build runs configure/make with proxies unset.

Exit: 0 done, 1 a check failed (hash, lock, build, version), 2 usage.
Stdlib only, python >= 3.9.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform as _platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from typing import Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PINS_PATH = os.path.join(HERE, "deps.lock.json")
VENDOR_DIR = os.path.join(REPO, "agents", "chat_ui", "vendor", "xterm")
TMUX_PARTS = ("libevent", "ncurses", "tmux")
XTERM_PARTS = ("xterm-js", "xterm-addon-fit")
SUPPORTED = {("linux", "aarch64"), ("linux", "x86_64"), ("darwin", "arm64"), ("darwin", "x86_64")}
RECEIPT = ".openbeast-den-deps.json"


class DepsError(RuntimeError):
    pass


def say(msg: str) -> None:
    print(msg, flush=True)


# ── pins ──────────────────────────────────────────────────────────────────────
def load_pins(path: str = PINS_PATH) -> Dict[str, dict]:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    out: Dict[str, dict] = {}
    for p in doc["packages"]:
        for k in ("name", "version", "file", "sha256"):
            if not isinstance(p.get(k), str) or not p[k]:
                raise DepsError(f"{path}: a package lacks {k!r}")
        if len(p["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in p["sha256"]):
            raise DepsError(f"{path}: {p['name']} sha256 is not 64 lowercase hex digits")
        if os.path.basename(p["file"]) != p["file"]:
            raise DepsError(f"{path}: {p['name']} file must be a bare file name")
        out[p["name"]] = p
    return out


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-") or "x"


# ── finding and verifying a tarball ──────────────────────────────────────────
def candidates(src: str, pin: dict) -> List[str]:
    """Where `pin`'s tarball may sit under `src`: the ark layout first, then
    flat, then a shallow walk (a USB stick with a folder or two)."""
    out: List[str] = []
    ark = os.path.join(src, "files", pin["name"], slug(pin["version"]), "any", pin["file"])
    for p in (ark, os.path.join(src, pin["file"])):
        if os.path.isfile(p) and p not in out:
            out.append(p)
    base = src.rstrip(os.sep).count(os.sep)
    for root, dirs, files in os.walk(src):
        depth = root.count(os.sep) - base
        dirs[:] = [d for d in sorted(dirs) if not d.startswith(".")] if depth < 5 else []
        if pin["file"] in files:
            p = os.path.join(root, pin["file"])
            if p not in out:
                out.append(p)
    return out


def ark_lock_hashes(src: str, filename: str) -> List[str]:
    """Every sha256 the drive's ark.lock records for a file of this name."""
    lock = os.path.join(src, "ark.lock")
    if not os.path.isfile(lock):
        return []
    try:
        with open(lock, encoding="utf-8") as f:
            doc = json.load(f)
        items = doc["items"].values()
    except (OSError, ValueError, KeyError, AttributeError) as e:
        raise DepsError(f"{lock} is not a readable ark lock ({e}); refusing to trust this drive") from None
    out = []
    for it in items:
        for rec in (it.get("files") or []) if isinstance(it, dict) else []:
            if isinstance(rec, dict) and os.path.basename(str(rec.get("path", ""))) == filename:
                out.append(str(rec.get("sha256", "")))
    return out


def verify_one(src: str, pin: dict) -> str:
    """The path of `pin`'s tarball under `src`, proven to match the pin. On an
    ark drive, its ark.lock must record the same hash (a drive filled from a
    different catalog, or edited, is refused, not trusted)."""
    found = candidates(src, pin)
    if not found:
        raise DepsError(f"{pin['name']} {pin['version']}: {pin['file']} is not under {src} "
                        f"(fill the drive with: ./scripts/ark.sh fetch --to DIR --only {pin['name']})")
    wrong = []
    for p in found:
        got = sha256_file(p)
        if got == pin["sha256"]:
            locked = ark_lock_hashes(src, pin["file"])
            bad = [h for h in locked if h != pin["sha256"]]
            if bad:
                raise DepsError(f"{pin['name']}: the drive's ark.lock records sha256 {bad[0][:16]}… for "
                                f"{pin['file']}, the pin is {pin['sha256'][:16]}… — the drive and "
                                f"scripts/den/deps.lock.json disagree; refused")
            if not locked and os.path.isfile(os.path.join(src, "ark.lock")):
                # The pin alone still proves the bytes; say the provenance
                # cross-check had nothing to compare (a file copied in by hand).
                say(f"note: {pin['file']} is not listed in {src}/ark.lock; trusted on the "
                    f"deps.lock.json pin alone")
            return p
        wrong.append((p, got))
    p, got = wrong[0]
    raise DepsError(f"{pin['name']}: {p} has sha256 {got[:16]}…, the pin is {pin['sha256'][:16]}… — "
                    f"CORRUPT or a different release; refused")


def verify(src: str, names: Sequence[str], pins: Dict[str, dict]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    errors: List[str] = []
    for n in names:
        try:
            out[n] = verify_one(src, pins[n])
        except DepsError as e:
            errors.append(str(e))
    if errors:
        raise DepsError("\n".join(errors))
    return out


# ── safe extraction ──────────────────────────────────────────────────────────
def _inside(root: str, path: str) -> bool:
    root = os.path.realpath(root)
    path = os.path.realpath(path)
    return path == root or path.startswith(root + os.sep)


def check_member(m: tarfile.TarInfo, topdir: Optional[str], dest: str) -> None:
    name = m.name
    parts = name.replace("\\", "/").split("/")
    if name.startswith("/") or ".." in parts or (len(name) > 1 and name[1] == ":"):
        raise DepsError(f"unsafe path in tarball: {name!r}")
    if topdir:
        # "./x" is "x": strip leading "." parts, then the first real part must
        # be the topdir. A bare "." or "./" is allowed only as a directory.
        rel = [x for x in parts if x not in ("", ".")]
        if not rel:
            if not m.isdir():
                raise DepsError(f"tarball member {name!r} is outside {topdir}/")
        elif rel[0] != topdir:
            raise DepsError(f"tarball member {name!r} is outside {topdir}/")
    if m.isdev() or m.isfifo():
        raise DepsError(f"device or fifo in tarball: {name!r}")
    if m.issym():
        target = os.path.join(dest, os.path.dirname(name), m.linkname)
        if os.path.isabs(m.linkname) or not _inside(dest, target):
            raise DepsError(f"link {name!r} -> {m.linkname!r} leaves the tree")
    if m.islnk():
        if not _inside(dest, os.path.join(dest, m.linkname)):
            raise DepsError(f"hard link {name!r} -> {m.linkname!r} leaves the tree")


def safe_extract(tarball: str, dest: str, topdir: Optional[str]) -> str:
    os.makedirs(dest, exist_ok=True)
    with tarfile.open(tarball, "r:*") as tf:
        members = tf.getmembers()
        for m in members:
            check_member(m, topdir, dest)
        kw = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        tf.extractall(dest, members=members, **kw)  # noqa: S202 — every member checked above
    return os.path.join(dest, topdir) if topdir else dest


def read_member(tarball: str, name: str) -> bytes:
    with tarfile.open(tarball, "r:*") as tf:
        try:
            m = tf.getmember(name)
        except KeyError:
            raise DepsError(f"{os.path.basename(tarball)} has no {name}") from None
        if not m.isfile():
            raise DepsError(f"{name} in {os.path.basename(tarball)} is not a regular file")
        f = tf.extractfile(m)
        assert f is not None
        return f.read()


# ── the tmux build ───────────────────────────────────────────────────────────
def host() -> Tuple[str, str]:
    sysname = _platform.system().lower()
    mach = _platform.machine().lower()
    mach = {"amd64": "x86_64", "arm64": "arm64" if sysname == "darwin" else "aarch64"}.get(mach, mach)
    return sysname, mach


def build_steps(pins: Dict[str, dict], prefix: str, srcroot: str, sysname: str,
                jobs: int) -> List[dict]:
    """The exact configure/make commands, in order. Pure: the dry run prints
    these and the tests read them."""
    le, nc, tm = pins["libevent"], pins["ncurses"], pins["tmux"]
    le_p = os.path.join(prefix, f"libevent-{le['version']}")
    nc_p = os.path.join(prefix, f"ncurses-{nc['version']}")
    tm_p = os.path.join(prefix, f"tmux-{tm['version']}")
    terminfo = os.path.join(nc_p, "share", "terminfo")
    make = ["make", f"-j{jobs}"]
    le_conf = ["./configure", f"--prefix={le_p}", "--disable-openssl", "--disable-shared",
               "--enable-static", "--with-pic", "--disable-samples",
               "--disable-libevent-regress", "--disable-debug-mode"]
    if sysname == "darwin":
        # A newer SDK declares pipe2/dup3 for a LATER macOS than the one
        # running; configure's link test passes, the symbol is weak-imported,
        # and tmux crashes at its first event loop (NULL call in
        # evutil_make_internal_pipe_). Found on macOS 26 with the 27 SDK.
        le_conf += ["ac_cv_func_pipe2=no", "ac_cv_func_dup3=no"]
    steps = [
        {"part": "libevent", "prefix": le_p, "cwd": os.path.join(srcroot, le["topdir"]), "env": {},
         "cmds": [le_conf, make, ["make", "install"]]},
        # Static and wide-character; the terminfo database (with tmux-256color)
        # is installed under the prefix and searched before the system's.
        {"part": "ncurses", "prefix": nc_p, "cwd": os.path.join(srcroot, nc["topdir"]), "env": {},
         "cmds": [["./configure", f"--prefix={nc_p}", "--enable-widec", "--without-shared",
                   "--with-normal", "--without-debug", "--without-ada", "--without-cxx-binding",
                   "--without-manpages", "--without-tests", "--enable-pc-files",
                   f"--with-pkg-config-libdir={os.path.join(nc_p, 'lib', 'pkgconfig')}",
                   f"--with-default-terminfo-dir={terminfo}",
                   f"--with-terminfo-dirs={terminfo}:/etc/terminfo:/lib/terminfo:/usr/share/terminfo"],
                  make, ["make", "install"]]},
    ]
    # tmux's configure is handed both libraries explicitly (the *_CFLAGS /
    # *_LIBS answers to its PKG_CHECK_MODULES), so the build is the same with
    # or without pkg-config and never picks a system copy. Static archives
    # only, so the binary needs neither at run time.
    env = {
        "PKG_CONFIG_PATH": os.pathsep.join([os.path.join(le_p, "lib", "pkgconfig"),
                                            os.path.join(nc_p, "lib", "pkgconfig")]),
        "CPPFLAGS": " ".join([f"-I{os.path.join(le_p, 'include')}", f"-I{os.path.join(nc_p, 'include')}",
                              f"-I{os.path.join(nc_p, 'include', 'ncursesw')}"]),
        "LDFLAGS": f"-L{os.path.join(le_p, 'lib')} -L{os.path.join(nc_p, 'lib')}",
        # tinfow is the first curses module tmux's configure asks for; set,
        # these answer it without pkg-config, and win over a system .pc.
        "LIBTINFOW_CFLAGS": f"-I{os.path.join(nc_p, 'include', 'ncursesw')}",
        "LIBTINFOW_LIBS": f"-L{os.path.join(nc_p, 'lib')} -lncursesw",
        "LIBEVENT_CORE_CFLAGS": f"-I{os.path.join(le_p, 'include')}",
        "LIBEVENT_CORE_LIBS": f"-L{os.path.join(le_p, 'lib')} -levent_core",
    }
    if sysname == "linux":
        env["LIBEVENT_CORE_LIBS"] += " -lpthread"
    conf = ["./configure", f"--prefix={tm_p}"]
    if sysname == "darwin":
        # macOS: tmux's configure insists on two choices. utf8proc is not in the
        # ark; macOS wcwidth is imperfect for some emoji widths. Homebrew's
        # tmux (built with utf8proc) is the better Mac choice when present.
        conf.append("--disable-utf8proc")
        # And on jemalloc, which is not in the ark either: tmux warns that
        # macOS calloc(3) may not zero some allocations. Another reason the
        # Mac should prefer Homebrew's tmux; this build is the offline fallback.
        conf.append("--disable-jemalloc")
    steps.append({"part": "tmux", "prefix": tm_p, "cwd": os.path.join(srcroot, tm["topdir"]), "env": env,
                  "cmds": [conf, make, ["make", "install"]]})
    return steps


def build_env(extra: Dict[str, str]) -> Dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if k.lower() not in ("http_proxy", "https_proxy", "all_proxy", "ftp_proxy", "no_proxy")}
    env["LC_ALL"] = "C"
    # A stray user CPPFLAGS/LDFLAGS/PKG_CONFIG_PATH must not pick another
    # libevent; only ours.
    for k in ("CPPFLAGS", "LDFLAGS", "CFLAGS", "PKG_CONFIG_PATH", "LIBS"):
        env.pop(k, None)
    env.update(extra)
    return env


def link_tmux(target: str, bindir: str, force: bool) -> str:
    os.makedirs(bindir, exist_ok=True)
    link = os.path.join(bindir, "tmux")
    if os.path.lexists(link):
        if os.path.islink(link) or force:
            os.unlink(link)
        else:
            raise DepsError(f"{link} is a regular file, not a link; refused (--force replaces it)")
    os.symlink(target, link)
    return link


def tmux_version(binary: str) -> str:
    p = subprocess.run([binary, "-V"], capture_output=True, text=True, timeout=30)
    return p.stdout.strip()


def smoke_test(binary: str) -> None:
    """Start a throwaway server on a private socket, list it, end it. A build
    that links but cannot run its event loop fails here, not in the den."""
    d = tempfile.mkdtemp(prefix="den-smoke-")
    os.chmod(d, 0o700)
    sock = os.path.join(d, "s")
    base = [binary, "-S", sock, "-f", "/dev/null"]
    try:
        r = subprocess.run(base + ["new-session", "-d", "-s", "smoke", "sleep 30"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise DepsError(f"the built tmux cannot start a server (exit {r.returncode}): "
                            f"{(r.stderr or '').strip()[:200]}")
        r = subprocess.run(base + ["list-sessions", "-F", "#{session_name}"],
                           capture_output=True, text=True, timeout=30)
        if r.stdout.strip() != "smoke":
            raise DepsError("the built tmux started a server but does not list its session")
    finally:
        subprocess.run(base + ["kill-server"], capture_output=True, timeout=30)
        shutil.rmtree(d, ignore_errors=True)


def has_terminfo(nc_prefix: str, name: str = "tmux-256color") -> bool:
    base = os.path.join(nc_prefix, "share", "terminfo")
    return any(os.path.isfile(os.path.join(base, d, name)) for d in (name[0], "%02x" % ord(name[0])))


def build_tmux(src: str, prefix: str, bindir: str, jobs: int, force: bool, dry_run: bool,
               pins: Dict[str, dict], sysname: str, mach: str, workdir: Optional[str] = None) -> int:
    if (sysname, mach) not in SUPPORTED:
        raise DepsError(f"{sysname}/{mach} is not a host this build is written for "
                        f"(Linux aarch64/x86_64, macOS arm64/x86_64)")
    tarballs = verify(src, TMUX_PARTS, pins)
    for n in TMUX_PARTS:
        say(f"ok   {n} {pins[n]['version']}  {tarballs[n]}  sha256 {pins[n]['sha256'][:16]}…")
    tools = [t for t in ("cc", "make") if shutil.which(t) is None]
    if tools:
        raise DepsError("missing build tools: " + ", ".join(tools)
                        + " (Ubuntu/DGX OS: build-essential, from the ark's apt mirror or the OS image; macOS: xcode-select --install)")
    if shutil.which("pkg-config") is None:
        say("note pkg-config not found: tmux's configure falls back to the explicit flags")
    tm_p = os.path.join(prefix, f"tmux-{pins['tmux']['version']}")
    tm_bin = os.path.join(tm_p, "bin", "tmux")
    want = f"tmux {pins['tmux']['version']}"
    if not force and os.path.isfile(tm_bin) and not dry_run:
        got = tmux_version(tm_bin)
        if got == want:
            link = link_tmux(tm_bin, bindir, force=False)
            say(f"done {got} is already built at {tm_bin}; linked {link}")
            return 0
    work = workdir or tempfile.mkdtemp(prefix="den-deps-")
    srcroot = os.path.join(work, "src")
    steps = build_steps(pins, prefix, srcroot, sysname, jobs)
    if dry_run:
        for s in steps:
            say(f"\n# {s['part']} -> {s['prefix']}")
            say(f"tar -xzf {shlex.quote(tarballs[s['part']])} -C {shlex.quote(srcroot)}")
            for k, v in s["env"].items():
                say(f"export {k}={shlex.quote(v)}")
            for c in s["cmds"]:
                say(f"(cd {shlex.quote(s['cwd'])} && {' '.join(shlex.quote(x) for x in c)})")
        say(f"\nln -sfn {shlex.quote(tm_bin)} {shlex.quote(os.path.join(bindir, 'tmux'))}")
        if not workdir:
            shutil.rmtree(work, ignore_errors=True)
        return 0
    created: List[str] = []
    try:
        for s in steps:
            pin = pins[s["part"]]
            if os.path.exists(s["prefix"]):
                if not force:
                    raise DepsError(f"{s['prefix']} already exists; --force rebuilds it")
                shutil.rmtree(s["prefix"])
            safe_extract(tarballs[s["part"]], srcroot, pin["topdir"])
            env = build_env(s["env"])
            log = os.path.join(work, f"{s['part']}.log")
            say(f"build {s['part']} {pin['version']} -> {s['prefix']}  (log {log})")
            created.append(s["prefix"])
            with open(log, "w") as lf:
                for c in s["cmds"]:
                    lf.write("$ " + " ".join(c) + "\n")
                    lf.flush()
                    r = subprocess.run(c, cwd=s["cwd"], env=env, stdout=lf, stderr=subprocess.STDOUT)
                    if r.returncode != 0:
                        raise DepsError(f"{s['part']}: `{' '.join(c[:2])}` failed (exit {r.returncode}); "
                                        f"see {log}")
        got = tmux_version(tm_bin)
        if got != want:
            raise DepsError(f"built tmux reports {got!r}, wanted {want!r}")
        smoke_test(tm_bin)
        nc_p = os.path.join(prefix, f"ncurses-{pins['ncurses']['version']}")
        if not has_terminfo(nc_p):
            say("WARN the built terminfo database has no tmux-256color entry")
        receipt = {"built_from": {n: {"file": pins[n]["file"], "sha256": pins[n]["sha256"]} for n in TMUX_PARTS},
                   "host": f"{sysname}/{mach}", "prefix": prefix}
        with open(os.path.join(tm_p, RECEIPT), "w") as f:
            json.dump(receipt, f, indent=1)
        link = link_tmux(tm_bin, bindir, force)
    except BaseException:
        for p in created:
            shutil.rmtree(p, ignore_errors=True)
        say(f"build files kept for inspection: {work}")
        raise
    shutil.rmtree(work, ignore_errors=True)
    say(f"done {got} at {tm_bin}; linked {link}")
    say(f"     the den finds {link} with no setting (check: ./scripts/doctor.sh, beast-den rows)")
    return 0


# ── xterm.js ─────────────────────────────────────────────────────────────────
def load_vendor_lock(vendor_dir: str) -> dict:
    with open(os.path.join(vendor_dir, "VENDOR.lock"), encoding="utf-8") as f:
        return json.load(f)


def xterm(src: str, vendor_dir: str, write: bool, pins: Dict[str, dict]) -> int:
    lock = load_vendor_lock(vendor_dir)
    by_name = {pins[n]["vendor"]: pins[n] for n in XTERM_PARTS}
    tarballs = verify(src, XTERM_PARTS, pins)
    problems = 0
    for pkg in lock["packages"]:
        pin = by_name.get(pkg["name"])
        if pin is None:
            raise DepsError(f"VENDOR.lock names {pkg['name']}, which deps.lock.json does not pin")
        if pkg["tarball_sha256"] != pin["sha256"] or pkg["version"] != pin["version"]:
            raise DepsError(f"VENDOR.lock and deps.lock.json disagree on {pkg['name']}")
        tb = tarballs[pin["name"]]
        say(f"ok   {pkg['name']} {pkg['version']}  {tb}")
        for out_name, spec in pkg["files"].items():
            if os.path.basename(out_name) != out_name:
                raise DepsError(f"VENDOR.lock file name {out_name!r} is not a bare name")
            data = read_member(tb, spec["from"])
            got = hashlib.sha256(data).hexdigest()
            if got != spec["sha256"]:
                raise DepsError(f"{spec['from']} in {os.path.basename(tb)} has sha256 {got[:16]}…, "
                                f"VENDOR.lock says {spec['sha256'][:16]}…; refused")
            dest = os.path.join(vendor_dir, out_name)
            have = sha256_file(dest) if os.path.isfile(dest) else None
            if have == spec["sha256"]:
                say(f"ok   {out_name}  matches the tarball")
                continue
            if write:
                tmp = dest + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, dest)
                say(f"wrote {out_name}  ({'was missing' if have is None else 'was different'})")
            else:
                problems += 1
                say(f"DIFF {out_name}  {'missing' if have is None else 'differs from the tarball'} "
                    f"(--write restores it)")
    return 1 if problems else 0


# ── CLI ──────────────────────────────────────────────────────────────────────
def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="install-deps.sh",
                                 description="beast-den's tmux and xterm.js from the ark, offline.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--from", dest="src", required=True, help="an ark drive, or a folder of the tarballs")
        p.add_argument("--pins", default=PINS_PATH, help=argparse.SUPPRESS)

    p = sub.add_parser("verify", help="hash every pinned tarball")
    common(p)
    p.add_argument("--only", choices=("tmux", "xterm"), help="only the tmux trio or the xterm pair")
    for name in ("tmux", "plan"):
        p = sub.add_parser(name, help="build tmux" if name == "tmux" else "print the tmux build")
        common(p)
        p.add_argument("--prefix", default=os.path.expanduser("~/.local/opt"))
        p.add_argument("--bindir", default=os.path.expanduser("~/.local/bin"))
        p.add_argument("--jobs", type=int, default=max(1, min(8, os.cpu_count() or 1)))
        p.add_argument("--force", action="store_true", help="rebuild over an existing prefix")
        p.add_argument("--workdir", help=argparse.SUPPRESS)
    p = sub.add_parser("xterm", help="re-derive the vendored xterm.js files")
    common(p)
    p.add_argument("--vendor-dir", default=VENDOR_DIR)
    p.add_argument("--write", action="store_true", help="restore a missing or different file")
    a = ap.parse_args(argv)

    src = os.path.abspath(os.path.expanduser(a.src))
    if not os.path.isdir(src):
        print(f"ERROR: --from {a.src}: not a directory", file=sys.stderr)
        return 2
    try:
        pins = load_pins(a.pins)
        if a.cmd == "verify":
            names = {"tmux": TMUX_PARTS, "xterm": XTERM_PARTS}.get(a.only or "", TMUX_PARTS + XTERM_PARTS)
            got = verify(src, names, pins)
            for n in names:
                say(f"ok   {n} {pins[n]['version']}  {got[n]}  sha256 {pins[n]['sha256'][:16]}…")
            return 0
        if a.cmd in ("tmux", "plan"):
            sysname, mach = host()
            if a.jobs < 1 or a.jobs > 256:
                print("ERROR: --jobs takes 1 to 256", file=sys.stderr)
                return 2
            return build_tmux(src, os.path.abspath(os.path.expanduser(a.prefix)),
                              os.path.abspath(os.path.expanduser(a.bindir)), a.jobs, a.force,
                              a.cmd == "plan", pins, sysname, mach, a.workdir)
        if a.cmd == "xterm":
            return xterm(src, os.path.abspath(a.vendor_dir), a.write, pins)
    except DepsError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
