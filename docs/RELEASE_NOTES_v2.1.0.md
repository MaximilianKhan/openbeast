# OpenBeast v2.1.0 — beast-watch and four-Spark serving

**Check the queue, inspect a network path and ask the local model about
a slowdown from your phone.** This release brings the existing dashboard
together under the name [beast-watch](BEAST_WATCH.md). It also adds an optional
four-Spark inference profile and changes how the v5 board ranks repeated runs.

## Follow a request across the cluster

- **Overview** shows serving load, GPU power, free storage and unified
  memory. On a configured four-Spark ring, select any of the four hops to
  inspect its two paths. The dashboard checks reachability, port state,
  speed and MTU. Traffic arrows show observed transmit rates.
- **Nodes** compares GPU utilization and temperature on a shared timeline.
  Inspect individual machines and browse their model inventories. Add
  [other systems](../extensions/dashboard/FLEET.md) separately to keep
  storage shares and auxiliary machines out of the Spark totals.
- **Ask beast-watch** answers questions using a recent snapshot and the
  model already serving through beast-gate. It checks for spare capacity,
  uses one stream and has no shell or tools. Enable it separately for one
  Tailscale login on a private Linux socket. The TCP dashboard stays read-only.

[Explore a simulated ring](https://openbeast.ai/beast-watch/) or
[set up your own dashboard](BEAST_WATCH.md). The extension key remains
`dashboard`. Existing clients can continue using `/api/slot`.

## Serve DeepSeek on four Sparks

The [Mia four-Spark profile](MIA4.md) runs DeepSeek-V4.1-Flash-1214-DERISKED
FP8 on a prepared, switchless ring. Optional image tiling helps with small
text at the cost of additional prompt tokens. A manual crop is more efficient
when you already know which part of an image matters.

The two-Spark evaluation default and the RTX 5090 default stay in place.
Run the four-node profile from a separate checkout on rank zero. Stop the
two-node services and pause their watchdog before starting the four-node profile.

## Read the v5 board

The [results board](RESULTS.md) uses the average SCORE across five seeded runs
where available, then a same-setup mean or a single run. The board identifies
statistical tiers and shows which configuration ships by default. A single
high score can differ from the result you should expect across repeated runs.
The suite still scores 71 units across 34 base tasks.

## Upgrade from v2.0.0

1. Follow the [update guide](UPDATING.md) for your host. The Python dependency
   lock changed. Refresh the environment and any offline wheelhouse you use.
2. Run `./start.sh --version` in the updated checkout to confirm the release.
   The doctor report and client version command also identify the installed build.
3. If you want ring monitoring, configure the private
   [wiring map](../extensions/dashboard/RING.md) and restart the dashboard.
   Keep dashboard access restricted to trusted devices. Check existing Serve
   mounts before choosing a port, especially if you also run ntfy.

This release also improves interrupted weight downloads, offline engine
rollback, terminal recovery in beast-den, and handling of identity headers
in beast-gate. The [review report](reviews/FULL-REVIEW-2026-12-25.md)
documents the findings and remaining work.

[Compare v2.0.0 with v2.1.0](https://github.com/MaximilianKhan/openbeast/compare/v2.0.0...v2.1.0)
