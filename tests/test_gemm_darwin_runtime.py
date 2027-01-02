"""Regression for v5 task 122 on macOS 27.2. No model or inference required."""

import ast
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def guard():
    """Read the embedded monitor without executing a validator or touching fixtures."""
    task = json.loads((ROOT / "evals/tasks/122_gemm_blocked.json").read_text())
    monitors = []
    assert len(task["variants"]) == 5
    for variant in task["variants"]:
        tree = ast.parse(variant["validation"]["script"])
        names = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in {"_MON_SRC", "_DARWIN_LIBS"}:
                    exec(compile(ast.Module([node], []), "<guard>", "exec"),
                         {"__builtins__": {"range": range}}, names)
        assert names["_DARWIN_LIBS"] == {
            "/usr/lib/libSystem.B.dylib", "/usr/lib/libc++.1.dylib",
            "/usr/lib/libc++abi.dylib", "/usr/lib/libresolv.9.dylib",
        }
        monitors.append(names["_MON_SRC"])
    assert len(set(monitors)) == 1
    return monitors[0]


def test_exact_runtime_images():
    monitor = guard()
    array = monitor.split("static const char *ok[] = {")[1].split("};")[0]
    expected = {"/usr/lib/lib" + name + ".dylib" for name in (
        "System.B", "c++.1", "c++abi", "objc.A", "Rosetta", "resolv.9", "sharedcache"
    )}
    expected.update(f"/usr/lib/objc/libobjcMsgSend{n or ''}.dylib" for n in range(36))
    assert set(re.findall(r'"([^"]+)"', array)) == expected


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("cc"),
                    reason="needs the Darwin loader and a C compiler")
def test_system_only_startup_and_nonruntime_load(tmp_path):
    def build(name, src, *flags):
        binary = tmp_path / name
        subprocess.run(["cc", "-x", "c", "-", *flags, "-o", str(binary)],
                       input=src, text=True, check=True)
        return str(binary)

    monitor = build("guard.dylib", guard(), "-dynamiclib")
    hello = build("hello", "int main(void) { return 0; }")
    extra = build("extra.dylib", "int extra(void) { return 42; }", "-dynamiclib")
    loader = build("loader", """
        #include <dlfcn.h>
        int main(int argc, char **argv) { return dlopen(argv[1], RTLD_NOW) ? 0 : 2; }
    """)
    alive = tmp_path / "alive"
    env = {"DYLD_INSERT_LIBRARIES": monitor, "OPENBEAST_LIBGUARD_ALIVE": str(alive)}
    subprocess.run([hello], env=env, check=True)
    assert alive.read_text() == "1"
    subprocess.run([loader, extra], check=True)
    result = subprocess.run([loader, extra], env=env, capture_output=True, text=True)
    assert result.returncode == 86
    assert "OPENBEAST_LIBGUARD: loaded " in result.stderr
    assert "extra.dylib" in result.stderr
