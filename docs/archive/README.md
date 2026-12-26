# Archived documentation

Point-in-time records — design plans for features that have since shipped, dated
reviews, and superseded work-plans. Kept for **provenance and the project's
evolution narrative**, not as current documentation. For the live state see
[`../../README.md`](../../README.md), [`../TODO.md`](../TODO.md), and
[`../REFERENCE.md`](../REFERENCE.md).

| Doc | What it was | Status / superseded by |
|---|---|---|
| [EVAL_REVIEW_2026-07-07.md](EVAL_REVIEW_2026-07-07.md) | Double-pass review of the v3.5 eval suite (117 of 159 tasks flagged; ~240 findings) | Drove the v4 rebuild; see [`../../evals/CHANGELOG.md`](../../evals/CHANGELOG.md) |
| [EVAL_V4_PLAN.md](EVAL_V4_PLAN.md) | Plan to prune + harden the suite into v4 | v4 shipped; [`../../evals/README.md`](../../evals/README.md) |
| [WORK_PLAN.md](WORK_PLAN.md) | v3 / v3.5 eval-suite build save-state | Superseded by v4; deferred tasks tracked in [`../TODO.md`](../TODO.md) |
| [WEAK_SPOT_ASSESSMENT.md](WEAK_SPOT_ASSESSMENT.md) | v3-era research: which eval axes to add next | Research/hypothesis; its first recommendation (axis 3, the tool-selection analyzer) was built as [`../../evals/tool_efficiency.py`](../../evals/tool_efficiency.py); long-context and others partly folded into v4/v5 |
| [MTP_PROFILING_PLAN.md](MTP_PROFILING_PLAN.md) | Plan + config ledger for MTP speed profiling | Done; tuned configs live in the `serve-*.sh` scripts + [`../REFERENCE.md`](../REFERENCE.md). Every config in its ledger is `-np 1`, i.e. single-slot — for what that means to remote clients see [`../BEAST_SLOT.md`](../BEAST_SLOT.md) |
| [IDENTITY_TOOLS_PLAN.md](IDENTITY_TOOLS_PLAN.md) | Design for the identity-aware **tool** server | Shipped as `agents/openapi_tools.py`; [`../RBAC_PLAN.md`](../RBAC_PLAN.md). Covers the TOOL path only — identity on the **inference** path is beast-gate ([`../BEAST_SLOT.md`](../BEAST_SLOT.md)) |
| [PRODUCTION_ROADMAP.md](PRODUCTION_ROADMAP.md) | 2026-07-07 production review + roadmap | Roadmap role now [`../TODO.md`](../TODO.md); most items shipped. Its process inventory predates beast-gate (`.run/edge.pid`) and the removal of mcpo |
| [TODO-2026-05-to-10.md](TODO-2026-05-to-10.md) | The older half of `docs/TODO.md`: its sections from 2026-05 to 2026-10, moved 2026-12-25 | Live work is [`../TODO.md`](../TODO.md); the items still open on 2026-12-25 are in its "Carried forward" section and its "Next era roll (checklist)" |
| [TOOL_ARSENAL_RESEARCH.md](TOOL_ARSENAL_RESEARCH.md) | Adopt-vs-build research for the tool arsenal | **Partly built**: Sandlock (opt-in) shipped; Playwright covered by the imported `webapp-testing` skill; ChunkHound / memory / SQLite not a current plan ([`../TODO.md`](../TODO.md), [`../TOOLS.md`](../TOOLS.md)). Its slot/RBAC assumptions predate beast-slot |
