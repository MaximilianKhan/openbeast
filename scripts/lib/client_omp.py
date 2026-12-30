"""Interactive Oh My Pi client. No dependency on the evaluation harness."""

import argparse
import contextlib
import hashlib
import http.client
import http.server
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse

import client_rigs as rigs

VERSION = "19.8.14"
# Independent terminal pin. Checked against Stencil's CMS-signed SHA256SUMS.txt.
PINS = {
    "darwin-arm64": "47c2af460568b8cab892eae098e7580044b381178ff5e7bf6176e1ae2679dc8d",
    "linux-x64": "91383cac9bee60ff5c4c8434a4121766828c4b1e2639c5ef4e0a85637c6a725a",
    "linux-arm64": "443d295404a20375635343310c8d74aa1edb95f807e10b70ff26416da48a2432",
}
ROOT = Path.home() / ".openbeast-client/omp"
BINARY = ROOT / VERSION / "omp"


GLOBAL_CONFIG = Path.home() / ".omp/agent/config.yml"
METRICS = {
    "composer": {"tokenRate": True},
    "display": {
        "usage": {
            "enabled": True,
            "items": [
                "turn.time",
                "turn.tokens",
                "turn.cost",
                "request.rate",
                "request.duration",
                "request.ttft",
                "request.input",
                "request.output",
                "request.cache",
                "request.cost",
                "request.stamp",
                "request.delta",
            ],
        }
    },
    "statusLine": {
        "preset": "custom",
        "leftSegments": ["vim", "model", "mode", "path", "git", "pr"],
        "rightSegments": [
            "session_name",
            "context_pct",
            "context_total",
            "token_in",
            "token_out",
            "token_rate",
            "cache_read",
            "cost",
        ],
        "contextLine": "embedded",
        "separator": "powerline-thin",
        "segmentOptions": {
            "model": {"showThinkingLevel": True},
            "path": {"abbreviate": True, "maxLength": 40, "stripWorkPrefix": True},
            "git": {
                "showBranch": True,
                "showStaged": True,
                "showUnstaged": True,
                "showUntracked": True,
            },
        },
    },
}


def enable_metrics():
    """Create a display-only global config. Never rewrite someone's OMP settings."""
    GLOBAL_CONFIG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with GLOBAL_CONFIG.open("x") as f:
            json.dump(METRICS, f, indent=2)
            f.write("\n")
    except FileExistsError:
        if read_metrics() != METRICS:
            raise ValueError(
                "An OMP config already exists. Preserved it. See docs/OMP.md to customize metrics."
            ) from None
    print(f"OMP display settings: {GLOBAL_CONFIG}")


def read_metrics():
    if not GLOBAL_CONFIG.is_file() or GLOBAL_CONFIG.stat().st_size > 512 * 1024:
        return {}
    text = GLOBAL_CONFIG.read_text()
    try:
        data = json.loads(text)
    except ValueError:
        import yaml

        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
            raise ValueError("invalid YAML") from None
    return data if isinstance(data, dict) else {}


def display_options():
    # Only this display schema crosses into the isolated session. Never import
    # global tools, extensions, arbitrary commands, providers or approval settings.
    def merge(base, value):
        if type(value) is not type(base):
            return base
        if isinstance(base, dict):
            return {k: merge(v, value.get(k)) for k, v in base.items()}
        if isinstance(base, list):
            if len(value) > 32 or any(
                not isinstance(x, str) or not re.fullmatch(r"[a-z_]+(?:\.[a-z_]+)?", x)
                for x in value
            ):
                return base
        if isinstance(base, str) and not re.fullmatch(r"[a-z-]{1,32}", value):
            return base
        if type(base) is int and not 1 <= value <= 240:
            return base
        return value

    try:
        return merge(METRICS, read_metrics())
    except (OSError, ValueError, ImportError, RecursionError):
        print(
            "OMP display overrides unreadable. Using built-in metrics.", file=sys.stderr
        )
        return METRICS


def verify(path, digest):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            h.update(block)
    if h.hexdigest() != digest:
        raise ValueError("OMP digest mismatch. Refusing to run.")


def install(asset, src):
    BINARY.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=BINARY.parent) as td:
        dest = Path(td) / "omp"
        if src:
            shutil.copyfile(src, dest)
        else:
            url = f"https://github.com/can1357/oh-my-pi/releases/download/v{VERSION}/omp-{asset}"
            subprocess.run(
                [
                    "curl",
                    "-q",
                    "-fL",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "--max-time",
                    "900",
                    "--retry",
                    "2",
                    "-o",
                    dest,
                    url,
                ],
                check=True,
            )
        verify(dest, PINS[asset])
        dest.chmod(0o700)
        dest.replace(BINARY)
    print(f"Installed verified OMP {VERSION} at {BINARY}")


def check_url(url):
    u = urllib.parse.urlsplit(url)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username is not None
        or u.query
        or u.fragment
        or u.path.rstrip("/") != "/v1"
    ):
        raise ValueError("Expected an enrolled HTTPS gate ending in /v1.")
    return u


@contextlib.contextmanager
def relay(url, key, model, token, thinking):
    """One loopback capability, one fixed upstream. No redirects or ambient proxy."""
    gate = check_url(url)

    class Handler(http.server.BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *_args):
            pass

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                return self.send_error(404)
            if not secrets.compare_digest(
                self.headers.get("Authorization", "").encode(),
                ("Bearer " + token).encode(),
            ):
                return self.send_error(401)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if (
                    self.headers.get("Transfer-Encoding")
                    or not 0 < size <= 32 * 1024**2
                ):
                    return self.send_error(413)
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict) or data.get("model") != model:
                    return self.send_error(400)
                # Preserve the host default even when OMP sends reasoning_effort=none.
                for field in (
                    "reasoning_effort",
                    "thinking",
                    "reasoning",
                    "enable_thinking",
                    "chat_template_kwargs",
                    "thinking_budget",
                    "reasoning_budget_tokens",
                ):
                    data.pop(field, None)
                if thinking != "default":
                    data["chat_template_kwargs"] = {"enable_thinking": thinking == "on"}
                body = json.dumps(data, allow_nan=False).encode()
            except (ValueError, RecursionError):
                return self.send_error(400)
            upstream = http.client.HTTPSConnection(
                gate.hostname, gate.port, timeout=600
            )
            started = False
            try:
                upstream.request(
                    "POST",
                    "/v1/chat/completions",
                    body,
                    {
                        "Authorization": "Bearer " + key,
                        "Content-Type": "application/json",
                    },
                )
                response = upstream.getresponse()
                if response.status != 200:
                    return self.send_error(
                        response.status if 400 <= response.status < 600 else 502
                    )
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    response.getheader("Content-Type", "application/json"),
                )
                self.end_headers()
                started = True
                while chunk := response.read1(65536):
                    self.wfile.write(chunk)
            except (OSError, http.client.HTTPException):
                if not started:
                    self.send_error(502)
            finally:
                upstream.close()

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def prepare(home, sessions, args, model, ctx, out, port, token):
    approval = "yolo" if args.yolo else "always-ask"
    agent = home / ".omp/agent"
    agent.mkdir(parents=True)
    chosen = "openbeast/" + model
    provider = {
        "baseUrl": f"http://127.0.0.1:{port}/v1",
        "api": "openai-completions",
        "apiKey": token,
        "models": [
            {
                "id": model,
                "name": model,
                "input": ["text", "image"] if args.vision else ["text"],
                "contextWindow": ctx,
                "maxTokens": out,
                "reasoning": False,
                "compat": {
                    "maxTokensField": "max_tokens",
                    "supportsDeveloperRole": False,
                    "supportsStore": False,
                    "supportsUsageInStreaming": True,
                },
            }
        ],
    }
    config = {
        **display_options(),
        "modelRoles": {"default": chosen},
        "models": {"offline": True},
        "startup": {"checkUpdate": False, "setupWizard": False},
        "update": {"auto": False},
        "fetch": {"enabled": False},
        "web_search": {"enabled": False},
        "providers": {"webKeyless": False},
        "dev": {"autoqa": False},
        "telemetry": {"otlpExportEnabled": False},
        "memory": {"backend": "off"},
        "tools": {"approvalMode": approval},
        "edit": {"mode": "replace"},
        "disabledProviders": [
            "ollama",
            "lm-studio",
            "llama.cpp",
            "apple-foundation-models",
        ],
        **{
            k: {"enabled": False}
            for k in ("memories", "advisor", "lsp", "skills", "ttsr")
        },
    }
    (agent / "config.yml").write_text(json.dumps(config))
    (agent / "models.yml").write_text(
        json.dumps({"providers": {"openbeast": provider}})
    )
    argv = [
        str(BINARY),
        "--model",
        chosen,
        "--thinking",
        "off",
        "--offline",
        "--no-tools",
        "--no-lsp",
        "--no-extensions",
        "--no-skills",
        "--no-rules",
        "--no-context-files",
        "--no-title",
        "--no-pty",
        "--approval-mode",
        approval,
        "--cwd",
        os.getcwd(),
    ]
    if args.prompt is not None:
        argv.extend(["--no-session", "-p", "--max-time", "3m", args.prompt])
    else:
        sessions.mkdir(mode=0o700, parents=True, exist_ok=True)
        argv.extend(
            [
                "--tools",
                "read" if args.read_only else "read,edit,write,bash",
                "--session-dir",
                str(sessions),
            ]
        )
        if args.resume:
            argv.append("--continue")
    env = {
        k: os.environ[k]
        for k in ("TERM", "COLORTERM", "LANG", "LC_ALL", "TZ", "PATH")
        if k in os.environ
    }
    env.update(
        HOME=str(home),
        DO_NOT_TRACK="1",
        OTEL_SDK_DISABLED="true",
        PI_AUTO_QA="0",
        PI_NO_PTY="1",
        PI_NO_TITLE="1",
    )
    return argv, env


def mac_filter(port, rig, writable=()):
    """Limit direct network access and keep enrollment files out of local tools."""
    cmd = ["/usr/bin/sandbox-exec"]
    paths = [
        rigs.OB_DIR,
        rigs.ENV_FILE,
        rigs.OC_CONFIG,
        str(Path.home() / ".ssh"),
        rig["key_file"],
        str(BINARY.parent),
    ]
    rules = [
        "(version 1)",
        "(allow default)",
        "(deny network-outbound)",
        f'(allow network-outbound (remote tcp "localhost:{int(port)}"))',
    ]
    if writable:
        rules += [
            "(deny file-write*)",
            '(allow file-write* (literal "/dev/null") (literal "/dev/tty") (regex #"^/dev/ttys[0-9]+$"))',
        ]
        for i, directory in enumerate(writable):
            cmd += ["-D", f"WRITE{i}={directory.resolve()}"]
            rules.append(f'(allow file-write* (subpath (param "WRITE{i}")))')
    for i, path in enumerate(paths):
        cmd += ["-D", f"PROTECTED{i}={Path(path).expanduser().resolve()}"]
        ops = "file-write*" if i == len(paths) - 1 else "file-read* file-write*"
        rules.append(f'(deny {ops} (subpath (param "PROTECTED{i}")))')
    return cmd + ["-p", "\n".join(rules)]


def parser():
    p = argparse.ArgumentParser(prog="openbeast-client omp", allow_abbrev=False)
    p.add_argument(
        "action",
        nargs="?",
        choices=["doctor", "install", "uninstall", "enable-metrics"],
    )
    p.add_argument(
        "--from-file",
        type=Path,
        help="install an offline copy of the same pinned binary",
    )
    p.add_argument("--rig", help="registered rig (defaults to active)")
    p.add_argument("--thinking", choices=["default", "on", "off"], default="default")
    p.add_argument(
        "--vision",
        action="store_true",
        help="declare image support on a compatible model",
    )
    p.add_argument("--read-only", action="store_true", help="offer only the read tool")
    p.add_argument(
        "--yolo",
        "--auto-approve",
        action="store_true",
        help="allow local edits and commands without confirmation for this session only",
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--continue", dest="resume", action="store_true")
    mode.add_argument("-p", "--prompt", help="one tool-free prompt, no history")
    return p


def main():
    cli = parser()
    args = cli.parse_args()
    if args.yolo:
        if args.action or args.read_only or args.prompt is not None:
            cli.error("--yolo requires an interactive editing session")
        cwd = Path.cwd().resolve()
        if cwd == Path.home().resolve() or cwd in Path.home().resolve().parents:
            cli.error("Choose a trusted project directory before using --yolo")
    arch = {"x86_64": "x64", "aarch64": "arm64"}.get(
        platform.machine(), platform.machine()
    )
    asset = platform.system().lower() + "-" + arch
    if asset not in PINS:
        raise ValueError("No pinned build for this platform.")
    if args.action == "enable-metrics":
        enable_metrics()
        return 0
    if args.action == "install":
        install(asset, args.from_file)
        return 0
    if args.action == "uninstall":
        BINARY.unlink(missing_ok=True)
        print("Removed the terminal binary. Saved sessions are unchanged.")
        return 0
    if args.from_file or (
        args.prompt is not None
        and (
            not args.prompt.strip() or args.prompt.lstrip().startswith(("-", "@", "/"))
        )
    ):
        raise ValueError(
            "Use --from-file only with install. Use a non-empty plain text prompt."
        )
    if not BINARY.is_file():
        raise ValueError("Run openbeast-client omp install first.")
    verify(BINARY, PINS[asset])
    reg = rigs.load_registry() or {"rigs": {}}
    name = args.rig or reg.get("active")
    rig = reg["rigs"].get(name)
    if not rig:
        raise ValueError("Unknown rig. Run openbeast-client rigs.")
    url = rig.get("inference_url", "")
    check_url(url)
    key = rigs.read_key(rig)
    if not key or not rig.get("key_file"):
        raise ValueError("Missing enrolled device key.")
    p = rigs.probe(rig, key)
    if p["models_code"] != 200 or not p["healthy"] or not p["ids"] or not p["ctx"]:
        raise ValueError(
            "Gate, model or context unavailable. Check openbeast-client status."
        )
    model = p["ids"][0]
    if not re.fullmatch(r"[a-zA-Z0-9_./:+-]{1,256}", model):
        raise ValueError("Unsupported model identifier.")
    limits = rigs.limit_for(rig, p["ctx"])
    mode = (
        "no tools"
        if args.prompt is not None
        else "read only"
        if args.read_only
        else "read, edit, write, bash"
    )
    print(
        f"OMP {VERSION} | {name} | {model} | {p['ctx']:,} context | {p['busy']}/{p['total']} busy"
        f" | thinking {args.thinking} | vision {'requested' if args.vision else 'off'} | {mode}"
        + (
            " | AUTO-APPROVE edits and shell commands for this session"
            if args.yolo
            else " | ask before writes"
            if args.prompt is None and not args.read_only
            else ""
        ),
        file=sys.stderr,
        flush=True,
    )
    if args.action == "doctor":
        return 0
    if p["total"] and p["busy"] is not None and p["busy"] >= p["total"]:
        raise ValueError("All streams busy. Try again later.")
    if args.prompt is None and not sys.stdin.isatty():
        raise ValueError("Use a terminal or supply -p 'prompt'.")
    token = secrets.token_hex(32)
    project = hashlib.sha256(
        json.dumps([name, model, os.getcwd()]).encode()
    ).hexdigest()
    with (
        tempfile.TemporaryDirectory(prefix="ob-omp-") as home,
        relay(url, key, model, token, args.thinking) as port,
    ):
        sessions = ROOT / "sessions" / project
        argv, env = prepare(
            Path(home),
            sessions,
            args,
            model,
            p["ctx"],
            limits["output"],
            port,
            token,
        )
        if sys.platform == "darwin":
            writable = ()
            if args.yolo:
                env["TMPDIR"] = home
                writable = (Path.cwd(), Path(home), sessions)
            argv = mac_filter(port, rig, writable) + argv
        return subprocess.run(argv, env=env).returncode


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"omp: {exc}")
    except KeyboardInterrupt:
        sys.exit(130)
