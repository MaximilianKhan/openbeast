---
name: beast-spark-profile
description: Explain or check four-Spark Mia stream profiles, including safe previews and when to defer a restart.
---

# Four-Spark serving capacity

Run `beast-spark-profile help` locally. Use `~/.local/bin/beast-spark-profile` if the command is outside PATH. Interactive is the default with 4 streams.
Balanced has 8 for parallel work. Swarm has 16 for short batches. More streams
reduce individual decode speed and can increase prompt latency. These are slots
on one distributed model. Use live capacity for scheduling. Never infer available
worker count from a profile name.

Only check `beast-spark-profile status` when the owner authorizes rig access.
On a configured controller `beast-spark-profile balanced` validates without a
restart. A guide-only node cannot switch. Never grant a worker SSH access or
enable delegation to change profiles. Follow local operator policy and leave
private, held or evaluating rigs alone.

Adding `--apply` restarts the whole ring. Never restart your own serving endpoint.
An external administrator needs explicit authorization, an idle window and a
check for remote jobs. Verify health, total slots, queue and gateway afterward.
Recover with `beast-spark-profile interactive --apply` only on a healthy idle
deployment. If recovery failed or health is unknown, stop and report to the owner.
