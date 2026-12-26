# OpenBeast v1.2.0 — beast-assist 🔧

*The GitHub release text of v1.2.0 (2026-09-10), copied here on 2026-12-25 so it can be read offline like the other releases' notes. Figures are as of the release.*

**The stack makes the model smarter.**

OpenBeast's thesis has always been *max intelligence, no compromise*: fill your
hardware with the largest model that fits. v1.2.0 adds the corollary we spent
six weeks measuring: **intelligence also comes from the serving stack itself.**
This release ships a new default model, a new engine era, a data-derived
reasoning budget, and **beast-assist** — compiler feedback pushed straight into
the agent loop — every one of them validated by paired, pre-registered A/B
experiments on the rig they run on.

76 commits, 338 files, +273,359/−472 since v1.1.0.

---

## New default: Qwen3.8-27B-Uncensored MTP Q5

The default model is now **Qwen3.8-27B-Uncensored MTP Q5_K_M** — ~140 tok/s at
the full native 262K context, displacing Heretic v2. Measured, not vibes: the
Phase A/A′ benchmark campaign (291 tasks, paired statistics) found abliteration
**costs nothing** — the uncensored build ties its stock twin on solve rate to
four digits. The displaced Qwen3.6-era models were retired and 131 GB
reclaimed; the Qwen3.6-27B dense champion still tops the capability
leaderboard and ships alongside.

## beast-assist (opt-in): the compiler joins the agent loop

Set `BEAST_ASSIST=1` and every `write_file`/`edit_file` in the agent tool
suite runs the language's real checker — zig (full semantic analysis, not
ast-check, which we measured passing stale code clean), rustc, `go vet`,
gcc/g++, py_compile, shellcheck — and pushes its diagnostics into the tool
result. The model learns *at write time* that `std.mem.trimRight` no longer
exists, instead of at validation, or never.

We ship it honestly. Across two full A/B replicates: every assist-ON cell
passed **more** tasks than its OFF twin, completion tokens dropped 2–4%, and
no regression appeared on any non-target language — but the headline zig
effect sits inside run-to-run churn at two replicates, so **the default is
OFF** until better-powered designs land. Per-write checker latency is recorded
into run provenance (p50/p95/p99) whenever the feature is on. Missing
toolchains no-op silently. The full experimental record — including the first
measured within-era churn floor for agentic eval suites — lives in
[`docs/LANG_AWARENESS_PLAN.md`](LANG_AWARENESS_PLAN.md), with the roadmap
(version-pinned awareness packs, per-project toolchain resolution, C++ edition
axis, doc-site escalation) queued in `docs/TODO.md`.

## Reasoning budget: bounded thinking is free — measured

Every Qwen-family serve script now bakes `--reasoning-budget 20480`. The
number comes from paired eval eras and 4,700+ per-request server-log
measurements: productive thinking tops out ≈ p99.5 = 17.8k tokens per request
across three different models; beyond ~20k lives only pathology (runaway
65–77k-token failures, hour-long marathons). The cap measured **zero
capability cost** (imputed 97.70 capped vs 97.63 uncapped, solve identical)
and eliminated the marathon failure class outright. It is **per-request** —
long-horizon agent loops get a fresh budget every call, subagents carry their
own, and the API accepts `reasoning_budget_tokens` per request for the rare
deep dive. Global `REASONING_BUDGET` (including `-1` = unlimited) still
overrides everything.

## Engine: pristine llama.cpp b10865

Serving moved to a clean b10865 build — the GDN-norm fix and MoE speedups
included, and the research-kernel separation now enforced *by construction*
(the beast-rank experiment kernels live in their own build, vendored as a
patch, and can never touch the serving path again). The new build also runs
the Qwen4-architecture preview models (QSA + n-gram embedding) as-is.

## Evals: v5-fast, provenance, and cache eras

- **v5-fast pinned suite**: a 112-unit imputation-scored fast eval (~0.85–4.5h
  per row depending on model verbosity) that reproduces full-suite capability
  scores, with tripwires that detect when its assumptions break, and a
  `--check-run` pre-flight.
- **Provenance hardening**: every run now stamps the repo SHA, the live
  llama-server flags (the reasoning budget included), GPU, engine build, and
  toolchain versions.
- **Cache eras**: results caches are now isolated by reasoning-budget era
  (`rb<N>`) and diagnostics-toolchain era, so rows from different serving
  configurations can never silently replay across experiments. Environmental
  deaths (signal kills, zero-token failures) are never cached.
- `--jobs N` parallel harness with contention-scaled timeouts.

## Also in this release

- **MCP server migrated to mcp 2.x** (FastMCP → MCPServer); dependency pins
  refreshed across the agent stack (openai 3.9, fastapi, uvicorn, httpx).
- **Leaderboard**: README table rebuilt with full model attributes and run
  statistics; Phase A′ corrected rows (stock 97.68 / uncensored 97.63 / champion
  98.7).
- **Docs**: architecture refresh, serving/research separation audit,
  language-awareness design (adversarially reviewed), long-horizon reasoning-cap
  assertions, and the 24/7 bespoke-jobs groundwork.
- YaRN >262K context probe recorded (fits at 1.25×; deliberately not shipped).

## Upgrade

```bash
git pull && ./scripts/update.sh --python
# restart the stack to pick up the new default + engine
./stop.sh && ./start.sh
```

Eval rows recorded before and after this release are different serving eras —
provenance stamps make them distinguishable; don't mix them in one table.
