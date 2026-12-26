# shellcheck shell=bash
# GNU-vs-BSD stand-ins for the shell suites. tests/run_tests.sh runs every
# suite on every OS, and stock macOS has no `timeout` or `setsid`, a BSD
# `sed -i` that wants a suffix, and a BSD `stat` that takes -f, not -c.
# Source it once near the top of a suite:
#
#   source "$REPO_DIR/tests/lib/portable.sh"
#
# bash 3.2 safe (macOS /bin/bash): no associative arrays, no ${x,,}, no
# `local -n`. Nothing here starts a process or writes a file until called.
#
#   _to SECS CMD...       GNU `timeout SECS CMD...`: timeout, else gtimeout,
#                         else a perl stand-in (TERM, then KILL 2 s later,
#                         exit 124), else runs CMD with no limit and says so
#                         on stderr. Exit status is CMD's, or 124 on timeout.
#   ob_timeout_shim DIR [PATH]
#                         writes that perl stand-in to DIR/timeout when PATH
#                         (default: the current one) has no `timeout`, for
#                         commands run under `env -i PATH=DIR:/usr/bin:/bin`.
#                         A Linux box keeps its real one and gets nothing.
#   sedi SED-ARGS... FILE in-place sed: `-i.bak` is the one spelling GNU and
#                         BSD sed both take; the .bak is removed.
#   _mode FILE            octal permission bits (e.g. 600)
#   _size FILE            size in bytes
#   _inode FILE           inode number
#   _setsid CMD... &      run CMD as the leader of a new session and process
#                         group (setsid(1), else python3 os.setsid + exec, so
#                         `$!` of `_setsid cmd &` is still the group leader).
#                         Background only: it execs.
#   _is_pid VALUE         true only for a positive decimal pid: never let an
#                         empty or 0 pid reach `kill`, where `kill 0` and
#                         `kill -- -0` signal the caller's whole group.
#   _free_port            an OS-assigned free TCP port on 127.0.0.1

# The perl body of the timeout stand-in: argv is SECS CMD...
# shellcheck disable=SC2016  # perl, not shell: nothing here is meant to expand
_OB_TIMEOUT_PL='my $t = shift @ARGV; $t =~ s/s$//;
my $pid = fork(); die "fork: $!" unless defined $pid;
if ($pid == 0) { exec { $ARGV[0] } @ARGV; exit 127; }
use POSIX ":sys_wait_h";
$SIG{ALRM} = sub { kill "TERM", $pid;
  my $gone = 0;
  for (1 .. 20) { if (waitpid($pid, WNOHANG) > 0) { $gone = 1; last; } select(undef, undef, undef, 0.1); }
  kill "KILL", $pid unless $gone; exit 124; };
alarm $t; waitpid($pid, 0);
exit($? & 127 ? 128 + ($? & 127) : $? >> 8);'

_to() {
  if command -v timeout >/dev/null 2>&1; then timeout "$@"
  elif command -v gtimeout >/dev/null 2>&1; then gtimeout "$@"
  elif command -v perl >/dev/null 2>&1; then perl -e "$_OB_TIMEOUT_PL" "$@"
  else
    echo "  WARN: no timeout, gtimeout or perl: running '${*:2}' with no time limit" >&2
    shift; "$@"
  fi
}

ob_timeout_shim() {
  local dir="$1" path="${2:-$PATH}"
  PATH="$path" command -v timeout >/dev/null 2>&1 && return 0
  command -v perl >/dev/null 2>&1 || return 0
  mkdir -p "$dir"
  { printf '#!%s\n' "$(command -v perl)"
    printf '# timeout SECS CMD... (tests/lib/portable.sh): the part of GNU timeout the suites use.\n'
    printf '%s\n' "$_OB_TIMEOUT_PL"; } > "$dir/timeout"
  chmod +x "$dir/timeout"
}

sedi() { local f="${*: -1}"; sed -i.bak "$@" && rm -f "$f.bak"; }

_mode()  { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }
_size()  { stat -c %s "$1" 2>/dev/null || stat -f %z "$1"; }
_inode() { stat -c %i "$1" 2>/dev/null || stat -f %i "$1"; }

# Background use ONLY (`_setsid CMD... &`): it execs, so the background
# subshell becomes setsid / python and then CMD, and $! is CMD's pid. Called
# in the foreground it would replace the calling shell.
_setsid() {
  if command -v setsid >/dev/null 2>&1; then exec setsid "$@"
  else exec python3 -c 'import os, sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' "$@"
  fi
}

_is_pid() { [[ "${1:-}" =~ ^[1-9][0-9]*$ ]]; }

_free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()'; }
