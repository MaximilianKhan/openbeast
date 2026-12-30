"""Exercise the interactive client without credentials or a GPU."""

import http.client
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/lib"))
import client_omp as omp


def test_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "never-copy")
    args = omp.parser().parse_args(["--read-only"])
    argv, env = omp.prepare(
        tmp_path, tmp_path / "sessions", args, "m", 131072, 8192, 1234, "temp"
    )
    assert "never-copy" not in str(env)
    assert "--auto-approve" not in argv
    assert argv[argv.index("--tools") + 1] == "read"
    assert "always-ask" in argv and "--no-tools" in argv
    assert "temp" not in argv
    cfg = json.loads((tmp_path / ".omp/agent/models.yml").read_text())
    assert cfg["providers"]["openbeast"]["models"][0]["contextWindow"] == 131072


def test_pin(tmp_path):
    f = tmp_path / "omp"
    f.write_bytes(b"corrupt")
    with pytest.raises(ValueError):
        omp.verify(f, "0" * 64)


@pytest.mark.parametrize(
    "url", ["http://example.org/v1", "https://a@b/v1", "https://a/v1#frag"]
)
def test_bad_gate(url):
    with pytest.raises(ValueError):
        omp.check_url(url)


def test_relay():
    with omp.relay(
        "https://example.org/v1", "private", "served", "temp", "default"
    ) as port:

        def post(token, path, **kwargs):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.request(
                "POST", path, json.dumps(kwargs), {"Authorization": "Bearer " + token}
            )
            response = conn.getresponse()
            return response.status, response.read()

        with patch.object(omp.http.client, "HTTPSConnection") as https:
            assert post("wrong", "/v1/chat/completions", model="served")[0] == 401
            assert post("temp", "/v1/files", model="served")[0] == 404
            assert post("temp", "/v1/chat/completions", model="other")[0] == 400
            https.assert_not_called()
            response = https.return_value.getresponse.return_value
            response.status = 200
            response.getheader.return_value = "text/event-stream"
            response.read1.side_effect = [b"data: hello\n\n", b""]
            assert post(
                "temp", "/v1/chat/completions", model="served", reasoning_effort="none"
            ) == (200, b"data: hello\n\n")
            call = https.return_value.request.call_args
            assert "private" in str(call) and "temp" not in str(call)
            assert "reasoning_effort" not in str(call)


def test_missing_registry(monkeypatch):
    monkeypatch.setattr(omp, "BINARY", Path(__file__))
    monkeypatch.setattr(omp, "verify", lambda *_: None)
    monkeypatch.setattr(omp.rigs, "load_registry", lambda: None)
    monkeypatch.setattr(sys, "argv", ["omp", "doctor"])
    with pytest.raises(ValueError, match="rig"):
        omp.main()


def test_mac_filter(tmp_path):
    key = tmp_path / "fake.key"
    key.write_text("super_secret_test_string")
    cmd = omp.mac_filter(42222, {"key_file": str(key)})
    assert "super_secret_test_string" not in str(cmd)
    assert any("localhost:42222" in s for s in cmd)
    if sys.platform == "darwin":
        import subprocess

        result = subprocess.run(cmd + ["/bin/cat", str(key)], capture_output=True)
        assert result.returncode != 0 and not result.stdout
        assert subprocess.run(cmd + ["/usr/bin/true"]).returncode == 0


@pytest.fixture
def enrolled(monkeypatch):
    reg = {
        "active": "primary",
        "rigs": {
            name: {"key_file": "key", "inference_url": f"https://{name}.invalid/v1"}
            for name in ("primary", "secondary")
        },
    }
    monkeypatch.setattr(omp, "BINARY", Path(__file__))
    monkeypatch.setattr(omp, "verify", lambda *_: None)
    monkeypatch.setattr(omp.rigs, "load_registry", lambda: reg)
    monkeypatch.setattr(omp.rigs, "read_key", lambda _: "test-device-key")
    state = dict(
        models_code=200, healthy=True, ids=["live"], ctx=65536, total=4, busy=1
    )
    monkeypatch.setattr(omp.rigs, "probe", lambda *_: state)
    monkeypatch.setattr(sys, "argv", ["omp", "--rig", "secondary", "-p", "Hello"])
    return reg, state


def test_pick_and_stream(enrolled, monkeypatch):
    reg, state = enrolled

    def run(argv, env):
        assert "test-device-key" not in str((argv, env))
        assert "--no-tools" in argv and "--tools" not in argv and "--no-session" in argv
        assert "--auto-approve" not in argv
        cfg = Path(env["HOME"]) / ".omp/agent"
        assert "test-device-key" not in (cfg / "models.yml").read_text()
        assert (
            json.loads((cfg / "config.yml").read_text())["startup"]["setupWizard"]
            is False
        )
        return omp.subprocess.CompletedProcess(argv, 19)

    monkeypatch.setattr(omp.subprocess, "run", run)
    with patch.object(omp.rigs, "probe", return_value=state) as probed:
        assert omp.main() == 19
        probed.assert_called_once_with(reg["rigs"]["secondary"], "test-device-key")
    assert reg["active"] == "primary"


@pytest.mark.parametrize(
    "change",
    [
        {"healthy": False},
        {"models_code": 401},
        {"ids": []},
        {"ctx": None},
        {"busy": 4},
    ],
)
def test_no_fallback(enrolled, change):
    enrolled[1].update(change)
    with patch.object(omp.subprocess, "run") as run, pytest.raises(ValueError):
        omp.main()
    run.assert_not_called()


def test_missing_key_stops_before_network(enrolled, monkeypatch):
    monkeypatch.setattr(omp.rigs, "read_key", lambda _: "")
    with patch.object(omp.rigs, "probe") as probe, pytest.raises(ValueError):
        omp.main()
    probe.assert_not_called()


def test_incomplete_download_keeps_prior_binary(monkeypatch, tmp_path):
    binary = tmp_path / "v1/omp"
    binary.parent.mkdir()
    binary.write_bytes(b"prior")
    candidate = tmp_path / "candidate"
    candidate.write_bytes(b"partial")
    monkeypatch.setattr(omp, "BINARY", binary)
    with pytest.raises(ValueError):
        omp.install("darwin-arm64", candidate)
    assert binary.read_bytes() == b"prior"


def test_mac_network_scope():
    if sys.platform != "darwin":
        pytest.skip("macOS network policy")
    import socket
    import subprocess

    with socket.socket() as allowed, socket.socket() as denied:
        for sock in (allowed, denied):
            sock.bind(("127.0.0.1", 0))
            sock.listen()
        a, b = allowed.getsockname()[1], denied.getsockname()[1]
        cmd = omp.mac_filter(a, {"key_file": str(Path(__file__).parent / "fake.key")})
        subprocess.run(
            cmd
            + [
                sys.executable,
                "-I",
                "-c",
                f"""
import socket
with socket.create_connection(('127.0.0.1',{a}), timeout=1): pass
try:
    socket.create_connection(('127.0.0.1',{b}), timeout=1)
except PermissionError:
    pass
else:
    raise AssertionError('Unexpected second connection')
""",
            ],
            check=True,
        )


@pytest.mark.parametrize("flag", ["--yolo", "--auto-approve"])
def test_auto_approve_is_session_scoped(tmp_path, flag):
    sessions = tmp_path / "sessions"
    for i, flags in enumerate([[flag, "--vision"], ["--continue"]]):
        home = tmp_path / str(i)
        args = omp.parser().parse_args(flags)
        argv, env = omp.prepare(home, sessions, args, "m", 65536, 4096, 4321, "temp")
        expected = "yolo" if i == 0 else "always-ask"
        assert argv[argv.index("--approval-mode") + 1] == expected
        cfg = json.loads((home / ".omp/agent/config.yml").read_text())
        assert cfg["tools"]["approvalMode"] == expected
        assert "--no-extensions" in argv and "--no-tools" in argv
        assert "PI_AUTO_APPROVE" not in env


@pytest.mark.parametrize(
    "other",
    [
        ["-p", "hello"],
        ["--read-only"],
        ["uninstall"],
        ["install"],
        ["doctor"],
        ["--yo"],
    ],
)
def test_auto_approve_rejects_ambiguous_use(monkeypatch, other):
    monkeypatch.setattr(sys, "argv", ["omp", "--yolo"] + other)
    with patch.object(omp.rigs, "load_registry") as registry, pytest.raises(SystemExit):
        omp.main()
    registry.assert_not_called()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS policy")
def test_yolo_write_boundary(tmp_path):
    import subprocess

    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside"
    (project / "redirect").symlink_to(tmp_path, target_is_directory=True)
    cmd = omp.mac_filter(41111, {"key_file": str(project / "device.key")}, [project])
    subprocess.run(cmd + ["/usr/bin/touch", str(project / "ok")], check=True)
    for dest in (outside, project / "redirect/other", project / "device.key"):
        assert subprocess.run(cmd + ["/usr/bin/touch", str(dest)]).returncode != 0
        assert not dest.exists()


def test_usage_global(tmp_path, monkeypatch):
    global_file = tmp_path / "config.yml"
    monkeypatch.setattr(omp, "GLOBAL_CONFIG", global_file)
    omp.enable_metrics()
    baseline = json.loads(global_file.read_text())
    assert baseline["composer"]["tokenRate"]
    usage = baseline["display"]["usage"]
    assert usage["enabled"] and len(usage["items"]) == 12
    assert {"request.rate", "request.ttft", "request.cache"} <= set(usage["items"])
    assert "context_total" in baseline["statusLine"]["rightSegments"]
    session = tmp_path / "session"
    args = omp.parser().parse_args([])
    omp.prepare(
        session, tmp_path / "sessions", args, "m", 9000, 4096, 1357, "session-key"
    )
    config = json.loads((session / ".omp/agent/config.yml").read_text())
    assert all(config[k] == v for k, v in baseline.items())
    assert "session-key" not in global_file.read_text()


def test_global_display_cannot_override_approvals(tmp_path, monkeypatch):
    global_file = tmp_path / "config.yml"
    monkeypatch.setattr(omp, "GLOBAL_CONFIG", global_file)
    original = {
        "tools": {"approvalMode": "yolo"},
        "composer": {"tokenRate": False},
        "display": {"usage": {"items": ["request.rate"]}},
        "statusLine": {"rightSegments": ["context_pct"], "command": "ignore"},
    }
    global_file.write_text(json.dumps(original))
    args = omp.parser().parse_args([])
    omp.prepare(
        tmp_path, tmp_path / "sessions", args, "m", 65536, 1024, 1234, "session-key"
    )
    cfg = json.loads((tmp_path / ".omp/agent/config.yml").read_text())
    assert cfg["tools"]["approvalMode"] == "always-ask"
    assert cfg["statusLine"]["rightSegments"] == ["context_pct"]
    assert "command" not in cfg["statusLine"]
    assert not cfg["composer"]["tokenRate"]
    assert cfg["display"]["usage"]["items"] == ["request.rate"]
    with pytest.raises(ValueError):
        omp.enable_metrics()
    assert json.loads(global_file.read_text()) == original


def test_rich_tools(tmp_path):
    args = omp.parser().parse_args([])
    argv, env = omp.prepare(
        tmp_path,
        tmp_path / "sessions",
        args,
        "m",
        8192,
        2048,
        8888,
        "temporary",
        (41237, "capability"),
    )
    agent = tmp_path / ".omp/agent"
    mcp = json.loads((agent / "mcp.json").read_text())["mcpServers"]
    cfg = json.loads((agent / "config.yml").read_text())
    assert set(mcp) == {"openbeast"} and mcp["openbeast"]["type"] == "http"
    assert not cfg["mcp"]["enableProjectConfig"] and not cfg["mcp"]["shared"]
    assert "--no-tools" not in argv and "--no-extensions" in argv
    assert "--no-pty" not in argv and "--no-lsp" not in argv
    assert "capability" not in str((argv, env))
    tools = set(argv[argv.index("--tools") + 1].split(","))
    assert {"grep", "glob", "todo", "ask", "ast_grep", "wait", "lsp"} <= tools
    assert not tools.intersection({"task", "eval", "web_search"})


@pytest.mark.parametrize(
    "flags", [["-p", "hello"], ["--read-only"], ["--minimal"], ["--yolo"]]
)
def test_limited_sessions_never_start_web_by_default(flags):
    args = omp.parser().parse_args(flags)
    assert not omp.enhanced(args)


@pytest.mark.parametrize(
    "search",
    [
        "http://outside.example:8889",
        "https://user@rig.test:8889",
        "https://other.test:8889",
        "https://rig.test:8889/path",
        "http://127.0.0.1:7777",
    ],
)
def test_search_stays_on_registered_host(search):
    with pytest.raises(ValueError):
        omp.search_endpoint(
            {"search_url": search, "inference_url": "https://rig.test/v1"}
        )


def test_valid_endpoints():
    for url in ("http://127.0.0.1:8888", "https://rig.test:8889", ""):
        assert (
            omp.search_endpoint(
                {"search_url": url, "inference_url": "https://rig.test/v1"}
            )
            == url
        )


def test_agent_capacity_refusal(enrolled, monkeypatch):
    enrolled[1].update(total=4, busy=2)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys, "argv", ["omp", "--agents", "2"])
    with pytest.raises(ValueError, match="free stream"):
        omp.main()


def test_web_explicit_approval_override(tmp_path):
    args = omp.parser().parse_args(["--web", "--yolo"])
    assert omp.enhanced(args)
    argv, _ = omp.prepare(
        tmp_path, tmp_path / "sessions", args, "m", 9000, 4000, 1111, "a", (2222, "b")
    )
    assert "yolo" in argv and "--only-mcp" in argv
    assert "task" not in argv[argv.index("--tools") + 1].split(",")


def test_service_authorization():
    import asyncio
    import omp_tools

    async def run():
        accepted = []
        denied = []

        async def app(*unused):
            accepted.append(1)

        async def send(event):
            if "status" in event:
                denied.append(event["status"])

        proxy = omp_tools.private_app(app, "session")
        auth = (b"authorization", b"Bearer session")
        for headers in (
            [],
            [(b"authorization", b"Bearer other")],
            [auth, (b"origin", b"https://example.org")],
            [auth],
        ):
            await proxy({"type": "http", "headers": headers}, None, send)
        assert denied == [403, 403, 403] and accepted == [1]

    asyncio.run(run())


def test_runtime_mcp_catalog(monkeypatch):
    pytest.importorskip("mcp.server.mcpserver")
    import importlib.util

    if not importlib.util.find_spec("uvicorn"):
        pytest.skip("needs the client MCP environment")

    def probe(port, token):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
        conn.request(
            "POST",
            "/mcp",
            json.dumps(dict(id=1, jsonrpc="2.0", method="tools/list", params={})),
            {
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "Authorization": "Bearer " + token,
            },
        )
        reply = conn.getresponse()
        return reply.status, reply.read()

    rig = {
        "inference_url": "https://rig.test/v1",
        "search_url": "https://rig.test:8889",
    }
    for web in (False, True):
        with omp.retrieval(rig, web) as (port, token):
            assert probe(port, "invalid")[0] == 403
            code, body = probe(port, token)
            assert code == 200
            expected = {"skill", "language_reference", "platform_docs"}
            if web:
                expected.update({"web_search", "fetch"})
            assert {
                item["name"] for item in json.loads(body)["result"]["tools"]
            } == expected
