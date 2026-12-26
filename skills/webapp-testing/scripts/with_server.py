#!/usr/bin/env python3
"""
Start one or more servers, wait for them to be ready, run a command, then clean up.

Usage:
    # Single server
    python scripts/with_server.py --server "npm run dev" --port 5173 -- python automation.py
    python scripts/with_server.py --server "npm start" --port 8765 -- python test.py

    # Multiple servers
    python scripts/with_server.py \
      --server "cd backend && python server.py" --port 8765 \
      --server "cd frontend && npm run dev" --port 5173 \
      -- python test.py

Each server's output goes to its own log file (the path is printed); when a
server does not come up, the last lines of its log are printed. A port that
already answers before its server starts is refused, and a server that exits
before it is ready fails at once with its exit code. On exit every server's
whole process group is stopped (SIGTERM, then SIGKILL after 5 s).
"""
# Modified for OpenBeast: server output to per-port log files instead of
# unread pipes; each server in its own process group, stopped as a group;
# an occupied port is refused; a server that exits early fails fast; the
# example ports moved off the stack's own ports (3000 is Open WebUI).

import argparse
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time

LOG_TAIL_LINES = 40


def port_answers(port):
    """True when something already accepts connections on localhost:port."""
    try:
        with socket.create_connection(('localhost', port), timeout=1):
            return True
    except OSError:
        return False


def log_tail(path, lines=LOG_TAIL_LINES):
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except OSError:
        return ''
    text = data.decode('utf-8', errors='replace')
    return '\n'.join(text.splitlines()[-lines:])


def wait_until_ready(process, port, timeout=30):
    """Wait for the server to accept connections on its port.

    Returns None when ready, or a reason string: the server exited (with its
    code) or the timeout passed.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        rc = process.poll()
        if rc is not None:
            return f"server exited with code {rc} before port {port} was ready"
        if port_answers(port):
            return None
        time.sleep(0.25)
    return f"server did not answer on port {port} within {timeout}s"


def stop_group(process, grace=5.0):
    """Stop the server and everything it started (its process group)."""
    if not hasattr(os, 'killpg'):
        process.terminate()
        try:
            process.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        return
    pgid = process.pid  # start_new_session=True: the shell leads its own group
    # PermissionError: macOS refuses a signal to a group whose members are
    # only zombies; they are gone for our purposes once reaped.
    try:
        os.killpg(pgid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    deadline = time.time() + grace
    while time.time() < deadline:
        process.poll()  # reap the shell so it does not count as a member
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            break
        except PermissionError:
            pass  # zombies only: keep waiting for them to be reaped
        time.sleep(0.1)
    else:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        process.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        pass


def main():
    parser = argparse.ArgumentParser(description='Run command with one or more servers')
    parser.add_argument('--server', action='append', dest='servers', required=True, help='Server command (can be repeated)')
    parser.add_argument('--port', action='append', dest='ports', type=int, required=True, help='Port for each server (must match --server count)')
    parser.add_argument('--timeout', type=int, default=30, help='Timeout in seconds per server (default: 30)')
    parser.add_argument('--log-dir', default=None, help='Directory for the server logs (default: a new private temp directory)')
    parser.add_argument('command', nargs=argparse.REMAINDER, help='Command to run after server(s) ready')

    args = parser.parse_args()

    # Remove the '--' separator if present
    if args.command and args.command[0] == '--':
        args.command = args.command[1:]

    if not args.command:
        print("Error: No command specified to run")
        sys.exit(1)

    # Parse server configurations
    if len(args.servers) != len(args.ports):
        print("Error: Number of --server and --port arguments must match")
        sys.exit(1)

    servers = []
    for cmd, port in zip(args.servers, args.ports):
        servers.append({'cmd': cmd, 'port': port})

    # A SIGTERM to this script still runs the cleanup below.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))

    log_dir = args.log_dir or tempfile.mkdtemp(prefix='with_server-')
    os.makedirs(log_dir, exist_ok=True)

    server_processes = []

    try:
        # Start all servers
        for i, server in enumerate(servers):
            port = server['port']
            if port_answers(port):
                print(f"Error: port {port} already in use by another process; "
                      f"refusing to start server {i+1} ({server['cmd']})", file=sys.stderr)
                return 1

            log_path = os.path.join(log_dir, f"server-{port}.log")
            print(f"Starting server {i+1}/{len(servers)}: {server['cmd']}")
            print(f"  log: {log_path}")

            # shell=True so the operator's command may use cd and &&; its own
            # session makes the shell and all its children one process group.
            with open(log_path, 'wb') as log:
                process = subprocess.Popen(
                    server['cmd'],
                    shell=True,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            server_processes.append(process)

            # Wait for this server to be ready
            print(f"Waiting for server on port {port}...")
            reason = wait_until_ready(process, port, timeout=args.timeout)
            if reason:
                print(f"Error: {reason}", file=sys.stderr)
                tail = log_tail(log_path)
                if tail:
                    print(f"--- last lines of {log_path} ---\n{tail}\n---", file=sys.stderr)
                return 1

            print(f"Server ready on port {port}")

        print(f"\nAll {len(servers)} server(s) ready")

        # Run the command
        print(f"Running: {' '.join(args.command)}\n", flush=True)
        result = subprocess.run(args.command)
        return result.returncode

    finally:
        # Clean up all servers; a second SIGTERM must not cut this short.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        print(f"\nStopping {len(server_processes)} server(s)...")
        for i, process in enumerate(server_processes):
            stop_group(process)
            print(f"Server {i+1} stopped")
        print("All servers stopped", flush=True)


if __name__ == '__main__':
    sys.exit(main())
