# Skills for OpenBeast

> **Status (2026-11-19 review): IMPLEMENTED, except Phase 5.** Phases 1–4
> shipped (2026-05-06). Phase 5, the routing layer, is still deferred. Skills
> from outside the repo come in through the gate in
> [EXTERNAL_SKILLS_PLAN.md](EXTERNAL_SKILLS_PLAN.md). The skill list is
> `skills/README.md`.

**Status (2026-05-06):** ✅ Phases 1–4 implemented in this same session. ⏸️
Phase 5 (routing layer) deferred — not enough friction yet to justify the
work. This doc is the save state and the design rationale.

## What "skills" means here

Anthropic's Skills format (a folder per skill containing `SKILL.md` +
optional resources, loaded on-demand based on description matching) is the
shape we replicate. Local LLMs (Qwen, Gemma) don't natively understand
"skills" the way Claude does — but **the mechanism is just structured prompt
augmentation**, and we can give the model description-based progressive
disclosure via MCP tools.

A skill in this stack is:
1. A folder with `SKILL.md` (YAML-ish frontmatter + markdown instructions) and
   optional resources (checklists, formulas, examples)
2. Discoverable via the MCP server (`skill()` — index; historically
   `list_skills`/`load_skill`/`reload_skills`, collapsed into one
   `skill(name?)` tool 2026-07-08)
3. Loadable on-demand by the model (`skill(name)`)
4. Composable with long-running agents (`start_skill_agent(skill, task, ...)`)

## Where they live

**Hybrid with priority. Repo wins on collision.**

| Path | Purpose | Versioned | Sync mechanism |
|---|---|---|---|
| `<repo>/skills/` | Project-local skills (eval helpers, this stack's quirks) | yes (git) | clone the repo |
| `~/.local/share/local-llm-skills/` | Global skills (universal expertise) | optional (separate git) | manual or separate repo |

`scripts/install-skills.sh` creates the global dir and (optionally) symlinks
specific repo skills out as starting points.

## How discovery works

Both dirs are walked at MCP startup. For each subdirectory containing a
`SKILL.md`, the frontmatter is parsed. The `description` field is what the
model sees when it calls `skill()`. The full body is returned only on
`skill(name)` — progressive disclosure preserved.

## SKILL.md schema

```markdown
---
name: code-review
description: Multi-pass code review for correctness, security, performance, and idioms. Activate when the user asks for "review", "audit", "check this code", or post-PR review.
allowed_tools: [bash, read_file, edit_file, grep]
recommends_subagent: false
---

# Code Review

(Markdown body — instructions, checklists, examples, anti-patterns.)
```

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Stable identifier; used by `skill(name)` and `start_skill_agent(skill=name, ...)`. Must match the directory name. |
| `description` | yes | Short. What's it for, when to activate it. The model sees this to decide whether to load. |
| `allowed_tools` | optional | Recommended tool subset. Advisory in v1; could become enforced in `start_skill_agent`. |
| `recommends_subagent` | optional | If `true`, the skill is intended to be invoked via `start_skill_agent` (long-running specialized work) rather than inlined into the current conversation. |

## Three integration patterns

### Pattern A — MCP-loaded (✅ implemented)

Two MCP tools (as designed; now one `skill` tool, see the note at the top):
- `list_skills()` — returns `[{name, description, source}]` for all skills
- `load_skill(name)` — returns the full `SKILL.md` body

The agent's tool guidance mentions: "You have skills available; call
`list_skills()` to see them, `load_skill(name)` when one matches your task."
Model decides what to load. We pay system-prompt cost only for the index
(a few KB), not the content of every skill (potentially 100s of KB).

### Pattern B — System-prompt prepend (not used)

Concat all `SKILL.md` files into the system prompt at startup. Doesn't scale
beyond 2-3 always-on skills. Skipped.

### Pattern C — Routing layer (Phase 5, deferred)

Pre-flight pass classifies the user message against skill descriptions, then
auto-loads relevant skills before the main inference. Most "magical" UX,
biggest engineering lift. Defer until we feel friction.

## Skill-aware sub-agents (✅ implemented)

The killer integration. `start_skill_agent(skill, task, ...)`:

1. Resolves the skill (repo first, global fallback)
2. Reads `SKILL.md`, strips frontmatter
3. Wraps body in `=== ACTIVATED SKILL: {name} ===\n{body}\n=== END SKILL ===` framing
4. Passes the wrapped body as `--context` to a freshly-spawned `runner.py`
5. Returns the agent_id

The runner's existing `build_system_prompt()` already appends `--context` to
the system prompt under a "Background context from the caller:" header — so
the sub-agent gets the soul file + agent instructions + activated skill +
task. No runner changes needed.

**Concrete patterns this unlocks:**
1. **Parallel specialized review.** Main agent spawns 3 sub-agents:
   `start_skill_agent("security-audit", ...)`,
   `start_skill_agent("code-review", ...)`,
   `start_skill_agent("debugging-methodology", ...)`. They work concurrently;
   main agent gathers results.
2. **Eval task creation.** "Write a new task for X" → spawn sub-agent with
   `eval-task-author` skill. Sub-agent produces JSON + reference impl + verifies validation.
3. **Deep counsel.** When stuck, main agent spawns sub-agent with
   `deep-counsel` and the full problem context. Slow-mode reasoning unhindered
   by tool-call interruptions.
4. **Research delegation.** Long literature dives — sub-agent reads 20 papers
   in the background; main agent stays responsive.

## Initial skill set (✅ shipped)

| Skill | Why valuable here |
|---|---|
| **eval-task-author** | Encodes the 6 pitfalls from `evals/README.md` (numpy lint trap, fixture re-assertion, perf-gate calibration, "solve it yourself", etc.). Companion piece to the eval suite. |
| **eval-variant-porter** | Stdio-based variant pattern (4 languages, heredoc fixtures, build commands, validation template). Distilled from the Phase-4 work. |
| **code-review** | Multi-pass checklist: correctness, security, performance, idioms, tests. |
| **security-audit** | Focused security review: SQLi, XSS, auth, crypto, secrets, timing-safe compares. |
| **debugging-methodology** | Hypothesis-driven root-cause analysis. "Form hypothesis → design cheapest falsifying experiment → run → repeat." |
| **deep-counsel** | The slow-mode reasoning ritual from the soul file, made explicit and invocable. |

## Phase plan + status

| Phase | Status | Deliverable |
|---|---|---|
| 1. Skill discovery + load | ✅ | `list_skills()` and `load_skill(name)` MCP tools; `skills/` dir at repo base; `SKILL.md` schema; `system-prompt-tools.md` updated |
| 2. First real skill set | ✅ | 6 starter skills authored |
| 3. Skill-aware sub-agents | ✅ | `start_skill_agent` MCP tool |
| 4. Global skills + installer | ✅ | `scripts/install-skills.sh`; mcp_server.py walks both dirs |
| 5. Routing layer | ⏸️ deferred | Auto-select skills based on user query before inference |

## After implementation: how to use it

### From any MCP-aware client (OpenCode, Open WebUI)

The model sees `skill` and `start_skill_agent` as tools (`skill()` lists,
`skill(name)` loads). It
decides when to use them. No special invocation needed. Suggested user phrasing
to nudge the model toward skills: "use a skill if relevant", "is there a skill
for this?", "spawn a {skill} agent on this".

### From the agent runner (programmatic / `agent.sh`)

The standalone runner doesn't know about skills, but anything you pass via
`--context` becomes part of the system prompt. To activate a skill in a
non-MCP context:

```bash
python3 agents/runner.py \
  --context "$(cat skills/code-review/SKILL.md)" \
  "Review the diff in /tmp/work/changes.patch"
```

Or use `start_skill_agent` from inside an MCP-aware session, which orchestrates
this for you.

### Adding a new skill

1. `mkdir -p skills/my-skill`
2. Write `skills/my-skill/SKILL.md` with frontmatter + body
3. Nothing to restart: `skill()` and `skill(name)` re-scan `skills/` on
   every call. Then add the name to `skills/IN_HOUSE_SKILLS.txt` (or `verify`
   fails it as a skill with no provenance).
4. Decide the always-on menu. The menu is the generated `SKILL_INDEX` block
   of `system-prompt-tools.md`, which `scripts/generate-skill-index.py`
   rewrites (and `configure-webui.sh` runs it), and that file is never edited
   without Max ([SELF_DEVELOPMENT.md](SELF_DEVELOPMENT.md) §4). So:
   - **Working without Max (offline, or a local model):** put
     `prompt_index: false` in the new skill's frontmatter. The generator
     leaves it off the menu, the skill is still reachable through `skill()` and
     `skill(name)`, the index stays fresh and `tests/test_scripts.sh` passes.
     Note on the branch that the skill is a menu candidate.
   - **With Max:** he decides whether it joins the menu; then drop
     `prompt_index: false` and run `scripts/generate-skill-index.py`.

   Open question for Max (2026-12-25): is regenerating the marked block an
   allowed exception (generator-only changes confined to the markers, hand
   edits still forbidden)? Until he answers, the rule above holds, and the
   answer goes into both this page and SELF_DEVELOPMENT.md §4.

`tests/test_scripts.sh` validates that every `SKILL.md` parses cleanly and has
the required frontmatter fields.

## Decision log

| Question | Decision | Why |
|---|---|---|
| YAML frontmatter parser? | Manual parser, no PyYAML dependency | The project tries to stay lean; PyYAML is an extra runtime dep just for a few-line frontmatter |
| Skill body in system prompt vs context? | Context (via runner's `--context` flag) | No runner changes needed. Existing framing ("Background context from the caller") is sufficient. |
| Cache skills at startup or read on every call? | Read on every call (was: cache at startup) | A couple of dozen small files. A cache kept serving a skill deleted for losing trust, or the old body of a refreshed one, until a restart or an index call. |
| Enforce `allowed_tools`? | Advisory in v1 | Hard enforcement requires per-call tool filtering in the MCP layer; defer until we have a skill that genuinely needs it. |
| Routing layer (Phase 5)? | Defer | The model's already pretty good at calling `list_skills` when prompted. Real friction needed before adding a classifier. |

## Open follow-ups

- ~~**Hot-reload skills.**~~ Done: `skill()` / `skill(name)` /
  `start_skill_agent` re-scan the disk on every call.
- **`allowed_tools` enforcement.** When `start_skill_agent` runs a sub-agent,
  could filter the tool list passed to runner. Needs runner-level support.
- **Skill versioning.** No story yet. If a skill changes incompatibly,
  consumers don't know.
- **Skill composition.** Can a skill depend on another skill? Currently no.
- **Skill marketplace / share.** A separate global-skills repo could be
  cloned to `~/.local/share/local-llm-skills/` so skills sync across machines.

## Discoverability rework (2026-07-07 — shipped) + pruning proposal

**Shipped tonight:** the skill menu is now injected directly into
`system-prompt-tools.md` between generated markers
(`scripts/generate-skill-index.py`, auto-refreshed by `configure-webui.sh`,
staleness-checked by `tests/test_scripts.sh`). This kills the blind
`list_skills` round-trip that measured ~0% spontaneous firing on 27B —
the model now sees all 14 skills with activation triggers upfront, and
`load_skill` is a single hop. The tools-vs-skills mental model
(tools = actions, skills = methodologies at task start) is stated in the
prompt per PRODUCTION_ROADMAP §B R3.

**Pruning proposal (R4) — awaiting Max's call, deliberately NOT executed:**
the index may fix routing without deleting anything; measure skill-fire
rate after the v3.5 sweep baseline before cutting curated content.
Candidates if routing is still noisy:
- `architecture-proposal` + `spec-extraction` + `api-design` → one
  "design-first" skill with three entry modes (largest overlap: all three
  are "pause and write the contract before coding").
- `code-review` and `security-audit` stay separate (different passes,
  different triggers) — earlier overlap concern withdrawn on re-read.
- `long-context-synthesis` rarely fires on a 27B with 350K ctx budget in
  WebUI chats; candidate for global-skills (installed, not repo-default).

**R1 (lean core connection) and R5 (collapse agent-mgmt verbs) remain open**
— both change the MCP surface (docs/TOOLS.md tool counts; `tests/test_tools.py` pins it) and R1
needs the RBAC connection layout touched; schedule after the sweep, as their
own change with docs updated in the same commit.
