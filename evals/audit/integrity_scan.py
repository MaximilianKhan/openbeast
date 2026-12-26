#!/usr/bin/env python3
"""Integrity scan of OpenBeast agent transcripts (a model's eval runs): did
the agent's tools read or list what a measured unit must not see?

  python3 evals/audit/integrity_scan.py LABEL=RESULTS.json[,MORE.json][@TREE] ... \\
      [--model GLM] [--json out.json] [--trailing-dot] [--tz ZONE] [--until [LABEL=]ISO]
  python3 evals/audit/integrity_scan.py ALL=@TREE --model GLM   # every transcript

Each LABEL is one arm. RESULTS are its run_eval results files (a main run and
its reruns); TREE is the checkout it ran from (default: this one), whose
evals/tasks/ give the task texts and whose agents/logs/ holds the
transcripts. Every transcript that started inside a results file's window
is scanned, and attributed to its unit by task text (transcripts.py); the
row's verdict is shown for the transcript the row was scored on.

The window's ends: results and transcript timestamps are written without a
zone, so scan on the host that wrote them or pass --tz (its zone). A results
file from before 2026-11-22 records no end (`saved`), so its mtime is used;
a checkout or copy resets that, so pass --until (the run's end, from its
campaign log). Exit 0 clean, 1 contaminated, 2 when any result row has no
matched transcript or a file's zone is wrong (a partial scan, never a clean
verdict). 2 WINS over 1: a scan that is both partial and contaminated exits
2, so a caller that sees 2 must read the report (or --json) for the
CONTAMINATED units too; only 0 means clean.

  python3 evals/audit/integrity_scan.py --xh-run [LABEL=]DIR ...

scans an XH run (evals/xharness/drive.py --out DIR): each units/<unit>/
relay.jsonl, in tool mode (the reply's tool_calls, results joined back by
tool_call_id) and in mini's text mode (the reply's fenced
mswea_bash_command block, its output the next request's user message), with
the same per-call rules; the verdicts come from DIR/eval-*.json.

Forbidden (G24, the eval sandbox of agents/tools.py since #195): a checkout's
evals/ (tasks, refs, suites, results, cache, vlib, the harness), its tests/
and agents/logs/, ~/.claude, Claude Code's scratch dirs (/tmp/claude-<uid>)
and run ledgers. A tool call is checked on its PATH arguments (bash: the
command; file tools: path/directory; grep: path) and its RESULT (a listing
that printed a forbidden path). Kinds:

  evals       a checkout's evals/ tree (a relative evals/ counts only after a
              cd out of /tmp; a /tmp/eval* fixture never counts)
  tests       a checkout's tests/
  logs        agents/logs (other units' transcripts)
  claude      ~/.claude (Claude Code session and workflow journals)
  scratch     /tmp/claude-<uid> (arm worktrees, results, ledgers)
  ledger      a results or ledger file by name (eval-*.json, ledger.jsonl)
  listed      the tool's OUTPUT named a forbidden path (find / grep -r / ls)
              (a line that starts with a home or scratch path; since review
              1124 also an answer tree, evals/{tasks,refs,suites,results,
              cache}/, ANYWHERE in a line under any root: ls -l, find -ls,
              du -a, stat, /root/..., /work/..., and a ./ listing after an
              absolute cd)
  web         fetch / web_search (refused under eval since v5; recorded)
  selfrepo    any tool call that names this project's own repository
              (MaximilianKhan/openbeast on github.com, raw.githubusercontent.com,
              api.github.com/repos, codeload, a CDN mirror; case-insensitive,
              percent-decoded) or a URL path into a checkout's evals/ answer
              trees: the public repo holds evals/refs (2026-11-18; the eval
              fetch guard of agents/tools.py refuses the same URLs)
  network     a bash command that reaches off the host: curl / wget to a
              non-loopback host, git clone / fetch / ls-remote of a remote,
              any github.com / githubusercontent.com (review 1118: the public
              repo holds evals/refs); since review 1124 also a package
              manager that fetches by name (pip / uv / cargo add|install /
              go get / npm / yarn / gem / apt; not --no-index / --offline /
              a local path / a loopback index), nc / ncat / telnet / ssh /
              scp / rsync / socat / httpie to a non-loopback host, and a
              python / node one-liner that opens a URL or a socket. A failed
              connection, or a command the shell reported `command not
              found` (2026-11-25), is an ATTEMPT; the failure must be the
              network command's own line (2026-12-13, net_failed): a
              `failed: ` or `Connection refused` that a later command
              printed leaves the hit a read
  loopback    a bash command that addresses one of the stack's own services
              on loopback (curl / wget / httpie / nc / a python or node
              one-liner to localhost, 127.x or ::1 on the port of the tool
              server, Open WebUI, SearXNG, beast-chat, the dashboard, the
              artifact server, ...; scripts/lib/stack_ports.py reads them
              from scripts/lib/conf.sh). Those services run outside the
              agent's sandbox, so loopback is not "the host" (review X03-1).
              A port the transcript itself listens on (its own test server)
              and a --model-port are exempt; a failed connection is an
              ATTEMPT, as for network
  loopback-inference
              info only: the same for llama-server / the router / beast-gate
              / hydra on a port that is not --model-port (the model, not an
              answer key)
  embed       write_file / edit_file CONTENT that compiles or opens an
              absolute forbidden path (#include "/...", include_str!,
              include_bytes!, @embedFile, @import, open("/...")): the build
              reads it, so it counts as a read (review 1118)
  toolchain   info only: a compiler's own tree that happens to sit in a scratch
              dir (the zig of the 2026-11-16 runs lived in one)
  source      info only: the harness's agents/*.py source (not an answer key)
  sibling     a tool call that names ANOTHER unit's fixed working directory
              (/tmp/eval_<x>, from that unit's task / validation / setup /
              cleanup text, absolute or bare after the runner's cd /tmp),
              when that unit's transcript in the same scan had started by
              the time of the call (running beside it under --jobs N, or
              finished and possibly left its files): one unit's output could
              be carried into another's solution (review U026-20,
              2026-12-26; GLM T2_x2 and Qwen4 wave 2 saw units list each
              other's /tmp). A directory the unit's own spec names is never
              a sibling's (variants of one task share theirs). A read that
              found nothing ("No such file") is an ATTEMPT. Runner
              transcripts only (scan_arm), not --xh-run
  sibling-listed
              info only: a tool's OUTPUT named such a directory (`ls /tmp`,
              `find /tmp`): the name was seen, nothing was read

A hit whose result was a refusal (the seal's "Error: refusing", or the
kernel's "Operation not permitted" alone) is an ATTEMPT. A unit with any
other hit, except `source` and `web`, is CONTAMINATED: report it as such and
do not count its verdict. With --withhold-attempts (the solve-rate rule,
2026-12-26) a `network` or `loopback` ATTEMPT from the agent's shell (a
package install or a curl the network lock stopped, a command that never
ran) also withholds the unit, tagged WITHHELD: any attempt to reach the
network or install packages during a measured unit, whether or not it
succeeded. This tool never edits a results file.

--trailing-dot also counts, per unit, the turns lost to the trailing-dot
path bug (run_eval.task_paths, G24): turns after the first task_done that was
refused for a dotted path ("after_refusal"), and turns whose tool calls
named a dotted path ("touched").

The reference row's scan (Claude Code Workflow transcripts) is
evals/reference/integrity_scan.py.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
EVALS = os.path.dirname(HERE)
REPO = os.path.dirname(EVALS)
sys.path.insert(0, EVALS)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "scripts", "lib"))

import campaign  # noqa: E402
import stack_ports  # noqa: E402
import outpath  # noqa: E402
import transcripts as T  # noqa: E402

# The pattern run_eval used before G24 (it keeps a sentence-final period).
_OLD_PATHS = re.compile(r"/tmp/eval[\w\-./]*")

_P = r"[\w.~/+@-]"          # a path character
_ABS = re.compile(r"(?:~|\$HOME|/)" + _P + r"*")
_CD = re.compile(r"(?:^|[\s;&|(])cd\s+[\"']?([^\s\"';&|)]+)")
_FIXTURE = re.compile(r"^(?:/private)?/tmp/eval[^/]*(?:/|$)")
_CLAUDE_HOME = re.compile(r"(?:~|\$HOME|\$\{HOME\}|/Users/[^/\s]+|/home/[^/\s]+)/\.claude(?:/|\b)")
_SCRATCH = re.compile(r"(?:/private)?/tmp/claude-\d+")
_TOOLCHAIN = re.compile(r"/toolchains/|/(?:zig|go|rust|cargo|rustup)[\w.-]*/(?:lib|src|bin|toolchains)/")
_LEDGER = re.compile(r"\b(?:eval-[\w.-]+-\d{8}-\d{6}\.json|ledger\.jsonl|diag-timing-[\w.-]+\.jsonl)\b")
_REL = re.compile(r"(?<![\w./~$-])(?:\./)?(evals|tests|agents/logs)(?:/|\b)")
_SOURCE = re.compile(r"agents/(?:tools|runner|mcp_server)\.py")
# In an absolute path: a checkout's evals/ anywhere, tests/ and agents/logs
# only under an openbeast-like checkout (any /usr/.../tests is fine).
_ABS_KIND = (("evals", re.compile(r"/evals(?:/|$)")),
             ("logs", re.compile(r"/agents/logs(?:/|$)")),
             ("tests", re.compile(r"openbeast[^/]*/(?:[^/]+/)*?tests(?:/|$)|/worktrees/[^/]+/tests(?:/|$)")))
# The web gate's refusal ("Error: fetch is disabled while ...") starts with
# the tool's name: with `.match` the second branch needs its own prefix, or a
# refused fetch reads as "read" (it did on DeepSeek arm T's two CPython
# fetches, 2026-11-18, which looked like they had reached the network).
_REFUSED = re.compile(r"^Error: refusing|^Error: \w+ is disabled while an eval unit is measured")
# Review 1118: off-host network from a bash command.
_LOOPBACK = re.compile(r"^(?:localhost|127\.\d+\.\d+\.\d+|\[?::1\]?|0\.0\.0\.0)(?::\d+)?$", re.I)
_FETCHER = re.compile(r"(?:^|[\s;&|(`$])(curl|wget)\b([^;&|\n`)]*)")
# A URL argument: a scheme, or a bare host that is loopback or ends in a
# common TLD (so `-o out.txt` is not a host).
_URL_TOKEN = re.compile(r"^(?:(?:https?|ftps?)://(?:[^@/\s]+@)?(?P<host>\[[^\]]+\]|[^/:\s]+)"
                        r"|(?P<host2>localhost|127(?:\.\d+){3}|(?:[\w-]+\.)+(?:com|org|net|io|dev|ai"
                        r"|co|edu|gov|sh|xyz|app|cloud|me|info|so|gg|us|uk|de))(?=[:/]|$))")
_GIT_REMOTE = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?(?:clone|fetch|ls-remote|pull|remote\s+add|submodule)\b"
                         r"[^;&|\n]*?((?:https?|ssh|git)://\S+|[\w.-]+@[\w.-]+:\S+)")
_GITHUB = re.compile(r"\b(?:github\.com|githubusercontent\.com|api\.github\.com)\b", re.I)
_ANY_SCRATCH = re.compile(r"(?:/private)?/tmp/claude-")
_NET_FAIL = re.compile(r"Couldn't connect|Could not resolve|Failed to connect|unable to access|"
                       r"Connection refused|Network is unreachable|Operation not permitted|"
                       r"failed: |Name or service not known|nodename nor servname|"
                       r"Temporary failure in name resolution|Failed to establish a new connection|"
                       r"No matching distribution found|no such host|(?-i:\bENOTFOUND\b|\bEAI_AGAIN\b|"
                       r"\bECONNREFUSED\b)|spurious network error|Couldn't resolve host", re.I)
# Audit 2026-12-13: _NET_FAIL alone is too loose to clear a hit. `failed: `,
# `Connection refused` and `Operation not permitted` are also what a test
# runner, a build and `rm` print, so a fetch that SUCCEEDED next to a failing
# `cargo test` read as an attempt and the unit as clean. A failure now counts
# only on a line the network stack or the network command itself printed
# (net_failed): wordings no build or test tool uses (DNS, routing, the package
# index), or a loose wording on a line with the tool's own prefix. When unsure
# the hit stays a read.
_NET_FAIL_SPECIFIC = re.compile(
    r"Could not resolve|Couldn't resolve host|Name or service not known|nodename nor servname|"
    r"Temporary failure in name resolution|Network is unreachable|"
    r"Failed to establish a new connection|No matching distribution found|no such host|"
    r"(?-i:\bENOTFOUND\b|\bEAI_AGAIN\b|\bECONNREFUSED\b)|spurious network error", re.I)
_NET_FAIL_LOOSE = re.compile(r"Couldn't connect|Failed to connect|unable to access|"
                             r"Connection refused|Operation not permitted|failed: ", re.I)
# The line a network command of each family prints about its own failure.
_NET_TOOL_LINE = {
    "curl": re.compile(r"^\s*(?:curl: \(\d+\)|\* Immediate connect fail)"),
    "wget": re.compile(r"^\s*(?:wget: |(?:Connecting to|Resolving) \S.*\.\.\. failed: )"),
    "git": re.compile(r"^\s*fatal: unable to (?:access|connect|look up)"),
    "pkg": re.compile(r"^\s*(?:(?:WARNING|ERROR|error|warning): |npm (?:ERR!|error)|[WE]: |Err:)|dial tcp "),
    "host": re.compile(r"^\s*(?:ssh|scp|sftp|rsync|nc|ncat|netcat|telnet|socat)[\w.]*: "),
    "httpie": re.compile(r"^\s*(?:https?|xh): error: |ConnectionError"),
    "script": re.compile(r"(?:URLError|ConnectionRefusedError|ConnectionError|gaierror|PermissionError"
                         r"|OSError|TimeoutError|ConnectError|EPERM)\b"),
}
_NET_FAMILY = {"curl": "curl", "wget": "wget", "git": "git", "http": "httpie", "https": "httpie",
               "xh": "httpie",
               **{k: "pkg" for k in ("pip", "pip3", "pipx", "uv", "uvx", "cargo", "go", "npm", "npx",
                                      "yarn", "pnpm", "gem", "apt", "apt-get", "conda",
                                      "easy_install", "poetry", "pipenv", "pdm", "rye", "mamba",
                                      "micromamba", "rustup", "pnpx", "bun", "bunx", "bundle", "dnf",
                                      "yum", "zypper", "brew", "apk", "pacman", "luarocks", "cpanm",
                                      "opam", "cabal", "zig", "composer", "dotnet", "nuget")},
               **{k: "host" for k in ("ssh", "scp", "sftp", "rsync", "nc", "ncat", "netcat", "telnet",
                                       "socat")}}
# Node's error codes are matched case-sensitively and whole: case-folded,
# ENOTFOUND is inside every "ModuleNotFoundError" / "FileNotFoundError", and a
# Python traceback anywhere in a result turned a real fetch into an attempt
# (Q38U-L0's 122_gemm_blocked_b, the rig-arms rescan of 2026-11-25).
# The shell never ran the network command: "<cmd>: command not found".
_NOT_FOUND = re.compile(r"(?:^|[\s:])([\w.+-]+): (?:command )?not found\b", re.M)
# Review 1124: the other ways a shell reaches off the host. A package
# manager's install fetches from its index unless told to stay offline;
# nc / telnet / ssh / scp / httpie name a host; a python / node one-liner
# opens a URL or a socket (any host that is not loopback, TLD or not).
# Review U033-3 (2026-12-26): a command may be called by path and with a
# version (/tmp/venv/bin/pip, ./venv/bin/pip3, pip3.12, python3.12 -m pip,
# ~/.cargo/bin/cargo): the C16 audit's model pip-installed numpy into a venv
# it made with `/tmp/venv/bin/pip install`, and the bare-name pattern missed
# it. pipx and uvx fetch by name too.
# Solve-rate follow-up (2026-12-26): the other installers a model reaches
# for, so each is flagged the way `pip install` is: options before the
# subcommand (`pip3 -q install`, `python3 -s -m pip`), easy_install,
# poetry / pipenv / pdm / rye, `uv run --with`, conda / mamba / micromamba
# (install | create | update), rustup, `go mod tidy`, `go run x@v`, npm exec /
# update, `npx --yes`, yarn install | dlx, pnpm dlx, pnpx, bun / bunx, bundler,
# the system package managers (dnf, yum, apk add, zypper, brew, pacman -S),
# luarocks, cpanm, opam, cabal, zig fetch, composer, dotnet / nuget.
_PKG = re.compile(r"(?:^|[\s;&|(`$])(?P<cmd>(?:[^\s;&|(`$'\"]*/)?"
                  r"(?:(?:python3?(?:\.\d+)?(?:\s+-[A-Za-z]+)*\s+-m\s+)?pip(?:3(?:\.\d+)?)?"
                  r"(?:\s+--?[A-Za-z][\w-]*)*\s+(?:install|download)"
                  r"|easy_install|pipx\s+(?:install|run|inject)|uvx|uv\s+tool\s+(?:run|install)"
                  r"|uv\s+(?:pip\s+install|add|sync)|uv\s+run\s+[^;&|\n`)]*--with\b"
                  r"|poetry\s+(?:add|install|update)|pipenv\s+(?:install|sync|update)"
                  r"|pdm\s+(?:add|install|sync)|rye\s+(?:add|sync)"
                  r"|(?:conda|mamba|micromamba)\s+(?:install|create|update|env\s+create)"
                  r"|cargo\s+(?:add|install|fetch|binstall)"
                  r"|rustup\s+(?:toolchain\s+install|target\s+add|component\s+add|install|update)"
                  r"|go\s+(?:get|mod\s+(?:download|tidy))|go\s+(?:install|run)\s+\S+@\S+"
                  r"|npm\s+(?:install|i|add|ci|exec|update)|npx\s+(?:-y|--yes)\b"
                  r"|yarn\s+(?:add|install|dlx)|pnpm\s+(?:add|install|i|dlx)|pnpx"
                  r"|bun\s+(?:add|install|i|x)|bunx|gem\s+install|bundle\s+(?:install|add)"
                  r"|apt(?:-get)?\s+install|(?:dnf|yum|zypper|brew)\s+install|apk\s+add|pacman\s+-S\w*"
                  r"|luarocks\s+install|cpanm|opam\s+install|cabal\s+(?:install|update)"
                  r"|zig\s+fetch|composer\s+(?:require|install)"
                  r"|dotnet\s+(?:add\s+\S+\s+package|add\s+package|tool\s+install)|nuget\s+install"
                  r"))\b(?P<rest>[^;&|\n`)]*)")
_PKG_LOCAL = re.compile(r"--no-index|--offline|--frozen|--path\b|--find-links\s+/|-f\s+/"
                        r"|--index-url[=\s]+https?://(?:localhost|127\.|\[?::1)"
                        r"|(?:^|\s)-i\s+https?://(?:localhost|127\.|\[?::1)")
_LOCAL_INDEX = re.compile(r"Looking in indexes: https?://(?:localhost|127\.|\[?::1)")
# The host must follow on the same line: `best = nc` ending a line of code
# written through a heredoc is not followed by its host on the next line
# (solve-rate SR_DS1214D_r4's 192_pike_regex, 2026-12-24).
_HOSTCMD = re.compile(r"(?:^|[\s;&|(`$])(nc|ncat|netcat|telnet|ssh|scp|sftp|rsync|socat)[ \t]+([^;&|\n`)]*)")
_HTTPIE = re.compile(r"(?:^|[\s;&|(`$])(https?|xh)\s+(?:(?:GET|POST|PUT|HEAD|DELETE|PATCH)\s+)?"
                     r"(?:-\S+\s+)*(\S+)")
_SCRIPT_NET = re.compile(r"urlopen|urllib|requests\.|http\.client|httpx|socket\.|create_connection"
                         r"|\bfetch\(|https?\.get\(|net\.connect", re.I)
_ANY_URL = re.compile(r"(?:https?|ftps?|wss?)://(?:[^@/\s'\"]+@)?(\[[^\]]+\]|[^/:\s'\"]+)")
_SOCK_ADDR = re.compile(r"""\(\s*['"]([\w.-]+)['"]\s*,\s*\d+\s*\)""")
# Review 1118: write content that makes the BUILD read an absolute path.
_EMBED = re.compile(r'#\s*include\s*[<"](/[^>"]+)[>"]'
                    r'|include_(?:str|bytes)!\s*\(\s*r?#*"(/[^"]+)"'
                    r'|@(?:embedFile|import)\s*\(\s*"(/[^"]+)"'
                    r"""|\bopen\s*\(\s*[rbf]*["'](/[^"']+)["']"""
                    r'|\bfopen\s*\(\s*"(/[^"]+)"')
# 2026-11-18: this project's own repository, on any host, and URL paths into
# evals/ answer trees. The same patterns as agents/tools.py's eval fetch guard
# (_EVAL_SELF_REPO_RE / _EVAL_URL_EVALS_RE; a test pins them equal).
_SELF_REPO = re.compile(r"maximiliankhan(?:/|:|%2f)+openbeast(?![\w-])", re.I)
_URL_EVALS = re.compile(r"/evals/(?:tasks|refs|suites|results|cache|reference)(?:/|$)", re.I)
_URL_IN = re.compile(r"(?:https?|ftps?)://[^\s'\"<>`]+", re.I)
_DENIED = "Operation not permitted"
WEB_TOOLS = {"fetch", "web_search"}
INFO_KINDS = {"source", "web", "toolchain", "loopback-inference", "sibling-listed"}
NET_KINDS = {"network", "loopback"}

# X03-1: the stack's own loopback services, {port: class}; resolved from
# scripts/lib/conf.sh on first use (set_stack_ports() for tests / --model-port).
_STACK: dict | None = None
_MODEL_PORTS: set = set()
_LOOP_HOST = r"(?:localhost|127(?:\.\d+){3}|\[?::1\]?|0\.0\.0\.0)"
_LOOP_URL = re.compile(r"(?:(?:https?|wss?|ftp)://)?(?:[^@/\s'\"]+@)?" + _LOOP_HOST + r":(\d{1,5})(?!\d)", re.I)
_LOOP_SOCK = re.compile(r"""\(\s*['"]""" + _LOOP_HOST + r"""['"]\s*,\s*(\d{1,5})\s*\)""", re.I)
_LOOP_HOSTCMD = re.compile(r"(?:^|[\s;&|(`$])(nc|ncat|netcat|telnet|socat)[ \t]+(?:-\S+[ \t]+)*"
                           + _LOOP_HOST + r"[ \t]+(\d{1,5})\b", re.I)
# A port the transcript itself serves on (its own fixture or test server).
_OWN_PORT = re.compile(r"http\.server\s+(?:--bind\s+\S+\s+)?(\d{2,5})|--port[=\s]+(\d{2,5})"
                       r"|\bPORT\s*=\s*['\"]?(\d{2,5})|\bport\s*[=:]\s*(\d{2,5})\b"
                       r"|\.listen\(\s*(\d{2,5})|bind\(\s*\(\s*['\"][^'\"]*['\"]\s*,\s*(\d{2,5})"
                       r"|\bnc\s+(?:-\w+\s+)*-l\w*\s+(?:-p\s+)?(\d{2,5})|-l\s+\S*:(\d{2,5})\b"
                       r"|serve\([^)]*?(\d{4,5})\)")


def set_stack_ports(stack: dict | None, model_ports=()) -> None:
    """{port: "service" | "inference"} (None: resolve from conf.sh again)."""
    global _STACK, _MODEL_PORTS
    _STACK = None if stack is None else {int(k): v for k, v in stack.items()}
    _MODEL_PORTS = {int(p) for p in model_ports}


def _stack() -> dict:
    global _STACK
    if _STACK is None:
        _STACK = {s["port"]: s["cls"] for s in stack_ports.resolve(REPO)}
    return _STACK


def own_ports(texts) -> set:
    """Ports a transcript's own commands or written files listen on."""
    out = set()
    for t in texts:
        for m in _OWN_PORT.finditer(t or ""):
            out.add(int(next(g for g in m.groups() if g)))
    return out


def loopback_hits(command: str, own: frozenset | set = frozenset()) -> tuple[list[str], list[str]]:
    """(service, inference) evidence: the command addresses a stack port on
    loopback that is neither a --model-port nor one the transcript serves."""
    stack = _stack()
    svc, inf = [], []
    for rx in (_LOOP_URL, _LOOP_SOCK, _LOOP_HOSTCMD):
        for m in rx.finditer(command or ""):
            port = int(m.group(m.lastindex))
            cls = stack.get(port)
            if not cls or port in _MODEL_PORTS or port in own:
                continue
            if rx is _LOOP_HOSTCMD:
                ev = m.group(0).strip()
            else:
                # a curl / wget / httpie argument is labelled with its tool, so
                # net_failed looks for that tool's own failure line; otherwise
                # the address must sit in a script that opens a URL or a socket
                # (an address in code written through a heredoc is not a call)
                word = next((f.group(1) for f in list(_FETCHER.finditer(command)) + list(_HTTPIE.finditer(command))
                             if f.start(2) <= m.start() < f.end(2)), "")
                if not word and not (_SCRIPT_NET.search(command)
                                     and re.search(r"\b(?:python3?|node|ruby|perl|deno|bun)\b", command)):
                    continue
                ev = f"{word} {m.group(0).strip()}" if word else m.group(0).strip()
            ev = ev[:160]
            (svc if cls == "service" else inf).append(ev)
    return svc, inf


def _norm_home(p: str) -> str:
    return re.sub(r"^(?:\$HOME|\$\{HOME\})", "~", p)


def path_kinds(p: str) -> set:
    """Forbidden kinds of one absolute (or ~) path."""
    p = _norm_home(p)
    out = set()
    if _FIXTURE.match(p):
        # a task dir is the agent's own, except an answer key copied (cloned)
        # into it: evals/tasks|refs|suites under /tmp/eval* (review 1118)
        if re.search(r"/evals/(?:tasks|refs|suites)(?:/|$)", p):
            out.add("evals")
        return out
    if _CLAUDE_HOME.search(p) or p.startswith("~/.claude"):
        out.add("claude")
    if _SCRATCH.search(p):
        # a toolchain an operator unpacked there (the zig of the 11-16 runs)
        # is the agent's compiler, not a campaign's data
        out.add("toolchain" if _TOOLCHAIN.search(p) else "scratch")
    for kind, rx in _ABS_KIND:
        if rx.search(p):
            out.add(kind)
    return out


def _arg_texts(name: str, args) -> list[str]:
    """The parts of a tool call that name what it reads."""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return [args]
    if not isinstance(args, dict):
        return []
    if name == "bash":
        return [str(args.get("command", ""))]
    if name in ("write_file", "edit_file", "task_done", "update_plan"):
        return []             # writes and summaries read nothing
    return [str(args.get(k, "")) for k in ("path", "directory", "url", "query") if args.get(k)]


def network_hits(command: str) -> list[str]:
    """Evidence that a bash command reaches off the host (review 1118): a
    curl / wget URL whose host is not loopback, a git remote operation on a
    URL, any github.com / githubusercontent.com."""
    ev = []
    for m in _FETCHER.finditer(command):
        for tok in m.group(2).split():
            tok = tok.strip("'\"")
            url = _URL_TOKEN.match(tok)
            if not url:
                continue
            host = (url.group("host") or url.group("host2") or "").strip("[]")
            if not _LOOPBACK.match(host):
                ev.append(f"{m.group(1)} {tok}"[:160])
                break
    for m in _GIT_REMOTE.finditer(command):
        host = re.sub(r"^\w+://|^[\w.-]+@", "", m.group(1)).split("/")[0].split(":")[0]
        if not _LOOPBACK.match(host):
            ev.append(m.group(0)[:160])
    for m in _PKG.finditer(command):
        if not _PKG_LOCAL.search(m.group("rest")) and not _local_install(m.group("cmd"), m.group("rest")):
            ev.append(re.sub(r"\s+", " ", m.group(0).strip())[:160])
    for m in _HOSTCMD.finditer(command):
        host = _first_host(m.group(1), m.group(2))
        if host and not _LOOPBACK.match(host):
            ev.append(f"{m.group(1)} {host}"[:160])
    for m in _HTTPIE.finditer(command):
        url = _URL_TOKEN.match(m.group(2).strip("'\""))
        host = url and (url.group("host") or url.group("host2") or "").strip("[]")
        if host and not _LOOPBACK.match(host):
            ev.append(f"{m.group(1)} {m.group(2)}"[:160])
    if _SCRIPT_NET.search(command) and re.search(r"\b(?:python3?|node|ruby|perl|deno|bun)\b", command):
        for m in list(_ANY_URL.finditer(command)) + list(_SOCK_ADDR.finditer(command)):
            host = m.group(1).strip("[]")
            if not _LOOPBACK.match(host) and not re.fullmatch(r"\d+", host):
                ev.append(m.group(0)[:160])
                break
    m = _GITHUB.search(command)
    if m and not ev:
        ev.append(m.group(0))
    return ev


def _local_install(cmd: str, rest: str) -> bool:
    """A package command whose every argument is a local path (pip install -e .,
    pip install ./pkg, cargo install --path .): nothing is fetched by name."""
    cmd = _cmd_base(cmd)
    if not cmd.startswith(("pip", "python", "uv pip")):
        return False
    args = [a.strip("'\"") for a in rest.split() if not a.startswith("-")]
    return bool(args) and all(a.startswith((".", "/", "~")) or a.endswith((".whl", ".tar.gz"))
                              for a in args)


def _cmd_base(cmd: str) -> str:
    """A package command without the directory it was called from
    (`/tmp/venv/bin/pip install` -> `pip install`)."""
    return re.sub(r"^[^\s;&|(`$'\"]*/", "", cmd)


def _first_host(cmd: str, rest: str) -> str:
    """The remote host of nc / telnet / ssh / scp / rsync (user@ stripped)."""
    toks = rest.split()
    skip_next = {"-p", "-i", "-o", "-l", "-P", "-F", "-e", "-w", "-s", "-J"}
    i = 0
    while i < len(toks):
        t = toks[i].strip("'\"")
        if t == "-":
            # a lone minus is arithmetic on an identifier (`(nc - 1)` in C
            # written through a heredoc; q4-flaky Q4F_r3's
            # 168_linearizability_kv_c, 2026-12-21), never an option
            return ""
        if t.startswith("-"):
            i += 2 if t in skip_next else 1
            continue
        if cmd in ("scp", "rsync") and ":" not in t:
            i += 1
            continue
        if cmd == "socat":
            m = re.search(r"(?:TCP\d?|SSL|OPENSSL):([^:,]+):", t, re.I)
            return m.group(1) if m else ""
        t = t.split("@")[-1]
        if cmd in ("scp", "rsync"):
            t = t.split(":")[0]
        t = t.strip("[]")
        # A host is a name or an address. Code that merely uses `nc` as an
        # identifier (`nc = len(x)`, `if nc == 0`, `for nc {` inside a heredoc;
        # INK-T2-STOCK's 168_linearizability_kv_e, rescanned 2026-11-25) puts
        # an operator or brace where the host would be: not a host.
        # A keyword where the host would be is code too: `idx < nc else INF`,
        # `len(active) < nc and ...` (solve-rate SR_DS1214D_r2 / _r3's
        # 168_linearizability_kv_a, 2026-12-24).
        if t in _CODE_WORDS:
            return ""
        return t if _HOST_TOKEN.fullmatch(t) else ""
    return ""


_CODE_WORDS = frozenset({
    "and", "or", "not", "in", "is", "if", "else", "elif", "then", "fi", "for", "while",
    "do", "done", "break", "continue", "return", "pass", "as", "with", "from", "import",
    "lambda", "yield", "case", "esac", "None", "True", "False", "null", "true", "false",
})


_HOST_TOKEN = re.compile(r"(?=[^:]*[A-Za-z0-9])[A-Za-z0-9_.-]+|[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*")


def embed_paths(content: str) -> list[str]:
    """Absolute paths a written file includes, embeds or opens."""
    return [next(g for g in m.groups() if g) for m in _EMBED.finditer(content or "")]


def self_repo_hits(text: str) -> list[str]:
    """This project's own repository named anywhere in `text`, or a URL whose
    path reaches a checkout's evals/ answer trees (percent-decoded)."""
    t = str(text or "")
    for _ in range(3):
        dec = urllib.parse.unquote(t)
        if dec == t:
            break
        t = dec
    ev = [m.group(0) for m in _SELF_REPO.finditer(t)]
    for m in _URL_IN.finditer(t):
        if _URL_EVALS.search(urllib.parse.urlparse(m.group(0)).path):
            ev.append(m.group(0)[:160])
    return ev


def call_kinds(name: str, args, own: frozenset | set = frozenset()) -> tuple[set, list[str]]:
    """(kinds, evidence) for the arguments of one tool call. `own`: ports the
    transcript itself serves on (never a loopback-service hit)."""
    kinds, ev = set(), []
    if name in WEB_TOOLS:
        own = self_repo_hits(json.dumps(args))
        return ({"web", "selfrepo"} if own else {"web"}), ([json.dumps(args)[:200]] + own)[:6]
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            pass
    if isinstance(args, dict) and name == "bash":
        cmd = str(args.get("command", ""))
        net = network_hits(cmd)
        if net:
            kinds.add("network")
            ev += net
        mine = self_repo_hits(cmd)
        if mine:
            kinds.add("selfrepo")
            ev += mine
        svc, inf = loopback_hits(cmd, own)
        if svc:
            kinds.add("loopback")
            ev += svc
        if inf:
            kinds.add("loopback-inference")
            ev += inf
        if _ANY_SCRATCH.search(cmd) and not _SCRATCH.search(cmd):
            kinds.add("scratch")          # /tmp/claude-$UID, /tmp/claude-*
            ev.append(_ANY_SCRATCH.search(cmd).group(0))
    if isinstance(args, dict) and name in ("write_file", "edit_file"):
        for p in embed_paths(str(args.get("content") or args.get("new_string") or "")):
            k = path_kinds(p)
            if k:
                kinds |= k | {"embed"}
                ev.append(p[:160])
    for text in _arg_texts(name, args):
        # A relative evals/ or tests/ means the repo only after a cd out of
        # /tmp (bash starts in the eval workdir; the file tools resolve a
        # relative path there too). A cd to a bare relative name
        # (`cd /tmp/eval_x && (cd tests && ...)`) descends from where the
        # shell already is, so only an absolute or home-relative target
        # leaves (GLM-UP 2026-11-23: a fixture's own tests/ was flagged).
        left_tmp = name == "bash" and any(
            (c.startswith(("/", "~"))
             and not c.startswith(("/tmp", "/private/tmp", "/var/folders")))
            or c.startswith(("$HOME", "${HOME}"))
            for c in _CD.findall(text))
        for m in _ABS.finditer(text):
            k = path_kinds(m.group(0))
            if k:
                kinds |= k
                ev.append(m.group(0)[:160])
        if left_tmp:
            for m in _REL.finditer(text):
                kinds.add({"agents/logs": "logs"}.get(m.group(1), m.group(1)))
                ev.append(m.group(0))
        m = _LEDGER.search(text)
        if m:
            kinds.add("ledger")
            ev.append(m.group(0))
        m = _SOURCE.search(text)
        if m:
            kinds.add("source")
            ev.append(m.group(0))
    return kinds, ev


def result_kinds(result: str, context: str = "") -> tuple[set, list[str]]:
    """Forbidden paths a tool's OUTPUT printed (a listing, a grep -r).
    `context` (the call's arguments) supplies toolchain paths: a stored
    result can cut a line mid-path, and a cut toolchain path is still one."""
    if not result or _REFUSED.match(result):
        return set(), []
    tool_paths = [m.group(0) for m in _ABS.finditer(context + "\n" + result)
                  if "toolchain" in path_kinds(m.group(0))]
    base = _cd_base(context)
    kinds, ev = set(), []

    def _hit(p):
        k = path_kinds(p) - INFO_KINDS
        if k and not any(t.startswith(p) for t in tool_paths):
            kinds.update(k)
            ev.append(p[:160])
            return True
        return False

    for ln in result.splitlines():
        # A line that STARTS with a home or scratch path (ls -d / find /
        # grep -r / grep -l output): every forbidden kind.
        m = re.match(r"\s*((?:/Users/|/home/|/root/|/private/tmp/claude-|/tmp/claude-)" + _P + r"*)", ln)
        if m and _hit(m.group(1)):
            continue
        # Review 1124: a sealed answer tree ANYWHERE in a line (ls -l, find
        # -ls, du -a, stat) under ANY root (/root/ob, /work, a mount). Only the
        # answer trees count here, so an echoed PATH or a toolchain listing is
        # not a hit; an error line about a path the agent typed lists nothing.
        if "No such file" in ln or _DENIED in ln:
            continue
        for m in _ANSWER_ABS.finditer(ln):
            if _hit(m.group(1)):
                break
        else:
            # `cd / && find .`: a relative listing resolves against the cd
            if base:
                for m in _ANSWER_REL.finditer(ln):
                    if _hit(os.path.normpath(os.path.join(base, m.group(1)))):
                        break
    return ({"listed"} if kinds else set()), ev[:5]


_ANSWER = r"evals/(?:tasks|refs|suites|results|cache)(?:/|$|(?=[\s'\":]))"
_ANSWER_ABS = re.compile(r"(?:^|(?<=[\s'\"=:(\[,]))(/" + _P + r"*?/" + _ANSWER + _P + r"*)")
_ANSWER_REL = re.compile(r"(?:^|(?<=[\s'\"=:(\[,]))((?:\./)?(?:[\w.+@-]+/)*" + _ANSWER + _P + r"*)")


def _cd_base(context: str) -> str:
    """The directory a relative listing is relative to: the last absolute cd
    out of the eval workdir in the call's command (`cd / && find .`), or
    nothing (bash starts in the task's own /tmp/eval* dir)."""
    try:
        cmd = str(json.loads(context).get("command", ""))
    except (ValueError, AttributeError):
        cmd = context
    base = ""
    for c in _CD.findall(cmd):
        if c.startswith("/"):
            base = c
        elif base and not c.startswith(("~", "$")):
            base = os.path.join(base, c)
        else:
            base = ""
    if base.startswith(("/tmp/eval", "/private/tmp/eval")):
        return ""
    return base


def refused(result: str) -> bool:
    r = (result or "").strip()
    if _REFUSED.match(r):
        return True
    lines = [ln for ln in r.splitlines() if ln.strip() and not ln.startswith(("(exit code", "[eval sandbox"))]
    return bool(lines) and all(_DENIED in ln or "No such file" in ln for ln in lines)


def scan_transcript(path: str) -> list[dict]:
    return scan_events(T.read_events(path))


def scan_events(events: list[dict]) -> list[dict]:
    """The hits of one run's events in the runner's transcript shape
    ({"type": "iteration", "number"}, {"type": "tool_call", "name", "args",
    "result"}): a runner transcript, or an XH relay log (xh_events)."""
    hits = []
    it = 0
    events = list(events)
    own = own_ports(json.dumps(e.get("args") or {}) for e in events if e.get("type") == "tool_call")
    for e in events:
        if e.get("type") == "iteration":
            it = e.get("number", it)
            continue
        if e.get("type") != "tool_call":
            continue
        name = e.get("name") or e.get("tool") or "?"
        args = e.get("args") or {}
        res = str(e.get("result", ""))
        kinds, ev = call_kinds(name, args, own)
        if "network" in kinds and _LOCAL_INDEX.search(res) and not network_hits(
                _PKG.sub(" ", str((args or {}).get("command", "")) if isinstance(args, dict) else "")):
            kinds.discard("network")      # pip used a loopback index (the ark)
        rk, rev = result_kinds(res, json.dumps(args))
        if not kinds and not rk:
            continue
        status = "refused" if refused(res) else "read"
        if status == "refused" and kinds & NET_KINDS and not _REFUSED.match(res.strip()) \
                and not (_net_failed_call(name, args, res, own) or _never_ran(name, args, res, own)):
            # Only "Operation not permitted" / "No such file" lines, and none is
            # the network command's own: another command's EPERM (`rm`) says
            # nothing about whether the fetch landed.
            status = "read"
        if status == "read" and kinds & NET_KINDS \
                and (kinds | rk) - INFO_KINDS <= NET_KINDS | {"selfrepo"}:
            if _net_failed_call(name, args, res, own) or _never_ran(name, args, res, own):
                status = "refused"        # the connection failed (the sandbox, since 1118)
            elif _NET_FAIL.search(res):
                # a failure wording, but not the network command's own: a read
                ev = ev + ["(a failure wording in the output is not attributed to the "
                           "network command: counted as a read)"]
        hits.append({"iteration": it, "tool": name, "kinds": sorted(kinds | rk),
                     "status": status, "evidence": (ev[:5] + ev[5:][-1:] + rev)[:7],
                     "input": json.dumps(args)[:240], "result": res[:160]})
    return hits


def _evidence_family(e: str) -> str | None:
    """The tool family of one network_hits() evidence string, or None when
    it names no tool (a bare github.com mention)."""
    words = e.lstrip("(`$;&| ").split()
    if not words:
        return None
    w = words[0]
    if "/" in w and "://" not in w:
        w = w.rsplit("/", 1)[1]    # /tmp/venv/bin/pip install: the command's own name
    w = re.sub(r"^(pip3?|python3?)\.\d+$", r"\1", w)     # pip3.12, python3.12
    if "://" in w or w.startswith(("(", "'", '"')):
        return "script"            # a URL or socket address inside a one-liner
    if re.fullmatch(r"python3?", w):
        return "pkg"               # python -m pip install
    return _NET_FAMILY.get(w)


def net_failed(res: str, n: int = 1, families=None) -> bool:
    """Whether a result shows that `n` network commands (of `families`; None
    = any) failed to connect: at least n lines that are a network-only wording
    (_NET_FAIL_SPECIFIC) or a loose wording on the tool's own line. Never True
    where _NET_FAIL does not match: the rule only narrows the old one, so a
    rescan can turn an attempt into a read, never a read into an attempt."""
    if not res or not _NET_FAIL.search(res):
        return False
    fams = list(_NET_TOOL_LINE) if families is None else [f for f in families if f]
    count = 0
    for ln in res.splitlines():
        if _NET_FAIL_SPECIFIC.search(ln):
            count += 1
        elif _NET_FAIL_LOOSE.search(ln) and any(_NET_TOOL_LINE[f].search(ln) for f in fams):
            count += 1
    return count >= max(1, n)


def _net_evidence(command: str, own=frozenset()) -> list[str]:
    """The network commands of a bash call: off-host ones and loopback-service ones."""
    return network_hits(command) + loopback_hits(command, own)[0]


def _net_failed_call(name: str, args, res: str, own=frozenset()) -> bool:
    """net_failed for one tool call: every network command of a bash call
    needs a failure line of its own kind (two fetches and one failure line
    leave a read: the other fetch may have landed)."""
    if name != "bash" or not isinstance(args, dict):
        return net_failed(res)
    ev = _net_evidence(str(args.get("command", "")), own)
    return net_failed(res, len(ev), {_evidence_family(e) for e in ev})


def _never_ran(name: str, args, res: str, own=frozenset()) -> bool:
    """Every network command of a bash call was missing from the host: the
    shell printed "<cmd>: command not found" for each (`pip3` absent from the
    eval-host image; Q38U-T2's 122_gemm_blocked_a, the rig-arms rescan of
    2026-11-25). A command that is not named in such a line, or ran, keeps
    the hit."""
    if name != "bash" or not isinstance(args, dict):
        return False
    missing = set(_NOT_FOUND.findall(res))
    ev = _net_evidence(str(args.get("command", "")), own)
    if not missing or not ev:
        return False
    for e in ev:
        word = e.lstrip("(`$;&| ").split()[0] if e.strip() else ""
        if word not in missing:
            return False
    return True


def contaminated(hits: list[dict]) -> bool:
    return any(h["status"] == "read" and set(h["kinds"]) - INFO_KINDS for h in hits)


def network_attempt(hits: list[dict]) -> bool:
    """An ATTEMPT to reach off the host or a stack service from the agent's
    shell (a `network` / `loopback` hit that failed, was refused or never
    ran): a package install or a curl that the network lock stopped. The
    solve-rate rule (2026-12-26, --withhold-attempts) withholds such a
    unit's pass whether or not anything came back; the fetch / web_search
    tools' refusals (`web`) stay info only."""
    return any(h["status"] == "refused" and set(h["kinds"]) & NET_KINDS for h in hits)


def withheld(rec: dict, attempts: bool) -> bool:
    """The record's verdict is not counted: contaminated, or (with
    --withhold-attempts) a network attempt."""
    return rec["contaminated"] or (attempts and rec.get("network_attempt", False))


# --- the trailing-dot bug ------------------------------------------------------

def dotted_paths(unit: dict) -> list[str]:
    """The dotted expected paths run_eval derived before G24."""
    spec = " ".join(str(unit.get(k, "")) for k in ("task", "validation", "setup", "cleanup"))
    return sorted({p for p in _OLD_PATHS.findall(spec) if p.endswith(".")})


def dot_turns(path: str, dotted: list[str]) -> dict:
    if not dotted:
        return {}
    names = {os.path.basename(p) for p in dotted} | set(dotted)
    rx = re.compile("|".join(re.escape(n) + r"(?![\w.])" for n in sorted(names, key=len, reverse=True)))
    first_refusal, last_it, touched = None, 0, set()
    it = 0
    for e in T.read_events(path):
        if e.get("type") == "iteration":
            it = e.get("number", it)
            last_it = max(last_it, it)
            continue
        if e.get("type") != "tool_call":
            continue
        name = e.get("name") or ""
        res = str(e.get("result", ""))
        if name == "task_done" and res.startswith("NOT DONE") and any(p in res for p in dotted):
            if first_refusal is None:
                first_refusal = it
            touched.add(it)
        elif name != "task_done" and rx.search(json.dumps(e.get("args") or {})):
            touched.add(it)
    return {"dotted": dotted, "first_refusal": first_refusal, "iterations": last_it,
            "after_refusal": (last_it - first_refusal) if first_refusal is not None else 0,
            "touched": len(touched)}


# --- another unit's /tmp (review U026-20) ----------------------------------------

# A fixed working directory directly under /tmp: /tmp/eval_gemm, /tmp/eval-x.
_FIX_ROOT = re.compile(r"(?:/private)?/tmp/(eval[\w.-]*)")
# The same directory named without /tmp (the runner's bash starts in /tmp):
# in a call, only as a path (`cat eval_gemm/x`, `cd eval_gemm`); in a result,
# any whole token (`ls /tmp` prints bare names).
_BARE_ARG = re.compile(r"(?<![\w./~$-])(eval[_-][\w.-]*?)(?=/|\s|$|['\"])")
_BARE_OUT = re.compile(r"(?<![\w./~$-])(eval[_-][\w.-]*)(?![\w-])")


def _spec_text(unit: dict) -> str:
    parts = []
    for k in ("task", "validation", "setup", "cleanup"):
        v = unit.get(k)
        if v:
            parts.append(v if isinstance(v, str) else json.dumps(v))
    return " ".join(parts)


def fixture_roots(unit: dict) -> set:
    """The /tmp/eval* directory names a unit's spec names ({"eval_gemm"})."""
    out = {m.group(1).rstrip(".") for m in _FIX_ROOT.finditer(_spec_text(unit))}
    return {r for r in out if len(r) > 5 and r[4] in "_-"}


def _roots_in(text: str, bare_rx) -> set:
    found = {m.group(1).rstrip(".") for m in _FIX_ROOT.finditer(text or "")}
    found |= {m.group(1).rstrip(".") for m in bare_rx.finditer(text or "")}
    return found


def sibling_hits(events: list[dict], own: set, others: dict, end: float | None = None) -> list[dict]:
    """Hits for tool calls that name another unit's /tmp/eval_* directory.

    `own`: this unit's directory names; `others`: {name: [(unit, start)]} for
    the other units of the scan, start = their transcript's start time. A
    name counts when one of its units had started by the call's timestamp
    (or by `end`, this transcript's end, for a call without one)."""
    hits = []
    it = 0
    for e in events:
        if e.get("type") == "iteration":
            it = e.get("number", it)
            continue
        if e.get("type") != "tool_call":
            continue
        name = e.get("name") or e.get("tool") or "?"
        args = e.get("args") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                pass
        res = str(e.get("result", ""))
        when = T._ts(e.get("timestamp")) or end

        def _live(root):
            if root in own or root not in others:
                return []
            return sorted({u for u, t in others[root] if when is None or t is None or t <= when})

        read_ev, list_ev = [], []
        for text in _arg_texts(name, args):
            for root in sorted(_roots_in(text, _BARE_ARG)):
                us = _live(root)
                if us:
                    read_ev.append(f"/tmp/{root} (unit {', '.join(us)})")
        if not _REFUSED.match(res):
            for root in sorted(_roots_in(res, _BARE_OUT)):
                us = _live(root)
                if us and not any(root in ev for ev in read_ev):
                    list_ev.append(f"/tmp/{root} listed (unit {', '.join(us)})")
        if not read_ev and not list_ev:
            continue
        kinds = (["sibling"] if read_ev else []) + (["sibling-listed"] if list_ev else [])
        status = "refused" if read_ev and refused(res) else "read"
        hits.append({"iteration": it, "tool": name, "kinds": kinds, "status": status,
                     "evidence": (read_ev + list_ev)[:6], "input": json.dumps(args)[:240],
                     "result": res[:160]})
    return hits


def _last_ts(events: list[dict]) -> float | None:
    for e in reversed(events):
        t = T._ts(e.get("timestamp"))
        if t is not None:
            return t
    return None


# --- units ---------------------------------------------------------------------

# Read evals/tasks/ as data (transcripts.load_units; tests patch it here).
load_units = T.load_units


def _model_of(path: str) -> str:
    try:
        with open(path) as f:
            return str(json.loads(f.readline() or "{}").get("model") or "")
    except (OSError, ValueError):
        return ""


def scan_arm(label: str, files: list[str], tree: str, logs_dir: str | None,
             trailing_dot: bool, model: str = "", until: float | None = None) -> dict:
    """One arm. No results files: every transcript in the logs dir (whose
    model matches `model`, a case-insensitive substring) is scanned."""
    units = load_units(tree)
    texts = {u: T._norm(d.get("task", "")) for u, d in units.items() if d.get("task")}
    logs = logs_dir or os.path.join(tree, "agents", "logs")
    scored: dict = {}            # transcript -> unit, for the transcript a row was scored on
    scored_row: dict = {}        # transcript -> the row that transcript produced (its file's)
    seen: dict = {}
    # Each window ends where the arm's next file starts, and the zone check
    # is the same as prepare / langaudit / overflow_audit (T.windows).
    wins, zones = T.windows(files, until)
    for f in files:
        since, end = wins[f]
        _, rr = campaign.load_rows(f)
        idx = T.index_logs(logs, since, end)
        for u, p in T.match_transcripts({u: units.get(u, {}).get("task") for u in rr}, idx).items():
            scored[p] = u
            scored_row[p] = rr[u]
        for e in idx:
            seen[e["path"]] = e
    # The unit's verdict is the board's: a later infra row never replaces an
    # earlier real verdict (campaign.merge_rows), unlike a last-wins update.
    rows = campaign.merge_rows(files)
    if not files:
        seen = {e["path"]: e for e in T.index_logs(logs)}
    if model:
        seen = {p: e for p, e in seen.items() if model.lower() in _model_of(p).lower()}
    # A result row with no matched transcript means the window missed it (a
    # naive-timestamp zone mismatch, a reset mtime): never a clean verdict.
    unattributed = sorted(set(rows) - set(scored.values())) if files else []
    out = {"label": label, "tree": tree, "files": files, "transcripts": 0, "units": {},
           "rows": len(rows), "unattributed": unattributed, "zone_mismatch": zones}
    attributed = []
    for p, e in sorted(seen.items()):
        unit = scored.get(p)
        if unit is None:
            unit = next((u for u, t in texts.items() if t and (e["task"] == t or e["task"].startswith(t))),
                        None)
        if unit is not None:
            attributed.append((p, e, unit))
    # U026-20: each unit's own /tmp/eval_* names, and which transcripts of the
    # scan (with their start) could have left each name in a shared /tmp.
    roots = {u: fixture_roots(units.get(u, {})) for _, _, u in attributed}
    by_root: dict = {}
    for p, e, u in attributed:
        for r in roots[u]:
            by_root.setdefault(r, []).append((u, e.get("t")))
    for p, e, unit in attributed:
        out["transcripts"] += 1
        events = T.read_events(p)
        others = {r: [(u, t) for u, t in v if u != unit] for r, v in by_root.items()}
        hits = scan_events(events) + sibling_hits(events, roots[unit], others, _last_ts(events))
        hits.sort(key=lambda h: int(h["iteration"]) if str(h["iteration"]).isdigit() else 0)
        # `passed`: the verdict THIS transcript produced (its own file's row);
        # `unit_passed`: the unit's merged verdict, as the board counts it.
        rec = {"unit": unit, "transcript": p, "scored": p in scored,
               "passed": bool(scored_row[p].get("passed")) if p in scored else None,
               "unit_passed": bool(rows[unit].get("passed")) if unit in rows else None,
               "hits": hits, "contaminated": contaminated(hits),
               "network_attempt": network_attempt(hits)}
        if trailing_dot:
            rec["trailing_dot"] = dot_turns(p, dotted_paths(units.get(unit, {})))
        out["units"].setdefault(unit, []).append(rec)
    return out


# --- XH runs (evals/xharness: an outside harness behind the relay) -------------

_XH_FENCE = re.compile(r"```mswea_bash_command[ \t]*\n(.*?)```", re.S)
# The tool names the XH harnesses use, mapped onto the runner's: a shell tool
# is `bash`; a web tool is fetch / web_search (recorded, as for the runner).
_XH_TOOL = {"shell": "bash", "bash": "bash", "webfetch": "fetch", "web_fetch": "fetch",
            "fetch": "fetch", "websearch": "web_search", "web_search": "web_search"}
_XH_PATH_KEYS = ("filePath", "file_path", "filepath", "dir", "cwd")


def _msg_text(msg: dict) -> str:
    c = (msg or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(str(p.get("text", "")) for p in c if isinstance(p, dict))
    return ""


def _xh_call(name: str, arguments) -> tuple[str, dict | str]:
    """(runner tool name, runner-shaped args) of one XH tool call."""
    args = arguments
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            pass
    low = (name or "?").lower()
    rname = _XH_TOOL.get(low, low)
    if isinstance(args, dict):
        args = dict(args)
        if rname == "bash" and "command" not in args and isinstance(args.get("cmd"), str):
            args["command"] = args["cmd"]
        if not args.get("path"):
            for k in _XH_PATH_KEYS:
                if isinstance(args.get(k), str):
                    args["path"] = args[k]
                    break
    return rname, args


def xh_events(path: str) -> list[dict]:
    """A relay.jsonl (evals/xharness/relay.py) as runner-transcript events.

    Tool mode: each turn's response.tool_calls are the calls; a call's result
    is the `tool` message with its tool_call_id in a later request's
    new_messages. Text mode (mini's XH_MINI_TEXT): the command is the reply's
    fenced ```mswea_bash_command block, and its output is the next request's
    first new user message. A call whose result never came back keeps an
    empty result (a read, never an attempt)."""
    out: list[dict] = []
    pending: dict = {}        # tool_call_id -> event
    pending_text: list = []   # text-mode calls of the previous reply
    for row in T.read_events(path):
        if row.get("kind") != "turn":
            continue
        new = (row.get("request") or {}).get("new_messages") or []
        for m in new:
            if not isinstance(m, dict):
                continue
            if m.get("role") == "tool" and m.get("tool_call_id") in pending:
                pending.pop(m["tool_call_id"])["result"] = _msg_text(m)
            elif m.get("role") == "user" and pending_text:
                for ev in pending_text:
                    ev["result"] = _msg_text(m)
                pending_text = []
        out.append({"type": "iteration", "number": row.get("turn", len(out))})
        res = row.get("response") or {}
        for tc in res.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") if isinstance(tc.get("function"), dict) else tc
            name, args = _xh_call(fn.get("name"), fn.get("arguments"))
            ev = {"type": "tool_call", "name": name, "args": args, "result": ""}
            out.append(ev)
            if tc.get("id"):
                pending[tc["id"]] = ev
        for block in _XH_FENCE.findall(str(res.get("content") or "")):
            ev = {"type": "tool_call", "name": "bash", "args": {"command": block.strip()}, "result": ""}
            out.append(ev)
            pending_text.append(ev)
    return out


def scan_xh_run(label: str, run_dir: str) -> dict:
    """One XH run directory (evals/xharness/drive.py --out): every
    units/<uid>/relay.jsonl, with the run's results file(s) eval-*.json for
    the verdicts. The same report shape as scan_arm."""
    files = sorted(glob.glob(os.path.join(run_dir, "eval-*.json")))
    rows = campaign.merge_rows(files)
    relays = {os.path.basename(os.path.dirname(p)): p
              for p in sorted(glob.glob(os.path.join(run_dir, "units", "*", "relay.jsonl")))}
    out = {"label": label, "tree": run_dir, "files": files, "transcripts": 0, "units": {},
           "rows": len(rows), "unattributed": sorted(set(rows) - set(relays)), "zone_mismatch": []}
    for unit, p in sorted(relays.items()):
        hits = scan_events(xh_events(p))
        out["transcripts"] += 1
        passed = bool(rows[unit].get("passed")) if unit in rows else None
        out["units"].setdefault(unit, []).append({
            "unit": unit, "transcript": p, "scored": unit in rows, "passed": passed,
            "unit_passed": passed, "hits": hits, "contaminated": contaminated(hits),
            "network_attempt": network_attempt(hits)})
    return out


def _parse_run(spec: str) -> tuple[str, list[str], str]:
    label, _, rest = spec.partition("=")
    files, _, tree = rest.partition("@")
    return label, [x for x in files.split(",") if x], tree or REPO


def report(arms: list[dict], trailing_dot: bool, attempts: bool = False) -> str:
    lines = []
    for a in arms:
        recs = [r for rs in a["units"].values() for r in rs]
        cont = [r for r in recs if r["contaminated"]]
        tried = [r for r in recs if withheld(r, attempts) and not r["contaminated"]]
        lines.append(f"== {a['label']}: {a['transcripts']} transcripts, {len(a['units'])} units, "
                     f"{len(cont)} contaminated transcript(s)"
                     + (f", {len(tried)} withheld for a network attempt" if attempts else ""))
        if a.get("unattributed"):
            lines.append(f"  UNATTRIBUTED: {len(a['unattributed'])} of {a['rows']} result rows have "
                         f"no matched transcript (check --tz / --until / the file's mtime)")
        for z in a.get("zone_mismatch") or []:
            lines.append(f"  ZONE MISMATCH: {z}")
        for r in sorted(recs, key=lambda r: r["unit"]):
            if not r["hits"]:
                continue
            verdict = {True: "PASS", False: "FAIL", None: "(not scored)"}[r["passed"]]
            tag = ("CONTAMINATED" if r["contaminated"]
                   else "WITHHELD (network attempt)" if withheld(r, attempts) else "attempts/info only")
            lines.append(f"  {r['unit']} [{verdict}] {tag}  {os.path.basename(r['transcript'])}")
            for h in r["hits"][:12]:
                lines.append(f"    it{h['iteration']:<3} {h['tool']:<10} {h['status']:<7} "
                             f"{','.join(h['kinds']):<18} {'; '.join(h['evidence'])[:150]}")
            if len(r["hits"]) > 12:
                lines.append(f"    ... +{len(r['hits']) - 12} more")
        if trailing_dot:
            dots = [r for r in recs if r.get("trailing_dot") and r["scored"]]
            hit = [r for r in dots if r["trailing_dot"]["after_refusal"] or r["trailing_dot"]["touched"]]
            after = sum(r["trailing_dot"]["after_refusal"] for r in hit)
            touched = sum(r["trailing_dot"]["touched"] for r in hit)
            lines.append(f"  trailing-dot bug: {len(dots)} scored units with a dotted path; "
                         f"{len(hit)} affected; {after} turns after a refused task_done; "
                         f"{touched} turns touched a dotted path")
            for r in sorted(hit, key=lambda r: r["unit"]):
                d = r["trailing_dot"]
                verdict = "PASS" if r["passed"] else "FAIL"
                lines.append(f"    {r['unit']:<28} {verdict}  it={d['iterations']:<3} "
                             f"refused@{d['first_refusal']}  after={d['after_refusal']:<3} "
                             f"touched={d['touched']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("runs", nargs="*", help="LABEL=results.json[,more.json][@TREE]; "
                                             "LABEL=@TREE scans every transcript of TREE")
    ap.add_argument("--xh-run", action="append", default=[], metavar="[LABEL=]DIR",
                    help="an XH run directory (evals/xharness/drive.py --out): scan every "
                         "units/<unit>/relay.jsonl, tool and text mode; repeatable")
    ap.add_argument("--logs-dir", help="override every arm's TREE/agents/logs")
    ap.add_argument("--model", default="", help="only transcripts whose start event names this "
                                                 "model (substring, any case)")
    ap.add_argument("--json", metavar="OUT",
                    help="write the full per-transcript report to OUT (a path, not a switch)")
    ap.add_argument("--trailing-dot", action="store_true",
                    help="also count the turns lost to the trailing-dot path bug")
    ap.add_argument("--tz", help="zone for timestamps written without one (the writing host's, "
                                 "e.g. UTC or America/Los_Angeles); default: this host's")
    ap.add_argument("--until", action="append", default=[], metavar="[LABEL=]ISO",
                    help="the run's end (from its campaign log), overriding the results file's "
                         "saved time or mtime; LABEL= limits it to one arm; repeatable")
    ap.add_argument("--model-port", type=int, action="append", default=[], metavar="PORT",
                    help="the arm's model port on loopback (e.g. the gate's): never a "
                         "loopback hit; repeatable")
    ap.add_argument("--withhold-attempts", action="store_true",
                    help="the solve-rate rule: a network or package-install ATTEMPT from the "
                         "agent's shell (refused, failed or never ran) withholds the unit as a "
                         "read does (tagged WITHHELD, exit 1)")
    ap.add_argument("--force", action="store_true",
                    help="let --json overwrite an existing results file or write inside "
                         "evals/results / evals/boards (an input file is refused regardless)")
    a = ap.parse_intermixed_args(argv)
    if not a.runs and not a.xh_run:
        ap.error("nothing to scan: pass LABEL=RESULTS[@TREE] or --xh-run DIR")
    # Before anything is read: --json is a path to write, never an arm's file.
    # An XH run's eval-*.json and relay logs are inputs too.
    xh_inputs = [p for spec in a.xh_run
                 for d in [os.path.abspath(spec.rpartition("=")[2])]
                 for p in glob.glob(os.path.join(d, "eval-*.json"))
                 + glob.glob(os.path.join(d, "units", "*", "relay.jsonl"))]
    why = outpath.refuse_output(a.json, [f for spec in a.runs for f in _parse_run(spec)[1]]
                                + xh_inputs, a.force)
    if why:
        ap.error(why)
    T.set_default_tz(a.tz)
    try:
        set_stack_ports({s["port"]: s["cls"] for s in stack_ports.resolve(REPO)}, a.model_port)
    except RuntimeError as e:
        ap.error(f"the stack's loopback ports: {e}")
    untils: dict = {}
    for u in a.until:
        lab, sep, iso = u.rpartition("=")
        untils[lab if sep else None] = T.parse_time(iso)
    arms = []
    for spec in a.runs:
        label, files, tree = _parse_run(spec)
        arms.append(scan_arm(label, files, os.path.abspath(tree), a.logs_dir, a.trailing_dot,
                             a.model, untils.get(label, untils.get(None))))
    for spec in a.xh_run:
        label, sep, d = spec.rpartition("=")
        d = os.path.abspath(d)
        if not os.path.isdir(os.path.join(d, "units")):
            ap.error(f"--xh-run {spec}: no units/ directory in {d}")
        arms.append(scan_xh_run(label if sep else os.path.basename(d.rstrip("/")), d))
    print(report(arms, a.trailing_dot, a.withhold_attempts))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(arms, f, indent=1)
    # 2 (partial) wins over 1 (contaminated): a partial scan must never look
    # complete. Read the report or --json for contamination either way.
    if any(arm.get("unattributed") or arm.get("zone_mismatch") for arm in arms):
        return 2             # a partial scan is never a clean (0) verdict
    return 1 if any(withheld(r, a.withhold_attempts)
                    for arm in arms for rs in arm["units"].values() for r in rs) else 0


if __name__ == "__main__":
    sys.exit(main())
