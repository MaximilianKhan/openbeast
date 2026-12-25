"""Shared env isolation and helpers for the beast-artifact test suites.

The artifact tests used to carry their own copy of the env fixture and of
the `local` / `publish` / `enroll` helpers (test_artifact_server.py,
test_artifact_review_0930.py, test_artifact_review_1129.py,
test_artifact_mcp_tools.py, test_artifact_store.py, test_artifact_owner.py).
The copies drifted: only one cleared the index knobs, two cleared
OPENBEAST_BIND, none set them all. A caller's shell that had sourced
scripts/lib/conf.sh (OPENBEAST_BIND exported) or set
OPENBEAST_ARTIFACT_FTS=off then changed what a test measured, or hung it.

So the list of variables a test must never inherit lives HERE, once. A new
artifact env knob goes into ARTIFACT_ENV_CLEARED and every suite picks it up.
The module is imported by name (pytest puts tests/ on sys.path; the
unittest file inserts it itself).
"""
import hashlib
import json
import os

PAGE = "<title>Hello</title><p>hi</p>"

# Every knob agents/artifact.py, agents/artifact_index.py and
# agents/artifact_server.py read whose value a caller's shell could carry in.
# A test that needs one sets it itself, after isolate_artifact_env().
ARTIFACT_ENV_CLEARED = (
    "OPENBEAST_ARTIFACT_OPERATORS",
    "OPENBEAST_CHAT_OPERATORS",
    "OPENBEAST_ARTIFACT_ADMINS",
    "OPENBEAST_ARTIFACT_RETAIN_DAYS",
    "OPENBEAST_ARTIFACT_LOGIN_FROM",
    "OPENBEAST_ARTIFACT_SOCKET",
    "OPENBEAST_ARTIFACT_ALLOWED_HOSTS",
    "OPENBEAST_ARTIFACT_LOCK_TIMEOUT",
    "OPENBEAST_ARTIFACT_INDEX",
    "OPENBEAST_ARTIFACT_INDEX_RECONCILE_S",
    "OPENBEAST_ARTIFACT_FTS",
    # the bind decides which address main() takes and which peer the login
    # path trusts (test_main_refuses_a_taken_port hung on a LAN bind)
    "OPENBEAST_BIND",
    "OPENBEAST_SESSION_ID",
)

BASE_URL = "https://beast:8446"


def clear_artifact_env(monkeypatch, keep=()):
    """Delete every inherited artifact knob except those in `keep`."""
    for var in ARTIFACT_ENV_CLEARED:
        if var not in keep:
            monkeypatch.delenv(var, raising=False)


def isolate_artifact_env(monkeypatch, tmp_path, port=None, run_dir=True,
                         chat_base_url=True):
    """A temp store, a temp run dir, no checkout conf, no real tailscale.

    `port` must be one nothing answers on: create_app() probes it before
    reusing a token file (D18), and a test must never depend on the rig.
    """
    monkeypatch.setenv("OPENBEAST_FILES_DIR", str(tmp_path / "files"))
    if run_dir:
        monkeypatch.setenv("OPENBEAST_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("OPENBEAST_ARTIFACT_BASE_URL", BASE_URL)
    if port is not None:
        monkeypatch.setenv("OPENBEAST_ARTIFACT_PORT", str(port))
    # Hermetic: never the checkout's own openbeast.conf, never the real
    # `tailscale serve` (the shell's session link asks it about :8445).
    monkeypatch.setenv("OPENBEAST_CONF", str(tmp_path / "absent.conf"))
    if chat_base_url:
        monkeypatch.setenv("OPENBEAST_CHAT_BASE_URL", "off")
    clear_artifact_env(monkeypatch)
    return tmp_path


def local(c, extra=None):
    """The rig-locality header for a client built by a suite's make_client."""
    h = {"X-OpenBeast-Local": c.token}
    h.update(extra or {})
    return h


def publish(c, headers=None, page=PAGE, **kw):
    body = {"html": page}
    body.update(kw)
    r = c.post("/api/artifacts", json=body, headers=headers or local(c))
    assert r.status_code == 201, r.text
    return r.json()


def enroll(tmp_path, dev_id="phone", scopes=("artifact",), revoked=False,
           login=None):
    """Write an enrolled device into <tmp>/run/clients.json (the schema
    scripts/clients.sh owns) and return its bearer header. `login` binds the
    key to one tailnet login (`clients.sh enroll ... --login`)."""
    key = f"key-{dev_id}-{'-'.join(scopes)}-{int(revoked)}"
    path = tmp_path / "run" / "clients.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        doc = {"version": 1, "devices": []}
    doc["devices"] = [d for d in doc["devices"] if d.get("id") != dev_id]
    doc["devices"].append({
        "id": dev_id, "key_sha256": hashlib.sha256(key.encode()).hexdigest(),
        "scopes": list(scopes), "revoked_at": "2026-01-01" if revoked else None,
        **({"login": login} if login else {})})
    path.write_text(json.dumps(doc))
    os.chmod(path, 0o600)
    return {"Authorization": f"Bearer {key}"}
