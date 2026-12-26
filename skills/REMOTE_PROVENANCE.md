# Remote Skill Provenance Ledger

Every skill in this directory that was sourced from outside our repo gets
one entry below. The ledger is the *only* record that connects a SKILL.md
on disk back to its upstream origin — so it's the only way we'd notice if
a "trusted" skill turned out to be a poisoning vector.

The full review gate, its design and what is still open are in
[`../docs/EXTERNAL_SKILLS_PLAN.md`](../docs/EXTERNAL_SKILLS_PLAN.md) (§5,
"Design of the gate"). Short version: per-skill human review, sandbox probe,
hash pin, no auto-pull.

## How to add an entry

Use the tool; it does the fetch, the probe, the hashes and the row, and it
refuses to do any of them out of order:

```bash
./scripts/skill-import.sh install-scanner                 # once: pinned SkillSpector, own venv
./scripts/skill-import.sh fetch https://github.com/<owner>/<repo> \
    --rev <40-hex commit sha> --name <skill> [--path <dir in repo>]
#   → .run/skill-staging/<skill>/ plus the scan's findings. Nothing in skills/ yet.
#   Read every file. Rewrite the staged copy (tool names, paths, frontmatter name).
./scripts/skill-import.sh promote <skill> --reviewed-by <initials> --notes "what we changed"
#   → re-scans what you edited, copies it to skills/<skill>/, writes the row below.
git add skills/<skill> skills/REMOTE_PROVENANCE.md      # one commit
```

**No row, no skill** — a remote skill landing without a ledger entry is
a tree-state bug, not a forgivable oversight. `./scripts/skill-import.sh
verify` (also run by `./start.sh doctor` and `tests/test_scripts.sh`) fails
when a row and the files on disk disagree, and for every `skills/<dir>/SKILL.md`
— hidden directories included — that is in neither this ledger nor
`IN_HOUSE_SKILLS.txt`, is not a valid skill name, or whose frontmatter `name`
is not `<dir>`. The loader serves only `skills/<name>/SKILL.md` naming itself
`<name>`, so a directory can never claim another skill's name. A directory
with no SKILL.md (skill-creator's `<skill>-workspace/`) is never loaded and
never counted, and a local `__pycache__/` is left out of the tree hash (an
import never carries one: promote refuses it).

A scanner finding is accepted only by naming its rule id (`--accept TM1,PE3`),
and the accepted ids are written into the row's notes. The scan is static
(`--no-llm`), so a skill that *discusses* dangerous patterns is flagged like one
that uses them; reading the flagged lines is the reviewer's job.

A file the scanner could only **partly** inspect is open the same way, until
you name it: `--read-in-full SKILL.md,scripts/run.py` says "the scanner could
not finish this file, so I read all of it", and the row records it. A file it
did not inspect at all, a fatal exception or a failed analyzer cannot be named
away.

**Who signs.** `--reviewed-by MK` means a human read every file. An agent
asked to do an import signs as an agent (`--agent-read <agent> --ordered-by
MK`), and the `Reviewed by` cell reads `agent <agent> for MK`. That row is
weaker: the reader is the kind of system a poisoned skill is written to fool.
`verify` and `./start.sh doctor` count such rows. After reading the skill
yourself, `./scripts/skill-import.sh attest <skill> --reviewed-by MK` replaces
the cell; it refuses if the files no longer match the row.

The hashes, by hand:

```bash
sha256sum skills/<name>/SKILL.md | cut -d' ' -f1
(cd skills/<name> && find . -type f -not -path '*/__pycache__/*' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1)
```

## Required fields

| Field | What goes here |
|---|---|
| `Skill` | Local directory name under `skills/` (e.g. `rust-borrow-patterns`) |
| `Source URL` | Exact upstream URL — pin a permalink (commit/tag), not a moving `main` |
| `Upstream rev` | Commit SHA / version tag at import time |
| `SHA-256` | sha256 of the *imported* SKILL.md as it sits on disk after our rewrite |
| `Tree SHA-256` | one digest over every file in the skill directory (command above), so a changed helper script or reference file is caught too |
| `Imported` | ISO date (YYYY-MM-DD) of the import |
| `Reviewed by` | Initials of the human who read every file, or `agent <name> for <initials>` when an agent read it on that human's instruction and no human has attested yet |
| `Rewrite notes` | One line on what we changed during the strip/rewrite pass (tool names remapped, paths generalized, dangerous instructions removed, etc.). `promote` appends the scan it passed (scanner version, score, accepted rule ids, partly inspected files read in full) |

## Ledger

| Skill | Source URL | Upstream rev | SHA-256 | Tree SHA-256 | Imported | Reviewed by | Rewrite notes |
|---|---|---|---|---|---|---|---|
| `executing-plans` | https://github.com/obra/superpowers/tree/8ca22dba9a94f28898bbce59f2537ff4d87c747d/skills/executing-plans | `8ca22dba9a94f28898bbce59f2537ff4d87c747d` | `847b109fadbb87668d631a3365e2124c4e05a043368c809f4342527dbf241e31` | `b83bd1cbb0ec1528898d912af553a771c4dfece7da3303e39c140ee64a31f9dd` | 2026-12-26 | agent claude-opus-5-5 for MK | Removed scripts/task-start and scripts/task-done (they call scripts from a skill not imported) and wrote their steps as plain commands; mapped superpowers:* names to ours; workspace moved to .run/plans/; reworded the 'git clean' warning; added MIT LICENSE and provenance 2026-12-26 refresh: todos optional (no todo tool in OpenBeast's harness; the ledger is then the only tracker); the final reviewer is routed by start_skill_agent base_url (it takes no model argument; origin must be configured). · scan: SkillSpector 2.12.0 static, score 0, CAUTION, scanner partial on SKILL.md (read in full) |
| `frontend-design` | https://github.com/anthropics/skills/tree/8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4/skills/frontend-design | `8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4` | `114db74fc36c8ec6797d6a9cc003e04d91c9f410e7022e5cefb14bd970e9bb31` | `4e2574f6d0b8b0aa7c31fb9c2b1f98f0babd8b241b068b536f4b663a24d83890` | 2026-12-26 | agent claude-opus-5-5 for MK | Body verbatim; added an 'In OpenBeast' section (beast-artifact page rules, offline fonts) and provenance. AR2 = the copywriting line 'Errors don't apologize' 2026-12-26 refresh: 'In OpenBeast' names all four allowlisted script hosts, says CDN scripts do not load offline (inline or guard with a no-library fallback) and wraps storage in try/catch. · scan: SkillSpector 2.12.0 static, score 13, CAUTION, accepted AR2 |
| `mcp-builder` | https://github.com/anthropics/skills/tree/8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4/skills/mcp-builder | `8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4` | `63ba10dc9d0d3035c54da4c404e3a575e8e9718aee36bf4ce79e78fb7b44dd9e` | `f40112c37dce2783054abdb6c1e6300eec13b3981c5dfdb9551b7d705fce9139` | 2026-12-26 | agent claude-opus-5-5 for MK | Removed scripts/ (evaluation harness calls Anthropic's hosted API) and the 'Running Evaluations' half of reference/evaluation.md; added an 'In OpenBeast' section; WebFetch → fetch; provenance. E1 = api.example.com in samples; PE3 = 'validate access tokens'; EA1 = 'should NOT call any tools that modify state'; RP1 = unpinned npx inspector (pin note added) 2026-10-27 refresh: supporting files read by the absolute skill dir from the skill() header (a relative skills/ path only works in the checkout); evaluation runs go through OpenCode, since runner.py cannot attach an MCP server. 2026-12-26 refresh: Python guide ported to mcp 2.x MCPServer (ctx.mcp_server, lifespan(server), lifespan_context, run(transport='streamable-http', host=OPENBEAST_BIND)) and checked against mcp 2.3.0; the API-key elicitation replaced by a confirm-a-delete schema with 'never elicit secrets'; Node HTTP examples bound to OPENBEAST_BIND (default 127.0.0.1) with a Host/Origin check; spec read offline first via platform_docs source mcp; tool count points at docs/TOOLS.md; evaluation.md no longer names runner.py. AE1 = partial reference files (read in full). · scan: SkillSpector 2.12.0 static, score 83, DO_NOT_INSTALL, accepted AE1,E1,EA1,PE3,RP1, scanner partial on reference/node_mcp_server.md,reference/python_mcp_server.md (read in full) |
| `receiving-code-review` | https://github.com/obra/superpowers/tree/8ca22dba9a94f28898bbce59f2537ff4d87c747d/skills/receiving-code-review | `8ca22dba9a94f28898bbce59f2537ff4d87c747d` | `98d154a7d2af0e29d3ced3e705758d7c273ab197518f02f06dfdfd1867270060` | `f00e56d88f676d38e9c24363f7e2a71f09ee66788509435dcc50b37c2147cca6` | 2026-12-26 | agent claude-opus-5-5 for MK | Body verbatim; added MIT LICENSE and a provenance section 2026-12-26 refresh: the 'instruction-file violation' parenthetical (upstream's own CLAUDE.md) now reads '(performative)'. · scan: SkillSpector 2.12.0 static, score 0, CAUTION |
| `skill-creator` | https://github.com/anthropics/skills/tree/8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4/skills/skill-creator | `8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4` | `6259475cdead15123b5cde2b58c11a883c1c9fa076fce41f2859e99d1cc1338d` | `6d8284f965b5108a20376cbc59748f43c78ed7a5f163490fd5e2e568925ae5f0` | 2026-12-26 | agent claude-opus-5-5 for MK | Removed run_eval.py, improve_description.py, run_loop.py, generate_report.py, utils.py (claude CLI / hosted model), quick_validate.py and package_skill.py (reject our frontmatter), assets/, and the Claude.ai and Cowork sections; viewer.html no longer loads Google Fonts or the SheetJS CDN; generate_review.py no longer kills the process on its port; added 'In OpenBeast' and 'Triggering' sections; provenance. LP3 = no declared permissions 2026-10-27 refresh: supporting files read by the absolute skill dir from the skill() header; a block-scalar description is read as '>' (not empty) and test_scripts.sh now rejects it. 2026-12-26 refresh: aggregate_benchmark.py reads the one-run-per-config layout SKILL.md prescribes (config dir with grading.json = run 1; evals found by eval_metadata.json), puts with_skill/new_skill before without_skill/old_skill so old_skill no longer flips the delta, takes tokens from timing.json only (null, not output_chars) and counts runs_per_configuration; generate_review.py escapes '<' in the embedded JSON and refuses feedback POSTs with a non-loopback Host, a foreign Origin or a non-JSON body; viewer.html checks r.ok, shows the feedback JSON to copy when a save or download fails, orders configs and escapes quotes; added scripts/jsonl_to_run.py (agent JSONL -> transcript.md, timing.json, metrics.json) and the SKILL.md steps for it; '<skill dir>' commands, port advice, era claim corrected, 'expectations' throughout; analyzer.md typo. · scan: SkillSpector 2.12.0 static, score 7, CAUTION, accepted LP3, scanner partial on eval-viewer/viewer.html (read in full) |
| `verification-before-completion` | https://github.com/obra/superpowers/tree/8ca22dba9a94f28898bbce59f2537ff4d87c747d/skills/verification-before-completion | `8ca22dba9a94f28898bbce59f2537ff4d87c747d` | `e433276376b4df1e6547d0df28693f2a48f7ba495c1f6d1671dab70288111d9e` | `bca766c22ee3325e14a7483b29375fe5b5e61cc688245b365d2701e2d0ca442e` | 2026-10-02 | agent claude-opus-5-5 for MK | Body verbatim; added MIT LICENSE and a provenance section. EA2 is the red-flag list line 'About to commit/push/PR without verification' · scan: SkillSpector 2.12.0 static, score 7, CAUTION, accepted EA2 |
| `webapp-testing` | https://github.com/anthropics/skills/tree/8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4/skills/webapp-testing | `8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4` | `373b5b02b3e1ce0532e9ad5214d1007e9001e81b1f891ca9fc1c06e3fd552acb` | `1ebeca1fe35892e059bfed638c0d8edfad4ea4e3e35828b799cd6694ef29887c` | 2026-12-26 | agent claude-opus-5-5 for MK | Added an 'In OpenBeast' paragraph (Playwright needs its own venv; not in the lockfile) and a caution on with_server.py; example output paths /mnt/user-data/outputs → /tmp; provenance. TM1/AST4 = with_server.py runs the operator's server command with shell=True; LP3 = no declared permissions 2026-10-27 refresh: script paths resolved against the absolute skill dir from the skill() header, not the cwd. 2026-12-26 refresh: with_server.py logs each server to a per-port file (no unread pipes), runs each server in its own session and stops the whole process group, refuses a port that already answers and fails fast when a server exits; example ports off 3000; Playwright pinned to 1.65.3 and no offline path stated; examples write to OUT_DIR or a private temp dir instead of fixed /tmp names; tests/test_with_server.py; cleanup tolerates the macOS EPERM on a zombie-only group and ignores a second SIGTERM. · scan: SkillSpector 2.12.0 static, score 64, DO_NOT_INSTALL, accepted AST4,LP3,TM1 |
| `writing-plans` | https://github.com/obra/superpowers/tree/8ca22dba9a94f28898bbce59f2537ff4d87c747d/skills/writing-plans | `8ca22dba9a94f28898bbce59f2537ff4d87c747d` | `d18580c009ce541ca8a872305ee2b8ecda3d1714ccd6f14d8bf8dccd5cf5ebb2` | `de83256a351c8335b98f40bb696f239bacafc43d418eb1a87accb31631cfa94c` | 2026-12-26 | agent claude-opus-5-5 for MK | Mapped superpowers:* skill names to ours; plans saved under docs/plans/; handoff offers only executing-plans (subagent-driven-development not imported); added MIT LICENSE and provenance 2026-12-26 refresh: the worktree Context line (its brainstorming referent was not imported) now says to write the plan in the checkout where it runs; executing-plans sets up the branch or worktree. · scan: SkillSpector 2.12.0 static, score 0, CAUTION |
| `writing-skills` | https://github.com/obra/superpowers/tree/8ca22dba9a94f28898bbce59f2537ff4d87c747d/skills/writing-skills | `8ca22dba9a94f28898bbce59f2537ff4d87c747d` | `ca9072d5312849906ff6751f9c428cd8b7b92942166466d49fae4093138cd772` | `8cdf4e9c83cb19b748016795bcef35b2076adeb7cea420020a0405081f6f5641` | 2026-12-26 | agent claude-opus-5-5 for MK | Removed anthropic-best-practices.md (not MIT) and render-graphs.js; added an 'In OpenBeast' section; mapped skill names and paths (examples now use skills/ not ~/.claude/skills/); added MIT LICENSE and provenance. RA1 = the phrase 'write skill'; AS3 = a wc -w example path 2026-10-27 refresh: supporting files read by the absolute skill dir from the skill() header; a block-scalar description is read as '>' (not empty) and test_scripts.sh now rejects it. 2026-12-26 refresh: lower-case name rule (NAME_RE) and a lower-case template; one supporting-file directory note; a no-todo-tool fallback for the checklist; examples/CLAUDE_MD_TESTING.md paths point at skills that exist (flat skills/, skills/README.md). · scan: SkillSpector 2.12.0 static, score 88, DO_NOT_INSTALL, accepted AE1,AS3,RA1, scanner partial on SKILL.md,testing-skills-with-subagents.md (read in full) |

## Refresh policy

A refresh = a fresh import. If you pull an updated SKILL.md from
upstream:

1. Diff the new upstream body against the version pinned by our current
   hash. Read every line of the diff.
2. Re-run the probe: `skill-import.sh fetch ... --force` stages and scans the
   new revision, and `skill-import.sh diff <skill>` shows it against the live
   copy. Check for `bash`/`fetch`/credential-touching instructions.
3. Re-apply our rewrite (tool names, paths, attribution).
4. **Replace** the ledger row — do not append a second row for the same
   skill (`promote` does this). Bump the `Upstream rev`, `SHA-256`, `Imported`, and `Reviewed
   by` fields, and rewrite the notes line to describe what changed
   relative to the prior import.

## Removal

If a skill gets pulled (because upstream went dark, we lost trust, or
it was superseded by an in-house version), delete both the
`skills/<name>/` directory and its ledger row in the same commit. The
ledger is meant to mirror the live catalog, not preserve history —
`git log` is the audit trail.
