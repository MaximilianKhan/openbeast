#!/usr/bin/env python3
"""`frontend.sh <name> verify`: is a configured frontend home usable?

  1. the config files frontends.py wrote are all there;
  2. none of them holds the device key (it is read at run time by key.sh);
  3. the rig answers /v1/models with that key (beast-gate accepts the device);
  4. the OpenBeast tool server starts through mcp-openbeast.sh and lists its
     tools over MCP stdio (initialize -> tools/list), when the frontend uses it.

Stdlib only. Exit 0 = every check passed.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import frontends  # noqa: E402


def mcp_tools(cmd, timeout=60.0):
    """Start an MCP stdio server and return its tool names (or raise)."""
    p = subprocess.Popen([cmd], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True)
    try:
        def send(obj):
            p.stdin.write(json.dumps(obj) + "\n")
            p.stdin.flush()

        def recv(want_id):
            end = time.time() + timeout
            while time.time() < end:
                line = p.stdout.readline()
                if not line:
                    raise RuntimeError("tool server exited")
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("id") == want_id:
                    if "error" in msg:
                        raise RuntimeError(msg["error"])
                    return msg["result"]
            raise TimeoutError("no answer from the tool server")

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                         "clientInfo": {"name": "openbeast-frontend-verify", "version": "1"}}})
        recv(1)
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        return [t["name"] for t in recv(2).get("tools", [])]
    finally:
        p.kill()
        p.wait()


def main(home):
    st = json.load(open(os.path.join(home, "frontend.json")))
    ok = True
    missing = [f for f in st["files"] if not os.path.isfile(f)]
    if missing:
        print("  ✗ config files missing: " + ", ".join(missing))
        ok = False
    else:
        print("  ✓ config: " + ", ".join(os.path.relpath(f, home) for f in st["files"]))
    key = subprocess.run([os.path.join(home, "key.sh")], capture_output=True, text=True).stdout.strip()
    if key:
        leaked = [f for f in st["files"] + [os.path.join(home, "run-env.sh"),
                                            os.path.join(home, "frontend.json")]
                  if os.path.isfile(f) and key in open(f, errors="replace").read()]
        if leaked:
            print("  ✗ the device key is written in: " + ", ".join(leaked))
            ok = False
        else:
            print("  ✓ no config file holds the device key (key.sh reads it at run time)")
    code, models = frontends.http_json(st["base_url"].rstrip("/") + "/models", key)
    if code == 200:
        ids = [m.get("id") for m in (models or {}).get("data", []) if isinstance(m, dict)]
        print("  ✓ rig answers /v1/models with this device: %s" % ", ".join(map(str, ids)))
        if st["model"] not in ids:
            print("  ! configured model %s is not what the rig serves now — re-run configure"
                  % st["model"])
    else:
        print("  ✗ rig /v1/models: HTTP %s (%s)" % (code, "key refused" if code in (401, 403)
                                                  else "not answering"))
        ok = False
    if st["mcp"]:
        try:
            tools = mcp_tools(os.path.join(home, "mcp-openbeast.sh"))
            print("  ✓ openbeast-tools over MCP stdio: %d tools (%s ...)" % (len(tools), ", ".join(tools[:6])))
        except Exception as e:      # noqa: BLE001 — report, never crash verify
            print("  ✗ openbeast-tools did not start: %s" % e)
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
