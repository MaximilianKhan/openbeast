# Additional systems in beast-watch

The optional **Other systems** panel on Overview shows auxiliary Linux hosts,
storage visible through those hosts, Tailscale presence and planned machines.
These rows never change Spark ranks, capacity totals or serving alerts. The
private assistant can see these same summaries. They are visible to everyone
who can read the dashboard.

In the dashboard install, create `.run/beast-fleet.json` owned by the service
account with mode 0600, inside its private run directory. Use your own display
labels, SSH aliases, mount points and tailnet DNS labels in place of this example.

```json
[
  {"name":"Workstation", "kind":"linux", "target":"gpu-worker",
   "mounts":{"System":"/", "NAS archive":"/mnt/archive"}},
  {"name":"Web server", "kind":"tailnet", "target":"web-host"},
  {"name":"Controller", "kind":"planned"}
]
```

Restart the dashboard to read changes. Use up to 12 uniquely named entries.
Remove the file and restart to disable. No requests from the browser can
add a host or initiate a probe.

- **linux** uses the coordinator account's existing SSH configuration and
  pinned host keys. It runs a fixed read-only Python probe with a timeout
  about once per minute. The Linux worker needs Python 3, nice and timeout.
  The first GPU's utilization, temperature, memory and power appear if
  nvidia-smi provides them. RAM is available / total. Up to six optional
  mount points report free / total. A missing mount shows unavailable.
  A mounted share reflects the space visible to that client. It cannot
  establish RAID, backup, drive or SMART health.
- **tailnet** uses the first DNS label of a peer in local Tailscale status.
  Online describes device presence only. It says nothing about apps or load.
- **planned** displays a label without making any connections.

Failed or older-than-90-second readings show unknown. Only enable a worker
with an SSH trust relationship you already intend to maintain. The private
configuration stays outside version control.
