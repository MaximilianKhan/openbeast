"""scripts/engines/basalt_bench.py: the key stays off argv and out of the
record, and a mode missing its input file is a usage error, not a traceback.

A stub OpenAI server on loopback answers the needle mode and records the
Authorization header it was sent.
"""
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BENCH = REPO / "scripts" / "engines" / "basalt_bench.py"


class _Stub(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        _Stub.seen.append(self.headers.get("Authorization"))
        body = (
            'data: {"choices": [{"delta": {"content": "cobalt-heron-4471"}}]}\n\n'
            'data: {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 3}}\n\n'
            "data: [DONE]\n\n"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture()
def stub():
    _Stub.seen = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _run(*args, env=None):
    e = {k: v for k, v in os.environ.items() if k != "OPENBEAST_BENCH_KEY"}
    e.update(env or {})
    return subprocess.run([sys.executable, str(BENCH), *args], capture_output=True, text=True, env=e, timeout=60)


@pytest.mark.parametrize("mode,flag", [("decode", "--prompts"), ("prefill", "--longtext"),
                                       ("longdecode", "--longtext"), ("needle", "--longtext")])
def test_mode_without_its_input_is_a_usage_error(tmp_path, mode, flag):
    r = _run(mode, "--out", str(tmp_path / "o.json"))
    assert r.returncode == 2, r.stderr
    assert f"{mode} needs {flag} FILE" in r.stderr
    assert "Traceback" not in r.stderr


def _needle(stub, tmp_path, *extra, env=None):
    lt = tmp_path / "long.txt"
    lt.write_text("lorem ipsum dolor sit amet\n" * 50)
    out = tmp_path / "o.json"
    r = _run("needle", "--base", stub, "--longtext", str(lt), "--sizes", "64", "--out", str(out), *extra, env=env)
    assert r.returncode == 0, r.stderr
    return r, out


def test_key_file_is_sent_and_never_recorded(stub, tmp_path):
    kf = tmp_path / "key"
    kf.write_text("sekrit-bench\n")
    kf.chmod(0o600)
    r, out = _needle(stub, tmp_path, "--key-file", str(kf))
    assert _Stub.seen == ["Bearer sekrit-bench"]
    assert "WARNING" not in r.stderr
    assert "sekrit-bench" not in out.read_text()


def test_env_key_is_used(stub, tmp_path):
    _needle(stub, tmp_path, env={"OPENBEAST_BENCH_KEY": "from-env"})
    assert _Stub.seen == ["Bearer from-env"]


def test_argv_key_still_works_but_warns(stub, tmp_path):
    r, out = _needle(stub, tmp_path, "--key", "on-argv")
    assert _Stub.seen == ["Bearer on-argv"]
    assert "--key puts the API key on argv" in r.stderr
    assert "on-argv" not in out.read_text()


def test_prefill_record_has_no_key(stub, tmp_path):
    lt = tmp_path / "long.txt"
    lt.write_text("lorem ipsum\n" * 50)
    out = tmp_path / "p.json"
    r = _run("prefill", "--base", stub, "--longtext", str(lt), "--sizes", "64", "--runs", "1", "--out", str(out),
             env={"OPENBEAST_BENCH_KEY": "from-env"})
    assert r.returncode == 0, r.stderr
    rec = json.loads(out.read_text())
    assert "key" not in rec["args"] and "key_file" not in rec["args"]
    assert "from-env" not in out.read_text()
