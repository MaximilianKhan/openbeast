---
name: Bug report
about: Something broken in the stack, tools, evals, or scripts
labels: bug
---

<!-- A security issue (a way around beast-gate, the RBAC tiers, the sandbox,
     a leaked key)? Do not file it here: see SECURITY.md for the private route. -->

**What happened**

**What you expected**

**Repro steps**

1.

> **Before you paste anything below, redact it.** This issue is public.
> Status output, logs and agent transcripts can carry your tailnet and host
> names, internal addresses, user names, file paths, keys a tool printed, and
> whole conversations. Replace tailnet and host names with `<tailnet>` /
> `<host>`, addresses with `<addr>`, keys and tokens with `<redacted>`, and
> leave out private prompt or file content. Agent JSONL logs hold the whole
> conversation: attach only the failing turn.

**Environment**
- Hardware: GPU + VRAM (e.g. RTX 5090 32 GB), or the DGX Spark cluster (how many Sparks):
- Rig or client mode (`openbeast-client` on a laptop sends only inference to the rig; the tools run on the client):
- Distro / kernel (and macOS version for a client):
- Install path: `bootstrap.sh` full / `--minimal` / `scripts/setup-client.sh` / manual
- Engine and model: `scripts/engine.sh status` output, and the `model` and `capacity.serving_profile` fields of `/api/slot`:
- `AGENT_PROFILE` (from `openbeast.conf`), if set:
- `./start.sh --status` output:
- `./scripts/healthcheck.sh` output:
- On the Sparks: `beaststatus` output (on spark-1)

**Logs**
Attach the relevant tail of `.run/stack.log` (daemon mode) or terminal
output (foreground), and, for agent issues, the failing turn from
`agents/logs/agent-*.jsonl`. Redacted, as above.
