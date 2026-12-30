# OpenBeast v2.2.0 — beast-operator

**Keep planning and final review with your coding assistant. Give independent
tasks to local models when streams are free.** [beast-operator](BEAST_OPERATOR_V2.md)
is experimental and off by default. [Try the dispatch simulator](https://openbeast.ai/beast-operator/)
without connecting a rig.

## Delegate a batch

A controller such as Codex or Claude Code can divide a change into focused
assignments. Workers can ask questions, send updates and request helpers
within the same pool and permissions. Waiting for a reply releases the stream.
Start with text-only tasks. Tool execution requires separate workspace setup.

- Queue up to 16 independent implementation briefs. The broker checks capacity
  as workers finish and adjusts effort using accepted work from the same family.
- Use `bop status` after installing the shortcut. Press `4` for workers,
  `s` to sort and `3` to compare solo and assisted work.
- In 39 matched coding sets, adaptive rolling finished faster than fixed
  batches 32 times. Both verified 624 of 624 tasks after review. Order mattered.
  The solo controller finished faster in all four follow-up comparisons.
  [Read the measurements and limits](reports/OPERATOR-2026-12-30.md).

## Other changes

- [Oh My Pi](OMP.md) joins the terminal clients. Run `openbeast-client omp doctor`
  after installation. Vision, local search and bounded helpers are available.
- [Spark profiles](SPARK_PROFILES.md) offer Interactive, Balanced and Swarm
  with 4, 8 and 16 streams. The [four-Spark launcher](MIA4.md) pins Mia v1.10
  and checks the original checkpoint before a planned switch.
- [beast-refresh](BEAST_REFRESH.md) can check documentation and software
  sources nightly on macOS or Linux. It produces reports without installing
  updates or publishing releases.
- [v5 results](RESULTS.md) now separate per-machine SCORE order from historical
  board positions and defaults. The SC117 Q5 and Q8 campaigns are included.
  Seed estimates combine repeated units with fixed outcomes. Spark scores
  still describe the pair. Four-Spark v5 results and recommendations are coming soon.

## Read before upgrading

Follow the [upgrade guide](UPDATING.md) for rigs and clients. Install the
operator broker and enroll clients separately if you want delegation.
Keep approvals enabled in unfamiliar workspaces. Back up your existing
four-Spark launcher and recipe together, run the new preflight and drain
requests before a profile change. Serving slots and operator limits are
separate. This release leaves both reference model defaults unchanged.
