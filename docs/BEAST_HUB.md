# beast-hub

A small read-only controller for an always-on Mac or Linux host. The reference
host is a Mac mini. It checks model identity and stream occupancy on each
configured inference endpoint, TCP reachability for each Spark, and a storage
mount. On macOS it can also inspect the mounted SMB session. A host check
cannot certify a GPU rank or a ring link. The optional cluster collector reads [beast-watch](BEAST_WATCH.md)
for machine metrics and dual-lane ring verification. Neither a mount nor an SMB session proves a backup completed.

The controller needs no inference keys. It never admits workers, publishes
weights, restarts services or writes to a share. A controller outage leaves
direct inference and independent backup schedules alone. The v2 contract is
observable here. Operator admission still requires v3.

## Install

Use Python 3.10+ and a private local state directory. Copy
[beast_hub.py](../agents/beast_hub.py), [hub_fleet.py](../agents/hub_fleet.py)
and the three agents/hub.{html,css,js} assets to a stable path outside a moving checkout.
Create ~/.local/state/beast-hub with mode 0700 and checks.json inside it with
mode 0600. Keep the real file out of git. Use a distinct entry for every rank.
For example

```json
{
  "spark-hydra": {"url":"https://<addr>:8444/api/slot","expected":"<model-id>"},
  "ring": {
    "kind":"cluster","cluster":"https://<addr>:8447/api/cluster",
    "nodes":["spark-1","spark-2","spark-3","spark-4"],
    "links":[["spark-1","spark-2"],["spark-2","spark-3"],["spark-3","spark-4"],["spark-4","spark-1"]]
  },
  "Mac mini":{"kind":"mini"},
  "Share capacity":{"kind":"volume","path":"/Volumes/<share>"},
  "Backup":{"kind":"backup","ok":"/path/to/success","failed":"/path/to/failure","hours":28},
  "Site":{"kind":"service","label":"<launchd-label>"},
  "rank-1": {"host":"<addr>","port":22},
  "storage": {"mount":"/Volumes/<share>"},
  "session": {"smb":"/Volumes/<share>"}
}
```

On Linux omit the macOS SMB, mini and launchd entries and change the mount path. Use a trusted
HTTPS slot endpoint. Proxy environment variables and redirects are disabled.
After a deliberate model switch, update the expected ID and take a new sample.

```sh
python3 beast_hub.py tick
python3 beast_hub.py status
python3 beast_hub.py watch
python3 beast_hub.py history
python3 beast_hub.py ack 1
```

Schedule the first command with absolute paths every 60 seconds. On macOS
use a user LaunchAgent with RunAtLoad and StartInterval of 60. It requires
the user session. On Linux use a systemd user timer with OnBootSec=60
and OnUnitActiveSec=60 and a oneshot service running the same command.
To migrate, validate the new host once, stop the old schedule, then enable
the new timer. Leave independent jobs in place.

A successful tick records a sample, including failures. Status exits nonzero
for an unhealthy, unknown, missing or stale check (over 150 seconds old or
dated in the future). Each change of health is logged once in local SQLite.
Current status lists active issues first. History shows the latest 50
transitions, including recoveries and acknowledged entries. Acknowledging
an event marks it for cleanup after 30 days. Watch uses 1 for compute, 2 for
storage and services, 3 for history, arrow keys for scrolling and q to quit.

## Private web view

After a successful tick, save web.json beside checks.json with permissions
0600. Use the exact HTTPS hostname with port and the owner's Tailscale login.

```json
{"host":"<host>.<tailnet>.ts.net:8448","login":"<owner>","port":8798}
```

Run the server as the same user under a supervisor. Confirm 8448 is free
in Tailscale Serve before adding the new route. Keep any other proxies intact.

```sh
python3 beast_hub.py serve
# In another terminal on the same machine
tailscale serve status
tailscale serve --bg --https=8448 http://127.0.0.1:8798
```

Visit https://<host>.<tailnet>.ts.net:8448/ on the tailnet. The origin binds
only to loopback and checks the Host and Tailscale-User-Login headers. Use
a trusted single-user machine because processes on that host can forge
loopback headers. Never expose this origin via Funnel or public tunnels.
Remove only this route with `tailscale serve --https=8448 off`.

The browser polls the latest local sample every 15 seconds. Optional browser
notifications cover changes while the tab is open. Charts show 1, 6 or 24
hours of a seven-day rolling history. The four-node diagram expects the
node names and ordered links above. A service PID confirms a running process.
Backup checks compare marker timestamps and cannot certify restore quality.
An SMB volume reports share capacity, without RAID or drive diagnostics.
