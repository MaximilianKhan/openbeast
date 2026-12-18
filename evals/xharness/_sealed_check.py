#!/usr/bin/env python3
"""Run ONE check command the way the measured agent ran it, and exit with its
return code. Used by evals/xharness/bestofk.py to replay an attempt's own
checks during selection.

The command goes through agents/tools.bash (unchanged), with OPENBEAST_EVAL=1,
so it gets exactly the agent's confinement: the oracle seal's command-text
refusal, and on macOS the sandbox-exec profile that denies reads of
evals/tasks, evals/refs, evals/suites (the grader and the reference
solutions) and every outbound connection but loopback. A check therefore
cannot read the hidden grader any more than the agent could.

stdin: the command. argv: timeout seconds, workdir.
stdout: the tool's output (for the ledger). Exit: the command's return code;
124 on timeout, 126 when the seal refused it before it ran.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "agents")


def main() -> int:
    timeout = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    workdir = sys.argv[2] if len(sys.argv) > 2 else "/tmp"
    command = sys.stdin.read()
    os.environ["OPENBEAST_EVAL"] = "1"
    os.environ["AGENT_WORKDIR"] = workdir
    sys.path.insert(0, AGENTS)
    import tools

    seen: dict = {}
    real = tools.run_reaped

    def recording(*a, **kw):
        try:
            rc, out = real(*a, **kw)
        except BaseException:
            seen["rc"] = 124
            raise
        seen["rc"] = rc
        return rc, out

    tools.run_reaped = recording
    out = tools.bash(command, timeout=timeout)
    sys.stdout.write(out[-4000:])
    if "rc" not in seen:
        return 126                       # refused before it ran (the seal)
    if out.startswith("Error: command timed out"):
        return 124
    return int(seen["rc"]) & 0xFF if seen["rc"] >= 0 else 125


if __name__ == "__main__":
    sys.exit(main())
