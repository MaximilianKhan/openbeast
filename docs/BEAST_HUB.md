# beast-hub

A small read-only controller for an always-on Mac or Linux host. The reference
host is a Mac mini. It checks model identity and stream occupancy on each
configured inference endpoint, TCP reachability for each Spark, and a storage
mount. On macOS it can also inspect the mounted SMB session. A host check
cannot certify a GPU rank or a ring link. Use [beast-watch](BEAST_WATCH.md)
for those checks. Neither a mount nor an SMB session proves a backup completed.

The controller needs no inference keys. It never admits workers, publishes
weights, restarts services or writes to a share. A controller outage leaves
direct inference and independent backup schedules alone. The v2 contract is
observable here. Operator admission still requires v3.

## Install

Use Python 3.10+ and a private local state directory. Copy
[beast_hub.py](../agents/beast_hub.py) to a stable path outside a moving checkout.
Create ~/.local/state/beast-hub with mode 0700 and checks.json inside it with
mode 0600. Keep the real file out of git. Use a distinct entry for every rank.
For example

```json
{
  "inference": {"url":"https://<addr>:8444/api/slot","expected":"<model-id>"},
  "rank-1": {"host":"<addr>","port":22},
  "storage": {"mount":"/Volumes/<share>"},
  "session": {"smb":"/Volumes/<share>"}
}
```

On Linux omit the macOS SMB entry and change the mount path. Use a trusted
HTTPS slot endpoint. Proxy environment variables and redirects are disabled.
After a deliberate model switch, update the expected ID and take a new sample.

```sh
python3 beast_hub.py tick
python3 beast_hub.py status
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
Status shows the newest 20 unacknowledged transitions. Acknowledging an ID
only clears that notification. The current state stays visible. Check the
scheduler if status is stale. No alerts are sent externally.
