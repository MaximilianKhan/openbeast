"""Only explicit committed blobs enter a worker snapshot. No agent-provided host paths."""

import asyncio
import difflib
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

if __package__:
    from . import op_guest
else:
    import op_guest


@dataclass(frozen=True)
class Project:
    revision: str
    files: dict
    level: int
    recipe: str


def load(projects):
    result = {}
    for name, spec in projects.items():
        rev = spec["revision"]
        if (
            not re.fullmatch(r"[0-9a-f]{40}", rev)
            or spec["recipe"] not in op_guest.RECIPES
        ):
            raise ValueError("invalid project revision or recipe")
        files = {}
        if (
            not 1 <= len(spec["files"]) <= 100
            or type(spec["level"]) is not int
            or not 1 <= spec["level"] <= 3
        ):
            raise ValueError("check project scope")

        def git(*args, repo=spec["repo"]):
            return subprocess.check_output(
                ["/usr/bin/git", "--no-replace-objects", "-C", repo, *args],
                timeout=10,
                stderr=subprocess.DEVNULL,
                env={
                    "PATH": "/usr/bin:/bin",
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_NO_LAZY_FETCH": "1",
                    "GIT_ALLOW_PROTOCOL": "",
                },
            )

        for path in spec["files"]:
            op_guest.safe_path(path)
            entry = git("ls-tree", "-z", rev, "--", path).decode()
            m = re.fullmatch(
                r"100(?:644|755) blob ([0-9a-f]{40})\t" + re.escape(path) + "\x00",
                entry,
            )
            if not m or int(git("cat-file", "-s", m[1])) > 64000:
                raise ValueError("not a small regular blob")
            files[path] = git("cat-file", "blob", m[1]).decode()
        op_guest.check(files)
        result[name] = Project(rev, files, spec["level"], spec["recipe"])
    return result


def apply(files, edits, action, level):
    if action["op"] == "list":
        return "\n".join(sorted(files))
    if action["op"] == "search":
        needle = action["text"]
        if not isinstance(needle, str) or not 1 <= len(needle) <= 160:
            raise ValueError()
        matches = []
        for filename, content in sorted(files.items()):
            for number, line in enumerate(content.splitlines(), 1):
                if needle in line:
                    matches.append(f"{filename}:{number} {line[:240]}")
                    if len(matches) == 20:
                        return "\n".join(matches) + "\nResult limit reached"
        return "\n".join(matches) or "No matches"
    path = action["path"]
    op_guest.safe_path(path)
    if action["op"] == "read":
        start = action.get("start", 1)
        if type(start) is not int or start < 1:
            raise ValueError()
        return "".join(files[path].splitlines(True)[start - 1 :])[:7500]
    if action["op"] != "edit" or level < 2:
        raise ValueError()
    old, new = action["old"], action["new"]
    if not isinstance(old, str) or not isinstance(new, str):
        raise TypeError()
    if path in files:
        if not old or files[path].count(old) != 1:
            return "Edit refused. Supply a unique exact old string."
        new = files[path].replace(old, new, 1)
    elif old or not path.startswith("generated/"):
        return "Creation allowed only under generated/ with empty old."
    op_guest.check({**files, path: new})
    edits[path] = new
    return "Applied in private snapshot: " + path


def diff(files, edits):
    result = []
    for path, text in sorted(edits.items()):
        op_guest.safe_path(path)
        if files.get(path) == text:
            continue
        for line in difflib.unified_diff(
            files.get(path, "").splitlines(True),
            text.splitlines(True),
            "a/" + path if path in files else "/dev/null",
            "b/" + path,
        ):
            result.append(
                line
                if line.endswith("\n")
                else line + "\n\\ No newline at end of file\n"
            )
    return "".join(result)


def command(remote=None):
    if remote:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,62}", remote):
            raise ValueError()
        return [
            "/usr/bin/ssh",
            "-T",
            "-oBatchMode=yes",
            "-oClearAllForwardings=yes",
            "-oForwardAgent=no",
            "-oStrictHostKeyChecking=yes",
            "-oConnectTimeout=8",
            remote,
            "/usr/bin/python3 -I .local/share/beast-operator/op_guest.py",
        ]
    return [sys.executable, "-I", str(Path(__file__).with_name("op_guest.py"))]


async def execute(files, recipe, valid, remote=None):
    op_guest.check(files)
    if not valid() or recipe not in op_guest.RECIPES:
        raise ValueError()
    data = json.dumps({"files": files, "recipe": recipe}).encode() + b"\n"
    p = await asyncio.create_subprocess_exec(
        *command(remote),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        if not valid():
            raise ValueError()
        p.stdin.write(data)
        while p.returncode is None:
            if not valid():
                raise ValueError()
            try:
                await asyncio.wait_for(p.wait(), 2)
            except TimeoutError:
                if valid() and p.returncode is None:
                    p.stdin.write(b"renew\n")
                    await p.stdin.drain()
        result = json.loads(await p.stdout.read(32000))
        if (
            p.returncode
            or type(result["exit"]) is not int
            or not isinstance(result["output"], str)
        ):
            raise ValueError()
        result["digest"] = hashlib.sha256(data).hexdigest()
        return result
    finally:
        p.stdin.close()
        if p.returncode is None:
            try:
                await asyncio.wait_for(p.wait(), 16)
            except TimeoutError:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await p.wait()
