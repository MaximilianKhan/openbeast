#!/usr/bin/env python3
"""openbeast-client chat / den (scripts/lib/client_chat.py, via scripts/client.sh).

Runs the real CLI under /bin/bash (the stock 3.2 on macOS) with a throwaway
HOME, against a stdlib HTTP server on an ephemeral loopback port that plays a
rig's beast-chat and beast-den routes. `ssh` is a stub that records its argv.
docs/BEAST_DEN.md, "The client CLI".

  - every call carries the rig's CHAT (or DEN) key file in the
    X-OpenBeast-Device-Key header, never the inference key, never on argv
  - a chat or den key equal to the inference key is refused, at `rig add`
    and at use, before any request
  - continue is a dry run, then a start carrying that plan's sha256; without
    --yes and with no terminal it starts nothing
  - den ls --all asks every rig with its own den key and names a failing one
  - den attach builds `ssh -t -- <alias> <repo>/scripts/den.sh attach [-r] <tid>`
    from checked parts only, and refuses anything that is not a terminal id
  - http:// is accepted only for a loopback console (the LAN break-glass);
    a redirect is never followed

Run: python3 -m pytest tests/test_client_chat.py -q
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = os.path.join(REPO, "scripts", "client.sh")

SID = "20261215-101500-0a1b2c3d"
SID2 = "20261215-111500-99887766"
TID = "d-1765800000-0badc0de"
PLAN = "ab" * 32
INFER_KEY = "infer-key-AAAA"
CHAT_KEY = "chat-key-BBBB"
DEN_KEY = "den-key-CCCC"


class FakeChat:
    """A rig's beast-chat. `den_status` steers /api/den/terms."""

    def __init__(self, den_status=200, redirect=False):
        self.hits = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _answer(self, code, doc, extra=None):
                data = json.dumps(doc).encode()
                self.send_response(code)
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _record(self, body=None):
                fake.hits.append({"method": self.command, "path": self.path,
                                  "key": self.headers.get("X-OpenBeast-Device-Key"),
                                  "auth": self.headers.get("Authorization"),
                                  "body": body})

            def do_GET(self):
                self._record()
                if redirect:
                    return self._answer(302, {}, {"Location": "http://127.0.0.1:9/elsewhere"})
                path = self.path.split("?", 1)[0]
                if path == "/api/chat/sessions":
                    return self._answer(200, {"sessions": [
                        {"id": SID, "kind": "agent", "state": "done",
                         "title": "fix the \x1b[31mparser\x1b[0m", "meta": {}},
                        {"id": SID2, "kind": "agent", "state": "running", "title": "turn two",
                         "meta": {"chain_turn": 2, "continued_from": SID, "chain_root": SID}}]})
                if path == "/api/chat/sessions/" + SID:
                    return self._answer(200, {"session": {
                        "id": SID, "kind": "agent", "state": "done", "title": "fix the parser",
                        "workdir": "/home/op/work", "summary": "parser fixed"}, "status": {}})
                if path == "/api/den/terms":
                    if den_status != 200:
                        return self._answer(den_status, {"detail": "Not Found"})
                    return self._answer(200, {"terms": [
                        {"tid": TID, "recipe": "shell", "title": "build", "state": "live",
                         "status": {"state": "working"}, "read_only": False}]})
                return self._answer(404, {"detail": "Not Found"})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                self._record(body)
                if self.path == "/api/chat/sessions/%s/continue" % SID:
                    if body.get("dry_run"):
                        return self._answer(200, {
                            "dry_run": True, "plan_sha256": PLAN, "workdir": "/home/op/work",
                            "display": "agent.sh <message sha256=…> <digest sha256=…>",
                            "chain_turn": 2, "chain_root": SID, "digest_bytes": 4096,
                            "digest_sessions": 1, "digest_truncated": False,
                            "pack": None})
                    if body.get("confirm_sha256") == PLAN:
                        return self._answer(201, {"session": {"id": SID2}})
                    return self._answer(409, {"detail": "what would run changed"})
                return self._answer(404, {"detail": "Not Found"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def _key(path, text):
    path.write_text(text + "\n")
    path.chmod(0o600)
    return str(path)


def _home(tmp_path, rigs, active=None):
    home = tmp_path / "home"
    ob = home / ".config" / "openbeast"
    (ob / "rigs").mkdir(parents=True)
    venv = home / ".openbeast-client" / "venv" / "bin"
    venv.mkdir(parents=True)
    os.symlink(sys.executable, venv / "python3")
    reg = {"version": 1, "rigs": rigs, "active": active or sorted(rigs)[0]}
    (ob / "rigs.json").write_text(json.dumps(reg))
    (ob / "rigs.json").chmod(0o600)
    stub = tmp_path / "bin"
    stub.mkdir()
    for tool in ("tailscale", "launchctl", "systemctl"):
        (stub / tool).write_text("#!/bin/sh\nexit 1\n")
        (stub / tool).chmod(0o755)
    (stub / "ssh").write_text('#!/bin/sh\nfor a in "$@"; do printf "%%s\\n" "$a"; done > "%s"\n'
                              % (tmp_path / "ssh.argv"))
    (stub / "ssh").chmod(0o755)
    return home, stub


def _run(home, stub, *args, stdin=None):
    env = {"HOME": str(home), "PATH": "%s:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin" % stub}
    bash = shutil.which("bash", path="/bin:/usr/bin") or "bash"
    r = subprocess.run([bash, CLIENT, *args], capture_output=True, text=True, env=env,
                       timeout=60, input=stdin if stdin is not None else "")
    return r.returncode, r.stdout + r.stderr


def _rig(tmp_path, url, name="beast", chat=True, den=True, **extra):
    d = tmp_path / "keys"
    d.mkdir(exist_ok=True)
    rig = {"host": "beast.example.ts.net", "chat_url": url,
           "key_file": _key(d / ("%s-infer.key" % name), INFER_KEY)}
    if chat:
        rig["chat_key_file"] = _key(d / ("%s-chat.key" % name), CHAT_KEY)
    if den:
        rig["den_key_file"] = _key(d / ("%s-den.key" % name), DEN_KEY + name)
    rig.update(extra)
    return rig


# ---- chat -----------------------------------------------------------------------

def test_chat_ls_sends_the_chat_key_and_strips_escapes(tmp_path):
    srv = FakeChat()
    try:
        home, stub = _home(tmp_path, {"beast": _rig(tmp_path, srv.url)})
        rc, out = _run(home, stub, "chat", "ls")
    finally:
        srv.close()
    assert rc == 0, out
    assert SID in out and SID2 in out and "fix the [31mparser[0m" in out
    assert "\x1b" not in out
    assert [h["key"] for h in srv.hits] == [CHAT_KEY]
    assert all(h["auth"] is None for h in srv.hits)
    assert INFER_KEY not in out and CHAT_KEY not in out


def test_chat_show_prints_the_record(tmp_path):
    srv = FakeChat()
    try:
        home, stub = _home(tmp_path, {"beast": _rig(tmp_path, srv.url)})
        rc, out = _run(home, stub, "chat", "show", SID)
    finally:
        srv.close()
    assert rc == 0, out
    assert "parser fixed" in out and "/home/op/work" in out


def test_continue_is_a_dry_run_then_a_pinned_start(tmp_path):
    srv = FakeChat()
    try:
        home, stub = _home(tmp_path, {"beast": _rig(tmp_path, srv.url)})
        rc, out = _run(home, stub, "chat", "continue", SID, "now", "add", "tests", "--yes")
    finally:
        srv.close()
    assert rc == 0, out
    posts = [h for h in srv.hits if h["method"] == "POST"]
    assert [p["body"].get("dry_run") for p in posts] == [True, None]
    assert posts[0]["body"]["message"] == "now add tests"
    assert posts[1]["body"]["confirm_sha256"] == PLAN
    assert all(p["key"] == CHAT_KEY for p in posts)
    assert "turn 2" in out and "continue with a summary" in out
    assert "started %s" % SID2 in out


def test_continue_without_yes_and_no_terminal_starts_nothing(tmp_path):
    srv = FakeChat()
    try:
        home, stub = _home(tmp_path, {"beast": _rig(tmp_path, srv.url)})
        rc, out = _run(home, stub, "chat", "continue", SID, "more")
    finally:
        srv.close()
    assert rc == 1 and "not started" in out
    assert [h["body"].get("dry_run") for h in srv.hits if h["method"] == "POST"] == [True]


def test_continue_dry_run_flag_never_starts(tmp_path):
    srv = FakeChat()
    try:
        home, stub = _home(tmp_path, {"beast": _rig(tmp_path, srv.url)})
        rc, out = _run(home, stub, "chat", "continue", SID, "more", "--dry-run", "--yes")
    finally:
        srv.close()
    assert rc == 0 and PLAN in out
    assert len([h for h in srv.hits if h["method"] == "POST"]) == 1


def test_continue_needs_a_chat_key_and_asks_nothing_without_one(tmp_path):
    srv = FakeChat()
    try:
        home, stub = _home(tmp_path, {"beast": _rig(tmp_path, srv.url, chat=False)})
        rc, out = _run(home, stub, "chat", "continue", SID, "more", "--yes")
    finally:
        srv.close()
    assert rc == 1 and "no chat key file" in out
    assert srv.hits == []


def test_a_chat_key_equal_to_the_inference_key_is_refused_before_any_request(tmp_path):
    srv = FakeChat()
    try:
        rig = _rig(tmp_path, srv.url)
        rig["chat_key_file"] = _key(tmp_path / "keys" / "same.key", INFER_KEY)
        home, stub = _home(tmp_path, {"beast": rig})
        rc, out = _run(home, stub, "chat", "ls")
    finally:
        srv.close()
    assert rc == 1 and "INFERENCE key" in out
    assert srv.hits == []


def test_bad_session_ids_never_reach_a_url(tmp_path):
    srv = FakeChat()
    try:
        home, stub = _home(tmp_path, {"beast": _rig(tmp_path, srv.url)})
        rc, out = _run(home, stub, "chat", "show", "../../api/den/terms")
    finally:
        srv.close()
    assert rc == 1 and "not a beast-chat session id" in out
    assert srv.hits == []


def test_http_is_refused_for_a_non_loopback_console(tmp_path):
    home, stub = _home(tmp_path, {"beast": _rig(tmp_path, "http://beast.example.ts.net:8445")})
    rc, out = _run(home, stub, "chat", "ls")
    assert rc == 1 and "no usable console URL" in out


def test_a_redirect_is_never_followed(tmp_path):
    srv = FakeChat(redirect=True)
    try:
        home, stub = _home(tmp_path, {"beast": _rig(tmp_path, srv.url)})
        rc, out = _run(home, stub, "chat", "ls")
    finally:
        srv.close()
    assert rc == 1 and "redirect refused" in out
    assert len(srv.hits) == 1


def test_404_names_the_usual_suspects(tmp_path):
    srv = FakeChat()
    try:
        home, stub = _home(tmp_path, {"beast": _rig(tmp_path, srv.url)})
        rc, out = _run(home, stub, "chat", "show", "20990101-000000-deadbeef")
    finally:
        srv.close()
    assert rc == 1 and "404" in out and "not authorized" in out


# ---- den ------------------------------------------------------------------------

def test_den_ls_all_asks_every_rig_with_its_own_den_key(tmp_path):
    a, b = FakeChat(), FakeChat(den_status=404)
    try:
        home, stub = _home(tmp_path, {"alpha": _rig(tmp_path, a.url, name="alpha"),
                                      "bravo": _rig(tmp_path, b.url, name="bravo")})
        rc, out = _run(home, stub, "den", "ls", "--all")
    finally:
        a.close()
        b.close()
    assert rc == 0, out
    assert TID in out and "working" in out
    assert "bravo: beast-den on bravo: 404" in out
    assert [h["key"] for h in a.hits] == [DEN_KEY + "alpha"]
    assert [h["key"] for h in b.hits] == [DEN_KEY + "bravo"]


def test_den_attach_runs_ssh_with_checked_parts_only(tmp_path):
    home, stub = _home(tmp_path, {"beast": _rig(tmp_path, "https://x.example:8445",
                                                ssh="beast-op", den_repo="ob")})
    rc, out = _run(home, stub, "den", "attach", TID, "-r")
    assert rc == 0, out
    argv = (tmp_path / "ssh.argv").read_text().splitlines()
    assert argv == ["-t", "--", "beast-op", "ob/scripts/den.sh attach -r %s" % TID]


def test_den_attach_refuses_a_non_tid_and_a_rig_without_ssh(tmp_path):
    home, stub = _home(tmp_path, {"beast": _rig(tmp_path, "https://x.example:8445", ssh="beast-op"),
                                  "nossh": _rig(tmp_path, "https://y.example:8445", name="nossh")})
    rc, out = _run(home, stub, "den", "attach", "d-1; rm -rf ~")
    assert rc == 1 and "not a den terminal id" in out
    rc, out = _run(home, stub, "den", "attach", TID, "--rig", "nossh")
    assert rc == 1 and "no ssh target" in out
    assert not (tmp_path / "ssh.argv").exists()


def test_den_attach_print_shows_the_default_repo(tmp_path):
    home, stub = _home(tmp_path, {"beast": _rig(tmp_path, "https://x.example:8445", ssh="beast-op")})
    rc, out = _run(home, stub, "den", "attach", TID, "--print")
    assert rc == 0 and "ssh -t -- beast-op 'openbeast/scripts/den.sh attach %s'" % TID in out


# ---- rig add: the new fields ----------------------------------------------------

def test_rig_add_stores_separate_key_files_and_refuses_the_inference_key(tmp_path):
    home, stub = _home(tmp_path, {"beast": _rig(tmp_path, "https://x.example:8445",
                                                chat=False, den=False)})
    rc, out = _run(home, stub, "rig", "add", "beast", "--chat-key-stdin", "--no-probe",
                   stdin=CHAT_KEY + "\n")
    assert rc == 0, out
    p = home / ".config" / "openbeast" / "rigs" / "beast.chat.key"
    assert p.read_text().strip() == CHAT_KEY
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    reg = json.loads((home / ".config" / "openbeast" / "rigs.json").read_text())
    assert reg["rigs"]["beast"]["chat_key_file"] == str(p)
    assert CHAT_KEY not in (home / ".config" / "openbeast" / "rigs.json").read_text()
    rc, out = _run(home, stub, "rig", "add", "beast", "--den-key-stdin", "--no-probe",
                   stdin=INFER_KEY + "\n")
    assert rc == 2 and "INFERENCE key" in out
    reg = json.loads((home / ".config" / "openbeast" / "rigs.json").read_text())
    assert "den_key_file" not in reg["rigs"]["beast"]


def test_rig_add_checks_chat_url_ssh_and_repo(tmp_path):
    home, stub = _home(tmp_path, {"beast": _rig(tmp_path, "https://x.example:8445")})
    rc, out = _run(home, stub, "rig", "add", "beast", "--chat-url", "http://beast.example:8445",
                   "--no-probe")
    assert rc == 2 and "--chat-url must be https://" in out
    rc, out = _run(home, stub, "rig", "add", "beast", "--chat-url", "http://127.0.0.1:18445",
                   "--ssh", "beast-op", "--den-repo", "src/openbeast", "--no-probe")
    assert rc == 0, out
    rig = json.loads((home / ".config" / "openbeast" / "rigs.json").read_text())["rigs"]["beast"]
    assert (rig["chat_url"], rig["ssh"], rig["den_repo"]) == (
        "http://127.0.0.1:18445", "beast-op", "src/openbeast")
    rc, out = _run(home, stub, "rig", "add", "beast", "--ssh", "-oProxyCommand=x", "--no-probe")
    assert rc == 2
    rc, out = _run(home, stub, "rig", "add", "beast", "--den-repo", "../etc", "--no-probe")
    assert rc == 2


def test_only_one_stdin_key_per_call(tmp_path):
    home, stub = _home(tmp_path, {"beast": _rig(tmp_path, "https://x.example:8445")})
    rc, out = _run(home, stub, "rig", "add", "beast", "--api-key-stdin", "--chat-key-stdin",
                   "--no-probe", stdin="k\n")
    assert rc == 2 and "only one --*-key-stdin" in out


def test_help_lists_chat_and_den():
    bash = shutil.which("bash", path="/bin:/usr/bin") or "bash"
    out = subprocess.run([bash, CLIENT, "help"], capture_output=True, text=True,
                         env={"HOME": "/nonexistent", "PATH": "/usr/bin:/bin"},
                         timeout=60).stdout
    assert "client.sh chat ls" in out and "client.sh den ls" in out
    # Completeness, on purpose: `help` prints the script's header comment up
    # to the "# Deliberately does NOT source" line, so the help must end with
    # the header's last line before that marker, whatever that line says. It
    # used to pin the literal text, so any new help section failed it
    # (review U081-10).
    header = []
    with open(CLIENT) as f:
        next(f)                                           # the shebang
        for line in f:
            if line.startswith("# Deliberately does NOT source"):
                break
            header.append(re.sub(r"^# ?", "", line.rstrip("\n")))
    last = [ln for ln in header if ln.strip()][-1]
    assert out.rstrip().splitlines()[-1] == last
    assert "Deliberately does NOT source" not in out
