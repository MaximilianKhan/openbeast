"""Trusted supervisor for one disposable Tart macOS VM. Runs on the executor host.

Only JSON in, bounded JSON out. A heartbeat over the same pipe renews
permission to continue. Never run a worker tool on this host.
"""

import fcntl
import json
import os
import re
import secrets
import select
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

RECIPES = ("python-tests", "swift-simulator")
ROOT = Path.home() / ".local/share/beast-operator"
TART = ROOT / "tart.app/Contents/MacOS/tart"
ENV = {
    "TART_HOME": str(ROOT / "tart"),
    "PATH": "/usr/bin:/bin",
    "HOME": str(Path.home()),
    "TART_NO_AUTO_PRUNE": "1",
    "TART_NO_TELEMETRY": "1",
}
BASE = "operator-xcode"
# No bind mounts, network forwarding, agent keys, clipboard, camera or user storage.
GUEST = r"""
import json,os,subprocess,sys,tempfile,pathlib,resource,platform
data=json.load(sys.stdin)
os.chdir(tempfile.mkdtemp())
for name,content in data["files"].items():
    p=pathlib.Path(name)
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(content,encoding='utf-8')
resource.setrlimit(resource.RLIMIT_CPU,(90,100))
resource.setrlimit(resource.RLIMIT_FSIZE,(32*1024**2,32*1024**2))
resource.setrlimit(resource.RLIMIT_NOFILE,(256,256))
if data["recipe"]=="swift-simulator":
    sources=[x for x in data["files"] if x.endswith(".swift")]
    assert sources
    args=["/usr/bin/xcrun","--sdk","iphonesimulator","swiftc","-target","arm64-apple-ios17.0-simulator","-parse-as-library","-emit-module","-module-name","Candidate"]+sources
else:
    args=["/usr/bin/python3","-I","-B","-m","unittest","discover","-s",".","-p","test*.py"]
print("macOS guest",platform.mac_ver()[0],data["recipe"],flush=True)
# Drop even guest-local login services such as the macOS SSH agent.
env={"PATH":"/usr/bin:/bin:/usr/sbin:/sbin","HOME":os.getcwd(),"TMPDIR":tempfile.gettempdir(),"LANG":"en_US.UTF-8"}
rc=subprocess.run(args,check=False,timeout=110,env=env).returncode
if rc==0: print("recipe complete",flush=True)
sys.exit(rc)
"""


def safe_path(path):
    if (
        not isinstance(path, str)
        or len(path) > 180
        or not all(
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", p)
            for p in path.split("/")
        )
        or not path.endswith(
            (
                ".py",
                ".swift",
                ".txt",
                ".md",
                ".go",
                ".rs",
                ".ts",
                ".tsx",
                ".c",
                ".h",
                ".cpp",
                ".java",
                ".kt",
            )
        )
    ):
        raise ValueError("path outside source scope")


def check(files):
    if not isinstance(files, dict) or not 1 <= len(files) <= 100:
        raise ValueError()
    used = 0
    for path, text in files.items():
        safe_path(path)
        if not isinstance(text, str) or "\x00" in text or len(text.encode()) > 64000:
            raise ValueError()
        used += len(text.encode())
    if used > 256000 or len({x.lower() for x in files}) != len(files):
        raise ValueError()


def check_host():
    if sys.platform != "darwin" or not TART.is_file():
        raise RuntimeError("guest image required")
    if shutil.disk_usage(ROOT).free < 110 * 1024**3:
        raise RuntimeError("executor disk headroom")
    if os.getloadavg()[0] > 0.8 * (os.cpu_count() or 1):
        raise RuntimeError("host busy")
    pressure = subprocess.check_output(["/usr/bin/memory_pressure", "-Q"], timeout=5)
    m = re.search(rb"free percentage:\s*(\d+)%", pressure)
    if not m or int(m[1]) < 25:
        raise RuntimeError("memory pressure")


def launch_args(name, fd):
    return [
        str(TART),
        "run",
        name,
        "--no-graphics",
        "--no-audio",
        "--no-usb-accessories",
        "--no-clipboard",
        "--no-keyboard",
        "--no-pointer",
        "--no-trackpad",
        "--net-fd",
        str(fd),
    ]


def main():
    data = json.loads(sys.stdin.buffer.readline(1800000))
    check(data["files"])
    if data["recipe"] not in RECIPES:
        raise ValueError()
    check_host()
    lock = open(ROOT / "guest.lock", "a")  # noqa: SIM115 - supervisor lifetime
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    name = "ob-" + secrets.token_hex(10)

    def tart(*args, timeout=12):
        return subprocess.run(
            [str(TART), *args],
            check=False,
            env=ENV,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode

    # Recover dead supervisors without deleting anyone else's VM.
    marker = ROOT / "active-vm"
    if marker.exists():
        previous = marker.read_text()
        if not re.fullmatch(r"ob-[a-f0-9]{20}", previous):
            raise ValueError()
        tart("stop", previous, "--timeout", "1")
        if tart("delete", previous):
            raise RuntimeError("inspect abandoned VM")
        marker.unlink()
    marker.write_text(name)
    vm = None
    process = None
    isolated, discard = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    renew = time.monotonic()
    until = renew + 300

    def tick():
        nonlocal renew
        if select.select([sys.stdin], [], [], 0.2)[0]:
            if sys.stdin.buffer.readline(20) != b"renew\n":
                raise RuntimeError("lease ended")
            renew = time.monotonic()
        if time.monotonic() > min(renew + 12, until):
            raise RuntimeError("lease expired")
        if vm.poll() is not None:
            raise RuntimeError("guest exited")

    def abort(*_):
        raise RuntimeError("stop")

    signal.signal(signal.SIGTERM, abort)
    answer = None
    try:
        if tart("clone", BASE, name) or tart(
            "set", name, "--cpu", "2", "--memory", "6144"
        ):
            raise RuntimeError()
        fd = isolated.fileno()
        vm = subprocess.Popen(
            launch_args(name, fd),
            env=ENV,
            pass_fds=(fd,),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        while True:
            try:
                if not tart("exec", name, "/usr/bin/true", timeout=4):
                    break
            except subprocess.TimeoutExpired:
                pass
            for _ in range(5):
                tick()
        tick()
        process = subprocess.Popen(
            [str(TART), "exec", "-i", name, "/usr/bin/python3", "-I", "-c", GUEST],
            env=ENV,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        os.set_blocking(process.stdin.fileno(), False)
        os.set_blocking(process.stdout.fileno(), False)
        payload = memoryview(json.dumps(data).encode())
        out = bytearray()
        while True:
            tick()
            if payload and select.select([], [process.stdin], [], 0)[1]:
                n = os.write(process.stdin.fileno(), payload[:4096])
                payload = payload[n:]
                if not payload:
                    process.stdin.close()
            chunk = process.stdout.read(16384)
            if chunk:
                out.extend(chunk)
            if len(out) > 500000:
                raise RuntimeError("output limit")
            if process.poll() is not None and not chunk:
                break
        text = out.decode("utf8", "replace")
        if not text.startswith("macOS guest ") or (
            process.returncode == 0 and not text.rstrip().endswith("recipe complete")
        ):
            raise RuntimeError("guest did not execute recipe")
        answer = {"exit": process.returncode, "output": text[-3600:]}
    finally:
        if process and process.poll() is None:
            process.kill()
            process.wait(timeout=4)
        if vm:
            tart("stop", name, "--timeout", "1", timeout=6)
            if vm.poll() is None:
                vm.kill()
                vm.wait(timeout=4)
        if tart("delete", name) == 0:
            marker.unlink()
        elif vm:
            raise RuntimeError("guest cleanup incomplete")
        discard.close()
        isolated.close()
        lock.close()
    print(json.dumps(answer))


if __name__ == "__main__":
    main()
