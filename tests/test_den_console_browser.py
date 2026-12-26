#!/usr/bin/env python3
"""beast-den's terminal pane in the console, in a real headless Chromium.

A real beast-chat process (BEAST_DEN=true), a real tmux server in a short
/tmp den dir, and a phone-sized page (390x844). Checks the M2 acceptance
items that only a browser can show:

  * the phone OBSERVER never resizes the window: the pane is the size it
    was started at, before and after the page renders it;
  * an OSC title carrying HTML is shown as text: no element is created and
    no handler runs;
  * the vendored xterm.js loads under the page's CSP (script-src 'self'
    plus the sha256 of the console's own inline scripts, never
    'unsafe-inline');
  * the device key (here with the den scopes) leaves localStorage for
    sessionStorage once the den answers;
  * taking control resizes (the writer's right), and the compose box and
    the key bar reach the program.

Skips without Chromium (CHROME_BIN / OPENBEAST_TEST_CHROME) or tmux >= 3.2.

Run: python3 -m pytest tests/test_den_console_browser.py -q
"""
import base64
import hashlib
import json
import os
import shutil
import sys
import tempfile
import textwrap
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS = os.path.join(REPO, "agents")
TESTS = os.path.dirname(os.path.abspath(__file__))
for _p in (AGENTS, TESTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import den  # noqa: E402
from chat_cdp import Browser, find_chrome  # noqa: E402

try:
    TMUX = den.find_tmux()
except den.DenError:
    TMUX = None

pytestmark = [
    pytest.mark.skipif(find_chrome() is None, reason="no chromium/chrome binary on this box"),
    pytest.mark.skipif(TMUX is None, reason="SKIPPED LOUDLY: needs tmux >= 3.2"),
]

KEY = "k-den-browser-0123456789"
LOGIN = "max@example.com"
HOSTILE = "<img src=x onerror=window.__pwned=1>"

# The title is set AFTER a pause: a repaint is a capture-pane snapshot, which
# carries no OSC title, so the page must be attached when the title is sent.
PROG = textwrap.dedent(f"""
    import sys, time
    sys.stdout.write("READY-DEN\\r\\n")
    sys.stdout.flush()
    time.sleep(4)
    sys.stdout.write("\\x1b]0;{HOSTILE}\\x07TITLE-SENT\\r\\n")
    sys.stdout.flush()
    for line in sys.stdin:
        if line.strip() == "QUERY":
            # DA1, DA2, DSR, CPR, an OSC 11 colour query, a size query,
            # DECRQM, DECRQSS, then focus reporting on (test 3).
            sys.stdout.write("\\x1b[c\\x1b[>c\\x1b[5n\\x1b[6n\\x1b]11;?\\x07"
                             "\\x1b[14t\\x1b[?2004$p\\x1bP$qm\\x1b\\\\"
                             "\\x1b[?1004hQUERIED\\r\\n")
        else:
            sys.stdout.write("GOT:" + line)
        sys.stdout.flush()
""")


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    from test_chat_review import _RealServer
    tmp = tmp_path_factory.mktemp("den-browser")
    short = tempfile.mkdtemp(prefix="obdenb-", dir="/tmp")
    ddir = os.path.join(short, "den")
    work = tmp / "work"
    work.mkdir()
    prog = tmp / "prog.py"
    prog.write_text(PROG)
    run = tmp / "srv-run"
    run.mkdir()
    recipes = run / "den-recipes.json"
    recipes.write_text(json.dumps({"cli": {"prog": {"argv": [sys.executable, str(prog)]}}}))
    os.chmod(recipes, 0o600)
    (run / "clients.json").write_text(json.dumps({"version": 1, "devices": [{
        "id": "browser", "label": "browser",
        "key_sha256": hashlib.sha256(KEY.encode()).hexdigest(),
        "enrolled_at": "now", "revoked_at": None,
        "scopes": ["chat", "den", "den-read"]}]}))
    srv = _RealServer(tmp, {"OPENBEAST_BEAST_DEN": "true",
                            "OPENBEAST_RUN_DIR": str(run),
                            "OPENBEAST_DEN_DIR": ddir,
                            "OPENBEAST_DEN_TMUX": TMUX,
                            "OPENBEAST_CONF": str(tmp / "absent.conf"),
                            "DEN_WORK_ROOTS": str(work),
                            "OPENBEAST_CHAT_HEARTBEAT_S": "2",
                            "OPENBEAST_INFERENCE_URL": "http://127.0.0.1:9",
                            "OPENBEAST_CHAT_SLOT_URL": "http://127.0.0.1:9/api/slot"})
    holder = den.TmuxHolder(ddir, tmux=TMUX)
    browser = Browser()
    w = {"srv": srv, "b": browser, "holder": holder, "work": work,
         "base": f"http://127.0.0.1:{srv.port}"}
    try:
        yield w
    finally:
        browser.close()
        srv.kill()
        holder.stop_server()
        shutil.rmtree(short, ignore_errors=True)


def start(w, cols=80, rows=24):
    body = {"recipe": "cli", "arg": "prog", "cwd": str(w["work"]),
            "cols": cols, "rows": rows}
    code, dry = w["srv"].request("POST", "/api/den/terms", dict(body, dry_run=True))
    assert code == 200, dry
    code, d = w["srv"].request("POST", "/api/den/terms",
                               dict(body, confirm_sha256=dry["plan_sha256"]))
    assert code == 201, d
    return d["term"]["tid"]


def open_page(w, hash_):
    b = w["b"]
    b.headers({"Tailscale-User-Login": LOGIN})
    b.goto(w["base"] + "/manifest.webmanifest")
    b.eval("localStorage.clear()")
    b.eval(f"localStorage.setItem('bc.devkey', {json.dumps(KEY)})")
    b.goto(w["base"] + "/" + hash_)


def screen_text(b):
    return b.eval("(function(){var r=document.querySelector('#denTerm .xterm-rows');"
                  "return r ? r.textContent : '';})()")


def test_phone_observer_renders_without_resizing_and_titles_are_text(world):
    tid = start(world, 80, 24)
    h = world["holder"]
    assert h.terminals()[tid].cols == 80
    open_page(world, f"#/den/{tid}")
    b = world["b"]
    b.until("typeof window.Terminal === 'function'", timeout=20)
    b.until("(document.querySelector('#denTerm .xterm-rows')||{}).textContent"
            " && document.querySelector('#denTerm .xterm-rows').textContent.indexOf('READY-DEN') >= 0",
            timeout=20)
    time.sleep(1.0)
    info = h.terminals()[tid]
    assert (info.cols, info.rows) == (80, 24), "the phone observer resized the window"
    assert b.eval("document.querySelector('#denTake') && !document.querySelector('#denTake').hidden")
    # A key that types into terminals lives for this tab only (U082-12).
    b.until("localStorage.getItem('bc.devkey') === null", timeout=10)
    assert b.eval("sessionStorage.getItem('bc.devkey')") == KEY
    csp = b.eval("fetch('/').then(function(r){ return r.headers.get('content-security-policy'); })")
    script = csp.split("script-src", 1)[1].split(";", 1)[0].split()
    assert script[0] == "'self'" and "'unsafe-inline'" not in script
    assert all(t.startswith("'sha256-") for t in script[1:]) and len(script) >= 3
    # The pill of the session view is not shown on a den view (U012-4).
    assert b.eval("document.querySelector('#conn').hidden") is True
    # The OSC title is text: the literal markup, no element, no handler.
    b.until("document.querySelector('#denTerm .xterm-rows').textContent.indexOf('TITLE-SENT') >= 0",
            timeout=20)
    b.until("document.querySelector('#denOsc').textContent.length > 0")
    assert b.eval("document.querySelector('#denOsc').textContent") == HOSTILE
    assert b.eval("document.querySelectorAll('#denOsc *').length") == 0
    assert b.eval("document.querySelectorAll('img').length") == 0
    assert b.eval("typeof window.__pwned") == "undefined"
    # The observer cannot type: no input reached the program.
    assert b.eval("document.querySelector('#denMsg').disabled") is True


def test_take_control_then_compose_and_key_bar_reach_the_program(world):
    tid = start(world, 80, 24)
    open_page(world, f"#/den/{tid}")
    b = world["b"]
    b.until("(document.querySelector('#denTerm .xterm-rows')||{}).textContent"
            " && document.querySelector('#denTerm .xterm-rows').textContent.indexOf('READY-DEN') >= 0",
            timeout=20)
    b.eval("document.querySelector('#denTake').click()")
    b.until("!document.querySelector('#denRelease').hidden", timeout=10)
    h = world["holder"]
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and h.terminals()[tid].cols == 80:
        time.sleep(0.1)
    assert h.terminals()[tid].cols != 80, "the writer's lease take did not fit the window"
    b.eval("document.querySelector('#denMsg').value = 'hello-from-the-phone'")
    b.eval("document.querySelector('#denSend').click()")
    b.eval("document.querySelector('#keybar [data-seq=enter]').click()")
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and b"GOT:hello-from-the-phone" not in h.snapshot(tid, joined=True):
        time.sleep(0.1)
    assert b"GOT:hello-from-the-phone" in h.snapshot(tid, joined=True)
    b.until("document.querySelector('#denTerm .xterm-rows').textContent"
            ".indexOf('GOT:hello-from-the-phone') >= 0", timeout=10)
    # Reader mode shows the same screen as plain text.
    b.eval("document.querySelector('#denReaderBtn').click()")
    b.until("document.querySelector('#denReader').textContent.indexOf('GOT:hello-from-the-phone') >= 0")
    # Kill from the page ends it.
    b.eval("window.confirm = function(){ return true; }")
    b.eval("document.querySelector('#denKill').click()")
    b.until("location.hash === '#/den'", timeout=10)
    assert tid not in h.terminals()


def test_terminal_queries_in_output_never_become_input(world):
    """tmux answers a program's terminal queries inside the pane. xterm.js
    must not answer them a second time through onData while this viewer
    holds the lease: vim would read ESC[?1;2c as keystrokes."""
    tid = start(world, 80, 24)
    open_page(world, f"#/den/{tid}")
    b = world["b"]
    b.until("(document.querySelector('#denTerm .xterm-rows')||{}).textContent"
            " && document.querySelector('#denTerm .xterm-rows').textContent.indexOf('READY-DEN') >= 0",
            timeout=20)
    b.eval("document.querySelector('#denTake').click()")
    b.until("!document.querySelector('#denRelease').hidden", timeout=10)
    # Count every /input POST from here on.
    b.eval("window.__inputs = []; (function(f){ window.fetch = function(u, o){"
           " if(String(u).indexOf('/input') >= 0) window.__inputs.push((o||{}).body || '');"
           " return f.apply(this, arguments); }; })(window.fetch);")
    # The program prints the queries; they reach xterm.js as `out` frames.
    # Typing QUERY is input, so it is counted: reset the count after it.
    b.eval("document.querySelector('#denMsg').value = 'QUERY'")
    b.eval("document.querySelector('#denSend').click()")
    b.eval("document.querySelector('#keybar [data-seq=enter]').click()")
    b.until("document.querySelector('#denTerm .xterm-rows').textContent"
            ".indexOf('QUERIED') >= 0", timeout=10)
    b.until("window.__inputs.length >= 1", timeout=5)
    time.sleep(1.0)
    # Focus reporting is on now: a focus change makes xterm.js emit ESC[O /
    # ESC[I through onData, which the input filter must drop.
    b.eval("(function(){var t=document.querySelector('#denTerm textarea');"
           " t.blur(); t.focus(); t.blur(); t.focus();})()")
    time.sleep(1.0)
    # Only what was typed (QUERY, Enter) was sent: no ESC from xterm.js.
    sent = [base64.b64decode(json.loads(x)["data"])
            for x in b.eval("window.__inputs")]
    assert sent and all(b"\x1b" not in d for d in sent), sent
    assert b"QUERY" in b"".join(sent)
    # A real key still goes through.
    n = len(sent)
    b.eval("document.querySelector('#keybar [data-seq=tab]').click()")
    b.until(f"window.__inputs.length === {n + 1}", timeout=5)
    code, _ = world["srv"].request("POST", f"/api/den/terms/{tid}/kill", {})
    assert code in (200, 202), code
