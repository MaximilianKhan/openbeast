---
name: skill-creator
description: Create new skills, modify and improve existing skills, and measure skill performance. Use when users want to create a skill from scratch, edit or improve an existing skill, run evals to test a skill, or benchmark skill performance with variance analysis.
prompt_index: false
---

# Skill Creator

A skill for creating new skills and iteratively improving them.

At a high level, the process of creating a skill goes like this:

- Decide what you want the skill to do and roughly how it should do it
- Write a draft of the skill
- Create a few test prompts and run an agent with access to the skill on them
- Help the user evaluate the results both qualitatively and quantitatively
  - While the runs happen in the background, draft some quantitative evals if there aren't any (if there are some, you can either use as is or modify if you feel something needs to change about them). Then explain them to the user (or if they already existed, explain the ones that already exist)
  - Use the `eval-viewer/generate_review.py` script to show the user the results for them to look at, and also let them look at the quantitative metrics
- Rewrite the skill based on feedback from the user's evaluation of the results (and also if there are any glaring flaws that become apparent from the quantitative benchmarks)
- Repeat until you're satisfied
- Expand the test set and try again at larger scale

Your job when using this skill is to figure out where the user is in this process and then jump in and help them progress through these stages. So for instance, maybe they're like "I want to make a skill for X". You can help narrow down what they mean, write a draft, write the test cases, figure out how they want to evaluate, run all the prompts, and repeat.

On the other hand, maybe they already have a draft of the skill. In this case you can go straight to the eval/iterate part of the loop.

Of course, you should always be flexible and if the user is like "I don't need to run a bunch of evaluations, just vibe with me", you can do that instead.

Cool? Cool.

## In OpenBeast

- **Paths.** This skill's files are under `skills/skill-creator/` in the OpenBeast checkout. `skill("skill-creator")` returns this file only; its header names the skill's directory. Read the others with `read_file` by that absolute path (`<skill dir>/agents/grader.md`, `<skill dir>/references/schemas.md`) and run the scripts from that directory. A relative `skills/...` path resolves against your working directory, so it works only when that is the OpenBeast checkout — not from Open WebUI, an OpenCode client in another project, or a sub-agent with its own workdir.
- **Runs.** A with-skill run is `start_skill_agent(<skill>, <task>)`; a baseline run is `start_agent(<task>)`. Read results with `check_agent` / `tail_agent`. With one inference slot they run one after another, not in parallel.
- **Timing, tokens and transcripts.** No task notification arrives when an OpenBeast agent finishes, and `check_agent` reports only its Runtime. Each agent writes a JSONL log (`agent-<id>.jsonl`: the `Log:` line `start_agent` / `start_skill_agent` print). When a run is done, turn that log into the run's files: `cd <skill dir> && python -m scripts.jsonl_to_run <log path> <run dir>`. It writes `transcript.md` (the grader's `transcript_path`), `timing.json` (duration from the log's first and last timestamps, tokens from its `tokens_total`, null when the server reported no usage) and `outputs/metrics.json`. Never invent a number: a missing token count stays null and the benchmark shows "—".
- **Our skill format.** `skills/README.md` is the schema: `description` on ONE line (a YAML block scalar such as `description: >` is read as the bare `>`, with the next line as a junk key; `bash tests/test_scripts.sh` rejects it), plus `allowed_tools`, `recommends_subagent`, `prompt_index`. `bash tests/test_scripts.sh` validates the frontmatter. Upstream's `quick_validate.py` rejects those extra fields and `package_skill.py` builds a `.skill` upload for claude.ai, so neither is imported.
- **The viewer stays on the box.** `eval-viewer/` had its Google Fonts and SheetJS CDN links removed, and no longer kills whatever owns its port. Keep the default port 3117, or pick one above 20000; `docs/ARCHITECTURE.md` lists the ports the stack uses. A busy port falls through to a free one, never to killing its owner.
- **Two skills, two opinions.** `writing-skills` (also imported) says a description must state only *when* to use a skill and leans on absolute rules; this skill wants *what and when* and prefers explained reasons over capitalised MUSTs. Our in-house skills follow this one's description style. Use `skills/README.md` for format, and measure the rest on the model that will use the skill.

## Communicating with the user

The skill creator is liable to be used by people across a wide range of familiarity with coding jargon. If you haven't heard (and how could you, it's only very recently that it started), there's a trend now where the power of Claude is inspiring plumbers to open up their terminals, parents and grandparents to google "how to install npm". On the other hand, the bulk of users are probably fairly computer-literate.

So please pay attention to context cues to understand how to phrase your communication! In the default case, just to give you some idea:

- "evaluation" and "benchmark" are borderline, but OK
- for "JSON" and "assertion" you want to see serious cues from the user that they know what those things are before using them without explaining them

It's OK to briefly explain terms if you're in doubt, and feel free to clarify terms with a short definition if you're unsure if the user will get it.

---

## Creating a skill

### Capture Intent

Start by understanding the user's intent. The current conversation might already contain a workflow the user wants to capture (e.g., they say "turn this into a skill"). If so, extract answers from the conversation history first — the tools used, the sequence of steps, corrections the user made, input/output formats observed. The user may need to fill the gaps, and should confirm before proceeding to the next step.

1. What should this skill enable Claude to do?
2. When should this skill trigger? (what user phrases/contexts)
3. What's the expected output format?
4. Should we set up test cases to verify the skill works? Skills with objectively verifiable outputs (file transforms, data extraction, code generation, fixed workflow steps) benefit from test cases. Skills with subjective outputs (writing style, art) often don't need them. Suggest the appropriate default based on the skill type, but let the user decide.

### Interview and Research

Proactively ask questions about edge cases, input/output formats, example files, success criteria, and dependencies. Wait to write test prompts until you've got this part ironed out.

Check available MCPs - if useful for research (searching docs, finding similar skills, looking up best practices), research in parallel via subagents if available, otherwise inline. Come prepared with context to reduce burden on the user.

### Write the SKILL.md

Based on the user interview, fill in these components:

- **name**: Skill identifier
- **description**: When to trigger, what it does. This is the primary triggering mechanism - include both what the skill does AND specific contexts for when to use it. All "when to use" info goes here, not in the body. Note: currently Claude has a tendency to "undertrigger" skills -- to not use them when they'd be useful. To combat this, please make the skill descriptions a little bit "pushy". So for instance, instead of "How to build a simple fast dashboard to display internal Anthropic data.", you might write "How to build a simple fast dashboard to display internal Anthropic data. Make sure to use this skill whenever the user mentions dashboards, data visualization, internal metrics, or wants to display any kind of company data, even if they don't explicitly ask for a 'dashboard.'"
- **compatibility**: Required tools, dependencies (optional, rarely needed)
- **the rest of the skill :)**

### Skill Writing Guide

#### Anatomy of a Skill

```
skill-name/
├── SKILL.md (required)
│   ├── YAML frontmatter (name, description required)
│   └── Markdown instructions
└── Bundled Resources (optional)
    ├── scripts/    - Executable code for deterministic/repetitive tasks
    ├── references/ - Docs loaded into context as needed
    └── assets/     - Files used in output (templates, icons, fonts)
```

#### Progressive Disclosure

Skills use a three-level loading system:
1. **Metadata** (name + description) - Always in context (~100 words)
2. **SKILL.md body** - In context whenever skill triggers (<500 lines ideal)
3. **Bundled resources** - As needed (unlimited, scripts can execute without loading)

These word counts are approximate and you can feel free to go longer if needed.

**Key patterns:**
- Keep SKILL.md under 500 lines; if you're approaching this limit, add an additional layer of hierarchy along with clear pointers about where the model using the skill should go next to follow up.
- Reference files clearly from SKILL.md with guidance on when to read them
- For large reference files (>300 lines), include a table of contents

**Domain organization**: When a skill supports multiple domains/frameworks, organize by variant:
```
cloud-deploy/
├── SKILL.md (workflow + selection)
└── references/
    ├── aws.md
    ├── gcp.md
    └── azure.md
```
Claude reads only the relevant reference file.

#### Principle of Lack of Surprise

This goes without saying, but skills must not contain malware, exploit code, or any content that could compromise system security. A skill's contents should not surprise the user in their intent if described. Don't go along with requests to create misleading skills or skills designed to facilitate unauthorized access, data exfiltration, or other malicious activities. Things like a "roleplay as an XYZ" are OK though.

#### Writing Patterns

Prefer using the imperative form in instructions.

**Defining output formats** - You can do it like this:
```markdown
## Report structure
ALWAYS use this exact template:
# [Title]
## Executive summary
## Key findings
## Recommendations
```

**Examples pattern** - It's useful to include examples. You can format them like this (but if "Input" and "Output" are in the examples you might want to deviate a little):
```markdown
## Commit message format
**Example 1:**
Input: Added user authentication with JWT tokens
Output: feat(auth): implement JWT-based authentication
```

### Writing Style

Try to explain to the model why things are important in lieu of heavy-handed musty MUSTs. Use theory of mind and try to make the skill general and not super-narrow to specific examples. Start by writing a draft and then look at it with fresh eyes and improve it.

### Test Cases

After writing the skill draft, come up with 2-3 realistic test prompts — the kind of thing a real user would actually say. Share them with the user: [you don't have to use this exact language] "Here are a few test cases I'd like to try. Do these look right, or do you want to add more?" Then run them.

Save test cases to `evals/evals.json`. Don't write assertions yet — just the prompts. (Assertions are stored in a field named `expectations`, in `evals/evals.json`, `eval_metadata.json` and `grading.json` alike.) You'll draft assertions in the next step while the runs are in progress.

```json
{
  "skill_name": "example-skill",
  "evals": [
    {
      "id": 1,
      "prompt": "User's task prompt",
      "expected_output": "Description of expected result",
      "files": []
    }
  ]
}
```

See `references/schemas.md` for the full schema (including the `expectations` field, which you'll add later).

## Running and evaluating test cases

This section is one continuous sequence — don't stop partway through. Do NOT use `/skill-test` or any other testing skill.

Put results in `<skill-name>-workspace/` as a sibling to the skill directory. Within the workspace, organize results by iteration (`iteration-1/`, `iteration-2/`, etc.) and within that, each test case gets a directory (named as in Step 1, with an `eval_metadata.json` in it). Don't create all of this upfront — just create directories as you go.

The layout the scripts read, one run per configuration:

```
iteration-1/
└── <eval-name>/
    ├── eval_metadata.json
    ├── with_skill/            grading.json, timing.json, transcript.md, outputs/
    └── without_skill/         (old_skill/ when improving a skill)
```

`aggregate_benchmark` finds an eval directory by its `eval_metadata.json` (or an `eval-` prefix) and takes a config directory that holds `grading.json` as run 1; for repeated runs put `run-1/`, `run-2/`, … inside the config directory instead. It reports the delta as with_skill (or new_skill) minus without_skill (or old_skill), whatever the directory order.

### Step 1: Spawn all runs (with-skill AND baseline) in the same turn

For each test case, spawn two subagents in the same turn — one with the skill, one without. This is important: don't spawn the with-skill runs first and then come back for baselines later. Launch everything at once so it all finishes around the same time.

**With-skill run:**

```
Execute this task:
- Skill path: <path-to-skill>
- Task: <eval prompt>
- Input files: <eval files if any, or "none">
- Save outputs to: <workspace>/iteration-<N>/<eval-name>/with_skill/outputs/
- Outputs to save: <what the user cares about — e.g., "the .docx file", "the final CSV">
```

**Baseline run** (same prompt, but the baseline depends on context):
- **Creating a new skill**: no skill at all. Same prompt, no skill path, save to `without_skill/outputs/`.
- **Improving an existing skill**: the old version. Before editing, snapshot the skill (`cp -r <skill-path> <workspace>/skill-snapshot/`), then point the baseline subagent at the snapshot. Save to `old_skill/outputs/`.

Write an `eval_metadata.json` for each test case (`expectations` can be empty for now). Give each eval a descriptive name based on what it's testing — not just "eval-0". Use this name for the directory too. If this iteration uses new or modified eval prompts, create these files for each new eval directory — don't assume they carry over from previous iterations.

```json
{
  "eval_id": 0,
  "eval_name": "descriptive-name-here",
  "prompt": "The user's task prompt",
  "expectations": []
}
```

### Step 2: While runs are in progress, draft assertions

Don't just wait for the runs to finish — you can use this time productively. Draft quantitative assertions for each test case and explain them to the user. If assertions already exist in `evals/evals.json`, review them and explain what they check.

Good assertions are objectively verifiable and have descriptive names — they should read clearly in the benchmark viewer so someone glancing at the results immediately understands what each one checks. Subjective skills (writing style, design quality) are better evaluated qualitatively — don't force assertions onto things that need human judgment.

Update the `expectations` field of the `eval_metadata.json` files and `evals/evals.json` with the assertions once drafted. Also explain to the user what they'll see in the viewer — both the qualitative outputs and the quantitative benchmark.

### Step 3: As runs complete, capture timing data

Save each run's timing to `timing.json` in the run directory (the config directory, e.g. `<eval-name>/with_skill/`):

```json
{
  "total_tokens": 84852,
  "duration_ms": 23332,
  "total_duration_seconds": 23.3
}
```

In OpenBeast this comes from the agent's JSONL log, which stays on disk: run `python -m scripts.jsonl_to_run <log path> <run dir>` from the skill directory as each run finishes (see "In OpenBeast" above); it writes this file and the transcript. Record `total_tokens` as null when the log has no usage, never a guess. (Upstream read these numbers from a Claude task notification, which OpenBeast agents do not send.)

### Step 4: Grade, aggregate, and launch the viewer

Once all runs are done:

1. **Grade each run** — spawn a grader subagent (or grade inline) that reads `agents/grader.md` and evaluates each assertion against the outputs. Pass it `<run dir>/transcript.md` as `transcript_path` and the eval's `expectations`. Save results to `grading.json` in each run directory. The grading.json expectations array must use the fields `text`, `passed`, and `evidence` (not `name`/`met`/`details` or other variants) — the viewer depends on these exact field names. For assertions that can be checked programmatically, write and run a script rather than eyeballing it — scripts are faster, more reliable, and can be reused across iterations.

2. **Aggregate into benchmark** — run the aggregation script from the skill-creator directory (the absolute `<skill dir>` from the `skill()` header):
   ```bash
   cd <skill dir> && python -m scripts.aggregate_benchmark <workspace>/iteration-N --skill-name <name>
   ```
   This produces `benchmark.json` and `benchmark.md` with pass_rate, time, and tokens for each configuration, with mean ± stddev and the delta. If generating benchmark.json manually, see `references/schemas.md` for the exact schema the viewer expects.
If you write benchmark.json by hand, put each with_skill version before its baseline counterpart (the script and the viewer order them that way themselves).

3. **Do an analyst pass** — read the benchmark data and surface patterns the aggregate stats might hide. See `agents/analyzer.md` (the "Analyzing Benchmark Results" section) for what to look for — things like assertions that always pass regardless of skill (non-discriminating), high-variance evals (possibly flaky), and time/token tradeoffs.

4. **Launch the viewer** with both qualitative outputs and quantitative data:
   ```bash
   python <skill dir>/eval-viewer/generate_review.py \
     <workspace>/iteration-N \
     --skill-name "my-skill" \
     --benchmark <workspace>/iteration-N/benchmark.json \
     --static <workspace>/iteration-N/review.html
   ```
   For iteration 2+, also pass `--previous-workspace <workspace>/iteration-<N-1>`.

   `--static` writes one standalone HTML file, which is what a rig reached over the tailnet needs: publish it with `publish_artifact`, or have the user open the file. Feedback is downloaded as `feedback.json` when the user clicks "Submit All Reviews"; copy it into the workspace directory for the next iteration to pick up. A page published with `publish_artifact` is read-only for feedback: its sandbox blocks both the save and the download, so the viewer shows the feedback JSON with a "Copy JSON" button and the user pastes it back to you (or into `feedback.json`). Without `--static` the script serves the page on `127.0.0.1:3117` and saves feedback straight into the workspace; start it as a background job the session owns and stop it when the review is done. It accepts feedback only from its own page (loopback Host, same Origin, JSON body); a user on another machine reaches it over an `ssh -L` tunnel. If the save fails the viewer says so and shows the JSON to copy, never "Saved".

Note: please use generate_review.py to create the viewer; there's no need to write custom HTML.

5. **Tell the user** something like: "The results are ready to review at <path or URL>. There are two tabs — 'Outputs' lets you click through each test case and leave feedback, 'Benchmark' shows the quantitative comparison. When you're done, come back here and let me know."

### What the user sees in the viewer

The "Outputs" tab shows one test case at a time:
- **Prompt**: the task that was given
- **Output**: the files the skill produced, rendered inline where possible
- **Previous Output** (iteration 2+): collapsed section showing last iteration's output
- **Formal Grades** (if grading was run): collapsed section showing assertion pass/fail
- **Feedback**: a textbox that auto-saves as they type
- **Previous Feedback** (iteration 2+): their comments from last time, shown below the textbox

The "Benchmark" tab shows the stats summary: pass rates, timing, and token usage for each configuration, with per-eval breakdowns and analyst observations.

Navigation is via prev/next buttons or arrow keys. When done, they click "Submit All Reviews" which saves all feedback to `feedback.json`.

### Step 5: Read the feedback

When the user tells you they're done, read `feedback.json`:

```json
{
  "reviews": [
    {"run_id": "eval-0-with_skill", "feedback": "the chart is missing axis labels", "timestamp": "..."},
    {"run_id": "eval-1-with_skill", "feedback": "", "timestamp": "..."},
    {"run_id": "eval-2-with_skill", "feedback": "perfect, love this", "timestamp": "..."}
  ],
  "status": "complete"
}
```

Empty feedback means the user thought it was fine. Focus your improvements on the test cases where the user had specific complaints.

If you started the viewer as a server, stop that job when you're done with it.

---

## Improving the skill

This is the heart of the loop. You've run the test cases, the user has reviewed the results, and now you need to make the skill better based on their feedback.

### How to think about improvements

1. **Generalize from the feedback.** The big picture thing that's happening here is that we're trying to create skills that can be used a million times (maybe literally, maybe even more who knows) across many different prompts. Here you and the user are iterating on only a few examples over and over again because it helps move faster. The user knows these examples in and out and it's quick for them to assess new outputs. But if the skill you and the user are codeveloping works only for those examples, it's useless. Rather than put in fiddly overfitty changes, or oppressively constrictive MUSTs, if there's some stubborn issue, you might try branching out and using different metaphors, or recommending different patterns of working. It's relatively cheap to try and maybe you'll land on something great.

2. **Keep the prompt lean.** Remove things that aren't pulling their weight. Make sure to read the transcripts, not just the final outputs — if it looks like the skill is making the model waste a bunch of time doing things that are unproductive, you can try getting rid of the parts of the skill that are making it do that and seeing what happens.

3. **Explain the why.** Try hard to explain the **why** behind everything you're asking the model to do. Today's LLMs are *smart*. They have good theory of mind and when given a good harness can go beyond rote instructions and really make things happen. Even if the feedback from the user is terse or frustrated, try to actually understand the task and why the user is writing what they wrote, and what they actually wrote, and then transmit this understanding into the instructions. If you find yourself writing ALWAYS or NEVER in all caps, or using super rigid structures, that's a yellow flag — if possible, reframe and explain the reasoning so that the model understands why the thing you're asking for is important. That's a more humane, powerful, and effective approach.

4. **Look for repeated work across test cases.** Read the transcripts from the test runs and notice if the subagents all independently wrote similar helper scripts or took the same multi-step approach to something. If all 3 test cases resulted in the subagent writing a `create_docx.py` or a `build_chart.py`, that's a strong signal the skill should bundle that script. Write it once, put it in `scripts/`, and tell the skill to use it. This saves every future invocation from reinventing the wheel.

This task is pretty important (we are trying to create billions a year in economic value here!) and your thinking time is not the blocker; take your time and really mull things over. I'd suggest writing a draft revision and then looking at it anew and making improvements. Really do your best to get into the head of the user and understand what they want and need.

### The iteration loop

After improving the skill:

1. Apply your improvements to the skill
2. Rerun all test cases into a new `iteration-<N+1>/` directory, including baseline runs. If you're creating a new skill, the baseline is always `without_skill` (no skill) — that stays the same across iterations. If you're improving an existing skill, use your judgment on what makes sense as the baseline: the original version the user came in with, or the previous iteration.
3. Launch the reviewer with `--previous-workspace` pointing at the previous iteration
4. Wait for the user to review and tell you they're done
5. Read the new feedback, improve again, repeat

Keep going until:
- The user says they're happy
- The feedback is all empty (everything looks good)
- You're not making meaningful progress

---

## Advanced: Blind comparison

For situations where you want a more rigorous comparison between two versions of a skill (e.g., the user asks "is the new version actually better?"), there's a blind comparison system. Read `agents/comparator.md` and `agents/analyzer.md` for the details. The basic idea is: give two outputs to an independent agent without telling it which is which, and let it judge quality. Then analyze why the winner won.

This is optional, requires subagents, and most users won't need it. The human review loop is usually sufficient.

---

## Triggering, in OpenBeast

Upstream has a "Description Optimization" loop here (`run_loop.py` and friends).
It drives the `claude` CLI against Anthropic's hosted models, so it is not
imported. What decides whether a skill gets used on this stack is different
anyway:

- A local model sees a skill only through the always-on menu
  (`system-prompt-tools.md`, built by `scripts/generate-skill-index.py`) or
  the task → skill table in `AGENTS.md`. In our 2026-05 smoke test, 0 of 197
  task agents called a skill unprompted.
- Every menu entry is paid for on every local-model WebUI turn (the eval agent
  never reads the menu, so it is not era-hashed). A skill written for cloud
  models sets `prompt_index: false`.
- So write the description to be accurate and short, on one line, and decide
  deliberately whether the skill earns a menu entry.

---

## Reference files

The agents/ directory contains instructions for specialized subagents. Read them when you need to spawn the relevant subagent.

- `agents/grader.md` — How to evaluate assertions against outputs
- `agents/comparator.md` — How to do blind A/B comparison between two outputs
- `agents/analyzer.md` — How to analyze why one version beat another

Scripts (run from the skill directory with `python -m scripts.<name>`):

- `scripts/jsonl_to_run.py` — an OpenBeast agent's JSONL log → `transcript.md`, `timing.json`, `outputs/metrics.json`
- `scripts/aggregate_benchmark.py` — graded runs → `benchmark.json` and `benchmark.md`

The references/ directory has additional documentation:
- `references/schemas.md` — JSON structures for evals.json, grading.json, etc.

---

Repeating one more time the core loop here for emphasis:

- Figure out what the skill is about
- Draft or edit the skill
- Run an agent with access to the skill on test prompts
- With the user, evaluate the outputs:
  - Create benchmark.json and run `eval-viewer/generate_review.py` to help the user review them
  - Run quantitative evals
- Repeat until you and the user are satisfied

Please add steps to your TodoList, if you have such a thing, to make sure you don't forget.

Good luck!

## Provenance

Imported from [anthropics/skills](https://github.com/anthropics/skills/tree/8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4/skills/skill-creator)
(Apache-2.0, © Anthropic, PBC; the licence is `LICENSE.txt` beside this file)
and modified for OpenBeast. Removed: the description-optimization scripts (`run_eval.py`, `improve_description.py`, `run_loop.py`, `generate_report.py`, `utils.py`), which drive the `claude` CLI against hosted models; `quick_validate.py` and `package_skill.py`, which reject our frontmatter and build a claude.ai upload; `assets/eval_review.html`; and the Claude.ai and Cowork sections. The viewer no longer loads Google Fonts or the SheetJS CDN and no longer kills the process on its port. Added the "In OpenBeast" and "Triggering" sections. 2026-12-26: `aggregate_benchmark.py` reads the one-run-per-config layout and descriptive eval names, orders primary before baseline (old_skill no longer flips the delta), leaves tokens null instead of counting characters and counts runs per configuration; `generate_review.py` escapes the embedded data for its `<script>` and refuses cross-origin feedback writes; the viewer reports a failed save and shows the JSON to copy, and escapes quotes in what it puts into attributes; added `scripts/jsonl_to_run.py` for timing and transcripts from an agent log; field name `expectations` throughout. The hashes this copy is pinned to:
`skills/REMOTE_PROVENANCE.md`. Editing this file is a re-import.
