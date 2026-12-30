"""Observe OpenBeast main and two fixed upstream sources once per Pacific day."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")
ORIGIN = "https://github.com/MaximilianKhan/openbeast.git"
DOC_PATH = "/ggml-org/llama.cpp/master/tools/server/README"
REF = "refs/remotes/origin/main"
GROUPS = {
    "ark": ["agents/ark/catalog.toml", "agents/ark/keys"],
    "docs": ["agents/docs/sources.toml"],
    "lang": ["agents/lang/claims", "agents/lang/escalate-index.json"],
    "assist": [
        "agents/lang/drivers.py",
        "agents/lang/packs.py",
        "scripts/lsp-bridge/pins.json",
    ],
    "harness": ["evals/xharness/pins.json", "scripts/noca/pins.json"],
    "skills": ["skills/REMOTE_PROVENANCE.md", "skills/IN_HOUSE_SKILLS.txt"],
    "engines": [
        "scripts/engines",
        "scripts/backends/data/recipe-engines.json",
        "recipes",
    ],
    "dependencies": ["agents/requirements.txt", "agents/requirements.lock"],
}


class Refused(ValueError):
    """Only constant reason codes are safe for an unattended status report."""


def canonical(data):
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def git(directory, *args):
    # Isolate credentials, config, hooks, filters and executable search from the
    # invoking shell. This mirror is never checked out or imported.
    return subprocess.check_output(
        [
            "git",
            "-C",
            str(directory),
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "http.followRedirects=false",
            "-c",
            "fetch.fsckObjects=true",
            *args,
        ],
        env={
            "PATH": "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "https",
            "GIT_NO_REPLACE_OBJECTS": "1",
            "LC_ALL": "C",
        },
        timeout=120,
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def fetch(state):
    if shutil.disk_usage(state).free < 21 * 1024**3:
        raise Refused("low-disk")
    repo = state / "main.git"
    if repo.is_symlink():
        raise Refused("invalid-mirror")
    if not repo.exists():
        git(state, "init", "--bare", "--template=", repo.name)
    if git(repo, "rev-parse", "--is-bare-repository").strip() != b"true":
        raise Refused("invalid-mirror")
    git(
        repo,
        "fetch",
        "--depth=1",
        "--no-tags",
        "--no-recurse-submodules",
        "--no-auto-maintenance",
        ORIGIN,
        f"+refs/heads/main:{REF}",
    )
    return repo


def inventory(repo):
    head = git(repo, "rev-parse", "--verify", REF + "^{commit}").decode().strip()
    groups = {}
    for group, paths in GROUPS.items():
        entries = [git(repo, "ls-tree", "-z", head, "--", path) for path in paths]
        if not all(entries):
            raise Refused("missing-input")
        groups[group] = hashlib.sha256(b"".join(entries)).hexdigest()

    def read(group):
        obj = head + ":" + GROUPS[group][0]
        if int(git(repo, "cat-file", "-s", obj)) > 2 * 1024**2:
            raise Refused("oversize-input")
        return tomllib.loads(git(repo, "cat-file", "blob", obj).decode())

    ark, docs = read("ark"), read("docs")
    (rg,) = [e for e in ark["entry"] if e["name"] == "ripgrep"]
    (doc,) = [s for s in docs["source"] if s["name"] == "llama-cpp"]
    if (
        doc.get("requires_ack")
        or doc.get("adapter") != "markdown"
        or doc.get("markdown_suffix") != ".md"
        or "https://raw.githubusercontent.com" + DOC_PATH not in doc["roots"]
        or "raw.githubusercontent.com" not in doc["hosts"]
        or not any(DOC_PATH.startswith(prefix) for prefix in doc["allow_prefixes"])
        or doc.get("deny_prefixes")
        or doc.get("delay", 1) > 1
        or rg["update"] != "github:BurntSushi/ripgrep"
    ):
        raise Refused("policy-changed")
    return {
        "commit": head,
        "groups": groups,
        "ark": {
            "entries": len(ark["entry"]),
            "artifacts": len(ark["artifact"]),
            "trust": Counter(a["verified"] for a in ark["artifact"]),
            "ripgrep_pin": rg["version"],
        },
        "docs": {
            "sources": len(docs["source"]),
            "requires_ack": sorted(
                s["name"] for s in docs["source"] if s.get("requires_ack")
            ),
        },
    }


def request(host, path, method):
    # Fixed destinations only. No proxies, credentials, redirects or downloads.
    conn = http.client.HTTPSConnection(host, timeout=15)
    try:
        conn.request(method, path, headers={"User-Agent": "OpenBeast-Refresh/1.0"})
        reply = conn.getresponse()
        return reply.status, reply.getheader("ETag"), reply.read(512 * 1024 + 1)
    finally:
        conn.close()


def probes():
    raw = "raw.githubusercontent.com"
    # The approved source had no robots rules. Require review on any change.
    if request(raw, "/robots.txt", "GET")[0] != 404:
        raise Refused("robots-changed")
    time.sleep(1)
    status, etag, _ = request(raw, DOC_PATH + ".md", "HEAD")
    if status != 200 or not etag or len(etag) > 256:
        raise Refused("doc-metadata")
    status, _, body = request(
        "api.github.com", "/repos/BurntSushi/ripgrep/releases/latest", "GET"
    )
    if status != 200 or len(body) > 512 * 1024:
        raise Refused("release-metadata")
    release = json.loads(body)
    tag = release["tag_name"]
    if not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", tag) or (
        release["draft"] or release["prerelease"]
    ):
        raise Refused("invalid-release")
    return {"ripgrep_release": tag, "llama_cpp_server_etag": etag}


def snapshot(state):
    data = inventory(fetch(state))

    # Bound the whole HTTPS phase, including DNS and slow byte-by-byte replies.
    # This one-shot POSIX command runs on the main thread.
    def overdue(*_):
        raise Refused("probe-timeout")

    previous = signal.signal(signal.SIGALRM, overdue)
    signal.alarm(60)
    try:
        data["upstream"] = probes()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    return data


def tick(state, now=None):
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        state.is_symlink()
        or state.stat().st_uid != os.getuid()
        or state.stat().st_mode & 0o077
    ):
        raise PermissionError("Use a private directory owned by the service account")
    with (state / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"result": "busy"}
        local = (now or datetime.now(PACIFIC)).astimezone(PACIFIC)
        summary = {
            "checked_at": local.isoformat(),
            "day": local.date().isoformat(),
            "publish_allowed": False,
        }
        try:
            pointer = state / "current.json"
            previous = load(pointer)
            if previous and previous["day"] >= summary["day"]:
                return {**previous, "result": "already-checked"}
            data = snapshot(state)
            summary["commit"] = data.pop("commit")
            payload = canonical(data)
            digest = hashlib.sha256(payload).hexdigest()
            report = state / (digest + ".json")
            if report.exists():
                if report.is_symlink() or report.read_bytes() != payload:
                    raise Refused("damaged-report")
            else:
                atomic(report, payload)
            summary.update(
                result="baseline"
                if not previous
                else "unchanged"
                if digest == previous["digest"]
                else "changed",
                digest=digest,
                groups=data["groups"],
                upstream=data.get("upstream", {}),
                changed_groups=sorted(
                    k
                    for k, v in data["groups"].items()
                    if previous.get("groups", {}).get(k) != v
                ),
            )
            atomic(state / f"day-{local.date().isoformat()}.json", canonical(summary))
            atomic(pointer, canonical(summary))
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            RecursionError,
            subprocess.SubprocessError,
            http.client.HTTPException,
        ) as exc:
            summary.update(
                result="failed",
                error=str(exc) if isinstance(exc, Refused) else type(exc).__name__,
            )
        atomic(state / "attempt.json", canonical(summary))
        return summary


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def status(state):
    current = load(state / "current.json")
    attempt = load(state / "attempt.json")
    return {
        "result": attempt.get("result", "never-run"),
        "current": current,
        "last_attempt": attempt,
        "publish_allowed": False,
    }


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("tick", "status", "launchd"))
    parser.add_argument(
        "--state", type=Path, default=Path.home() / ".local/state/beast-refresh"
    )
    args = parser.parse_args()
    state = args.state.absolute()
    if args.command == "launchd":
        plistlib.dump(
            {
                "Label": "ai.openbeast.refresh",
                "ProgramArguments": [
                    sys.executable,
                    "-I",
                    str(Path(__file__).resolve()),
                    "tick",
                    "--state",
                    str(state),
                ],
                "RunAtLoad": True,
                "ProcessType": "Background",
                "StartCalendarInterval": {"Hour": 0, "Minute": 0},
            },
            sys.stdout.buffer,
        )
        return 0
    result = status(state) if args.command == "status" else tick(state)
    print(json.dumps(result, sort_keys=True, indent=2))
    return int(result["result"] == "failed")


if __name__ == "__main__":
    sys.exit(main())
