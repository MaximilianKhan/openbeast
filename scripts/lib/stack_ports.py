#!/usr/bin/env python3
"""The OpenBeast stack's loopback ports, and which of them an eval agent may reach.

The stack's own services listen on loopback and run outside the measured
agent's sandbox: the identity tool server (:3001, keyless by default), Open
WebUI, SearXNG, beast-chat, the dashboard, the artifact server and the
others below. An agent shell that may reach every loopback port can use
them to step around the eval seal (review finding X03-1). Two consumers
need the same list:

  scripts/eval-netlock.sh   refuses TCP to these ports on loopback for the
                            eval-host containers, except the arm's model port
  evals/audit/integrity_scan.py
                            flags a transcript command that addresses one

Ports come from scripts/lib/conf.sh (the conf keys and their env overrides)
at the time they are asked for. The three fixed ports (3000, 3001, 8888) are
fixed in start.sh, and the beast-diffusion ports come from the same env
variables scripts/video.sh reads.

Two classes:

  service    never a model endpoint: a model port equal to one is refused
  inference  llama-server, the router, beast-gate, hydra: refused unless it
             is the arm's own model port (--model-port)

The v5 units that open loopback ports of their own (176's fixture server
defaults to :8000) must never collide with a refused port: `deny` checks
them and refuses when one does.

  python3 scripts/lib/stack_ports.py list [--json]
  python3 scripts/lib/stack_ports.py deny --model-port 8091 [--model-port ...]
        prints the refused ports, space-separated; exit 1 with the reason on
        a collision (a model port that is a service port, a unit port that
        would be refused)
  python3 scripts/lib/stack_ports.py unit-ports [--json]

Stdlib only; Python 3.9 compatible.
"""
from __future__ import annotations

import argparse
import base64
import glob
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import zlib

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# name -> (class, bash expression evaluated after sourcing conf.sh)
_FROM_CONF = (
    ("tool_server", "service", "3001"),                   # start.sh: fixed
    ("open_webui", "service", "3000"),                    # start.sh: fixed
    ("searxng", "service", "8888"),                       # start.sh: fixed
    ("dashboard", "service", "$DASHBOARD_PORT"),
    ("chat", "service", "$CHAT_PORT"),
    ("artifact", "service", "$ARTIFACT_PORT"),
    ("ntfy", "service", "$NTFY_PORT"),
    ("instinct", "service", "$INSTINCT_PORT"),
    ("den_opencode", "service", "$(_ob_conf_value DEN_OPENCODE_PORT 2>/dev/null || echo 49380)"),
    ("video", "service", "${BEAST_VIDEO_PORT:-3010}"),               # scripts/video.sh
    ("video_engine", "service", "${BEAST_VIDEO_ENGINE_PORT:-8188}"),  # scripts/video.sh
    ("llama", "inference", "$(p=${INFERENCE_URL##*://}; p=${p%%/*}; [[ $p == *:* ]] && echo ${p##*:} || echo 80)"),
    ("router", "inference", "$ROUTER_PORT"),
    ("gate", "inference", "$EDGE_PORT"),
    ("hydra", "inference", "$HYDRA_PORT"),
)


class Collision(Exception):
    pass


def resolve(repo: str = REPO, env: dict | None = None) -> list[dict]:
    """[{name, cls, port}] read from repo's scripts/lib/conf.sh. Raises
    RuntimeError when conf.sh cannot be read (never a guessed list)."""
    conf = os.path.join(repo, "scripts", "lib", "conf.sh")
    if not os.path.isfile(conf):
        raise RuntimeError(f"no {conf}: the stack's ports cannot be read")
    body = 'source "$1" >/dev/null 2>&1 || exit 3\n' + "".join(
        f'printf "%s %s %s\\n" {n} {c} "{e}"\n' for n, c, e in _FROM_CONF)
    e = dict(os.environ if env is None else env)
    e["REPO_DIR"] = repo
    r = subprocess.run(["bash", "-c", body, "stack_ports", conf], capture_output=True, text=True,
                       env=e, timeout=60, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise RuntimeError(f"sourcing {conf} failed (exit {r.returncode}): {r.stderr.strip()[:300]}")
    out = []
    for ln in r.stdout.splitlines():
        parts = ln.split()
        if len(parts) != 3 or not parts[2].isdigit() or not 0 < int(parts[2]) < 65536:
            raise RuntimeError(f"conf.sh gave an unreadable port line: {ln!r}")
        out.append({"name": parts[0], "cls": parts[1], "port": int(parts[2])})
    if len(out) != len(_FROM_CONF):
        raise RuntimeError(f"conf.sh gave {len(out)} of {len(_FROM_CONF)} ports")
    return out


# --- the units' own loopback ports -------------------------------------------------------------

_UNIT_PORT = re.compile(
    rb"(?:127\.0\.0\.1|localhost)[:\"', ]+(\d{2,5})\b"
    rb"|\bport\s*(?::\s*int\s*)?[=:,]\s*(\d{2,5})\b"
    rb"|\bPORT\b[^\n]{0,30}?\b(\d{4,5})\b")
_BLOB = re.compile(r"blob = zlib\.decompress\(base64\.b64decode\(''\.join\('''\n(.*?)'''", re.S)


def _texts(task_json: str):
    """The task file's own text and every embedded zlib'd tar fixture's files."""
    yield "", task_json.encode()
    try:
        doc = json.loads(task_json)
    except ValueError:
        return
    setups = []
    for v in [doc] + list(doc.get("variants") or []):
        if isinstance(v, dict) and isinstance(v.get("setup"), str):
            setups.append(v["setup"])
    for s in setups:
        for b in _BLOB.findall(s):
            try:
                raw = zlib.decompress(base64.b64decode("".join(b.split())))
                with tarfile.open(fileobj=io.BytesIO(raw)) as t:
                    for m in t.getmembers():
                        if m.isfile():
                            f = t.extractfile(m)
                            if f:
                                yield m.name, f.read()
            except (ValueError, zlib.error, tarfile.TarError, OSError):
                continue


def unit_ports(repo: str = REPO, suite: str = "v5") -> dict:
    """{port: [task files]} for the literal loopback / default ports the
    suite's units name (prompt, setup, fixture files)."""
    man_path = os.path.join(repo, "evals", "suites", f"{suite}.json")
    with open(man_path) as f:
        nums = {int(u["task"]) for u in json.load(f).get("units", [])}
    found: dict = {}
    for path in sorted(glob.glob(os.path.join(repo, "evals", "tasks", "*.json"))):
        m = re.match(r"(\d+)", os.path.basename(path))
        if not m or int(m.group(1)) not in nums:
            continue
        with open(path) as f:
            text = f.read()
        for _member, data in _texts(text):
            for hit in _UNIT_PORT.finditer(data):
                port = int(next(g for g in hit.groups() if g))
                if 0 < port < 65536:
                    found.setdefault(port, set()).add(os.path.basename(path))
    return {p: sorted(v) for p, v in sorted(found.items())}


# --- the deny list -------------------------------------------------------------------------------

def deny_ports(stack: list[dict], model_ports, units: dict | None = None) -> list[int]:
    """The ports to refuse on loopback: every stack port except the model
    ports. Raises Collision when a model port is a service port, or when a
    unit's own port would be refused."""
    model = {int(p) for p in model_ports}
    if not model:
        raise Collision("no model port given: name the arm's model port (e.g. the gate's)")
    bad = sorted({s["port"] for s in stack if s["cls"] == "service" and s["port"] in model})
    if bad:
        names = [s["name"] for s in stack if s["port"] in bad]
        raise Collision(f"model port {bad} is a stack service port ({', '.join(names)}): "
                        "an arm must not use the tool server or another service as its model")
    deny = sorted({s["port"] for s in stack} - model)
    hit = {p: f for p, f in (units or {}).items() if p in deny}
    if hit:
        raise Collision("a v5 unit uses a loopback port the lock would refuse: "
                        + "; ".join(f"{p} ({', '.join(f)})" for p, f in hit.items())
                        + ": move the stack service or the unit's port")
    return deny


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("deny")
    p.add_argument("--model-port", type=int, action="append", default=[])
    p.add_argument("--no-units", action="store_true", help="skip the unit-port collision check")
    p = sub.add_parser("unit-ports")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "unit-ports":
            u = unit_ports()
            print(json.dumps(u) if a.json else "\n".join(f"{p} {' '.join(f)}" for p, f in u.items()))
            return 0
        stack = resolve()
        if a.cmd == "list":
            print(json.dumps(stack) if a.json else
                  "\n".join(f"{s['port']:>5} {s['cls']:<9} {s['name']}" for s in stack))
            return 0
        print(" ".join(map(str, deny_ports(stack, a.model_port, None if a.no_units else unit_ports()))))
        return 0
    except (Collision, RuntimeError, OSError, ValueError) as e:
        print(f"stack_ports: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
