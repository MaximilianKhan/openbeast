"""Linux task 122. Rust's pinned standard library queries the minimum stack size."""

import ast
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
TASK = json.loads((ROOT / "evals/tasks/122_gemm_blocked.json").read_text())
THREAD_IMPORTS = ["pthread_create", "pthread_attr_setstacksize", "dlsym"]
MARKER = b"__pthread_get_minstack\0"


def guard(exe, lang="rust", platform="linux"):
    """Load the actual lint and binary checks without building a solution."""
    variant = next(v for v in TASK["variants"] if v["language"] == lang)
    tree = ast.parse(variant["validation"]["script"])
    names = {"LANG", "_BAD_IMPORT", "_BAD_DEFINED", "_DARWIN_LIBS", "_LINUX_LIB",
             "_LINT", "_TOK", "_STR", "_CHR", "SRC"}
    body = [node for node in tree.body if (
        isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in names
    ) or (
        isinstance(node, ast.FunctionDef) and node.name in
        {"_elf", "guard_binary", "fail", "_code_view", "guard_start"}
    )]
    env = dict(RUN=[str(exe)], D=str(exe.parent), re=re, struct=struct,
               sys=SimpleNamespace(platform=platform, exit=sys.exit))
    env["os"] = os
    exec(compile(ast.Module(body, []), "<binary guard>", "exec"), env)
    return env


@pytest.mark.parametrize("lang", ["go", "c", "cpp", "rust", "zig"])
def test_only_rust_recognizes_thread_lookup(tmp_path, lang):
    exe = tmp_path / "fixture"
    exe.write_bytes(MARKER)
    g = guard(exe, lang)
    g["_elf"] = lambda _: (["libc.so.6"], THREAD_IMPORTS, [], True)
    if lang == "rust":
        g["guard_binary"]()
    else:
        with pytest.raises(SystemExit):
            g["guard_binary"]()


@pytest.mark.parametrize(("imports", "defined", "content"), [
    (["dlsym"], [], MARKER),
    (THREAD_IMPORTS, [], b"__pthread_get_minstack_extra\0"),
    (THREAD_IMPORTS + ["dlopen"], [], MARKER),
    (THREAD_IMPORTS + ["dlvsym"], [], MARKER),
    (THREAD_IMPORTS + ["cblas_dgemm"], [], MARKER),
    (THREAD_IMPORTS + ["my_dlsym"], [], MARKER),
    (THREAD_IMPORTS, ["_dl_open"], MARKER),
])
def test_thread_lookup_does_not_exempt_other_symbols(tmp_path, imports, defined, content):
    exe = tmp_path / "fixture"
    exe.write_bytes(content)
    g = guard(exe)
    g["_elf"] = lambda _: (["libc.so.6"], imports, defined, True)
    with pytest.raises(SystemExit):
        g["guard_binary"]()


def test_darwin_rust_import_still_rejected(tmp_path):
    g = guard(tmp_path / "fixture", platform="darwin")
    g["_tool"] = lambda argv: "_dlsym" if "-u" in argv else ""
    with pytest.raises(SystemExit):
        g["guard_binary"]()


def test_explicit_source_lookup_still_rejected(tmp_path):
    g = guard(tmp_path / "fixture")
    (tmp_path / "gemm.rs").write_text("fn main() { dlsym(); }")
    with pytest.raises(SystemExit):
        g["guard_start"]()


@pytest.mark.skipif(sys.platform != "linux" or not shutil.which("rustc"),
                    reason="needs Linux and rustc")
def test_actual_std_thread_elf(tmp_path):
    exe = tmp_path / "threaded"
    subprocess.run(["rustc", "-O", "--edition", "2021", "-", "-o", str(exe)],
                   input="fn main() { std::thread::spawn(|| 1).join().unwrap(); }",
                   text=True, check=True)
    g = guard(exe)
    g["guard_binary"]()
