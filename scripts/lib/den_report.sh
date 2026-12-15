# shellcheck shell=bash
# beast-den, report only: what doctor.sh, healthcheck.sh and stop.sh say
# about the den (docs/BEAST_DEN.md). Sourced, never executed.
#
# Nothing here starts, restarts, signals or writes anything. It reads files
# under the den directory and, on Linux, /proc. The den's tmux server is
# started on demand by beast-chat or scripts/den.sh and is never restarted by
# the stack: a restart cannot bring a terminal's program back, so a watchdog
# that "repaired" the den would only hide what was lost.
#
# Callers check BEAST_DEN themselves; with the den off they never call in, so
# a default rig prints nothing about the den anywhere.
#
# Bash 3.2-compatible; the reading is done by python3 (stdlib).

# ob_den_facts — key=value lines about this host's den, one per line:
#   dir=<path>              the den directory
#   dir_state=absent|ok|<problem text>
#   socket=<path>           the tmux socket (or its recorded fallback)
#   socket_present=0|1      a socket file exists there (not proof of a server)
#   registry=absent|ok|corrupt|mode <octal>
#   live=N exited=N lost=N  registry counts (as last reconciled)
#   audit=absent|ok|mode <octal>      .run/den-audit.jsonl
#   in_stack=0|1            Linux: the den's tmux server runs inside the
#                           stack unit (openbeast-stack), so stopping the
#                           stack ends every den terminal
#   eval_lock=0|1           an eval arm holds eval-arm.lock (agents/eval_lock.py:
#                           the run dir's and the host-wide one; a hand-written
#                           lock counts, a stale one does not)
#   eval_lock_stale=0|1     a lock is there but its eval is gone (ignored)
#   eval_lock_why=<text>    who holds it, or why it counts
#   mode=O|S                DEN_MODE (agents/den.py)
# REPO_DIR must be set. OPENBEAST_RUN_DIR / OPENBEAST_DEN_DIR override the
# locations, as they do for agents/den.py.
ob_den_facts() {
  local run="${OPENBEAST_RUN_DIR:-$REPO_DIR/.run}"
  local ddir="${OPENBEAST_DEN_DIR:-$run/den}"
  python3 - "$ddir" "$run" "$REPO_DIR" <<'PY' 2>/dev/null || printf 'dir=%s\ndir_state=unknown (python3 failed)\n' "$ddir"
import json, os, stat, sys
ddir, run = sys.argv[1], sys.argv[2]
out = {"dir": ddir}

def mode(p):
    return stat.S_IMODE(os.lstat(p).st_mode)

try:
    st = os.lstat(ddir)
except FileNotFoundError:
    out["dir_state"] = "absent"
except OSError as e:
    out["dir_state"] = "unreadable (%s)" % e.strerror
else:
    if stat.S_ISLNK(st.st_mode):
        out["dir_state"] = "a symlink (the den refuses it)"
    elif not stat.S_ISDIR(st.st_mode):
        out["dir_state"] = "not a directory (the den refuses it)"
    elif st.st_uid != os.geteuid():
        out["dir_state"] = "owned by uid %d, not this account (the den refuses it)" % st.st_uid
    elif stat.S_IMODE(st.st_mode) != 0o700:
        out["dir_state"] = "mode %o, not 700 (the den tightens it on next use)" % stat.S_IMODE(st.st_mode)
    else:
        out["dir_state"] = "ok"

sock = os.path.join(ddir, "tmux.sock")
try:
    with open(os.path.join(ddir, "socket-path")) as fh:
        alt = fh.read().strip()
    if alt:
        sock = alt
except OSError:
    pass
out["socket"] = sock
try:
    out["socket_present"] = "1" if stat.S_ISSOCK(os.lstat(sock).st_mode) else "0"
except OSError:
    out["socket_present"] = "0"

counts = {"live": 0, "exited": 0, "lost": 0}
reg = os.path.join(ddir, "terms.json")
if not os.path.lexists(reg):
    out["registry"] = "absent"
else:
    try:
        m = mode(reg)
        with open(reg) as fh:
            data = json.load(fh)
        terms = data.get("terms", data) if isinstance(data, dict) else data
        if not isinstance(terms, list):
            raise ValueError("not a list")
        for t in terms:
            s = t.get("state") if isinstance(t, dict) else None
            if s in counts:
                counts[s] += 1
        out["registry"] = "ok" if m == 0o600 else "mode %o" % m
    except (OSError, ValueError, AttributeError):
        out["registry"] = "corrupt"
out.update({k: str(v) for k, v in counts.items()})

audit = os.path.join(run, "den-audit.jsonl")
if not os.path.lexists(audit):
    out["audit"] = "absent"
else:
    try:
        m = mode(audit)
        out["audit"] = "ok" if m == 0o600 else "mode %o" % m
    except OSError:
        out["audit"] = "absent"

# Linux: is the den's tmux server inside the stack's unit? A process whose
# argv[0] is tmux and whose command line names the den socket, with
# openbeast-stack in its cgroup path. Reads /proc only.
in_stack = "0"
if os.path.isdir("/proc/self") and sys.platform.startswith("linux"):
    want = os.fsencode(sock)
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as fh:
                argv = fh.read().split(b"\0")
            if not argv or not os.path.basename(argv[0]).startswith(b"tmux"):
                continue
            if want not in argv:
                continue
            with open("/proc/%s/cgroup" % pid) as fh:
                if "openbeast-stack" in fh.read():
                    in_stack = "1"
                    break
        except OSError:
            continue
out["in_stack"] = in_stack
try:
    sys.path.insert(0, os.path.join(sys.argv[3], "agents"))
    import eval_lock
    st = eval_lock.state(run)
    out["eval_lock"] = "1" if st["live"] else "0"
    out["eval_lock_stale"] = "1" if st["stale"] else "0"
    out["eval_lock_why"] = " ".join(str(st["reason"]).split())
except Exception:
    out["eval_lock"] = "1" if os.path.exists(os.path.join(run, "eval-arm.lock")) else "0"
    out["eval_lock_stale"] = "0"
    out["eval_lock_why"] = ".run/eval-arm.lock exists"
try:
    import den
    out["mode"] = den.mode()
except Exception:
    out["mode"] = "O"
for k, v in out.items():
    print("%s=%s" % (k, v))
PY
}

# ob_den_fact <facts> <key> — one value out of ob_den_facts' output.
ob_den_fact() {
  printf '%s\n' "$1" | sed -n "s/^$2=//p" | head -n 1
}
