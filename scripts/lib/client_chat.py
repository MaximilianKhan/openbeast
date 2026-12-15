#!/usr/bin/env python3
"""openbeast-client chat / den: beast-chat and beast-den from the laptop.

Driven by scripts/client.sh (`openbeast-client chat …`, `openbeast-client den …`).
docs/BEAST_DEN.md (The client CLI) and docs/BEAST_CHAT.md describe the user side.

  chat ls [--rig R] [--state S] [--json]
        the rig's beast-chat sessions (GET /api/chat/sessions)
  chat show <id> [--rig R] [--json]
        one session's record and status
  chat continue <id> <message…> [--rig R] [--workdir DIR] [--max-iter N]
                                [--yes] [--dry-run]
        a follow-up turn for a FINISHED agent session: a new session whose
        context is a digest of the chain so far. Always a dry run first; the
        start carries that plan's sha256, so what starts is what was shown.
        Without --yes it asks on the terminal.
  den ls [--rig R | --all] [--json]
        den terminals on one rig, or on every registered rig (metadata and
        status only; terminal content is never fetched here)
  den attach <tid> [-r] [--rig R]
        attach this terminal to a den terminal over ssh: `ssh -t <ssh> …
        scripts/den.sh attach [-r] <tid>` on the rig. -r observes only.

Keys. Each rig in the registry (scripts/lib/client_rigs.py) may name two
more 0600 key files besides its inference key:

  chat_key_file   a device key with the `chat` scope (beast-chat writes)
  den_key_file    a device key with `den-read` or `den` (den listing)

They are set with `openbeast-client rig add <rig> --chat-key-file F` (or
--chat-key-stdin) and --den-key-file / --den-key-stdin. A key that equals the
rig's INFERENCE key is refused, there and here: one stolen file must not
carry both inference and a write scope. Keys are read from their files, sent
only in the X-OpenBeast-Device-Key header, never on argv, never printed.

URLs. A rig's console is `chat_url` when set (`rig add --chat-url`), else
https://<host>:8445 (setup-tailscale.sh --publish-chat). http:// is accepted
only for a loopback address: that is the LAN break-glass, an `ssh -L
127.0.0.1:<port>:127.0.0.1:<chat-port>` forward with the WAN down, where
beast-chat ignores the login header and the device key is what counts.

Nothing here follows a redirect (a 3xx would carry the key elsewhere).
Python 3.9-compatible; stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import client_rigs as R  # noqa: E402

#: beast-chat session ids (agents/sessions.py new_id) and den terminal ids
#: (agents/den.py TID_RE). Anything else never reaches a URL or ssh.
SESSION_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{8}$")
TID_RE = re.compile(r"^d-[0-9]{6,12}-[0-9a-f]{8}$")
#: The remote checkout den.sh lives in, relative to the ssh login's home
#: unless absolute. Resolved on the rig, never expanded here.
DEFAULT_DEN_REPO = "openbeast"
_SAFE_REMOTE = re.compile(r"^[A-Za-z0-9._/~-]{1,200}$")
_SAFE_SSH = re.compile(r"^[A-Za-z0-9._@-][A-Za-z0-9._@:-]{0,127}$")
TIMEOUT = float(os.environ.get("OB_CHAT_TIMEOUT") or 20)
MAX_MESSAGE = 32 * 1024


class Refused(Exception):
    pass


def say(msg=""):
    print(msg, flush=True)


# ---- the rig, its URL and its keys --------------------------------------------

def registry():
    reg = R.load_registry()
    if not reg or not reg.get("rigs"):
        raise Refused("no rigs registered — openbeast-client rig add <name> --host <fqdn>")
    return reg


def pick(reg, name=None):
    name = name or reg.get("active")
    rig = reg["rigs"].get(name or "")
    if rig is None:
        raise Refused("no rig named '%s' (list: openbeast-client rigs)" % (name or ""))
    return name, rig


def url_ok(url):
    """https:// anywhere; http:// only to a loopback address."""
    p = urllib.parse.urlparse(url or "")
    if not p.hostname:
        return False
    if p.scheme == "https":
        return True
    return p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost", "::1")


def chat_url(rig):
    u = (rig.get("chat_url") or "").strip()
    if not u and rig.get("host"):
        u = "https://%s:8445" % rig["host"]
    return u.rstrip("/")


def _read(path):
    try:
        with open(os.path.expanduser(path)) as f:
            return f.read().strip()
    except OSError:
        return None


def scoped_key(rig, field):
    """The key in rig[field] ('chat_key_file' / 'den_key_file'), '' when the
    rig names none. Refused when unreadable, or when it is the rig's
    inference key."""
    path = rig.get(field) or ""
    if not path:
        return ""
    key = _read(path)
    if not key:
        raise Refused("%s %s cannot be read (moved? permissions?)" % (field, R._tilde(path)))
    if key == (R.read_key(rig) or None):
        raise Refused("%s holds the rig's INFERENCE key — enroll a separate device key "
                      "(scripts/clients.sh enroll <id> --scope %s) and point %s at it"
                      % (field, "chat" if field.startswith("chat") else "den-read", field))
    return key


def request(method, url, key="", body=None):
    """(status, parsed json or None, error text). Status 0 = no answer."""
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if key:
        req.add_unredirected_header("X-OpenBeast-Device-Key", key)
    try:
        r = R._OPENER.open(req, timeout=TIMEOUT)
        code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            return 0, None, "redirect refused (never followed)"
        code, raw = e.code, e.read() or b""
    except Exception as e:                                   # noqa: BLE001
        return 0, None, str(getattr(e, "reason", e))
    try:
        doc = json.loads(raw)
    except ValueError:
        doc = None
    detail = doc.get("detail") if isinstance(doc, dict) else ""
    return code, doc, detail if isinstance(detail, str) else ""


def _explain(code, detail, what):
    if code == 0:
        return "%s: no answer (%s)" % (what, detail or "unreachable")
    if code == 404:
        # beast-chat answers every refusal with 404: unknown id, no login, no
        # key, wrong scope, revoked. Name the usual suspects.
        return ("%s: 404 — unknown id, or not authorized (tailnet login, a key "
                "with the right scope, revoked?), or the feature is off on the rig" % what)
    return "%s: HTTP %d%s" % (what, code, " — " + detail if detail else "")


# ---- chat ---------------------------------------------------------------------

def _base(rig, name):
    u = chat_url(rig)
    if not url_ok(u):
        raise Refused("rig '%s' has no usable console URL (%r) — https://, or http:// to "
                      "127.0.0.1 only; set one: openbeast-client rig add %s --chat-url URL"
                      % (name, u, name))
    return u


def cmd_chat_ls(a):
    name, rig = pick(registry(), a.rig)
    base = _base(rig, name)
    q = {"limit": str(a.limit)}
    if a.state:
        q["state"] = a.state
    code, doc, det = request("GET", base + "/api/chat/sessions?" + urllib.parse.urlencode(q),
                             scoped_key(rig, "chat_key_file"))
    if code != 200 or not isinstance(doc, dict):
        raise Refused(_explain(code, det, "beast-chat on " + name))
    rows = doc.get("sessions") or []
    if a.json:
        print(json.dumps(rows, indent=1))
        return 0
    if not rows:
        say("no sessions on %s" % name)
        return 0
    say("%-26s %-5s %-8s %-4s %s" % ("ID", "KIND", "STATE", "TURN", "TITLE"))
    for s in rows:
        meta = s.get("meta") if isinstance(s.get("meta"), dict) else {}
        turn = meta.get("chain_turn") or ""
        say("%-26s %-5s %-8s %-4s %s" % (_line(s.get("id"), 40), _line(s.get("kind") or "agent", 5),
                                         _line(s.get("state"), 12), _line(turn, 4),
                                         _line(s.get("title"))))
    return 0


def _line(v, n=80):
    s = " ".join(str(v or "").split())
    s = "".join(ch for ch in s if ch.isprintable())
    return s[:n]


def _session_id(sid):
    if not SESSION_RE.match(sid or ""):
        raise Refused("'%s' is not a beast-chat session id (YYYYmmdd-HHMMSS-8hex)" % _line(sid, 40))
    return sid


def cmd_chat_show(a):
    name, rig = pick(registry(), a.rig)
    base = _base(rig, name)
    sid = _session_id(a.id)
    code, doc, det = request("GET", base + "/api/chat/sessions/" + sid,
                             scoped_key(rig, "chat_key_file"))
    if code != 200 or not isinstance(doc, dict):
        raise Refused(_explain(code, det, "session " + sid))
    if a.json:
        print(json.dumps(doc, indent=1))
        return 0
    s = doc.get("session") or {}
    meta = s.get("meta") if isinstance(s.get("meta"), dict) else {}
    say("session   %s (%s, %s)" % (sid, _line(s.get("kind") or "agent", 8), _line(s.get("state"), 12)))
    say("title     %s" % _line(s.get("title"), 200))
    say("workdir   %s" % _line(s.get("workdir"), 200))
    say("started   %s" % _line(s.get("started_at")))
    if meta.get("continued_from"):
        say("chain     turn %s, continued from %s (chain start %s)" % (
            _line(meta.get("chain_turn"), 6), _line(meta.get("continued_from"), 40),
            _line(meta.get("chain_root"), 40)))
    if s.get("summary"):
        say("summary   %s" % _line(s.get("summary"), 400))
    return 0


def _confirm(prompt):
    if not sys.stdin.isatty():
        return False
    try:
        return input(prompt).strip().lower() in ("y", "yes")
    except EOFError:
        return False


def cmd_chat_continue(a):
    name, rig = pick(registry(), a.rig)
    base = _base(rig, name)
    sid = _session_id(a.id)
    message = " ".join(a.message).strip()
    if a.message == ["-"]:
        message = sys.stdin.read().strip()
    if not message:
        raise Refused("an empty follow-up — say what to do next")
    if len(message.encode("utf-8")) > MAX_MESSAGE:
        raise Refused("the follow-up is over %d KiB" % (MAX_MESSAGE // 1024))
    key = scoped_key(rig, "chat_key_file")
    if not key:
        raise Refused("rig '%s' has no chat key file — Continue is a write: enroll a device "
                      "with the chat scope on the rig and run openbeast-client rig add %s "
                      "--chat-key-file F (or --chat-key-stdin)" % (name, name))
    body = {"message": message}
    if a.workdir:
        body["workdir"] = a.workdir
    if a.max_iter:
        body["max_iter"] = a.max_iter
    url = base + "/api/chat/sessions/%s/continue" % sid
    code, plan, det = request("POST", url, key, dict(body, dry_run=True))
    if code != 200 or not isinstance(plan, dict) or not plan.get("plan_sha256"):
        raise Refused(_explain(code, det, "Continue " + sid))
    say("Continue %s on %s — turn %s of chain %s" % (sid, name, _line(plan.get("chain_turn"), 6),
                                                    _line(plan.get("chain_root"), 40)))
    say("  workdir   %s" % _line(plan.get("workdir"), 200))
    say("  digest    %.1f KB from %s session(s)%s" % (
        (plan.get("digest_bytes") or 0) / 1024.0, plan.get("digest_sessions") or "?",
        ", truncated" if plan.get("digest_truncated") else ""))
    pack = plan.get("pack")
    if isinstance(pack, dict):
        pack = pack.get("label") or pack.get("name")
    if pack:
        say("  pack      %s" % _line(pack))
    disp = plan.get("display") or ""
    if isinstance(disp, list):
        disp = " ".join(str(x) for x in disp)
    if disp:
        say("  runs      %s" % _line(disp, 300))
    say("  plan      sha256 %s" % _line(plan["plan_sha256"], 64))
    say("  This is \"continue with a summary\": the new session gets a digest of the chain,")
    say("  not the full history (docs/BEAST_CHAT.md, Continue a finished agent).")
    if a.dry_run:
        return 0
    if not a.yes and not _confirm("Start it? [y/N] "):
        say("not started")
        return 1
    code, doc, det = request("POST", url, key, dict(body, confirm_sha256=plan["plan_sha256"]))
    if code not in (200, 201) or not isinstance(doc, dict):
        raise Refused(_explain(code, det, "Continue " + sid))
    sess = doc.get("session") if isinstance(doc.get("session"), dict) else {}
    new = sess.get("id") or doc.get("id")
    say("started %s (follow it: openbeast-client chat show %s --rig %s, or the console)"
        % (_line(new or "?", 40), _line(new or "<id>", 40), name))
    return 0


# ---- den ----------------------------------------------------------------------

def _den_list(name, rig, include_ended):
    base = _base(rig, name)
    q = "?all=1" if include_ended else ""
    code, doc, det = request("GET", base + "/api/den/terms" + q, scoped_key(rig, "den_key_file"))
    if code != 200 or not isinstance(doc, dict):
        return None, _explain(code, det, "beast-den on " + name)
    return doc.get("terms") or [], ""


def cmd_den_ls(a):
    reg = registry()
    names = sorted(reg["rigs"]) if a.all else [pick(reg, a.rig)[0]]
    out, errs = {}, {}
    for n in names:
        rig = reg["rigs"][n]
        try:
            terms, err = _den_list(n, rig, a.ended)
        except Refused as e:
            terms, err = None, str(e)
        if terms is None:
            errs[n] = err
        else:
            out[n] = terms
    if a.json:
        print(json.dumps({"rigs": out, "errors": errs}, indent=1))
        return 0 if out else 1
    for n in names:
        if n in errs:
            say("%s: %s" % (n, errs[n]))
            continue
        terms = out[n]
        if not terms:
            say("%s: no den terminals" % n)
            continue
        say("%s:" % n)
        say("  %-24s %-7s %-9s %-13s %s" % ("TID", "STATE", "STATUS", "RECIPE", "TITLE"))
        for t in terms:
            st = t.get("status") if isinstance(t.get("status"), dict) else {}
            ro = " (read-only)" if t.get("read_only") else ""
            say("  %-24s %-7s %-9s %-13s %s%s" % (
                _line(t.get("tid"), 40), _line(t.get("state"), 10), _line(st.get("state") or "-", 10),
                _line(t.get("recipe"), 16), _line(t.get("title"), 60), ro))
    return 0 if out else 1


def attach_argv(rig, name, tid, read_only):
    """The ssh argv for `den attach`. The remote command is a fixed string of
    checked parts: the rig's ssh target, its den checkout, `attach`, -r and
    a terminal id. Nothing from the network reaches it."""
    if not TID_RE.match(tid or ""):
        raise Refused("'%s' is not a den terminal id (d-<epoch>-<8hex>)" % _line(tid, 40))
    target = (rig.get("ssh") or "").strip()
    if not target:
        raise Refused("rig '%s' has no ssh target — openbeast-client rig add %s --ssh <alias> "
                      "(an entry in your ~/.ssh/config)" % (name, name))
    if not _SAFE_SSH.match(target):
        raise Refused("rig '%s': ssh target %r is not a plain host alias" % (name, target))
    repo = (rig.get("den_repo") or DEFAULT_DEN_REPO).strip()
    if not _SAFE_REMOTE.match(repo) or ".." in repo.split("/"):
        raise Refused("rig '%s': den_repo %r is not a plain path" % (name, repo))
    cmd = "%s/scripts/den.sh attach %s%s" % (repo.rstrip("/"), "-r " if read_only else "", tid)
    return ["ssh", "-t", "--", target, cmd]


def cmd_den_attach(a):
    name, rig = pick(registry(), a.rig)
    argv = attach_argv(rig, name, a.tid, a.read_only)
    if a.print:
        print(" ".join(argv[:-1]) + " '" + argv[-1] + "'")
        return 0
    ssh = shutil.which("ssh")
    if not ssh:
        raise Refused("ssh is not installed")
    sys.stdout.flush()
    os.execv(ssh, argv)
    return 0                                                  # not reached


# ---- main -----------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(prog="openbeast-client")
    top = ap.add_subparsers(dest="area", required=True)

    chat = top.add_parser("chat", help="beast-chat sessions on a rig")
    cs = chat.add_subparsers(dest="cmd", required=True)
    s = cs.add_parser("ls")
    s.add_argument("--rig")
    s.add_argument("--state")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_chat_ls)
    s = cs.add_parser("show")
    s.add_argument("id")
    s.add_argument("--rig")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_chat_show)
    s = cs.add_parser("continue")
    s.add_argument("id")
    s.add_argument("message", nargs="+", help="the follow-up; '-' reads it from stdin")
    s.add_argument("--rig")
    s.add_argument("--workdir")
    s.add_argument("--max-iter", type=int)
    s.add_argument("--yes", action="store_true", help="start without asking")
    s.add_argument("--dry-run", action="store_true", help="show the plan only")
    s.set_defaults(fn=cmd_chat_continue)

    den = top.add_parser("den", help="beast-den terminals")
    ds = den.add_subparsers(dest="cmd", required=True)
    s = ds.add_parser("ls")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--rig")
    g.add_argument("--all", action="store_true", help="every registered rig")
    s.add_argument("--ended", action="store_true", help="include ended terminals")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_den_ls)
    s = ds.add_parser("attach")
    s.add_argument("tid")
    s.add_argument("-r", "--read-only", action="store_true")
    s.add_argument("--rig")
    s.add_argument("--print", action="store_true", help="print the ssh command only")
    s.set_defaults(fn=cmd_den_attach)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except Refused as e:
        print("openbeast-client: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
