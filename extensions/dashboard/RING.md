# beast-watch on a four-Spark ring

[Operator guide and phone setup](../../docs/BEAST_WATCH.md) ·
[API and alerts](../README.md)

Open the coordinator dashboard at `#/`. Select a node for its history or a
numbered hop for both fabric paths. The Nodes page overlays all four GPUs
over the same time range. Serving shows cluster-wide request and token
statistics. Events records persistent fabric issues. Power estimates depend
on the sensors available on each node. GPU rail watts exclude the rest of
the machine. Memory totals use OS-visible GiB, including shared GPU memory.

## Enable on the coordinator

Use an existing, trusted SSH configuration with pinned host keys and
noninteractive access to the workers. Keep the file and the ring JSON
private. Set `DASHBOARD_RING_CONFIG` to the absolute JSON path in the
dashboard service environment. The Mia four-node launcher also recognizes
`.run/dashboard-ring.json` under the install root. Restart only the dashboard.
Remove the setting and file to return to ordinary peer discovery.

The JSON object contains an absolute `ssh_config` path and a `members` array
of exactly four objects in clockwise order. Each member has these fields.

| Field | Meaning |
| --- | --- |
| name | Unique display ID, up to 48 ASCII letters, digits, underscores or hyphens, starting with a letter or digit |
| target | JSON null on the first member, a unique trusted SSH alias on each worker |
| out | Two local network device names toward the next member |
| in | Two local network device names toward the previous member |
| dest | Two private IPv4 addresses on the next member's incoming devices, in matching order |

For example, this synthetic layout pairs each `p0` with its next node's
`p2`, and each `p1` with the next `p3`. Replace **all** aliases, interfaces,
addresses and the SSH config path with values from your own topology.

```json
{
  "ssh_config": "/absolute/path/to/private-ssh-config",
  "members": [
    {"name":"rank-0","target":null,    "out":["p0","p1"],"in":["p2","p3"],"dest":["10.201.0.2","10.201.1.2"]},
    {"name":"rank-1","target":"peer1", "out":["p0","p1"],"in":["p2","p3"],"dest":["10.201.2.2","10.201.3.2"]},
    {"name":"rank-2","target":"peer2", "out":["p0","p1"],"in":["p2","p3"],"dest":["10.201.4.2","10.201.5.2"]},
    {"name":"rank-3","target":"peer3", "out":["p0","p1"],"in":["p2","p3"],"dest":["10.201.6.2","10.201.7.2"]}
  ]
}
```

Each source interface must already be able to reach the matching destination.
Use distinct private or link-local IPv4 destinations for all eight paths.
On each host, check the network device names with `rdma link show` and
`ip -br addr`. Verify noninteractive SSH access with the same config file.
The dashboard checks the existing topology and leaves network settings alone.

## Read the fabric checks

The last member wraps to the first. Verify wiring before enabling. The
dashboard trusts the configured neighbor mapping. It samples existing RDMA
counters about every five seconds and checks small, interface-bound ICMP
round trips about every 30 seconds. Both ports must report ACTIVE, 200 Gb/s
and MTU 9000 for each path to be green. A reply proves IP reachability.
It does not measure sustained RDMA throughput or prove a jumbo frame passes.
Arrows are observed transmit rates, summed across the two paths per direction.
No rate is shown for an unverified path. Readings expire after 15 seconds for
node telemetry and 75 seconds for probes. A fault lasting 45 seconds raises
a dashboard alert. A blocked ping can trigger this warning.

Background inventory reports up to 80 groups by logical weight bytes per node
about every ten minutes. It checks Documents/weights, openbeast-models,
models/hf, dsgb10, the Hugging Face hub cache and selected legacy model
directories. It skips symlinks and counts hard links once per scan. A group
may include multiple variants or incomplete downloads. Keep this dashboard
private because viewers can see the names and sizes. HTTP requests never
supply a probe target or trigger a filesystem scan.

The switchless TensorFold frontend reports summed in-flight context tokens.
These can exceed one request's context limit. Physical KV block occupancy
is shown only when an engine supplies it.
