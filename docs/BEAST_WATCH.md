# beast-watch

[All guides](README.md) · [Set up](#start-on-the-command-center) · [Phone](#on-a-phone) · [Diagnose a slowdown](#find-a-slowdown) · [Ask a question](#ask-beast-watch)

Open **Overview** to see which model is serving, whether requests are
waiting, and what needs attention. Tap a number on the four-Spark ring
to inspect the two network paths between those nodes. On a single rig
you get the same serving, power, service and history views.

![beast-watch showing four nodes, eight verified paths and two running requests](images/beast-watch-overview.png)

*All screenshots in this guide use the dashboard UI with simulated readings
and an illustrative chat reply. The figures are examples, not benchmarks.*

## Start on the command center

The extension key is still `dashboard`. Existing installations keep their
URLs, port settings and [beast-slot discovery](BEAST_SLOT.md) endpoint.

From the repository root on a running, script-managed installation, run

```bash
./scripts/ext.sh enable dashboard
./scripts/ext.sh restart dashboard
curl -fsS http://127.0.0.1:3002/api/cluster | python3 -m json.tool
```

Open <http://127.0.0.1:3002/> on the rig. Substitute your configured
`DASHBOARD_PORT` if it differs. For a stopped stack, enable the extension
and use the normal start procedure. If a service manager owns the
dashboard, restart only its dashboard unit. Running a second copy on the
same port will fail. A dashboard restart briefly interrupts discovery.

## On a phone

Connect the phone to the same tailnet. Restrict the dashboard port to
trusted people and devices. **Anyone who can reach that port can read the
monitoring pages**, including host labels, model names and service states.
Keep the server on loopback. Do not expose the dashboard to the public
internet.

Check `tailscale serve status` on the host first. If port 8447 is free and
you want monitoring only, publish the loopback service with

```bash
tailscale serve --bg --https=8447 http://127.0.0.1:3002
```

For [Ask beast-watch](#ask-beast-watch), use the socket mount below in
place of this TCP mount. The default [ntfy](../extensions/ntfy/README.md)
port is also 8447. Choose a free port for each service. The usual
`--publish-slot` mount publishes discovery on 8444 and does not provide
these pages on current Tailscale builds.

Open `https://<host>.<tailnet>.ts.net:8447/#/` in the phone browser.
Use **Pages** on narrow screens. Bookmark a detail page such as `#/events`
or `#/nodes/rank-0` using the display name of your own node. Tap a chart
to read a sample and use the time controls to change the window.

<p align="center">
  <img src="images/beast-watch-hop.png" width="340" alt="Phone view with the first hop expanded, showing both paths, transmit rates, speed, MTU and probe age">
</p>

## Find a slowdown

| Question | Where to look |
| --- | --- |
| Is a new request waiting for a stream? | **Serving** shows waiting and running requests alongside prompt and generation rates. Compare total tok/s with the per-stream figure. Some engines report rates only when a request finishes. |
| Is one GPU hotter than its neighbors? | **Nodes** overlays GPU utilization and temperature in ring mode. Select a node for clock, memory, CPU, disk and individual port histories. |
| Did a link fail? | **Overview → Spark ring** shows both directions. Open a hop for each path's status and probe age. Zero traffic is normal on an idle link. Check **Events** for sustained failures. |
| Which machine has room for another model? | Compare free disk space on **Nodes**. In ring mode expand **Model inventory** and select a node to see its largest weight groups. A group can include multiple variants or a partial download. |
| Did a service stop or the gate reject requests? | **Services** shows state changes, **Gate** reports refusals and **Tools** counts calls and failures. |
| How much power did the cluster use? | **Power** shows sensor coverage and energy over time. GPU rail watts exclude the rest of the machine. **History** keeps daily summaries and model changes. |

On a Spark, GPU and system memory overlap. Adding them double counts
capacity. The ring sums OS-visible memory in GiB and withholds incomplete
totals. In-flight context counts tokens across active requests. Only an
engine that reports KV block occupancy can supply that percentage.

### Configure peers and ring checks

The coordinator reads its local sensors and samples trusted SSH peers in
the background. By default the Spark pair uses `CLUSTER_NODES` from
`scripts/backends/cluster.env`. Set `DASHBOARD_PEERS` to comma-separated SSH
aliases to choose peers or `none` for local monitoring only.

For four Sparks, follow the [ring configuration example](../extensions/dashboard/RING.md).
It replaces ordinary peer discovery with four members in wiring order. Use
`DASHBOARD_RING_CONFIG` in the dashboard service environment, or
`.run/dashboard-ring.json` for the Mia four-node launcher.

A healthy hop has two verified paths. Each requires a recent ping reply
and active ports at both ends reporting 200 Gb/s and MTU 9000. The arrows
show measured traffic. A small ping alone cannot certify jumbo frames or
sustained RDMA bandwidth. An unverified path lasting 45 seconds raises
an alert in the dashboard. A blocked ping can also cause this warning.

### Include other machines

Use [fleet configuration](../extensions/dashboard/FLEET.md) to add the
status of a GPU workstation, available archive space and the presence of
other tailnet hosts. These readings stay separate from Spark utilization,
memory and disk totals. A host marked planned has no measured status.
A tailnet presence check reads the local Tailscale peer list. An online
peer can still have an unavailable application.

## Ask beast-watch

Use **Overview → Ask beast-watch** to ask a question about the latest
readings. Try **Check the ring**, **Find bottlenecks**, or **Compare
storage**, then ask a follow-up. Verify any conclusion against the charts.

![An example answer comparing traffic in both directions on the first hop](images/beast-watch-ask.png)

Each question uses the model already serving through [beast-gate](BEAST_SLOT.md#beast-gate--the-identity-aware-inference-edge).
The dashboard checks that the model is healthy, a slot is free and no
request is queued. Unknown capacity or a busy model means try again later.
This is a point-in-time check. A question consumes inference capacity and
can affect other requests. Avoid asking during a measured run.

The model receives your question (up to 1,200 characters), up to three
prior exchanges and a new snapshot of the latest sampled readings. It
can compare current rates with the previous hour of generation, GPU load,
temperature and RAM statistics. In ring mode the snapshot also includes
the names and sizes of up to 20 weight groups per reporting node. The
snapshot excludes credentials, other users' prompts and raw logs.
Chat has no shell, tools, MCP access or controls to change the system.
The conversation stays in tab memory until you clear it or reload. The gate
can still record normal request metadata. Use [beast-chat](BEAST_CHAT.md)
for agent sessions.

### Enable questions for one operator

This is optional. Use Linux, a private Tailscale Serve mount and a working
local beast-gate with device keys enforced. Verify the gate points to the
same engine the dashboard observes. A previously working TCP mount can
keep serving telemetry even if the socket failed to start. The socket
trusts processes running as root or the dashboard account. Keep that
account private.

1. On the gate host, enroll a dedicated inference client in the registry
   used by the gate. Leave all extra scopes unset.

   ```bash
   ./scripts/clients.sh enroll beast-watch --label "Dashboard questions" --max-inflight 1
   ```

   Store only the one-time key in a private file outside the repository,
   owned by the dashboard account with mode `0600`. Use a secure editor
   and keep the key out of shell history. Never put it in a browser.

2. In the dashboard installation, use a private `.run` directory owned by
   the dashboard account with mode `0700`. Create `.run/beast-watch.json`
   under the same owner with mode `0600`. Replace every placeholder. The
   origin is the exact HTTPS origin without a path or trailing slash.
   The login is the operator's Tailscale login.

   ```json
   {
     "origin": "https://<host>.<tailnet>.ts.net:8447",
     "login": "<Tailscale login>",
     "gate_port": 8090,
     "key_file": "/absolute/path/to/inference-only.key"
   }
   ```

3. Restart the dashboard alone. Check for the private socket, then mount
   it through Tailscale Serve on the port selected for beast-watch.
   Some installations require `sudo` for Serve changes involving sockets.

   ```bash
   ./scripts/ext.sh restart dashboard
   test -S "$PWD/.run/beast-watch.sock" &&
     tailscale serve --bg --https=8447 unix:"$PWD/.run/beast-watch.sock"
   tailscale serve status
   ```

4. Reload the HTTPS URL as the configured operator. The normal TCP page
   stays read-only. Only the matching Serve identity on the socket sees
   the Ask panel. One question at a time is allowed. If the panel is
   missing, check the socket mount, account ownership, file modes, origin
   and login. If a reply is refused, check **Serving** and **Gate**.

To retire Ask while keeping monitoring, restore the TCP mount on the
dashboard port, remove the private settings file and restart the dashboard.
Revoke the dedicated credential with `./scripts/clients.sh revoke beast-watch`
in the gate installation. Remove its key file after revocation.

## More detail

- [Extension routes, history retention and alert thresholds](../extensions/README.md)
- [Four-Spark wiring map and inventory scope](../extensions/dashboard/RING.md)
- [Discovery and published ports](BEAST_SLOT.md#the-status-dashboard-8447)
- [Commands for querying monitoring data](COMMANDS.md)
