#!/usr/bin/env python3
"""
The v5 leaderboard: every model on the v5.0 suite, ranked by its rank estimate
(THE RANK ESTIMATE below: its 5-seed average where it has one, otherwise the
mean of its setup's runs, otherwise its single run), with its board run beside it.

Inputs are committed, not the live evals/results/ (which is not tracked):
evals/boards/v5/board.json lists every measured configuration (a model, a
short config label, and its result files: a main run plus any repair runs),
and the files themselves sit next to it as verbatim copies. A reference
ledger (evals/reference_attempt.py grade rows, .jsonl) is a run too, marked
"reference": it is shown as a ceiling, never ranked.

Rows are merged the way evals/campaign.py defines a lost unit: a later file's
row for the same unit supersedes an earlier row only when the earlier one is
missing or an infrastructure row (campaign.infra_reason: the eval interpreter
died, a validator timeout, a server error...; plus a validator whose own
interpreter failed to start). A repair run therefore fills
in lost units and never re-rolls a real verdict. Units still lost after the
merge count as not passed (out of the manifest's 71).

CONTEXT OVERFLOW IS A MODEL LOSS (Max's rule, 2026-11-25). A unit that ends
because the model's session outgrew the context window is a counted fail, never
an infrastructure loss: the session is the model's, and scoring it as lost would
shrink nothing here (lost units count as fails) but would let a repair run
re-roll it and would drop it from ablation.py's pairs. run_eval rows written
before the rule call such a unit server_error (the runner's overflow pattern
missed the engine's wording, e.g. Basalt's "exceeds the context window"), so
evals/boards/v5/overflow.json records a verdict, with its evidence, for every
server_error row of every committed result file: "overflow" rows are relabelled
reason context_overflow (scoring.MODEL_LOSS_REASONS) before the merge, so they
count as fails and no repair supersedes them; ablation.py applies the same
ledger. --check fails while a server_error row has no verdict, an entry is
stale, or a row's own text shows an overflow its verdict does not
(overflow_problems). evals/audit/overflow_audit.py reads the transcripts and
proposes the entries.

VOIDED ROWS (2026-12-09). A repair run never re-rolls a real verdict, with one
recorded exception: rows the harness host itself invalidated. When the host
slept or lost power mid-run, every unit in flight has a wall clock that includes
the outage, pass or fail alike. evals/boards/v5/voided.json names those rows
({file, units, reason}), chosen by the time window and never by outcome; the
merge drops them, so the rerun's row stands, and a voided unit with no rerun is
lost. --check fails on an entry naming a file or unit the board does not have,
or a unit no later file of the run reran (voided_problems).

SCORE is the v5 capability (evals/README.md "Scoring (v5)"):
0.75 x SOLVE + 0.25 x LANG, LANG over every multi-language base (an unsolved
one at 0, since 2026-12-21: before, LANG averaged over solved bases only, so a
first, partial solve could lower SCORE), computed by
scoring.compute_solve_breadth on rows enriched from the suite manifest. SCORE
is monotonic in passes: turning any fail into a pass never lowers it.

THE RANK ESTIMATE (Max's decision, 2026-12-27; it replaces "rank by the best
run" of 2026-12-21). "Rank by the 5-seed average where we have one, otherwise
by the mean of all runs of the same setup, otherwise the single run, which is
labelled '1 run'. Tiers are recomputed on the same basis. Within a tier, a
statistical tie goes to the shipped default." rank_estimate() gives each
(model, weights) one estimate, with its kind in "rank_basis":
  "seed_avg"  - the model has a solve-rate entry (board.json "solve_rate"):
                its seed average (AVERAGE SCORE OVER THE SEEDS), k = the
                entry's k. It defines the estimate whatever the other rows read.
  "mean_of_k" - otherwise, over the model's rankable rows (not a reference,
                a repeat, a budget reading, a model-specific or a
                foreign-harness row), the setup with the highest mean SCORE
                over its same-setup runs, when that setup has k >= 2 runs.
  "single"    - the same, when the setup has one run (labelled "1 run").
SAME SETUP (same_setup_runs): a run and its replicate_of repeats that change
only the draw (a seed, or the same arm rerun later on the same code: DS-T2-H9R
of DS-T2). A repeat that serves the same weights differently names it with
"serving_change" (the prompt micro-batch, the units at once, a request field
set in front of the server: Q4-T2-H11-UB64, Q4-T2-J4-H11 and its seed repeat,
Q4-T2-J4-T10-H11, Q4-T2-J4-REX-H11): it is a different setup and never enters
the mean. The board still prints each model's board run (best_per_model) as
its row, its config and its columns, so a model's board run stays visible; the
rank, the order and the tier come from the estimate ("rank", "rank_basis",
"rank_score", "rank_score_exact", "rank_passed", "rank_k", "rank_runs",
"rank_run", "rank_label" on each ranked row in --json). A seed campaign that
is boarded later (the solve-rate block's "measuring now" rows) moves its model
to "seed_avg" with no other change.

CONFIDENCE TIERS (Max's decision, 2026-12-21: "show tiers with rankings";
recomputed on the rank estimate, 2026-12-27). Every ranked row keeps its rank
number and also gets a tier (the board's Tier column, "tier" on each ranked row
in --json, and build()["tiers"] with the details). The rule,
confidence_tiers(): walk the ranked rows (references skipped) in the order of
their rank estimates; a row joins the current tier unless that tier's leader
(its highest estimate) beats it with probability above 0.90, and otherwise
starts the next tier (P exactly 0.90: the same tier). P(leader beats row) is a
paired bootstrap over the 34 base tasks (bases drawn with replacement, a base's
language variants moving together, every row on the same draws) of the
difference of the two estimates recomputed on each draw as
compute_solve_breadth does (a seed average or a mean of k: the mean of its
runs' SCOREs on the draw, each seed scored on its own 71 outcomes), with
Gaussian run noise N(0, sigma^2 (1/ka + 1/kb)) added to the difference and
integrated exactly: an estimate averaged over k runs carries sigma^2 / k (k = 5
for a 5-seed average, k for a mean of k runs, 1 for a single run; two single
runs give 2 sigma^2, the rule of 2026-12-21). sigma is the run-to-run SCORE
noise of one run, estimated from the board's replicate_of pairs
(non-reference, serving repeats included): sigma = sqrt(mean(d^2) / 2) over
the pairs' SCORE differences d (replicate_sigma). The draws come from
random.Random(TIER_SEED), TIER_RESAMPLES of them, stdlib only, so a board
always prints the same tiers. A tier says which neighbours the board cannot
tell apart; the only reordering it allows is the tie rule (A TIE GOES TO THE
SHIPPED DEFAULT).

WEIGHTS. Every run names its exact weights with "weights_id", an entry of
evals/boards/v5/weights.json (repo + revision, format, bpw, variant, stock or
abliterated, engine, drafter, KV cache, hosts and the evidence). A board row is
a model AND its exact weights: the best configuration is chosen per (model,
weights), so a second quantization of a model (another bpw, another pack) is
its own row and never replaces or merges with the first. An entry's optional
"display" is the name the tables print for its rows (the exact variant and bpw,
e.g. "DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)"): a label only,
so the board's keys ("model", "weights_id") and every grouping stay as they are.
An entry's optional "servings" maps each of its board runs to that run's own
serving (recipe_commit, recipe_tag, image_tag, engine_commit, patches, ranks:
SERVING_KEYS); once present it must cover every run of the entry
(servings_problems), and the Weights used block prints each run's record. A new
recipe version or another host count for the same pack is a new record, not a
new entry and not another clause of the prose fields.

HOSTS (2026-12-26, review U035-7). A run's machines are data: board.json
runs[].hosts = {"class": "dgx-spark" | "rtx5090", "count": n}, required for a
row dated HOSTS_REQUIRED_FROM or later (build() refuses one without it; --add
--hosts dgx-spark:4) and read from the host line ("DGX Spark pair" = 2, "RTX
5090" = 1) for the rows before it (run_hosts). platform_of() maps 2 DGX Sparks
to "spark-pair" and one RTX 5090 to "rtx5090"; any other count has no platform
key yet (whether four Sparks are "spark-quad" or replace "spark-pair" is Max's
decision, docs/TODO.md), so it never enters "defaults" or the solve rate until
it is made. The units-at-once sentences under the tables come from the shown
rows' hosts and --jobs (_units_sentence), never from a fixed string.

SEED REPLICATES. A run that repeats another run's configuration under a new
seed (a noise draw: DS-Ts1, INK-T2-S1) names that run with "replicate_of".
It is listed and scored with every run, and never chosen as the best row:
otherwise the board would rank the better of two draws of one setup, a
selection effect that a single-seed row of another model does not get. It
enters its setup's mean (THE RANK ESTIMATE). A
repeat that changes only how the same weights are served, with the agent's
switches and its per-unit token budget unchanged, is listed the same way: the
prompt micro-batch (Q4-T2-H11-UB64) and the units run at once (Q4-T2-J4-H11,
four units on a four-slot server; run_eval widens each unit's wall by the
contention scale so a unit's tokens stay the same: docs/MODEL_CAMPAIGN.md,
"T_j2, read before its result") and a request field rewritten in front of
the server (Q4-T2-J4-T10-H11, temperature 1.0 through a proxy) or the chat
template's reasoning effort set on the server (Q4-T2-J4-REX-H11,
--reasoning-effort xhigh): wave-2 arms, which count as a change only past
their wave's bar and a confirming repeat). Such a serving repeat names what
it changed with "serving_change" (--add --serving-change): it is not the same
setup, so it never enters the setup's mean (same_setup_runs).

BUDGET READINGS. A run that repeats another run's configuration with a
larger per-unit budget (more wall, or more turns and wall: the `_w8` and
`_x2` arms, docs/MODEL_CAMPAIGN.md section 7b; or a larger per-turn token
cap: the `_c32` and `_c16` arms, a controller decision of 2026-12-17, and
the wave-2 `Q4J_rb`, whose 16,384 cap comes with a server thinking budget
of 8,192; or a
bundle that includes any of these: the `_loose` arms) names that run with
"budget_of". It is listed and scored with every run, and never chosen as the
best row: the board ranks every model at one budget, and a row measured with
four times the wall is read against its own base, not against another
model's base row. A budget reading may say what its budget is with
"budget" (one plain line, e.g. "four times the unit wall; turns and the
8,192-token per-turn cap unchanged"), which the highest-reading block prints.

EXPECTED SOLVE RATE (2026-12-24, docs/reports/SOLVE_RATE_PLAN-2026-12-21.md
section 3). A ranked row is one run, and the best of several. board.json
"solve_rate" records, per model (one entry per weights, keyed to the ranked
setup's run), a campaign that reran the units whose outcome varies with k
seeds: the fixed units' pass/fail counts, one P/F/- string per repeated unit,
the recipe, the seeds, the report and the stated headline. solve_rate_stats()
computes E = fixed passes + the sum of per-unit pass rates, the 90% range
E +/- t(0.95, k-1) * sd / sqrt(k) (sd = max(sample SD of the per-repeat totals,
a Jeffreys floor), clipped to what the fixed units allow), pass^k and pass@k;
solve_rate_problems() refuses an entry whose inputs do not reproduce its
headline. The <!-- v5-solve-rate --> block (HANDBOOK.md, docs/RESULTS.md) prints
it beside each ranked model's row, with the platform the row ran on (from its
host: "DGX Spark pair" or "RTX 5090"). An entry may name its "platform" (it
must agree with the row's), its "exclusions" (integrity exclusions files of the
repository) and its "files", the repeats' result files under
evals/solve_rate/results/ (each must exist; tests/test_solve_rate_import.py
rebuilds the entry from them with evals/solve_rate/board_import.py, the one
command that makes an entry). board.json "solve_rate_pending" lists the models
whose campaign is "running" or "queued" (run, state, since, note): the block
prints that state in place of "not measured yet", never a figure. A boarded
entry's seed average is its model's rank estimate (THE RANK ESTIMATE, Max
2026-12-27); a pending one changes nothing until it is boarded.

AVERAGE SCORE OVER THE SEEDS (2026-12-27, Max). For a model with a "solve_rate"
entry, the board leads with its average over the k seeded runs: Avg SCORE is the
mean of the k per-seed SCOREs, Avg passed is E. Seed r's 71-unit outcome is the
repeated units' r-th letter (a "-" imputed at the unit's pass rate s/n, as E
does, scored as a pass probability by scoring.compute_solve_breadth) and the
fixed units' fixed outcome: the entry's run's, or where that row has no
observation (an integrity exclusion, a lost unit) the outcome its sibling rows
agree on (plan section 2.3; the siblings of the frozen sets file,
solve_rate_fixed_rows). solve_rate_seed_scores() refuses an entry whose fixed
outcomes do not give its fixed pass and fail counts. The SCORE of a
seed is the board's own (compute_solve_breadth, lang_multi_only). The figures
carry the circled digit of k (⑤ for 5, seed_symbol()), explained under every
table that prints them (seed_avg_legend). Since 2026-12-27 it is the model's
rank estimate: the rank and the tier come from it (THE RANK ESTIMATE).

HIGHEST MEASURED READING (2026-12-17). Ranking stays at one budget, but a
model's highest reading at any budget is a fact worth seeing: the
<!-- v5-highest --> block (HANDBOOK.md and docs/RESULTS.md) lists, for every
ranked (model, weights), its ranked row next to its highest-SCORE row among
ALL its listed rows (budget readings and seed or serving replicates included;
the same SCORE, then passes, then earlier date order as the ranked row), with
the highest row's budget stated plainly. It never changes a rank. See
highest_per_model().

MODEL-SPECIFIC SETTINGS (Max's rule, 2026-12-18). The board ranks only
harness settings that work on every model served (Qwen4, Inkling on Basalt,
DeepSeek, GLM). A run whose setting depends on one model or engine (a
mechanism that some served engine does not honour, or one that is unproven on
any of them) carries "model_specific": one plain line naming the setting and
the evidence. It is listed and scored with every run and never chosen as the
ranked row; the board prints it beside its model's ranked row as a one-model
reading (one_model_readings()), and the highest-reading block leaves it out.
Like a replicate or a budget reading, it is never a shipped default. The tag
is evidence-based and added row by row: a setting not yet tagged has not
been judged by it (docs/MODEL_CAMPAIGN.md, "Board rules").

FOREIGN-HARNESS ROWS (2026-12-19). A run driven by an outside agent harness
(evals/xharness: mini-swe-agent, OpenCode, omp), graded by run_eval's own
setup and validators, carries "foreign_harness": one plain line naming the
harness, its version and mode. It is a reference reading of the same weights
under another scaffold: listed and scored with every run, never chosen as the
ranked row, left out of the highest-reading block and never printed beside
the ranked row, never a shipped default. The results header marks such a file
(harness.reference_row / harness.never_ranked, evals/xharness/drive.py), and
build() refuses a file so marked whose run is not tagged, or a tagged run
whose file is not marked. A foreign-harness row is its own kind: never also
a seed replicate, a budget reading, a model-specific row or a reference ledger.
A file drive.py marked "unsealed" (--no-seal, tests only) is never listed:
build() refuses it. A file whose header lacks the grader's era
(harness.era, stamped since 2026-12-26) or ran under a Landlock seal without
signal scoping (harness.seal_signals_scoped false, ABI < 6) is listed, with
a WARN line from --check and --write (foreign_harness_warnings()).

SHIPPED DEFAULTS. The board ranks by the rank estimate; which row a platform SHIPS as its
default is a separate, human decision, recorded in board.json "defaults": one
entry per platform naming the run whose model, weights and agent setup that
platform serves by default, since when, the decision that made it so, and the
previous defaults ("previous", newest first). It is the one source of truth the
docs and the website read for "the rig's default" (never the rank, never a
hand-kept name). defaults_problems() checks every entry names a board run
that is not a reference, a seed replicate or a budget reading, once per
platform, with ISO dates in order; render_defaults() writes the <!-- v5-defaults --> block of
docs/RESULTS.md.

A TIE GOES TO THE SHIPPED DEFAULT (Max's decision, 2026-12-20; a statistical
tie since 2026-12-27). Inside a tier (CONFIDENCE TIERS: rows the board cannot
tell apart), the row a platform currently ships as its default (the "run" of a
board.json "defaults" entry) is listed above the rows of its own platform in
that tier (default_ties: it takes the first place those rows hold; they keep
their order below it; "default_tie" marks a default the rule moved). Rows of
another platform keep their places: a default is its platform's choice, and a
Spark model and an RTX 5090 model are never a tie for it to decide. It never
moves a default out of its tier, never chooses a model's ranked row, and never
ranks a replicate, a budget reading, a model-specific row or a foreign-harness
row. Before 2026-12-27 it decided exact ties of SCORE and passes only; its
first use was DS1214D-T2-H11-CACHE-V141 against DS-T2, both 65/71 and SCORE
94.9 (docs/reports/DECISIONS-2026-12-20.md). On the estimate it keeps
DS1214D (seed average 91.5) first of tier 1, above DS1214 (93.2, 1 run) and
DS-T2 (92.3, mean of 2), and Qwen4 (76.1) above Qwen3.8 (78.5) in tier 2.

The board is generated between markers in HANDBOOK.md and docs/RESULTS.md
(<!-- v5-board:start --> / <!-- v5-board:end -->), with the expected solve rate
beside it (<!-- v5-solve-rate:start --> / <!-- v5-solve-rate:end -->); docs/RESULTS.md also holds
every run of every model (<!-- v5-runs:start --> / <!-- v5-runs:end -->),
each run's token usage (<!-- v5-tokens:start --> / <!-- v5-tokens:end -->), its
efficiency (<!-- v5-efficiency:start --> / <!-- v5-efficiency:end -->) and
the weights behind them (<!-- v5-weights:start --> / <!-- v5-weights:end -->).
Appendix A of docs/reports/HARNESS_ABLATION_STUDY-2026-12-11.md lists every row
on the board in board order (<!-- v5-study-rows:start --> / <!-- v5-study-rows:end -->):
it had been hand-kept and fell behind the LANG fix of 2026-12-21 (review C05-1).

TOKENS. Each result row carries the runner's usage sums (tokens_prompt,
tokens_completion): the server's `usage` added up over every request of the
unit (agents/runner.py). A run's totals are summed over the board's merged rows
(a superseded infrastructure attempt is not counted); a row with no usage
(wall-killed before the partial-stats sidecar of 2026-11-18, or a reference
ledger) is counted as missing, and a wall-killed row with the sidecar
(stats_partial) is counted to its last reply. See token_stats().

EFFICIENCY. Per solved question, tokens_completion / elapsed_seconds: the tokens
the model generated for it over the seconds it took to finish it, in tok/s,
reported as the median over the solved questions with its interquartile range:
{n, p25, median, p75} for the tok/s, the generated tokens and the seconds per
solved question, plus tok/s over every measured unit. Shown as "median
(p25–p75)" (a column of the board, runs and defaults blocks, and the
v5-efficiency block); the IQR is N/A when n < 2. See efficiency_stats() and
evals/README.md "Efficiency".

Usage:
  python3 evals/v5_board.py              # print the board (markdown)
  python3 evals/v5_board.py --json       # per-model and per-run numbers
  python3 evals/v5_board.py --write      # regenerate the blocks in the docs
  python3 evals/v5_board.py --check      # exit 1 if a doc's block is stale (CI)

  # a new configuration (e.g. a campaign arm that just finished): copies the
  # files into evals/boards/v5/, records the run in board.json, rewrites docs
  # --weights-id names its weights.json entry (add the entry first for new weights)
  python3 evals/v5_board.py --add GLM-E --model GLM-5.3-Flash \\
      --weights-id glm53f-mia-exl3-4bpw-tf-ablit \\
      --config "thinking on, runner v3, ..." [--campaign-arm "v5-harness E"] \\
      evals/results/eval-<slug>-<ts>.json [repair files...]
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import filecmp
import hashlib
import json
import math
import os
import random
import re
import shutil
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

EVALS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(EVALS_DIR)
sys.path.insert(0, EVALS_DIR)

import campaign  # noqa: E402  (infra_reason / load_rows / load_ledger: one definition of "lost")
import scoring   # noqa: E402  (compute_solve_breadth, ineligibility_reasons)
import privacy_scan  # noqa: E402  (no account, tailnet or address in a board file)

BOARD_DIR = os.path.join(EVALS_DIR, "boards", "v5")
BOARD_FILE = os.path.join(BOARD_DIR, "board.json")
# Units withheld from a run's score (an integrity review, a contaminated
# run) and validator notes shown without adjusting anything. Data, not code:
# an integrity scan's verdicts are applied by editing this file + --write.
EXCLUSIONS_FILE = os.path.join(BOARD_DIR, "exclusions.json")
# Context overflow verdicts for the server_error rows of every committed result
# file (module docstring, CONTEXT OVERFLOW IS A MODEL LOSS).
OVERFLOW_FILE = os.path.join(BOARD_DIR, "overflow.json")
VOIDED_FILE = os.path.join(BOARD_DIR, "voided.json")
DIAGNOSTICS_DIR = os.path.join(BOARD_DIR, "diagnostics")
OVERFLOW_REASON = "context_overflow"
OVERFLOW_VERDICTS = ("overflow", "not_overflow", "undetermined")
# Infra labels that can hide a session that ended on an overflow: the runner
# counts an overflow it does not recognise as an API error, and run_eval turns
# a failed row whose run ended on API errors into server_error.
OVERFLOW_AUDITED = frozenset({"server_error"})
# Every serving engine's wording for a request that does not fit the window,
# plus the runner's own stop. agents/runner.py's _CTX_OVERFLOW_RE (era-hashed)
# lacks Basalt's; this one is the audit's and the board's.
OVERFLOW_RE = re.compile(
    r"exceed_context_size|exceeds the available context size|"            # llama.cpp
    r"larger than the max context size|context size has been exceeded|"   # llama.cpp, older
    r"context shift is disabled|"
    r"maximum context length is \d|"                                      # vLLM, TensorFold MLX
    r"-token (?:context window|safe cache capacity)|"                     # TensorFold CUDA
    r"server's context window is \d|"                                     # TensorFold MLX
    r"exceeds the context window|"                                        # Basalt
    r"context_overflow_unrecoverable|context overflow \(nothing left to compact\)",  # the runner
    re.IGNORECASE)
# Row fields that may carry an error's text (none do before the next era; the
# proposal in docs/HARNESS_NOTES.md adds them).
OVERFLOW_TEXT_FIELDS = ("stop_reason", "last_api_error", "api_error_sample")
# The exact weights behind each run (board.json "weights_id" -> an entry here).
WEIGHTS_FILE = os.path.join(BOARD_DIR, "weights.json")
MANIFEST = os.path.join(EVALS_DIR, "suites", "v5.json")

# Docs that hold a generated block, and the path prefix from that doc to the
# repo root (for links to the result files).
STUDY = os.path.join("docs", "reports", "HARNESS_ABLATION_STUDY-2026-12-11.md")
DOCS = {"HANDBOOK.md": "", os.path.join("docs", "RESULTS.md"): "../", STUDY: "../../"}
BLOCKS = {"v5-board": "board", "v5-solve-rate": "solve_rate", "v5-highest": "highest", "v5-runs": "runs", "v5-tokens": "tokens",
          "v5-efficiency": "efficiency", "v5-weights": "weights", "v5-defaults": "defaults",
          "v5-study-rows": "study_rows", "v5-machine-order": "machine_order"}
# Where a weights cell links when the weights have no Hub revision (the
# generated "Weights used" block), relative to the repo root.
WEIGHTS_ANCHOR = "docs/RESULTS.md#weights-used"

LANGS = (("python", "Py"), ("go", "Go"), ("c", "C"), ("cpp", "C++"),
         ("rust", "Rust"), ("zig", "Zig"), ("shell", "Sh"))


# --- inputs ---------------------------------------------------------------------------

def load_manifest(path: str = MANIFEST) -> dict:
    """{unit id: {base, lang, difficulty, k}} for the scored units of v5."""
    with open(path) as f:
        man = json.load(f)
    units = [u for u in man["units"] if u.get("role", "scored") == "scored"]
    k = Counter(u["task"] for u in units)
    known = {lang for lang, _ in LANGS}
    for u in units:
        if u["lang"] not in known:
            raise ValueError(f"unit {u['id']}: language {u['lang']!r} is not in v5_board.LANGS "
                             f"({', '.join(sorted(known))}): add its column label there")
    # run_eval records the one xl unit as "hard"; the scorer's weights have no xl.
    return {u["id"]: {"base": f"task-{u['task']}", "lang": u["lang"],
                      "difficulty": "hard" if u["tier"] == "xl" else u["tier"],
                      "k": k[u["task"]]} for u in units}


def load_board(path: str = BOARD_FILE) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# --- weights ---------------------------------------------------------------------------

WEIGHTS_REQUIRED = ("model", "label", "repo", "revision", "revision_kind", "format", "bpw",
                    "variant", "abliterated", "engine", "engine_version", "drafter",
                    "kv_dtype", "hosts", "evidence")
REVISION_KINDS = ("hub", "local", "hosted", "file-sha256")
_SHA = re.compile(r"^[0-9a-f]{40}$")


def load_weights(path: str = WEIGHTS_FILE) -> dict:
    """{weights id: entry}; an absent file is an empty registry (every run then fails
    validation, which names the missing file's entries)."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("weights") or {}


# A weights entry's optional "servings" (review U036-4): {board run id: one record of
# these keys}, the structured serving of each run of the entry. Serving belongs to a
# run, not to the weights: one pack served on recipe v1.4.1 and later on v1.6.1, or on
# two Sparks and later on four, is one entry with a record per run. The prose
# engine_version / image / recipe / evidence stay as the evidence behind the records.
SERVING_KEYS = ("recipe_commit", "recipe_tag", "image_tag", "engine_commit", "patches", "ranks")
_COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


def servings_problems(board: dict, weights: dict) -> list[str]:
    """Why an entry's "servings" is not usable ([] = fine). An entry that has the
    map needs one record for EVERY board run naming it, and a record for nothing
    else; each record has SERVING_KEYS, commits as hex (or null when no record
    names one), patches as an integer >= 0 (the patches applied on top of
    engine_commit) and ranks as a positive integer."""
    bad = []
    for wid, w in weights.items():
        if "servings" not in w:
            continue
        sv = w["servings"]
        if not isinstance(sv, dict):
            bad.append(f"weights {wid}: servings must be {{run id: record}}")
            continue
        runs = [r["id"] for r in board.get("runs", []) if r.get("weights_id") == wid]
        for rid in runs:
            if rid not in sv:
                bad.append(f"weights {wid}: no serving record for run {rid} (an entry with servings "
                           "records every run that names it)")
        for rid, rec in sv.items():
            where = f"weights {wid}: serving {rid}"
            if rid not in runs:
                bad.append(f"{where} is not a board run of these weights")
            if not isinstance(rec, dict):
                bad.append(f"{where}: a record must be an object")
                continue
            missing = [k for k in SERVING_KEYS if k not in rec]
            if missing:
                bad.append(f"{where}: missing {', '.join(missing)}")
                continue
            for k in ("recipe_commit", "engine_commit"):
                if rec[k] is not None and not _COMMIT.match(str(rec[k])):
                    bad.append(f"{where}: {k} must be a hex commit (7 to 40) or null")
            for k in ("recipe_tag", "image_tag"):
                if rec[k] is not None and not (isinstance(rec[k], str) and rec[k].strip()):
                    bad.append(f"{where}: {k} must be a non-empty string or null")
            for k, lo in (("patches", 0), ("ranks", 1)):
                v = rec[k]
                if not (isinstance(v, int) and not isinstance(v, bool) and v >= lo):
                    bad.append(f"{where}: {k} must be an integer >= {lo}")
    return bad


def weights_problems(board: dict, weights: dict) -> list[str]:
    """Why the registry or a run's weights_id is not usable ([] = fine)."""
    bad = []
    for wid, w in weights.items():
        missing = [k for k in WEIGHTS_REQUIRED if k not in w]
        if missing:
            bad.append(f"weights {wid}: missing {', '.join(missing)}")
            continue
        kind = w["revision_kind"]
        if kind not in REVISION_KINDS:
            bad.append(f"weights {wid}: revision_kind {kind!r} is not one of {', '.join(REVISION_KINDS)}")
        if kind == "hub" and not (isinstance(w["repo"], str) and "/" in w["repo"]
                                  and _SHA.match(str(w["revision"]))):
            bad.append(f"weights {wid}: a hub entry needs a repo id and a full 40-hex revision")
        if kind == "local" and not (w.get("local_id") and w["repo"] is None
                                    and _SHA.match(str(w["revision"]))):
            bad.append(f"weights {wid}: a local pack needs repo null, a local_id and its 40-hex local revision")
        if kind == "file-sha256" and not re.match(r"^[0-9a-f]{64}$", str(w.get("file_sha256"))):
            bad.append(f"weights {wid}: a file-pinned entry needs file and file_sha256")
        if "file" in w and not (re.match(r"^[0-9a-f]{64}$", str(w.get("file_sha256")))
                                and isinstance(w.get("file_bytes"), int) and not isinstance(w["file_bytes"], bool)
                                and w["file_bytes"] > 0):
            # a named file is pinned by its hash AND its size (2026-12-25: one entry had lost its size)
            bad.append(f"weights {wid}: a named file needs file_sha256 (64 hex) and file_bytes (its size)")
        if kind == "file-sha256" and not w["repo"] and not (w.get("derived_from") or {}).get("repo"):
            bad.append(f"weights {wid}: a locally built file (repo null) needs derived_from: what it was built from")
        if not isinstance(w["abliterated"], bool):
            bad.append(f"weights {wid}: abliterated must be true or false")
        if w["bpw"] is not None and not isinstance(w["bpw"], (int, float)):
            bad.append(f"weights {wid}: bpw must be a number or null")
    labels: dict = {}
    for wid, w in weights.items():
        key = (w.get("model"), w.get("label"))
        if key in labels:
            bad.append(f"weights {wid} and {labels[key]}: one model, one label: two variants need two labels")
        labels[key] = wid
    shown: dict = {}
    for wid, w in weights.items():
        if "display" not in w:
            continue
        if not (isinstance(w["display"], str) and w["display"].strip()):
            bad.append(f"weights {wid}: display must be a non-empty name")
        elif shown.setdefault(w["display"], w.get("model")) != w.get("model"):
            bad.append(f"weights {wid}: display {w['display']!r} already names another model")
    for r in board.get("runs", []):
        wid = r.get("weights_id")
        if not wid:
            bad.append(f"run {r['id']}: no weights_id (name its weights.json entry)")
        elif wid not in weights:
            bad.append(f"run {r['id']}: weights_id {wid!r} is not in weights.json")
        elif weights[wid].get("model") != r["model"]:
            bad.append(f"run {r['id']}: weights {wid} belong to {weights[wid].get('model')!r}, not {r['model']!r}")
    bad += servings_problems(board, weights)
    ids = {r["id"]: r for r in board.get("runs", [])}
    for r in board.get("runs", []):
        rep = r.get("replicate_of")
        if rep is None:
            continue
        base = ids.get(rep)
        if base is None or rep == r["id"]:
            bad.append(f"run {r['id']}: replicate_of {rep!r} is not another board run")
        elif (base["model"], base.get("weights_id")) != (r["model"], r.get("weights_id")):
            bad.append(f"run {r['id']}: a seed replicate needs the same model and weights as {rep}")
        elif base.get("replicate_of"):
            bad.append(f"run {r['id']}: replicate_of names {rep}, itself a replicate: name the original")
    for r in board.get("runs", []):
        bud = r.get("budget_of")
        if bud is None:
            continue
        base = ids.get(bud)
        if r.get("replicate_of"):
            bad.append(f"run {r['id']}: a run is a seed replicate or a budget reading, not both")
        elif base is None or bud == r["id"]:
            bad.append(f"run {r['id']}: budget_of {bud!r} is not another board run")
        elif (base["model"], base.get("weights_id")) != (r["model"], r.get("weights_id")):
            bad.append(f"run {r['id']}: a budget reading needs the same model and weights as {bud}")
        elif base.get("replicate_of") or base.get("budget_of"):
            bad.append(f"run {r['id']}: budget_of names {bud}, itself a replicate or a budget reading: name the base run")
    for r in board.get("runs", []):
        if "serving_change" not in r:
            continue
        if not r.get("replicate_of"):
            bad.append(f"run {r['id']}: \"serving_change\" describes how a repeat was served differently; "
                       "the run has no replicate_of")
        elif not (isinstance(r["serving_change"], str) and r["serving_change"].strip()):
            bad.append(f"run {r['id']}: serving_change must be a non-empty line")
    for r in board.get("runs", []):
        if "budget" not in r:
            continue
        if not r.get("budget_of"):
            bad.append(f"run {r['id']}: \"budget\" describes a budget reading's budget; the run has no budget_of")
        elif not (isinstance(r["budget"], str) and r["budget"].strip()):
            bad.append(f"run {r['id']}: budget must be a non-empty line")
    return bad


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_REQUIRED = ("platform", "label", "run", "agent_profile", "since", "decision")


def defaults_problems(board: dict, root: str = REPO_ROOT) -> list[str]:
    """Why board.json "defaults" is not usable ([] = fine). Module docstring, SHIPPED DEFAULTS.
    The path part of "decision" (before '#') must be a file under `root`."""
    bad = []
    ids = {r["id"]: r for r in board.get("runs", [])}
    seen = set()

    def usable(where: str, rid) -> None:
        r = ids.get(rid)
        if r is None:
            bad.append(f"{where}: run {rid!r} is not a board run")
        elif r.get("reference"):
            bad.append(f"{where}: run {rid} is a reference ledger, never a shipped default")
        elif r.get("replicate_of"):
            bad.append(f"{where}: run {rid} is a seed replicate; name the run it replicates ({r['replicate_of']})")
        elif r.get("budget_of"):
            bad.append(f"{where}: run {rid} is a budget reading; name its base run ({r['budget_of']})")
        elif r.get("model_specific"):
            bad.append(f"{where}: run {rid} has a model-specific setting; never a shipped default")
        elif r.get("foreign_harness"):
            bad.append(f"{where}: run {rid} ran under a foreign harness; never a shipped default")

    for i, d in enumerate(board.get("defaults", [])):
        where = f"defaults[{i}]"
        missing = [k for k in DEFAULT_REQUIRED if not d.get(k)]
        if missing:
            bad.append(f"{where}: missing {', '.join(missing)}")
            continue
        where = f"default {d['platform']}"
        if d["platform"] in seen:
            bad.append(f"{where}: two defaults for one platform")
        seen.add(d["platform"])
        usable(where, d["run"])
        if not _DATE.match(str(d["since"])):
            bad.append(f"{where}: since {d['since']!r} is not YYYY-MM-DD")
        doc = str(d["decision"]).split("#", 1)[0]
        if not doc or os.path.isabs(doc) or not os.path.isfile(os.path.join(root, doc)):
            bad.append(f"{where}: decision {d['decision']!r} does not name a file of the repository")
        for j, p in enumerate(d.get("previous", [])):
            pw = f"{where} previous[{j}]"
            usable(pw, p.get("run"))
            if not p.get("agent_profile"):   # render_defaults() prints it
                bad.append(f"{pw}: missing agent_profile")
            if p.get("run") == d["run"]:
                bad.append(f"{pw}: the previous default is the current one")
            if not (_DATE.match(str(p.get("from", ""))) and _DATE.match(str(p.get("until", "")))):
                bad.append(f"{pw}: from / until must be YYYY-MM-DD")
            elif not p["from"] <= p["until"] <= d["since"]:
                bad.append(f"{pw}: dates out of order (from {p['from']}, until {p['until']}, current since {d['since']})")
    return bad


def model_specific_problems(board: dict) -> list[str]:
    """Why a run's "model_specific" tag is not usable ([] = fine): it must be one
    non-empty line, and a reference ledger is never tagged. Module docstring,
    MODEL-SPECIFIC SETTINGS."""
    bad = []
    for r in board.get("runs", []):
        if "model_specific" not in r:
            continue
        v = r["model_specific"]
        if not isinstance(v, str) or not v.strip() or "\n" in v:
            bad.append(f"run {r.get('id')}: model_specific must be one non-empty line")
        elif r.get("reference"):
            bad.append(f"run {r.get('id')}: a reference ledger is never tagged model_specific")
    return bad


def foreign_harness_problems(board: dict) -> list[str]:
    """Why a run's "foreign_harness" tag is not usable ([] = fine): one
    non-empty line, on a run that is no other kind of listed row. Module
    docstring, FOREIGN-HARNESS ROWS (the header check is in score_run)."""
    bad = []
    for r in board.get("runs", []):
        if "foreign_harness" not in r:
            continue
        v = r["foreign_harness"]
        if not isinstance(v, str) or not v.strip() or "\n" in v:
            bad.append(f"run {r.get('id')}: foreign_harness must be one non-empty line")
        others = [k for k in ("reference", "replicate_of", "budget_of", "model_specific") if r.get(k)]
        if others:
            bad.append(f"run {r.get('id')}: a foreign-harness row is never also {', '.join(others)}")
    return bad


def foreign_harness_warnings(board: dict, base_dir: str = BOARD_DIR) -> list[str]:
    """What a listed foreign-harness file's header leaves unproven (module
    docstring, FOREIGN-HARNESS ROWS): no grader era (harness.era, written by
    drive.py since 2026-12-26), or a Linux seal below Landlock ABI 6 (signals
    to the driver not scoped). Warnings, never refusals: one line per file."""
    out = []
    for r in board.get("runs", []):
        if not r.get("foreign_harness"):
            continue
        for f in r.get("files", []):
            try:
                with open(os.path.join(base_dir, f), encoding="utf-8") as fh:
                    hx = json.load(fh).get("harness") or {}
            except (OSError, ValueError):
                continue          # score_run reports an unreadable file
            if not isinstance(hx, dict):
                continue
            if not hx.get("era"):
                out.append(f"run {r.get('id')}: {f}: no harness.era in the header (the grader's "
                           "era is unrecorded; made before drive.py stamped it)")
            if hx.get("seal_signals_scoped") is False:
                out.append(f"run {r.get('id')}: {f}: Landlock seal below ABI 6 (signals and "
                           "abstract unix sockets to the driver not scoped)")
    return out


# --- solve rate (docs/reports/SOLVE_RATE_PLAN-2026-12-21.md, section 3) -----------------

# t(0.95, df): the one-sided 95% quantile of Student's t, for a two-sided 90% range
# over k repeats (df = k - 1). The stdlib has no t distribution; k outside this table
# is refused by solve_rate_problems().
T95 = {1: 6.314, 2: 2.920, 3: 2.353, 4: 2.132, 5: 2.015, 6: 1.943, 7: 1.895, 8: 1.860, 9: 1.833}
SOLVE_RATE_REQUIRED = ("run", "date", "k", "seeds", "fixed", "repeats", "recipe", "report", "headline")
SOLVE_RATE_RESULTS_DIR = os.path.join(EVALS_DIR, "solve_rate", "results")
# The frozen uncertain sets (evals/solve_rate/select_sets.py): each model's sibling rows, whose agreed
# outcome is a fixed unit's outcome (the seed average reads it, solve_rate_fixed_rows).
SOLVE_RATE_SETS_FILE = os.path.join(EVALS_DIR, "solve_rate", "sets-2026-12-21.json")
# The platform of a ranked row, from its host (board.json "defaults" uses the same keys).
SOLVE_RATE_PLATFORMS = {"spark-pair": "DGX Spark pair", "rtx5090": "RTX 5090"}
SOLVE_RATE_STATES = {"running": "measuring now", "queued": "queued"}


# The machines a run was served on, as data (review U035-7): board.json runs[].hosts =
# {"class": one of HOST_CLASSES, "count": how many of them}. The host line stays prose.
# A row whose results header is dated HOSTS_REQUIRED_FROM or later must carry it
# (build() refuses it otherwise): four Sparks arrive that day, and a row on four
# Sparks must be told apart from a pair row by data, not by reading its host line.
# Older rows without it read it from the host line (run_hosts).
HOST_CLASSES = {"dgx-spark": "DGX Spark", "rtx5090": "RTX 5090"}
HOSTS_REQUIRED_FROM = "2026-12-26"


def run_hosts(run: dict) -> dict | None:
    """A run's {"class", "count"}: its board.json "hosts", else read from the
    host line of the rows boarded before the field existed ("DGX Spark pair..."
    is 2 DGX Sparks, "...RTX 5090..." one RTX 5090); None for any other host
    (the reference ledger)."""
    h = run.get("hosts")
    if isinstance(h, dict):
        return {"class": h.get("class"), "count": h.get("count")}
    host = run.get("host") or ""
    if host.startswith("DGX Spark pair"):
        return {"class": "dgx-spark", "count": 2}
    if "RTX 5090" in host:
        return {"class": "rtx5090", "count": 1}
    return None


def platform_of(run: dict) -> str | None:
    """"spark-pair" (2 DGX Sparks) or "rtx5090" (one RTX 5090) from a run's
    hosts, None for any other host. A row on another count (four Sparks) has no
    platform key yet: which key a four-Spark platform gets ("spark-quad" beside
    "spark-pair", or a replacement) is Max's decision (docs/TODO.md), so such a
    row never enters a platform's defaults or solve rate until it is made."""
    h = run_hosts(run) or {}
    if h.get("class") == "dgx-spark" and h.get("count") == 2:
        return "spark-pair"
    if h.get("class") == "rtx5090" and h.get("count") == 1:
        return "rtx5090"
    return None


def host_label(run: dict) -> str | None:
    """The hosts in words: the platform's name ("DGX Spark pair", "RTX 5090"),
    else "4× DGX Spark"; None when the run names no hosts (the reference)."""
    p = platform_of(run)
    if p:
        return SOLVE_RATE_PLATFORMS[p]
    h = run_hosts(run)
    if not h or h.get("class") not in HOST_CLASSES:
        return None
    return f"{h['count']}× {HOST_CLASSES[h['class']]}"


def hosts_problems(board: dict) -> list[str]:
    """Why a run's "hosts" is not usable ([] = fine): {class, count} with a known
    class and a positive count, never contradicting the host line. Whether a
    row must carry it is its date's question (build(), HOSTS_REQUIRED_FROM)."""
    bad = []
    for r in board.get("runs", []):
        where = f"run {r.get('id')}"
        if "hosts" not in r:
            continue
        h = r["hosts"]
        if not (isinstance(h, dict) and set(h) == {"class", "count"}):
            bad.append(f"{where}: hosts must be {{\"class\", \"count\"}}")
            continue
        if h["class"] not in HOST_CLASSES:
            bad.append(f"{where}: hosts class {h['class']!r} is not one of {', '.join(HOST_CLASSES)}")
        if not (isinstance(h["count"], int) and not isinstance(h["count"], bool) and h["count"] > 0):
            bad.append(f"{where}: hosts count must be a positive integer")
        legacy = run_hosts({"host": r.get("host")})
        if legacy and legacy != {"class": h["class"], "count": h["count"]}:
            bad.append(f"{where}: hosts {h['class']} x{h['count']} contradicts its host line "
                       f"({legacy['class']} x{legacy['count']}): fix one of them")
    return bad
_OUTCOME = {"P": 1, "F": 0}       # "-": a repeat that has no valid outcome for the unit


def solve_rate_stats(entry: dict) -> dict:
    """The headline numbers of one solve-rate campaign, computed from its inputs
    (plan section 3): E, the 90% range, pass^k, pass@k, the single-run totals.

    entry["fixed"] = {"pass": n, "fail": m}: the units not repeated, at their
    fixed outcome; entry["repeats"] = {unit: "PPFPP"}: one letter per repeat in
    seed order, P pass, F fail, - no valid outcome (imputed with s/n in S_r)."""
    k, fixed = entry["k"], entry["fixed"]["pass"]
    s = {u: sum(_OUTCOME.get(c, 0) for c in x) for u, x in entry["repeats"].items()}
    n = {u: sum(c in _OUTCOME for c in x) for u, x in entry["repeats"].items()}
    rate = {u: s[u] / n[u] for u in s}
    e = fixed + sum(rate.values())
    totals = [sum(_OUTCOME[x[r]] if x[r] in _OUTCOME else rate[u] for u, x in entry["repeats"].items())
              for r in range(k)]
    mean = sum(totals) / k
    sample_sd = math.sqrt(sum((t - mean) ** 2 for t in totals) / (k - 1))
    floor = math.sqrt(sum(((s[u] + 0.5) / (n[u] + 1)) * (1 - (s[u] + 0.5) / (n[u] + 1)) for u in s))
    sd = max(sample_sd, floor)
    half = T95[k - 1] * sd / math.sqrt(k)
    lo_clip, hi_clip = fixed, fixed + len(s)
    units = fixed + entry["fixed"]["fail"] + len(s)
    return {"units": units, "k": k, "e": e, "lo": max(lo_clip, e - half), "hi": min(hi_clip, e + half),
            "sd": sd, "sd_sample": sample_sd, "sd_floor": floor,
            "pass_all": fixed + sum(1 for u in s if n[u] and s[u] == n[u]),
            "pass_any": fixed + sum(1 for u in s if s[u] >= 1),
            "single_runs": [round(fixed + t, 2) for t in totals],
            "short": sorted(u for u in s if n[u] < k),          # the † units: fewer than k valid repeats
            "repeated": len(s), "fixed_pass": fixed, "fixed_fail": entry["fixed"]["fail"]}


def _r1(x: float) -> float:
    return float(Decimal(str(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def seed_symbol(k: int) -> str:
    """The mark of a k-seed average: the circled digit of k (⑤ for 5), from the
    data, never hard-coded; "(k)" past the circled numbers (1..20)."""
    return chr(0x2460 + k - 1) if 1 <= k <= 20 else f"({k})"


def seed_avg_legend(k: int, seeds: list[int]) -> str:
    """The line under a table that prints a k-seed average."""
    return (f"{seed_symbol(k)} = average of {k} seed estimates (seeds {seeds[0]}–{seeds[-1]}) of the model's setup; "
            f"a model that has one is ranked by its {k}-seed average, and its tier is computed on it.")


def load_solve_rate_sets(path: str = SOLVE_RATE_SETS_FILE) -> dict:
    """{weights id: its sibling rows} from the frozen sets file the fixed units
    were drawn from (evals/solve_rate/select_sets.py); {} without the file."""
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return {x["weights_id"]: list(x.get("siblings") or []) for x in json.load(f).get("sets", [])}


def solve_rate_fixed_rows(entry: dict, rows_of: dict) -> list[dict]:
    """The entry's run's scored rows with every unit not repeated at its fixed
    outcome, as the plan (section 2.3) and select_sets.py define it: the outcome
    the model's sibling rows observed, a row's excluded or lost unit being no
    observation. `rows_of` = {run id: (score_rows' numbers, its rows)}, the
    entry's run first, then the siblings. The run's own observed outcome is
    used; an unobserved one (an integrity exclusion, an infrastructure loss)
    takes the siblings' (each such row carries "fixed_from": the sibling).
    ValueError when the siblings disagree on such a unit or none observed it."""
    run, others = entry["run"], [x for x in rows_of if x != entry["run"]]
    seen = lambda x, u: u not in rows_of[x][0]["excluded"] and u not in rows_of[x][0]["lost"]  # noqa: E731
    out = []
    for t in rows_of[run][1]:
        u = t["id"]
        if u in entry["repeats"] or seen(run, u):
            out.append(dict(t))
            continue
        obs = {x: next(r["passed"] for r in rows_of[x][1] if r["id"] == u) for x in others if seen(x, u)}
        if not obs or len(set(obs.values())) != 1:
            raise ValueError(f"solve_rate {run}: fixed unit {u} is not observed on {run} and its sibling rows "
                             + ("never observed it" if not obs else f"disagree ({obs})"))
        x = next(iter(obs))
        out.append(dict(t, passed=obs[x], fixed_from=x))
    return out


# The anchor every seed-average mark links to: the legend line under the board.
SEED_AVG_ANCHOR = "seed-average"


def seed_avg_tooltip(x: dict) -> str:
    """The hover text of one model's seed-average mark, from that row's own
    numbers: x is a solve_rate_rows() row whose solve rate has its seed average."""
    s = x["solve_rate"]
    setup = f"the campaign based on {s['run']}"
    tie = ("; listed first of its platform in its tier, as the shipped default (a statistical tie goes to it)"
           if x.get("default_tie") else "")
    return (f"Average of {s['k']} seed estimates (seeds {s['seeds'][0]}–{s['seeds'][-1]}) of {setup}: "
            f"SCORE {s['score_avg']:.1f} (per seed " + ", ".join(f"{v:.1f}" for v in s["seed_scores"]) + "); "
            f"{s['e']:.1f} of {s['units']} passed on average (runs " + ", ".join(_num(t) for t in s["single_runs"])
            + f"). Ranked #{x['rank']}" + (f", tier {x['tier']}" if x.get("tier") else "")
            + f", by its {s['k']}-seed average{tie}. Board run: {x['passed']}/{x['units']}, SCORE {x['score']:.1f}.")


def _md_title(text: str) -> str:
    """Text made safe inside a Markdown link title in a table cell: no quote
    ends it, no pipe splits the cell, no line break."""
    return (text.replace("\\", "\\\\").replace('"', '\\"').replace("|", "\\|")
            .replace("\n", " ").replace("\r", " "))


def seed_mark(symbol: str, tooltip: str) -> str:
    """The seed-average mark as a Markdown link to the legend, its title the tooltip."""
    return f'[{symbol}](#{SEED_AVG_ANCHOR} "{_md_title(tooltip)}")'


def seed_outcome_rows(entry: dict, rows: list[dict]) -> list[list[dict]]:
    """The k seeds' 71-unit scored rows of a solve-rate campaign: seed r takes
    the repeats' r-th letter on a repeated unit (a "-" at the unit's pass
    rate s/n, a float that compute_solve_breadth scores as a pass
    probability) and the fixed outcome of `rows` on the rest. The input of
    solve_rate_seed_scores and of the tiers' draws for a seed average."""
    reps = entry["repeats"]
    rate = {u: sum(_OUTCOME.get(c, 0) for c in x) / sum(c in _OUTCOME for c in x) for u, x in reps.items()}
    return [[dict(t, passed=(bool(_OUTCOME[reps[t["id"]][r]]) if reps[t["id"]][r] in _OUTCOME
                             else rate[t["id"]]) if t["id"] in reps else bool(t["passed"]))
             for t in rows] for r in range(entry["k"])]


def solve_rate_seed_scores(entry: dict, rows: list[dict]) -> dict:
    """The k per-seed SCOREs of a solve-rate campaign and their mean (module
    docstring, AVERAGE SCORE OVER THE SEEDS). `rows` are score_rows' scored rows
    of the entry's run with every unit not repeated at its fixed outcome
    (solve_rate_fixed_rows); those must give entry["fixed"]'s pass and fail
    counts (ValueError otherwise). A
    repeated unit takes seed r's letter, a "-" its pass rate s/n (as
    solve_rate_stats imputes E). Each seed is scored by the board's own
    scoring.compute_solve_breadth; the per-seed passes sum to the single-run
    totals of solve_rate_stats."""
    k, reps = entry["k"], entry["repeats"]
    fixed = [t for t in rows if t["id"] not in reps]
    fp = sum(1 for t in fixed if t["passed"])
    if (fp, len(fixed) - fp) != (entry["fixed"]["pass"], entry["fixed"]["fail"]):
        raise ValueError(f"solve_rate {entry['run']}: the run's outcomes on the {len(fixed)} units not repeated give "
                         f"{fp} passes and {len(fixed) - fp} fails, the entry's fixed counts "
                         f"{entry['fixed']['pass']} and {entry['fixed']['fail']}: the seed average needs them to agree")
    if len(rows) != len(fixed) + len(reps) or any(u not in {t["id"] for t in rows} for u in reps):
        raise ValueError(f"solve_rate {entry['run']}: the run's rows do not cover the repeated units")
    per = []
    for r, seed_rows in enumerate(seed_outcome_rows(entry, rows)):
        solve, lang, cap = scoring.compute_solve_breadth(seed_rows, lang_multi_only=True)
        per.append({"seed": entry["seeds"][r], "score": cap, "solve": solve, "lang": lang,
                    "passed": round(sum(float(t["passed"]) for t in seed_rows), 2)})
    mean = sum(x["score"] for x in per) / k
    return {"score_avg": _r1(mean), "score_avg_exact": round(mean, 4), "per_seed": per,
            "fixed_from_siblings": {t["id"]: t["fixed_from"] for t in fixed if t.get("fixed_from")}}


def solve_rate_problems(board: dict, manifest: dict, root: str = REPO_ROOT) -> list[str]:
    """Why board.json "solve_rate" is not usable ([] = fine). Each entry must name a
    ranked-kind board run (the setup the repeats ran), cover every unit of the suite
    exactly once (fixed + repeated), give k seeds and k outcomes per unit, name a
    report file of the repository, and state a headline that its inputs reproduce
    (E and the range to one decimal, pass^k and pass@k exactly). One entry per
    weights: the board prints it beside that model's ranked row."""
    bad = []
    ids = {r["id"]: r for r in board.get("runs", [])}
    seen = set()
    for i, e in enumerate(board.get("solve_rate", [])):
        where = f"solve_rate[{i}]"
        missing = [x for x in SOLVE_RATE_REQUIRED if e.get(x) in (None, "", [], {})]
        if missing:
            bad.append(f"{where}: missing {', '.join(missing)}")
            continue
        where = f"solve_rate {e['run']}"
        r = ids.get(e["run"])
        if r is None:
            bad.append(f"{where}: not a board run")
            continue
        kinds = [x for x in ("reference", "replicate_of", "budget_of", "model_specific", "foreign_harness")
                 if r.get(x)]
        if kinds:
            bad.append(f"{where}: the run is {', '.join(kinds)}; name a ranked-kind run")
        wid = r.get("weights_id")     # a run without one is refused by weights_problems
        if wid is not None:
            if wid in seen:
                bad.append(f"{where}: two solve-rate entries for weights {wid}")
            seen.add(wid)
        if "platform" in e and e["platform"] != platform_of(r):
            bad.append(f"{where}: platform {e['platform']!r}, but the run's host is {platform_of(r)!r}")
        if e.get("model") is not None and e["model"] != r["model"]:
            bad.append(f"{where}: model {e['model']!r} is not the run's {r['model']!r}")
        for f in e.get("files") or []:
            if os.path.basename(f) != f or not os.path.isfile(os.path.join(root, "evals", "solve_rate", "results", f)):
                bad.append(f"{where}: file {f!r} is not in evals/solve_rate/results/")
        for x in e.get("exclusions") or []:
            if os.path.isabs(x) or not os.path.isfile(os.path.join(root, x)):
                bad.append(f"{where}: exclusions {x!r} does not name a file of the repository")
        k = e["k"]
        if not isinstance(k, int) or (k - 1) not in T95:
            bad.append(f"{where}: k = {k!r} is outside 2..{max(T95) + 1}")
            continue
        if len(e["seeds"]) != k or len(set(e["seeds"])) != k:
            bad.append(f"{where}: needs {k} distinct seeds, has {e['seeds']!r}")
        if not _DATE.match(str(e["date"])):
            bad.append(f"{where}: date {e['date']!r} is not YYYY-MM-DD")
        doc = str(e["report"]).split("#", 1)[0]
        if not doc or os.path.isabs(doc) or not os.path.isfile(os.path.join(root, doc)):
            bad.append(f"{where}: report {e['report']!r} does not name a file of the repository")
        unknown = sorted(u for u in e["repeats"] if u not in manifest)
        if unknown:
            bad.append(f"{where}: units not in the suite: {', '.join(unknown)}")
        for u, x in e["repeats"].items():
            if not isinstance(x, str) or len(x) != k or set(x) - set("PF-"):
                bad.append(f"{where}: {u}: {x!r} is not {k} letters of P, F or -")
            elif "-" * k == x:
                bad.append(f"{where}: {u}: no valid repeat")
        fx = e["fixed"]
        if not all(isinstance(fx.get(x), int) and fx[x] >= 0 for x in ("pass", "fail")):
            bad.append(f"{where}: fixed needs integer pass and fail counts")
            continue
        if fx["pass"] + fx["fail"] + len(e["repeats"]) != len(manifest):
            bad.append(f"{where}: fixed {fx['pass']} + {fx['fail']} and {len(e['repeats'])} repeated units "
                       f"do not make the suite's {len(manifest)}")
        if any(b for b in bad if b.startswith(where)):
            continue
        st, h = solve_rate_stats(e), e["headline"]
        want = {"e": _r1(st["e"]), "lo": _r1(st["lo"]), "hi": _r1(st["hi"]),
                "pass_all": st["pass_all"], "pass_any": st["pass_any"]}
        off = [f"{x} {h.get(x)!r} (inputs give {v!r})" for x, v in want.items() if h.get(x) != v]
        if off:
            bad.append(f"{where}: headline does not match its inputs: " + "; ".join(off))
    for i, p in enumerate(board.get("solve_rate_pending", [])):
        where = f"solve_rate_pending[{i}]"
        r = ids.get(p.get("run"))
        if r is None:
            bad.append(f"{where}: {p.get('run')!r} is not a board run")
            continue
        if p.get("state") not in SOLVE_RATE_STATES:
            bad.append(f"{where}: state {p.get('state')!r} is not one of {', '.join(SOLVE_RATE_STATES)}")
        if not _DATE.match(str(p.get("since"))):
            bad.append(f"{where}: since {p.get('since')!r} is not YYYY-MM-DD")
        wid = r.get("weights_id")
        if wid is not None:
            if wid in seen:
                bad.append(f"{where}: {p['run']} already has a solve-rate entry (or a second pending line)")
            seen.add(wid)
    return bad


def solve_rate_rows(board: dict, best: list[dict], seed_rows: dict | None = None) -> list[dict]:
    """For every ranked model, in rank order: its ranked row and its solve rate,
    or None when that model has not been measured yet. The reference ceiling has
    no solve rate (it is not a local model). Never changes a rank. With
    `seed_rows` ({run: score_rows' rows without integrity exclusions}, build()),
    a solve rate also carries its seed average (solve_rate_seed_scores)."""
    ids = {r["id"]: r for r in board.get("runs", [])}
    by_w = {ids[e["run"]]["weights_id"]: e for e in board.get("solve_rate", [])}
    pend = {ids[p["run"]]["weights_id"]: p for p in board.get("solve_rate_pending", [])}
    out = []
    rank = 0
    for r in best:
        if r["reference"]:
            continue
        rank += 1
        e = by_w.get(r["weights_id"])
        p = pend.get(r["weights_id"])
        sr = None
        if e:
            st = solve_rate_stats(e)
            sr = {"run": e["run"], "date": e["date"], "k": e["k"], "seeds": e["seeds"],
                  "recipe": e["recipe"], "arm": e.get("arm"), "report": e["report"],
                  "e": _r1(st["e"]), "lo": _r1(st["lo"]), "hi": _r1(st["hi"]),
                  "pct": _r1(100 * st["e"] / st["units"]),
                  "pass_all": st["pass_all"], "pass_any": st["pass_any"],
                  "flaky": st["pass_any"] - st["pass_all"], "sd": round(st["sd"], 2),
                  "single_runs": st["single_runs"], "repeated": st["repeated"], "files": e.get("files", []),
                  "fixed_pass": st["fixed_pass"], "fixed_fail": st["fixed_fail"], "short": st["short"],
                  "units": st["units"], "symbol": seed_symbol(e["k"])}
            if seed_rows is not None and e["run"] in seed_rows:
                avg = solve_rate_seed_scores(e, seed_rows[e["run"]])
                sr.update({"score_avg": avg["score_avg"], "score_avg_exact": avg["score_avg_exact"],
                           "seed_scores": [x["score"] for x in avg["per_seed"]], "per_seed": avg["per_seed"],
                           "passed_avg": sr["e"], "fixed_from_siblings": avg["fixed_from_siblings"]})
        out.append({"model": r["model"], "display": r["display"], "ranked": r["id"],
                    "rank": rank, "tier": r.get("tier"), "default_tie": bool(r.get("default_tie")),
                    "rank_basis": r.get("rank_basis"), "rank_score": r.get("rank_score"),
                    "rank_k": r.get("rank_k"), "rank_label": r.get("rank_label"),
                    "platform": platform_of(ids.get(r["id"], r)),
                    "passed": r["passed"], "units": r["units"], "score": r["score"], "solve_rate": sr,
                    "pending": {"state": p["state"], "since": p["since"], "run": p["run"],
                                "note": p.get("note")} if p and not sr else None})
        if sr and "score_avg" in sr:
            sr["tooltip"] = seed_avg_tooltip(out[-1])
    return out


def hub_url(w: dict) -> str | None:
    """The Hub page of the exact revision, for weights that are on the Hub."""
    if w.get("revision_kind") == "hub":
        return f"https://huggingface.co/{w['repo']}/tree/{w['revision']}"
    if w.get("revision_kind") == "file-sha256" and _SHA.match(str(w.get("revision"))):
        # A file pinned by sha256 that also names the Hub commit it was checked at.
        return f"https://huggingface.co/{w['repo']}/blob/{w['revision']}/{w['file']}"
    return None


def infra_reason(row: dict) -> str | None:
    """campaign.infra_reason, plus one case it misses: a failed row whose
    VALIDATOR could not start its interpreter ("Could not find platform
    independent libraries" in validation_output) after the agent ran. The
    agent's work was never judged, so the unit is lost, not failed (2026-11-16,
    arm B: 36_black_scholes_e and 173_taskgroup_cancel)."""
    why = campaign.infra_reason(row)
    if why or row.get("passed"):
        return why
    if campaign.INTERPRETER_STARTUP.search(row.get("validation_output") or ""):
        return "validator_interpreter"
    return None


def load_exclusions(path: str = EXCLUSIONS_FILE) -> dict:
    """{"exclusions": [{unit, run | file, reason}], "validator_notes":
    [{unit, run | file, note}]}; an absent file excludes nothing."""
    if not os.path.exists(path):
        return {"exclusions": [], "validator_notes": []}
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    return {"exclusions": d.get("exclusions") or [],
            "validator_notes": d.get("validator_notes") or []}


def applies(entry: dict, run: dict) -> bool:
    """An entry names its run by board.json id ("run") or by one of its
    files ("file"); an entry naming neither applies to every run."""
    if entry.get("run") is not None and entry["run"] != run["id"]:
        return False
    if entry.get("file") is not None and entry["file"] not in run["files"]:
        return False
    return True


def exclusions_problems(board: dict, exclusions: dict, manifest: dict) -> list[str]:
    """Why exclusions.json does not fit the board ([] = fine). An entry whose
    run id, file or unit is mistyped applies to nothing, silently, and the
    contaminated pass it was written for goes back into the score. An entry
    naming neither a run nor a file stays allowed (applies())."""
    problems = []
    ids = {r["id"] for r in board.get("runs", [])}
    files = {f for r in board.get("runs", []) for f in r.get("files", [])}
    for kind, text in (("exclusions", "reason"), ("validator_notes", "note")):
        for i, e in enumerate(exclusions.get(kind) or []):
            where = f"exclusions.json {kind}[{i}] ({e.get('run') or e.get('file') or 'every run'}, {e.get('unit')})"
            if e.get("unit") not in manifest:
                problems.append(f"{where}: unit {e.get('unit')!r} is not a scored unit of the suite")
            if e.get("run") is not None and e["run"] not in ids:
                problems.append(f"{where}: run {e['run']!r} is not a board run")
            if e.get("file") is not None and e["file"] not in files:
                problems.append(f"{where}: {e['file']!r} is a file of no board run")
            if not str(e.get(text) or "").strip():
                problems.append(f"{where}: an entry needs a {text}")
    return problems


def load_overflow(path: str = OVERFLOW_FILE) -> list[dict]:
    """overflow.json's "audit": [{file, unit, label, verdict, cause, evidence}];
    an absent file is an empty ledger."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("audit") or []


def load_voided(path: str = VOIDED_FILE) -> list[dict]:
    """voided.json's "voided": [{file, units, reason}]; an absent file voids nothing."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("voided") or []


def voided_units(voided: list[dict] | None, file: str) -> set:
    """Units of one result file (by basename) that the host invalidated."""
    base = os.path.basename(file)
    return {u for e in voided or [] if e.get("file") == base for u in e.get("units") or []}


def voided_problems(board: dict, voided: list[dict], base_dir: str = BOARD_DIR) -> list[str]:
    """Why voided.json does not fit the committed files ([] = fine)."""
    problems = []
    owner = {f: r for r in board["runs"] for f in r["files"]}
    for e in voided:
        name = e.get("file")
        if name not in owner:
            problems.append(f"voided.json names {name}, a file of no board run")
            continue
        if not (e.get("reason") or "").strip() or not e.get("units"):
            problems.append(f"voided.json {name}: an entry needs units and a reason")
            continue
        files = owner[name]["files"]
        rows = campaign.load_rows(os.path.join(base_dir, name))[1]
        later = set()
        for f in files[files.index(name) + 1:]:
            later |= set(campaign.load_rows(os.path.join(base_dir, f))[1])
        for u in e["units"]:
            if u not in rows:
                problems.append(f"voided.json {name} {u}: the file has no such row")
            elif u not in later:
                problems.append(f"voided.json {name} {u}: no later file of {owner[name]['id']} reran it")
    return problems


def overflow_verdicts(audit: list[dict] | None, file: str) -> dict:
    """{unit: entry} of the ledger's "overflow" verdicts for one result file (by basename)."""
    base = os.path.basename(file)
    return {e["unit"]: e for e in audit or []
            if e.get("file") == base and e.get("verdict") == "overflow"}


def reclassify_overflows(rows: dict, file: str, audit: list[dict] | None) -> dict:
    """rows with every ledger-confirmed overflow relabelled: reason context_overflow
    (a model fail: campaign.infra_reason and ablation.invalid_reason pass it),
    the original label kept in reason_before_overflow. A pass is left alone."""
    hits = overflow_verdicts(audit, file)
    out = dict(rows)
    for uid in hits:
        r = rows.get(uid)
        if r is None or r.get("passed") or r.get("reason") == OVERFLOW_REASON:
            continue
        out[uid] = {**r, "reason": OVERFLOW_REASON, "reason_before_overflow": r.get("reason")}
    return out


def row_overflow_text(row: dict) -> str | None:
    """The first overflow wording found in a row's own error fields, or None."""
    for k in OVERFLOW_TEXT_FIELDS:
        m = OVERFLOW_RE.search(str(row.get(k) or ""))
        if m:
            return f"{k}: {m.group(0)}"
    return None


def overflow_files(board: dict, base_dir: str = BOARD_DIR) -> dict:
    """{basename: path} of every committed run_eval result file: each board run's
    files and evals/boards/v5/diagnostics/eval-*.json (reference ledgers excluded)."""
    out = {}
    for r in board.get("runs", []):
        if r.get("reference"):
            continue
        for f in r["files"]:
            out[f] = os.path.join(base_dir, f)
    diag = os.path.join(base_dir, "diagnostics")
    if os.path.isdir(diag):
        for f in sorted(os.listdir(diag)):
            if f.startswith("eval-") and f.endswith(".json"):
                out.setdefault(f, os.path.join(diag, f))
    return out


def overflow_problems(board: dict, audit: list[dict], base_dir: str = BOARD_DIR) -> list[str]:
    """Why the overflow ledger does not cover the committed files ([] = fine):
    a server_error row with no verdict; an entry without a known verdict or
    evidence, naming no committed file or no infrastructure row; a row whose
    own text shows an overflow its verdict does not."""
    bad = []
    files = overflow_files(board, base_dir)
    seen: dict = {}
    for i, e in enumerate(audit):
        key = (e.get("file"), e.get("unit"))
        where = f"overflow.json audit[{i}] {e.get('file')} {e.get('unit')}"
        if key in seen:
            bad.append(f"{where}: a second entry for the same row")
        seen[key] = e
        if e.get("verdict") not in OVERFLOW_VERDICTS:
            bad.append(f"{where}: verdict {e.get('verdict')!r} is not one of {', '.join(OVERFLOW_VERDICTS)}")
        if not (e.get("evidence") or "").strip():
            bad.append(f"{where}: no evidence")
        if e.get("file") not in files:
            bad.append(f"{where}: not a committed result file (a board run's or diagnostics/)")
    for name, path in files.items():
        _, rows = campaign.load_rows(path)
        for uid, r in rows.items():
            label = infra_reason(r)
            e = seen.get((name, uid))
            if e is None:
                if label in OVERFLOW_AUDITED:
                    bad.append(f"{name} {uid}: a {label} row with no overflow.json verdict "
                               "(a context overflow is a model loss, 2026-11-25: audit it with "
                               "evals/audit/overflow_audit.py)")
                continue
            if not label:
                bad.append(f"{name} {uid}: overflow.json has a verdict but the row is not an "
                           "infrastructure row (stale entry)")
            elif e.get("label") and e["label"] != label:
                bad.append(f"{name} {uid}: overflow.json says label {e['label']!r}, the row is {label!r}")
            text = row_overflow_text(r)
            if text and e.get("verdict") != "overflow":
                bad.append(f"{name} {uid}: the row shows a context overflow ({text}) but its verdict "
                           f"is {e.get('verdict')!r}: reclassify it (a model loss)")
    for (name, uid), e in seen.items():
        if name in files and uid not in campaign.load_rows(files[name])[1]:
            bad.append(f"overflow.json {name} {uid}: no such unit in the file")
    return bad


REGRADE_FILE = os.path.join(BOARD_DIR, "regrades.json")


def load_regrades(path: str = REGRADE_FILE) -> list[dict]:
    """Replay evidence for changed verdicts only. Integrity exclusions always take priority."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)["entries"]


def apply_regrades(rows: dict, path: str, entries: list[dict]) -> dict:
    """Match immutable inputs before changing verdicts. Never alter usage or timing."""
    changes = [e for e in entries if e["file"] == os.path.basename(path)]
    if not changes:
        return rows
    with open(path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    updated = rows.copy()
    for e in changes:
        u = e["unit"]
        row = updated.get(u)
        if (not row or type(e["passed"]) is not bool or type(row.get("passed")) is not bool
                or row["passed"] == e["passed"]
                or infra_reason(row)
                or e["file_sha256"] != digest
                or row.get("validation_output", "").strip() != e["original_output"]
                or not re.fullmatch(r"[a-f0-9]{64}", e["source_sha256"])
                or not e["validation_output"].startswith("OK: " if e["passed"] else "FAIL: ")
                or e["verified_replays"] < 2):
            raise ValueError(f"invalid or stale regrade for {e['file']} / {u}")
        updated[u] = dict(row, passed=e["passed"], validation_output=e["validation_output"],
                          regraded=True, original_validation_output=row["validation_output"])
    return updated


def merge_runs(paths: list[str], overflow: list[dict] | None = None,
               voided: list[dict] | None = None,
               regrades: list[dict] | None = None) -> tuple[dict, dict]:
    """(header of the first file, {unit: row}) over a main run and its repair
    runs: a later row replaces an earlier one only if the earlier is an
    infrastructure row (or the unit was missing). Each file's ledger-confirmed
    overflows are relabelled first (reclassify_overflows): a model fail, which
    no repair row supersedes. overflow None reads the committed ledger
    (every caller agrees: the board, v5_report.py, ablation.py); [] applies none.
    Rows the host invalidated (voided.json, read the same way) are dropped before
    the merge, so their rerun stands. ablation.py does not merge the rerun
    file: it reads voided.json through its apply_exclusions and drops the
    voided rows from a pair."""
    overflow = load_overflow() if overflow is None else overflow
    voided = load_voided() if voided is None else voided
    regrades = load_regrades() if regrades is None else regrades
    header: dict = {}
    merged: dict = {}
    for p in paths:
        h, rows = campaign.load_rows(p)
        rows = reclassify_overflows(rows, p, overflow)
        gone = voided_units(voided, p)
        rows = {u: r for u, r in rows.items() if u not in gone}
        rows = apply_regrades(rows, p, regrades)
        header = header or h
        for uid, r in rows.items():
            old = merged.get(uid)
            if old is None or (infra_reason(old) and not infra_reason(r)):
                merged[uid] = r
    return header, merged


def load_reference(path: str) -> tuple[dict, dict]:
    """A reference ledger as (header, {unit: row}) in run_eval's row shape."""
    led = campaign.load_ledger(path)
    rows = {u: {"id": u, "passed": bool(r.get("passed")) and not r.get("indeterminate"),
                "elapsed_seconds": r.get("elapsed_s"),
                "over_budget": bool(r.get("over_budget"))} for u, r in led.items()}
    graded = [r.get("graded_at") for r in led.values() if r.get("graded_at")]
    ts = (datetime.fromtimestamp(max(graded), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
          if graded else None)
    return {"timestamp": ts, "model": next(iter(led.values()), {}).get("model")}, rows


# --- tokens ---------------------------------------------------------------------------

def token_stats(rows: dict, manifest: dict, passed: int, reference: bool = False) -> dict:
    """A run's token usage over the manifest's units. prompt / completion are the
    sums of the rows' tokens_prompt / tokens_completion (each the server's usage
    summed over every request of the unit, so the prompt re-counts the whole
    context every turn). A row with neither is `missing` (no usage recorded);
    `partial` rows were wall-killed and count to their last reply (a lower bound).
    per_unit is over the units with data; per_pass is the total over the scored
    passes (the tokens spent for each pass). A reference ledger has no usage."""
    prompt = completion = with_data = partial = 0
    for uid in manifest:
        r = None if reference else rows.get(uid)
        tp = (r or {}).get("tokens_prompt") or 0
        tc = (r or {}).get("tokens_completion") or 0
        if not (isinstance(tp, int) and isinstance(tc, int)) or tp + tc <= 0:
            continue
        prompt += tp
        completion += tc
        with_data += 1
        partial += bool(r.get("stats_partial"))
    total = prompt + completion
    return {"prompt": prompt, "completion": completion, "total": total,
            "units_with_data": with_data, "missing": len(manifest) - with_data,
            "partial": partial,
            # round half up (as the website's Math.round), not Python's half-to-even
            "per_unit": _round_half_up(total, with_data) if with_data else None,
            "per_pass": _round_half_up(total, passed) if with_data and passed else None}


def _round_half_up(num: int, den: int) -> int:
    """num / den rounded half up, exact for non-negative integers (JS Math.round)."""
    return (2 * num + den) // (2 * den)


# --- efficiency: generated tok/s per solved question, median (IQR) ----------------------

def quartiles(xs: list[float]) -> dict:
    """{n, p25, median, p75} of xs: linear-interpolation quantiles (numpy's
    default, "type 7") on the sorted values: for p in (0.25, 0.5, 0.75),
    h = (n - 1)·p, i = floor(h), q = x[i] + (x[i + 1] - x[i])·(h - i), with
    x[i + 1] taken as x[i] at the top. n == 0: everything None (N/A); n == 1:
    the median only, p25 and p75 None (no spread). The same float operations in
    the same order, so a JS port reproduces them bit for bit. Floats are stored
    rounded to 4 decimals (the --json and the website snapshot carry these)."""
    n = len(xs)
    if not n:
        return {"n": 0, "p25": None, "median": None, "p75": None}
    x = sorted(xs)

    def q(p: float) -> float:
        h = (n - 1) * p
        i = int(h)
        return x[i] + (x[min(i + 1, n - 1)] - x[i]) * (h - i)
    if n < 2:
        return {"n": 1, "p25": None, "median": round(x[0], 4), "p75": None}
    return {"n": n, "p25": round(q(0.25), 4), "median": round(q(0.5), 4), "p75": round(q(0.75), 4)}


def efficiency_stats(rows: dict, manifest: dict, excluded, reference: bool = False,
                     jobs=None) -> dict:
    """The efficiency of one run (evals/README.md "Efficiency"): per solved
    question, the tokens the model GENERATED for it (the engine's completion
    tokens, reasoning included) divided by the seconds the agent took to finish
    it, aggregated over the solved questions as the median with its
    interquartile range (p25 to p75). Per unit u with a standing row:
    gen_u = tokens_completion, seconds_u = elapsed_seconds, e_u = gen_u / seconds_u.

      M = units whose row stands (not lost to infrastructure), with usage
          (both token counts ints, sum > 0), elapsed > 0, and not from_cache
      S = the units of M that are scored passes (excluded units are not)

    gen_tps (the headline), gen_tokens and seconds are quartiles() over S;
    gen_tps_all is e_u over M. n = |S|, solved = the scored passes (a pass
    with no usage is in solved, not in S: the † coverage n/solved), partial =
    wall-killed passes in S (a lower bound each), n_all = |M|, jobs = units
    the run ran at once (header "jobs"). A reference ledger records no usage:
    gen_tps and gen_tokens are N/A, seconds is over its passes' elapsed."""
    excluded = set(excluded or ())
    S, M, ref_secs = [], [], []
    solved = partial = 0
    for uid in manifest:
        r = rows.get(uid)
        if r is None or (not reference and infra_reason(r)):
            continue                      # lost or missing: in neither set
        passed = bool(r.get("passed")) and uid not in excluded
        solved += passed
        el = r.get("elapsed_seconds")
        timed = isinstance(el, (int, float)) and not isinstance(el, bool) and el > 0
        if reference:
            if passed and timed:
                ref_secs.append(float(el))
            continue
        tp, tc = r.get("tokens_prompt"), r.get("tokens_completion")
        if not (isinstance(tp, int) and isinstance(tc, int) and not isinstance(tp, bool)
                and not isinstance(tc, bool) and tp + tc > 0 and timed and not r.get("from_cache")):
            continue
        M.append((tc, float(el)))
        if passed:
            S.append((tc, float(el)))
            partial += bool(r.get("stats_partial"))
    return {"gen_tps": quartiles([t / s for t, s in S]),
            "gen_tokens": quartiles([t for t, _ in S]),
            "seconds": quartiles(ref_secs if reference else [s for _, s in S]),
            "gen_tps_all": quartiles([t / s for t, s in M]),
            "n": len(S), "solved": solved, "partial": partial, "n_all": len(M),
            "jobs": None if reference else jobs}


# --- scoring --------------------------------------------------------------------------

def experiment_reasons(header: dict, rows: dict) -> list[str]:
    """Why this configuration is an experiment arm rather than the v5 board
    protocol (L0 bare, the manifest's own budget). [] = on protocol."""
    reasons = scoring.ineligibility_reasons({**header, "tasks": list(rows.values())})
    if header.get("turns_per_wall_s"):
        reasons.append("wall-scaled turns")
    ws = header.get("wall_scale")
    if ws not in (None, 1, 1.0):
        reasons.append(f"wall ×{ws:g}")
    return reasons


def score_run(run: dict, manifest: dict, base_dir: str = BOARD_DIR,
              exclusions: dict | None = None, overflow: list[dict] | None = None) -> dict:
    """A run's numbers. An excluded unit counts as NOT passed (the
    conservative figure: since the LANG fix of 2026-12-21 SCORE is monotonic
    in passes, so an exclusion never raises it); `passed_raw` keeps the
    unadjusted count. A unit that ended on a context overflow (overflow.json)
    is a counted fail and is listed in `overflow` with its original label."""
    return score_rows(run, manifest, base_dir, exclusions, overflow)[0]


def score_rows(run: dict, manifest: dict, base_dir: str = BOARD_DIR,
               exclusions: dict | None = None, overflow: list[dict] | None = None
               ) -> tuple[dict, list[dict]]:
    """score_run's numbers and the scored rows behind them: one
    {id, base_id, variant_count, difficulty, passed} per manifest unit, the
    input of scoring.compute_solve_breadth (the tiers resample them)."""
    exclusions = exclusions or {}
    excluded = {e["unit"]: e.get("reason", "excluded")
                for e in exclusions.get("exclusions", []) if applies(e, run)}
    vnotes = {e["unit"]: e.get("note", "") for e in exclusions.get("validator_notes", [])
              if applies(e, run)}
    paths = [os.path.join(base_dir, f) for f in run["files"]]
    if run.get("reference"):
        header, rows = load_reference(paths[0])
    else:
        header, rows = merge_runs(paths, overflow)
    hx = header.get("harness") if isinstance(header.get("harness"), dict) else {}
    marked = bool(hx.get("reference_row") or hx.get("never_ranked"))
    if marked and header.get("unsealed"):
        raise ValueError(f"run {run['id']}: its results file was run with --no-seal (header "
                         "\"unsealed\": true, tests only): an unsealed foreign-harness row is never listed")
    if marked != bool(run.get("foreign_harness")):
        raise ValueError(f"run {run['id']}: " + (
            "its results header is a foreign-harness reference row (harness.never_ranked): "
            "tag the run foreign_harness" if marked else
            "tagged foreign_harness, but its results header is not a foreign-harness row"))
    scored, lost, secs, raw = [], {}, [], 0
    by_lang = {lang: [0, 0] for lang, _ in LANGS}
    for uid, meta in manifest.items():
        r = rows.get(uid)
        why = "missing" if r is None else (None if run.get("reference")
                                           else infra_reason(r))
        passed = bool(r and not why and r.get("passed"))
        raw += passed
        if uid in excluded:
            passed = False
        if why:
            lost[uid] = why
        elif isinstance(r.get("elapsed_seconds"), (int, float)):
            secs.append(float(r["elapsed_seconds"]))
        by_lang[meta["lang"]][1] += 1
        by_lang[meta["lang"]][0] += passed
        scored.append({"id": uid, "base_id": meta["base"], "variant_count": meta["k"],
                       "difficulty": meta["difficulty"], "passed": passed})
    solve, lang, cap = scoring.compute_solve_breadth(scored, lang_multi_only=True)
    ts = header.get("timestamp") or ""
    out = {
        "id": run["id"], "model": run["model"], "config": run["config"],
        "host": run.get("host"), "hosts": run_hosts(run), "campaign_arm": run.get("campaign_arm"),
        "reference": bool(run.get("reference")), "note": run.get("note"),
        "replicate_of": run.get("replicate_of"),
        "serving_change": run.get("serving_change"),
        "budget_of": run.get("budget_of"),
        "budget": run.get("budget"),
        "model_specific": run.get("model_specific"),
        "foreign_harness": run.get("foreign_harness"),
        "files": run["files"], "timestamp": ts, "date": ts[:10],
        "passed": sum(1 for t in scored if t["passed"]), "units": len(scored),
        "solve": solve, "lang": lang, "score": cap,
        "by_lang": {k: tuple(v) for k, v in by_lang.items()},
        "mean_s": round(sum(secs) / len(secs), 1) if secs else None,
        "lost": lost,
        "overflow": {u: rows[u].get("reason_before_overflow") for u in manifest
                     if (rows.get(u) or {}).get("reason") == OVERFLOW_REASON},
        "passed_raw": raw,
        "excluded": {u: why for u, why in excluded.items() if u in manifest},
        "validator_notes": {u: n for u, n in vnotes.items() if u in manifest},
        "experiment": [] if run.get("reference") else experiment_reasons(header, rows),
    }
    out["tokens"] = token_stats(rows, manifest, out["passed"], bool(run.get("reference")))
    out["efficiency"] = efficiency_stats(rows, manifest, excluded, bool(run.get("reference")),
                                         header.get("jobs"))
    if run.get("reference"):
        out["passed_strict_wall"] = sum(1 for u in manifest if rows.get(u, {}).get("passed")
                                        and not rows[u].get("over_budget"))
    out["tier"] = None          # set on the ranked rows by build() (confidence_tiers)
    return out, scored


def display_name(run: dict, weights: dict) -> str:
    """The model name the tables print: the weights entry's optional "display"
    (a label only: it names the exact variant and bpw where the model key does
    not, e.g. "DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw)"),
    else the run's model. Grouping, the best row and every check still key on
    "model" and "weights_id"."""
    return (weights.get(run.get("weights_id")) or {}).get("display") or run["model"]


def best_per_model(results: list[dict], defaults: list[dict] | None = None) -> list[dict]:
    """Each (model, weights)'s board run (SCORE, then passes, then the earlier
    date), in best-run order; reference runs last and unranked. Two
    quantizations of one model are two entries: a 3.5 bpw build never replaces
    or merges with the 2.9 bpw one. Between models at the same SCORE and
    passes, a row that `defaults` (board.json "defaults") names as a platform's
    shipped default is listed first. The row the board prints for a model;
    build() then orders the rows by their rank estimate (rank_estimate,
    default_ties), which is the board's order since 2026-12-27."""
    shipped = {d.get("run") for d in (defaults or [])}
    best: dict = {}
    for r in results:
        if r.get("replicate_of") or r.get("budget_of") or r.get("model_specific") \
                or r.get("foreign_harness"):
            continue   # a seed replicate, a budget reading, a model-specific setting or a foreign harness never ranks
        key = (r["model"], r.get("weights_id"))
        cur = best.get(key)
        if cur is None or (r["score"], r["passed"], _neg_date(r)) > (
                cur["score"], cur["passed"], _neg_date(cur)):
            best[key] = r
    rows = sorted(best.values(), key=lambda r: (r["reference"], -r["score"], -r["passed"],
                                                r["id"] not in shipped,
                                                r["model"], r.get("weights_id") or ""))
    return rows


def _rank_key(r: dict) -> tuple:
    return (r["score"], r["passed"], _neg_date(r))


# --- the rank estimate (Max, 2026-12-27) ---------------------------------------------------

RANK_BASES = ("seed_avg", "mean_of_k", "single")


def _rankable(r: dict) -> bool:
    """A row that may set its model's rank: not a reference, a repeat, a budget
    reading, a model-specific setting or a foreign harness."""
    return not (r.get("reference") or r.get("replicate_of") or r.get("budget_of")
                or r.get("model_specific") or r.get("foreign_harness"))


def same_setup_runs(results: list[dict], rid: str) -> list[str]:
    """`rid` and every run of the same setup (module docstring, THE RANK
    ESTIMATE): its replicate_of repeats that change nothing but the draw (a
    seed, or the same arm rerun later), never a repeat that names a
    "serving_change" (the micro-batch, the units at once, a request field set
    in front of the server), a model-specific row, a foreign harness or a
    reference. replicate_of is one level deep (weights_problems), so this is
    the whole group."""
    return [rid] + [r["id"] for r in results
                    if r.get("replicate_of") == rid and not r.get("serving_change")
                    and not r.get("model_specific") and not r.get("foreign_harness")
                    and not r.get("reference")]


def rank_label(basis: str, k: int, symbol: str | None = None) -> str:
    """The words beside a rank estimate: the seed mark (⑤) for a k-seed
    average, "mean of k" for a mean of k runs of one setup, "1 run" for one."""
    if basis == "seed_avg":
        return symbol or seed_symbol(k)
    return f"mean of {k}" if basis == "mean_of_k" else "1 run"


def rank_estimate(results: list[dict], best_row: dict, seed_avg: dict | None) -> dict:
    """The estimate a (model, weights) ranks by (module docstring, THE RANK
    ESTIMATE): its seed average when it has one (`seed_avg`: the solve-rate
    entry's {run, k, score_avg, score_avg_exact, passed_avg}); otherwise, over
    its rankable rows, the setup whose mean SCORE over its same-setup runs is
    highest (then mean passes, then the earlier date): "mean_of_k" when that
    setup has k >= 2 runs, "single" when it has one. {rank_basis, rank_run
    (the setup's run), rank_runs (the runs averaged; a seed average names its
    entry's run), rank_k, rank_score (one decimal), rank_score_exact (sorts),
    rank_passed, rank_label}."""
    if seed_avg:
        est = {"rank_basis": "seed_avg", "rank_run": seed_avg["run"], "rank_runs": [seed_avg["run"]],
               "rank_k": seed_avg["k"], "rank_score": seed_avg["score_avg"],
               "rank_score_exact": seed_avg["score_avg_exact"], "rank_passed": seed_avg["passed_avg"]}
        est["rank_label"] = rank_label("seed_avg", seed_avg["k"], seed_avg.get("symbol"))
        return est
    by = {r["id"]: r for r in results}
    key = (best_row["model"], best_row.get("weights_id"))
    top = None
    for r in results:
        if (r["model"], r.get("weights_id")) != key or not _rankable(r):
            continue
        ids = same_setup_runs(results, r["id"])
        sc = sum(by[x]["score"] for x in ids) / len(ids)
        ps = sum(by[x]["passed"] for x in ids) / len(ids)
        cand = ((round(sc, 4), round(ps, 4), _neg_date(r)), r["id"], ids, sc, ps)
        if top is None or cand[0] > top[0]:
            top = cand
    _, rid, ids, sc, ps = top
    basis = "mean_of_k" if len(ids) > 1 else "single"
    return {"rank_basis": basis, "rank_run": rid, "rank_runs": ids, "rank_k": len(ids),
            "rank_score": _r1(round(sc, 4)), "rank_score_exact": round(sc, 4),
            "rank_passed": round(ps, 2), "rank_label": rank_label(basis, len(ids))}


def _estimate_key(r: dict, shipped: set) -> tuple:
    return (r["reference"], -(r["rank_score_exact"] if not r["reference"] else r["score"]),
            -(r["rank_passed"] if not r["reference"] else r["passed"]),
            r["id"] not in shipped, r["model"], r.get("weights_id") or "")


def default_ties(ranked: list[dict], tiers: list[dict], defaults: list[dict] | None,
                 platform: dict | None = None) -> list[dict]:
    """The final order (module docstring, A TIE GOES TO THE SHIPPED DEFAULT):
    `ranked` in estimate order with its `tiers` (confidence_tiers, same
    order). Inside each tier, a platform's shipped default (a board.json
    "defaults" run) is listed above the rows of ITS platform in that tier
    (`platform` = {run id: platform key}, platform_of): it takes the first of
    the places those rows hold, and they keep their order below it. A row of
    another platform keeps its place: a default is that platform's choice and
    decides no tie with another platform's model. A tier is the set of rows the
    board cannot tell apart, so the rule decides only statistical ties: a
    default never leaves its tier and never passes a row of a higher tier.
    Without `platform` every row counts as the default's platform."""
    shipped = {d.get("run"): d.get("platform") for d in (defaults or [])}
    platform = platform or {}
    tier_of = {t["run"]: t["tier"] for t in tiers}
    out = list(ranked)
    for rid, plat in shipped.items():
        if rid not in tier_of:
            continue
        same = [i for i, r in enumerate(out) if tier_of[r["id"]] == tier_of[rid]
                and (not platform or platform.get(r["id"]) == plat)]
        rows = [out[i] for i in same]
        rows.sort(key=lambda r: r["id"] != rid)          # stable: the default first, the rest in order
        for i, r in zip(same, rows):
            out[i] = r
    return out


def highest_per_model(results: list[dict], best: list[dict]) -> list[dict]:
    """For each ranked (model, weights) in `best` (references skipped), in
    board order: {"model", "weights_id", "ranked", "highest"}, run ids, where
    `highest` is the top row by the ranked row's own order (SCORE, then
    passes, then the earlier date) over EVERY listed run of those weights,
    budget readings and seed or serving replicates included. It equals
    `ranked` when no listed row reads higher. A display aid only: ranks stay
    at one budget (best_per_model)."""
    out = []
    for b in best:
        if b["reference"]:
            continue
        key = (b["model"], b.get("weights_id"))
        top = b
        for r in results:
            if (r["model"], r.get("weights_id")) == key and not r["reference"] \
                    and not r.get("model_specific") and not r.get("foreign_harness") \
                    and _rank_key(r) > _rank_key(top):
                top = r
        out.append({"model": b["model"], "weights_id": b.get("weights_id"),
                    "ranked": b["id"], "highest": top["id"]})
    return out


def one_model_readings(results: list[dict], best: list[dict]) -> dict:
    """{ranked run id: the top model-specific row of the same (model, weights)}
    by the ranked row's own order (SCORE, then passes, then the earlier date),
    over the rows that would otherwise compete for the rank (not a seed or
    serving replicate, not a budget reading). The board prints it beside the
    ranked row: a one-model reading, never the rank (module docstring,
    MODEL-SPECIFIC SETTINGS)."""
    out = {}
    for b in best:
        if b["reference"]:
            continue
        key = (b["model"], b.get("weights_id"))
        cands = [r for r in results if (r["model"], r.get("weights_id")) == key
                 and r.get("model_specific") and not r.get("replicate_of")
                 and not r.get("budget_of") and not r.get("foreign_harness")]
        if cands:
            out[b["id"]] = max(cands, key=_rank_key)["id"]
    return out


def _neg_date(r: dict) -> tuple:
    return tuple(-int(x) for x in re.findall(r"\d+", r.get("date") or "")) or (0,)


# --- confidence tiers (2026-12-21) ------------------------------------------------------

TIER_THRESHOLD = 0.90     # a row starts a new tier when its tier's leader beats it with P > this
TIER_RESAMPLES = 20000    # paired bootstrap draws over the base tasks
TIER_SEED = 20261221      # fixed: the same board always prints the same tiers


def replicate_sigma(runs: list[dict]) -> dict:
    """The run-to-run SCORE noise of one setup, from the board's replicate_of
    pairs (non-reference): each pair's SCORE difference d is the difference of
    two draws, Var(d) = 2 sigma^2, so sigma = sqrt(mean(d^2) / 2). With no pair
    sigma is 0 (the tiers then rest on the bootstrap alone)."""
    by = {r["id"]: r for r in runs}
    pairs = [{"run": r["id"], "of": r["replicate_of"],
              "diff": round(r["score"] - by[r["replicate_of"]]["score"], 2)}
             for r in runs if r.get("replicate_of") and not r["reference"]
             and r["replicate_of"] in by and not by[r["replicate_of"]]["reference"]]
    ms = sum(p["diff"] ** 2 for p in pairs) / len(pairs) if pairs else 0.0
    return {"sigma": math.sqrt(ms / 2), "pairs": pairs}


def base_parts(scored: list[dict]) -> dict:
    """{base: (d, k, p, s)} from compute_solve_breadth's input rows: the base's
    difficulty weight, its variant count, its passes and whether it is solved
    (the same grouping and fallbacks as scoring.compute_solve_breadth). A
    fractional `passed` (a pass probability: a seed's imputed outcome) counts
    as compute_solve_breadth counts it: p is the expected number of passes and
    s = P(at least one port passes); with 0/1 outcomes p is the count and s is
    1 or 0."""
    by: dict = {}
    for t in scored:
        by.setdefault(t.get("base_id") or t.get("id"), []).append(t)
    out = {}
    for b, ents in by.items():
        q = [scoring._pass_prob(x.get("passed")) for x in ents]
        miss = 1.0
        for x in q:
            miss *= 1 - x
        out[b] = (scoring.DIFFICULTY_WEIGHTS.get(ents[0].get("difficulty", "medium"), 1.5),
                  ents[0].get("variant_count") or len(ents), sum(q), 1 - miss if sum(q) > 0 else 0.0)
    return out


def resampled_scores(scored_by_run: dict, resamples: int, seed: int,
                     groups: dict | None = None) -> dict:
    """{run id: [SCORE on each bootstrap draw]}: every draw resamples the base
    tasks with replacement (a base's language variants move together) and
    recomputes the v5 capability of compute_solve_breadth(lang_multi_only=True)
    on it, unrounded: SOLVE over the drawn bases, LANG over the drawn
    multi-language bases (an unsolved one at 0; 0 with none drawn). Every run
    sees the same draws (a paired bootstrap). Per-base contributions are
    precomputed, so a draw costs one pass over its indices per run.

    groups = {row id: [ids of scored_by_run]}: a row whose estimate is the
    mean of several runs' SCOREs (a seed average, a mean of k runs of one
    setup) gets, on each draw, the mean of its members' SCOREs on that draw.
    SCORE on a draw is linear in the per-base contributions over denominators
    every run shares, so the members' contributions are averaged once and the
    row costs one pass, like a single run. Without groups every id is its own row."""
    groups = groups if groups is not None else {rid: [rid] for rid in scored_by_run}
    parts = {rid: base_parts(sc) for rid, sc in scored_by_run.items()}
    if not parts or not groups:
        return {}
    key = (tuple(sorted((rid, tuple(sorted(pt.items()))) for rid, pt in parts.items())),
           tuple(sorted((g, tuple(m)) for g, m in groups.items())), resamples, seed)
    if key not in _DRAWS_CACHE:      # a process builds the same board many times (the tests): draw once
        _DRAWS_CACHE.clear()
        _DRAWS_CACHE[key] = _draw_scores(parts, groups, resamples, seed)
    return {rid: list(v) for rid, v in _DRAWS_CACHE[key].items()}


_DRAWS_CACHE: dict = {}


def _draw_scores(parts: dict, groups: dict, resamples: int, seed: int) -> dict:
    bases = sorted(next(iter(parts.values())))
    for rid, pt in parts.items():
        if sorted(pt) != bases:
            raise ValueError(f"run {rid}: its scored bases differ from the other ranked rows'")
        if any(pt[b][:2] != parts[next(iter(parts))][b][:2] for b in bases):
            raise ValueError(f"run {rid}: a base's weight or variant count differs between ranked rows")
    first = parts[next(iter(parts))]
    dvec = [first[b][0] for b in bases]
    mvec = [first[b][0] if first[b][1] > 1 else 0.0 for b in bases]
    s1 = {rid: [pt[b][0] * pt[b][3] for b in bases] for rid, pt in parts.items()}
    l1 = {rid: [pt[b][0] * pt[b][2] / pt[b][1] if pt[b][1] > 1 else 0.0 for b in bases]
          for rid, pt in parts.items()}
    svec = {g: [sum(s1[m][i] for m in ms) / len(ms) for i in range(len(bases))] for g, ms in groups.items()}
    lvec = {g: [sum(l1[m][i] for m in ms) / len(ms) for i in range(len(bases))] for g, ms in groups.items()}
    sw, lw = 100 * scoring.SOLVE_WEIGHT, 100 * scoring.LANG_WEIGHT
    rng = random.Random(seed)
    nb, idx_all = len(bases), range(len(bases))
    out = {g: [] for g in groups}
    for _ in range(resamples):
        idx = rng.choices(idx_all, k=nb)
        dsum = sum(map(dvec.__getitem__, idx))
        msum = sum(map(mvec.__getitem__, idx))
        for g in groups:
            solve = sum(map(svec[g].__getitem__, idx)) / dsum
            lang = sum(map(lvec[g].__getitem__, idx)) / msum if msum else 0.0
            out[g].append(sw * solve + lw * lang)
    return out


def p_beats(a: list[float], b: list[float], sigma: float, ka: int = 1, kb: int = 1) -> float:
    """P(row a's estimate > row b's): the mean over the paired draws of
    P(D + e > 0), D = a - b on the draw and e the two estimates' run noise,
    e ~ N(0, sigma^2 (1/ka + 1/kb)) for a row averaged over ka runs and one
    averaged over kb (a single run: k = 1; a 5-seed average: k = 5),
    integrated exactly: Phi(D / s) = (1 + erf(D / (s sqrt 2))) / 2 with
    s = sigma sqrt(1/ka + 1/kb). Two single runs: s = sigma sqrt 2, the rule
    of 2026-12-21. With sigma 0 a draw counts 1 when D > 0, 1/2 on a tie, 0 below."""
    s = sigma * math.sqrt(1 / ka + 1 / kb)
    tot = 0.0
    for x, y in zip(a, b):
        d = x - y
        if s > 0:
            tot += 0.5 * (1 + math.erf(d / (s * math.sqrt(2))))
        else:
            tot += 1.0 if d > 0 else (0.5 if d == 0 else 0.0)
    return tot / len(a) if a else 0.5


def confidence_tiers(best: list[dict], scored_by_run: dict, sigma: float,
                     threshold: float = TIER_THRESHOLD, resamples: int = TIER_RESAMPLES,
                     seed: int = TIER_SEED, groups: dict | None = None) -> list[dict]:
    """The tiers of the ranked rows (module docstring, CONFIDENCE TIERS): in
    the order given (the rank estimate's order), a row joins the current tier
    unless the tier's leader (its first row) beats it with P > threshold (P
    exactly at the threshold: the same tier), and otherwise starts the next
    tier. One entry per ranked row (references skipped): {run, tier (1 = top),
    leader, p_leader (P the tier's leader beats the row; None for a leader),
    p_prev (for a leader below tier 1: P the previous tier's leader beats it),
    k (the runs its estimate averages)}. groups = {row id: [ids of
    scored_by_run]} (resampled_scores): a row is the mean of its members, and
    its run noise shrinks with their number (p_beats); without it every row
    is the single run of its own id."""
    ranked = [r for r in best if not r["reference"]]
    groups = {r["id"]: (groups or {}).get(r["id"]) or [r["id"]] for r in ranked}
    members = {m for ms in groups.values() for m in ms}
    draws = resampled_scores({m: scored_by_run[m] for m in members}, resamples, seed, groups)
    k = {g: len(ms) for g, ms in groups.items()}
    out, leader, tier = [], None, 0
    for r in ranked:
        p = p_beats(draws[leader], draws[r["id"]], sigma, k[leader], k[r["id"]]) if leader else None
        if leader is None or p > threshold:
            tier += 1
            out.append({"run": r["id"], "tier": tier, "leader": r["id"], "p_leader": None,
                        "p_prev": round(p, 4) if p is not None else None, "k": k[r["id"]]})
            leader = r["id"]
        else:
            out.append({"run": r["id"], "tier": tier, "leader": leader, "p_leader": round(p, 4),
                        "p_prev": None, "k": k[r["id"]]})
    return out


def build(board: dict | None = None, base_dir: str = BOARD_DIR,
          manifest: dict | None = None, exclusions: dict | None = None,
          weights: dict | None = None, overflow: list[dict] | None = None) -> dict:
    # exclusions.json is checked against the board it was written for: the
    # committed pair, or whatever pair the caller passes. A caller's own board
    # with the committed exclusions (a synthetic board in a test) is not.
    check_exclusions = board is None or exclusions is not None
    board = board if board is not None else load_board()
    manifest = manifest if manifest is not None else load_manifest()
    exclusions = exclusions if exclusions is not None else load_exclusions()
    overflow = overflow if overflow is not None else load_overflow()
    weights = weights if weights is not None else load_weights()
    problems = weights_problems(board, weights) + defaults_problems(board) \
        + model_specific_problems(board) + foreign_harness_problems(board) + hosts_problems(board)
    if check_exclusions:
        problems += exclusions_problems(board, exclusions, manifest)
    problems += solve_rate_problems(board, manifest)
    if problems:
        raise ValueError("weights.json / board.json / exclusions.json: " + "; ".join(problems))
    runs, scored = [], {}
    for r in board["runs"]:
        s, scored[r["id"]] = score_rows(r, manifest, base_dir, exclusions, overflow)
        if "hosts" not in r and not r.get("reference") and s["date"] >= HOSTS_REQUIRED_FROM:
            raise ValueError(f"board.json: run {r['id']} is dated {s['date']}: a row from "
                             f"{HOSTS_REQUIRED_FROM} on names its \"hosts\" {{class, count}} "
                             "(--add --hosts dgx-spark:4, say)")
        s["weights_id"] = r["weights_id"]
        s["weights"] = {**weights[r["weights_id"]], "id": r["weights_id"],
                        "hub_url": hub_url(weights[r["weights_id"]])}
        # the run's own serving (weights.json "servings"), None for an entry without the map
        s["serving"] = (weights[r["weights_id"]].get("servings") or {}).get(r["id"])
        s["display"] = display_name(r, weights)
        d = next((d for d in board.get("defaults", []) if d.get("run") == r["id"]), None)
        s["shipped_default"] = {"platform": d["platform"], "label": d["label"],
                                "since": d["since"]} if d else None
        runs.append(s)
    used = {r["weights_id"] for r in runs}
    defaults = board.get("defaults", [])
    best = best_per_model(runs, defaults)        # each (model, weights)'s board run: the row the board prints
    noise = replicate_sigma(runs)
    # the seed average: each solve-rate run's rows with the fixed units at their fixed outcome
    by_id = {r["id"]: r for r in runs}
    sets = load_solve_rate_sets()
    seed_rows, seed_avgs, members = {}, {}, dict(scored)
    for e in board.get("solve_rate", []):
        wid = by_id[e["run"]]["weights_id"]
        sib = sets.get(wid) or [r["id"] for r in runs if r["weights_id"] == wid and not r["reference"]
                                and not (r.get("budget_of") or r.get("model_specific") or r.get("foreign_harness"))]
        seed_rows[e["run"]] = solve_rate_fixed_rows(
            e, {x: (by_id[x], scored[x]) for x in [e["run"]] + sib if x in by_id})
        avg = solve_rate_seed_scores(e, seed_rows[e["run"]])
        seeds = [f"{e['run']}#seed{s}" for s in e["seeds"]]
        members.update(zip(seeds, seed_outcome_rows(e, seed_rows[e["run"]])))
        seed_avgs[wid] = {"run": e["run"], "k": e["k"], "symbol": seed_symbol(e["k"]), "members": seeds,
                          "score_avg": avg["score_avg"], "score_avg_exact": avg["score_avg_exact"],
                          "passed_avg": _r1(solve_rate_stats(e)["e"])}
    # the rank estimate of every ranked row, its order, the tiers on it, then the tie rule
    for r in best:
        if not r["reference"]:
            r.update(rank_estimate(runs, r, seed_avgs.get(r["weights_id"])))
    shipped = {d.get("run") for d in defaults}
    est_order = sorted(best, key=lambda r: _estimate_key(r, shipped))
    ranked = [r for r in est_order if not r["reference"]]
    groups = {r["id"]: (seed_avgs[r["weights_id"]]["members"] if r["rank_basis"] == "seed_avg"
                        else r["rank_runs"]) for r in ranked}
    tiers = confidence_tiers(ranked, members, noise["sigma"], groups=groups)
    board_runs = {r["id"]: r for r in board["runs"]}
    final = default_ties(ranked, tiers, defaults, {r["id"]: platform_of(board_runs[r["id"]]) for r in ranked})
    pos = {r["id"]: i for i, r in enumerate(final)}
    est_pos = {r["id"]: i for i, r in enumerate(ranked)}
    tiers = sorted(tiers, key=lambda t: pos[t["run"]])
    by_tier = {t["run"]: t for t in tiers}
    for i, r in enumerate(final, 1):
        t = by_tier[r["id"]]
        r["tier"], r["rank"] = t["tier"], i
        t["rank_score"], t["rank_basis"] = r["rank_score"], r["rank_basis"]
        # a shipped default listed above a row that its estimate is below (the tie rule moved it)
        t["default_tie"] = r["default_tie"] = r["id"] in shipped and est_pos[r["id"]] > pos[r["id"]]
    best = final + [r for r in est_order if r["reference"]]
    solve_rate = solve_rate_rows(board, best, seed_rows)
    avg_of = {x["ranked"]: x["solve_rate"] for x in solve_rate if x["solve_rate"] and "score_avg" in x["solve_rate"]}
    for r in best:
        sr = avg_of.get(r["id"])
        r["seed_avg"] = None if not sr else {
            "k": sr["k"], "symbol": sr["symbol"], "seeds": sr["seeds"], "run": sr["run"],
            "rank": next(x["rank"] for x in solve_rate if x["ranked"] == r["id"]), "tier": r.get("tier"),
            "score_avg": sr["score_avg"], "passed_avg": sr["passed_avg"], "seed_scores": sr["seed_scores"],
            "single_runs": sr["single_runs"], "units": sr["units"], "tooltip": sr["tooltip"],
            "anchor": SEED_AVG_ANCHOR}
    return {"units": len(manifest), "bases": len({m["base"] for m in manifest.values()}),
            "machine_order": machine_order(solve_rate, defaults, runs),
            "runs": runs, "best": best, "highest": highest_per_model(runs, best),
            "tiers": {"threshold": TIER_THRESHOLD, "resamples": TIER_RESAMPLES, "seed": TIER_SEED,
                      "sigma": round(noise["sigma"], 4), "sigma_pairs": noise["pairs"], "rows": tiers},
            "one_model": one_model_readings(runs, best),
            "solve_rate": solve_rate,
            "seed_avg_legend": seed_avg_legend(*_legend_k(solve_rate)) if avg_of else None,
            "weights": {wid: {**w, "id": wid, "hub_url": hub_url(w),
                              "runs": [r["id"] for r in runs if r["weights_id"] == wid]}
                        for wid, w in weights.items() if wid in used},
            "not_yet_run": board.get("not_yet_run", []),
            "defaults": board.get("defaults", [])}


# --- rendering ------------------------------------------------------------------------

def _mins(s: float | None) -> str:
    return "—" if s is None else f"{s / 60:.1f} min"


def _files(r: dict, prefix: str) -> str:
    links = [f"[{f}]({prefix}evals/boards/v5/{f})" for f in r["files"]]
    return links[0] + (f" + {len(links) - 1} repair" if len(links) > 1 else "")


def _weights_cell(r: dict, prefix: str) -> str:
    """The exact weights in one cell: the label, then the revision (linked on the Hub;
    a local pack links to the "Weights used" block, which names what it is)."""
    w = r["weights"]
    if w.get("hub_url"):
        return f"{w['label']} · [{w['repo']}@{w['revision'][:8]}]({w['hub_url']})"
    if w["revision_kind"] == "local":
        return f"{w['label']} · [local pack @{w['revision'][:8]}]({prefix}{WEIGHTS_ANCHOR})"
    if w["revision_kind"] == "file-sha256" and not w["repo"]:
        # a file converted or built locally, pinned by its sha256 (not on the Hub)
        return f"{w['label']} · [local file sha256 {w['file_sha256'][:8]}]({prefix}{WEIGHTS_ANCHOR})"
    return w["label"]


def _langs(r: dict) -> list[str]:
    return [f"{p}/{n}" for p, n in (r["by_lang"][lang] for lang, _ in LANGS)]


def _status(r: dict) -> str:
    if r["reference"]:
        return "reference ceiling, not ranked: a different scaffold"
    bits = []
    if r["experiment"]:
        bits.append("experiment arm (" + ", ".join(r["experiment"]) + ")")
    else:
        bits.append("board protocol (L0)")
    if r["lost"]:
        n = len(r["lost"])
        bits.append(f"{n} unit{'s' * (n != 1)} lost to infrastructure, counted as {'fails' if n != 1 else 'a fail'}")
    if r.get("overflow"):
        n = len(r["overflow"])
        bits.append(f"{n} unit{'s' * (n != 1)} ended on context overflow: model fail{'s' * (n != 1)} "
                    "(overflow.json)")
    if r.get("replicate_of") and r.get("serving_change"):
        bits.append(f"serving repeat of {r['replicate_of']} ({r['serving_change']}): never the ranked row, "
                    "not in its setup's mean")
    elif r.get("replicate_of"):
        bits.append(f"seed replicate of {r['replicate_of']}: never the ranked row")
    if r.get("budget_of"):
        bits.append(f"larger-budget reading of {r['budget_of']}: never the ranked row")
    if r.get("model_specific"):
        bits.append(f"model-specific setting ({r['model_specific']}): a one-model reading, "
                    "never the ranked row")
    if r.get("foreign_harness"):
        bits.append(f"foreign harness ({r['foreign_harness']}): a reference reading under another "
                    "scaffold, listed, never ranked")
    if r.get("shipped_default"):
        d = r["shipped_default"]
        bits.append(f"the {d['label']} default since {d['since']} (board.json \"defaults\")")
    return "; ".join(bits)


def _footnoted(r: dict) -> bool:
    return bool(r.get("excluded") or r.get("validator_notes"))


def _runs_order(runs: list[dict]) -> list[dict]:
    """The run table's row order; footnote numbers follow it in every table."""
    return sorted(runs, key=lambda r: (r["reference"], r["model"], r["weights_id"], r["timestamp"], r["id"]))


def _exclusion_clauses(excluded: dict) -> str:
    """One "unit: reason" clause per excluded unit, units that share a reason
    folded into one clause ("u1, u2: reason"), in unit order."""
    by_why: dict[str, list[str]] = {}
    for u, why in sorted(excluded.items()):
        by_why.setdefault(why, []).append(u)
    return " — ".join(f"{', '.join(us)}: {why}" for why, us in by_why.items())


def _footnotes(rows: list[dict], order: list[dict] | None = None) -> tuple[dict, list[str]]:
    """({run id: mark}, footnote lines) for the rows with exclusions or
    validator notes. A mark is a bracketed number, [1], [2], ..., numbered in
    `order` (the run table's order, by default `rows`), so one run carries the
    same number in every table of a generation. It used to be k escaped
    asterisks for the k-th row, which ran to 50 stars (review C08-11)."""
    num = {r["id"]: i for i, r in enumerate((x for x in (order or rows) if _footnoted(x)), 1)}
    marks, lines = {}, []
    for r in rows:
        if not _footnoted(r):
            continue
        mark = f"[{num[r['id']]}]"
        marks[r["id"]] = mark
        bits = []
        if r["excluded"]:
            n = len(r["excluded"])
            bits.append(f"{r['passed_raw']}/{r['units']} raw; {n} unit{'s' * (n != 1)} excluded: "
                        + _exclusion_clauses(r["excluded"]))
        for u, note in sorted(r["validator_notes"].items()):
            bits.append(f"{u} is {note}; not adjusted")
        lines.append(f"{mark} {r['display']}, {r['id']}: " + ". ".join(bits) + ".")
    return marks, lines


def _with_notes(lines: list[str], notes: list[str]) -> str:
    if notes:
        lines = lines + [""] + [n + ("  " if i < len(notes) - 1 else "")
                                for i, n in enumerate(notes)]
    return "\n".join(lines)


def render_board(b: dict, prefix: str = "") -> str:
    head = ("| # | Tier | Model | Weights | Host | Board configuration | Rank SCORE | Rank passed | "
            "Passed (board run) | SCORE (board run) | "
            + " | ".join(lbl for _, lbl in LANGS)
            + " | Mean / unit | " + EFF_HEAD + " | Units at once | Date | Result file | Status |")
    lines = ["<!-- generated by evals/v5_board.py: do not hand-edit -->", "",
             head, "|" + "---:|---:|---|---|---|---|---:|---:|---:|---:|" + "---:|" * len(LANGS)
             + "---:|---:|---:|---|---|---|"]
    rank = 0
    runs = {r["id"]: r for r in b["runs"]}
    beside = b.get("one_model", {})
    shown = []                       # every printed row, in order (for the notes)
    for r in b["best"]:
        shown.append(r)
        if r["id"] in beside:
            shown.append(runs[beside[r["id"]]])
    marks, notes = _footnotes(shown, _runs_order(b["runs"]))
    for r in shown:
        m = marks.get(r["id"], "")
        if r["reference"]:
            num, model = "ref", f"*{r['display']}* (reference)"
            passed = f"*{r['passed']}/{r['units']}*{m}"
            score = f"*{r['score']:.1f}*"
        elif r.get("model_specific"):
            # listed beside its model's ranked row: a one-model reading, no rank
            num, model = "—", f"*{r['display']}* (one-model reading)"
            passed = f"*{r['passed']}/{r['units']}*{m}"
            score = f"*{r['score']:.1f}*"
        else:
            rank += 1
            num, model = str(rank), f"**{r['display']}**"
            passed, score = f"{r['passed']}/{r['units']}{m}", f"{r['score']:.1f}"
        tier = str(r["tier"]) if num.isdigit() and r.get("tier") else "—"
        avg_score, avg_passed = _rank_cells(r if num.isdigit() else {})
        lines.append(f"| {num} | {tier} | {model} | {_weights_cell(r, prefix)} | {r['host'] or '—'} | {r['config']} | "
                     f"{avg_score} | {avg_passed} | {passed} | {score} | "
                     + " | ".join(_langs(r)) + f" | {_mins(r['mean_s'])} | {_eff_cell(r)} | "
                     f"{_units_at_once(r)} | {r['date']} | {_files(r, prefix)} | {_status(r)} |")
    for name in b["not_yet_run"]:
        cells = ["—", "—", name, "", "", "not yet run on v5"] + [""] * (4 + len(LANGS) + 6)
        lines.append("| " + " | ".join(cells).rstrip() + " |")
    extra = [ONE_MODEL_NOTE] if beside else []
    extra += [tier_note(b)] if b.get("tiers") else []
    return _with_notes(lines, [rank_note(b)] + _seed_notes(b, anchor=True) + _mean_notes(b) + notes
                       + _eff_notes(shown) + extra + _eff_foot(prefix, shown))


def _seed_head(b: dict) -> str:
    """The mark in a column head: the campaigns' circled k, or "(k)" when the k differ."""
    ks = sorted({r["seed_avg"]["k"] for r in b.get("best", []) if r.get("seed_avg")})
    return seed_symbol(ks[0]) if len(ks) == 1 else "(k)" if ks else seed_symbol(5)


def _seed_cells(r: dict) -> tuple[str, str]:
    """(Avg SCORE, Avg passed) cells of a board row: bold figures with the
    seed-average mark (a link whose title is the row's tooltip), or "—"."""
    a = r.get("seed_avg")
    if not a:
        return "—", "—"
    m = seed_mark(a["symbol"], a["tooltip"])
    return f"**{a['score_avg']:.1f}** {m}", f"**{a['passed_avg']:.1f}/{a['units']}** {m}"


def _rank_cells(r: dict) -> tuple[str, str]:
    """(Rank SCORE, Rank passed) cells of a ranked row: the estimate it ranks
    by (module docstring, THE RANK ESTIMATE), bold, with its kind: the seed
    mark (⑤, a link whose title is the tooltip) for a seed average, "(mean of
    k)" for a mean of k runs of one setup, "(1 run)" for one run; "—" for a
    row that has no rank."""
    if r.get("seed_avg"):
        return _seed_cells(r)
    if not r.get("rank_basis"):
        return "—", "—"
    lbl = f"({r['rank_label']})"
    return f"**{r['rank_score']:.1f}** {lbl}", f"**{_num(r['rank_passed'])}/{r['units']}** {lbl}"


def _seed_notes(b: dict, anchor: bool = False) -> list[str]:
    """The legend of the seed-average mark (with the anchor its links point at,
    in the one block that holds it: the board) and one line per averaged model."""
    if not b.get("seed_avg_legend"):
        return []
    lines = [(f'<a id="{SEED_AVG_ANCHOR}"></a>' if anchor else "") + b["seed_avg_legend"]]
    for x in b.get("solve_rate", []):
        s = x["solve_rate"]
        if s and "score_avg" in s:
            lines.append(f"{seed_mark(s['symbol'], s['tooltip'])} {x['display']}: averaged over {s['k']} seeds, SCORE {s['score_avg']:.1f} "
                         f"(per seed " + ", ".join(f"{v:.1f}" for v in s["seed_scores"]) + f"), {s['e']:.1f}/{s['units']} "
                         f"passed; ranked #{x['rank']}" + (f" (tier {x['tier']})" if x.get("tier") else "")
                         + f" by it; board run SCORE {x['score']:.1f}, {x['passed']}/{x['units']}.")
    return lines


def rank_note(b: dict) -> str:
    """The line under the board and the solve-rate block that states the rank rule."""
    sym = _seed_head(b)
    ks = sorted({r["seed_avg"]["k"] for r in b.get("best", []) if r.get("seed_avg")})
    avg = f"{ks[0]}-seed average" if len(ks) == 1 else "seed average"
    return (f"Rank: each model is ranked by its {avg} where it has one ({sym}), otherwise by the mean of all runs "
            "of its setup (\"mean of k\": the run and its repeats that change only the draw, a seed or a later "
            "rerun), otherwise by its single run (\"1 run\"); the tiers are computed on the same estimate, and "
            "within a tier a statistical tie goes to the platform's shipped default. The board run is the "
            "highest-SCORE eligible full-suite configuration at the shared budget. It can differ from the seed setup (Max, 2026-12-27; evals/README.md, \"Scoring (v5)\").")


def _mean_notes(b: dict) -> list[str]:
    """One line per model ranked by a mean of k runs: the runs and their SCOREs."""
    runs = {r["id"]: r for r in b["runs"]}
    out = []
    for r in b["best"]:
        if r.get("rank_basis") != "mean_of_k":
            continue
        each = ", ".join(f"{x} {runs[x]['score']:.1f} ({runs[x]['passed']}/{runs[x]['units']})"
                         for x in r["rank_runs"])
        out.append(f"(mean of {r['rank_k']}) {r['display']}: the mean of {r['rank_k']} runs of the setup of "
                   f"{r['rank_run']} ({each}): SCORE {r['rank_score']:.1f}, {_num(r['rank_passed'])}/{r['units']} "
                   f"passed; ranked #{r['rank']} (tier {r['tier']}) by it.")
    return out


def tier_note(b: dict) -> str:
    """The line under the board that says what a tier is and where each tier
    after the first begins (module docstring, CONFIDENCE TIERS)."""
    t = b["tiers"]
    starts = [f"tier {x['tier']} at {x['run']} ({x['rank_score']:.1f}; "
              f"P {x['p_prev']:.3f} that tier {x['tier'] - 1}'s leader is above it)"
              for x in t["rows"] if x["p_prev"] is not None]
    lifted = [x["run"] for x in t["rows"] if x.get("default_tie")]
    n = len(t["sigma_pairs"])
    return ("Tier: the ranked rows in one tier are not told apart with confidence. Walking down the "
            "rank estimates from the highest, a row starts a new tier only when the current tier's leader "
            f"(its highest estimate) beats it with probability above {t['threshold']:.2f}: a paired "
            f"bootstrap over the {b['bases']} base tasks ({t['resamples']:,} draws, a base's language ports "
            "together, each estimate recomputed on each draw: a seed average or a mean of k as the mean of "
            "its runs' SCOREs on the draw) plus run-to-run noise of variance σ²/k for an estimate averaged "
            f"over k runs (σ = {t['sigma']:.2f} SCORE, from the board's {n} seed and serving replicate "
            f"pair{'s' * (n != 1)}; k = 5 for a 5-seed average, k for a mean of k, 1 for one run). "
            "Within a tier, a platform's shipped default is listed above the rows of its own platform"
            + (f" ({', '.join(lifted)})" if lifted else "") + "; the other rows keep the estimate's order. "
            + ("Boundaries: " + "; ".join(starts) + "." if starts else "One tier.")
            + " (evals/README.md, \"Scoring (v5)\")")


ONE_MODEL_NOTE = ("— *(one-model reading)*: a row whose setting depends on one model or engine "
                  "(model_specific in board.json), listed beside that model's ranked row and never "
                  "ranked: the board ranks only settings that work on every model served "
                  "(docs/MODEL_CAMPAIGN.md, \"Board rules\").")


def _reading_kind(r: dict) -> str:
    """What a listed row is against the ranking, in plain words."""
    if r.get("budget_of"):
        budget = r.get("budget") or f"a larger per-unit budget than {r['budget_of']}"
        return f"{budget}; a budget reading of {r['budget_of']}, listed, not ranked"
    if r.get("replicate_of"):
        return (f"the same budget as {r['replicate_of']}: a repeat (another seed, or the same "
                "setup served differently), listed, not ranked")
    return "the ranked row's budget"


HIGHEST_NOTE = ("Ranks stay at one budget (the board above). This table shows, for each ranked "
                "model, the highest reading among all of its listed rows at any budget, with that "
                "budget stated; when it is the board run itself the last columns say so. The unit "
                "wall, the turn limits and the per-turn cap are the eval's limits, so a reading at "
                "a larger budget shows what the same weights and switches reach with more of them. "
                "Rows with a model-specific setting (one-model readings on the board above) are left "
                "out of this table. "
                "Single seed: the spread of a repeat is several units (docs/RESULTS.md, "
                "\"Every v5 configuration measured\").")


SOLVE_RATE_NOTE = (
    "The # is the board's rank: a model with a seed average is ranked by its Avg SCORE, one without by the mean "
    "of its setup's runs or its single run (the board above), and the tiers are on the same basis. Expected "
    "solved (E) is the number of the 71 units one run of the model's averaged setup solves on "
    "average: the units that vary across runs are rerun with k seeds and counted at their pass rate, the rest at "
    "their fixed outcome. The approximate 90% range estimates the mean pass count (E ± t·sd/√k, sd the larger of the "
    "repeats' sample SD and a Jeffreys floor); it is not the spread of one run, which the single-run totals show. "
    "pass^k: units solved in every one of the k runs (what an agent can be left alone with); pass@k: solved at least "
    "once (what the model can do). The Single runs column contains reconstructed seed totals. "
    "Fixed outcomes are reused, and missing repeats take the unit's observed pass rate. "
    "The board run is a separate full-suite measurement and can lie outside the seed range. "
    "\"not measured yet\": no solve-rate campaign has finished for that model; no number is imputed. \"measuring now\" / \"queued\": its repeats are running or waiting in a "
    "queue; the figure appears when the last seed is in. Platform: where the ranked row and the repeats ran. "
    "Method: docs/reports/SOLVE_RATE_PLAN-2026-12-21.md, section 3; "
    "how to read it: evals/README.md, \"Expected solve rate\".")


def _legend_k(solve_rate: list[dict]) -> tuple[int, list[int]]:
    """(k, seeds) of the legend: the campaigns' common k and seeds (the first
    campaign's when they differ; each figure still carries its own k's mark)."""
    s = next(x["solve_rate"] for x in solve_rate if x["solve_rate"])
    return s["k"], s["seeds"]


SEED_AVG_NOTE = (
    " Avg SCORE: the mean of the per-seed SCOREs, each seed's 71 outcomes being its repeats' outcome on the "
    "repeated units (one with no valid outcome counted at the unit's pass rate) and the fixed outcome on the rest, "
    "scored as the board scores a run; its average passed is Expected solved.")


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:.1f}"


def machine_order(rows: list[dict], defaults: list[dict], runs: list[dict] | None = None) -> list[dict]:
    """Numeric order within each known machine, independent of tier/default placement.

    Keep the board and seed setup IDs distinct. Never rank synthetic seed maxima,
    repeat-only rows, reference scaffolds or larger budgets as standalone models.
    """
    out = []
    models = {r["id"]: (r["model"], r["weights_id"]) for r in runs or [] if r.get("weights_id")}
    for platform in SOLVE_RATE_PLATFORMS:
        group = []
        for row in rows:
            if row.get("platform") != platform:
                continue
            s = row["solve_rate"]
            seeded = bool(s and "score_avg_exact" in s)
            group.append({
                "platform": platform, "display": row["display"], "board_run": row["ranked"],
                "setup": s["run"] if seeded else row["ranked"],
                "score": s["score_avg_exact"] if seeded else row["score"],
                "passed": s["passed_avg"] if seeded else row["passed"], "units": row["units"],
                "seeds": s["k"] if seeded else None,
                "score_range": [min(s["seed_scores"]), max(s["seed_scores"])] if seeded else None,
                "repeated": s["repeated"] if seeded else None,
                "short": len(s["short"]) if seeded else None,
                "default": any(d["platform"] == platform and (
                    d["run"] == row["ranked"] or (seeded and d["run"] == s["run"])
                    or (d["run"] in models and models[d["run"]] == models.get(row["ranked"])))
                    for d in defaults),
            })
        group.sort(key=lambda x: (-x["score"], -x["passed"], x["board_run"]))
        out.extend(dict(r, rank=i) for i, r in enumerate(group, 1))
    return out


def render_machine_order(b: dict, prefix: str = "") -> str:
    lines = ["<!-- generated by evals/v5_board.py: do not hand-edit -->", "",
             "Within each machine, sort by mean seed SCORE when measured, otherwise by the highest "
             "eligible shared-budget SCORE. Ties use passes then run ID. Default status has no effect. "
             "A single selected configuration has more opportunity to benefit from a lucky draw.", "",
             "Each seed estimate reuses fixed outcomes and fills missing repeats with that unit’s observed "
             "pass rate. The range spans the seed SCOREs. The last column counts units with missing repeats. "
             "Setup identifies the base run. The seed recipe may differ, as detailed below. The board run in the tier table is a separate full-suite measurement.", "",
             "| Machine | # | Model | SCORE | Passed | Basis | Setup | Seed SCORE range | Repeated units | Incomplete units |",
             "|---|---:|---|---:|---:|---|---|---|---:|---:|"]
    for x in b["machine_order"]:
        mark = " **(default)**" if x["default"] else ""
        basis = f"{x['seeds']}-seed estimate" if x["seeds"] else "Single configuration"
        span = "–".join(f"{v:.2f}" for v in x["score_range"]) if x["seeds"] else "—"
        count = f"{x['repeated']}/{x['units']} | {x['short']}" if x["seeds"] else "— | —"
        lines.append(f"| {SOLVE_RATE_PLATFORMS[x['platform']]} | {x['rank']} | {x['display']}{mark} | "
                     f"**{_r1(x['score']):.1f}** | {_num(x['passed'])}/{x['units']} | {basis} | "
                     f"{x['setup']} | {span} | {count} |")
    return "\n".join(lines)


def render_solve_rate(b: dict, prefix: str = "") -> str:
    """Each ranked model, in rank order, with its rank estimate and board run beside
    its expected solve rate over k seeds (board.json "solve_rate"), or "not measured yet"."""
    rows = b.get("solve_rate", [])
    best = {r["id"]: r for r in b.get("best", [])}
    ks = sorted({x["solve_rate"]["k"] for x in rows if x["solve_rate"]})
    k = str(ks[0]) if len(ks) == 1 else "k"
    lines = ["<!-- generated by evals/v5_board.py: do not hand-edit -->", "",
             "| # | Model | Platform | Rank SCORE | Board run | Passed | SCORE | "
             f"Expected solved, {k} seeds (90% range) | "
             f"Solved every run (pass^{k}) | Solved at least once (pass@{k}) | Single runs | SCORE per seed | "
             "Measured on | Report |",
             "|---:|---|---|---:|---|---:|---:|---|---:|---:|---|---|---|---|"]
    notes = []
    for i, x in enumerate(rows, 1):
        plat = SOLVE_RATE_PLATFORMS.get(x.get("platform"), "—")
        s = x["solve_rate"]
        has_avg = bool(s and "score_avg" in s)
        sm = seed_mark(s["symbol"], s["tooltip"]) if has_avg else ""
        avg = _rank_cells(best.get(x["ranked"], {}))[0]
        head = (f"| {i} | {x['display']} | {plat} | {avg} | {x['ranked']} | {x['passed']}/{x['units']} | "
                f"{x['score']:.1f} | ")
        if not s:
            p = x.get("pending")
            state = f"{SOLVE_RATE_STATES[p['state']]} (since {p['since']})" if p else "not measured yet"
            lines.append(head + f"{state} | — | — | — | — | — | — |")
            continue
        mark = ""
        if s["short"]:
            mark = "†" * (len(notes) + 1)
            notes.append(f"{mark} {x['display']}: {len(s['short'])} unit{'s' * (len(s['short']) != 1)} with fewer "
                         f"than {s['k']} valid repeats ({', '.join(s['short'])}); pass^{s['k']} leans optimistic and "
                         f"pass@{s['k']} pessimistic.")
        ksfx = f" (k = {s['k']})" if k == "k" else ""
        on = (f"{s['recipe']}; the setup of {s['run']}" + (f" (arm {s['arm']})" if s.get("arm") else "")
              + f"; seeds {s['seeds'][0]}–{s['seeds'][-1]}; {s['repeated']} units repeated, "
              f"{s['fixed_pass'] + s['fixed_fail']} fixed; {s['date']}")
        lines.append(head + f"**{s['e']:.1f} of {s['units']}** ({s['pct']:.1f}%; "
                     f"{s['lo']:.1f}–{s['hi']:.1f}){ksfx}{mark}" + (f" {sm}" if sm else "")
                     + f" | **{s['pass_all']}** | **{s['pass_any']}** | "
                     + ", ".join(_num(t) for t in s["single_runs"]) + " | "
                     + (", ".join(f"{v:.1f}" for v in s["seed_scores"]) if has_avg else "—")
                     + f" | {on} | [report]({prefix}{s['report']}) |")
    legend = [b["seed_avg_legend"] + SEED_AVG_NOTE] if b.get("seed_avg_legend") else []
    return _with_notes(lines, [rank_note(b)] + legend + [SOLVE_RATE_NOTE] + notes)


def render_highest(b: dict, prefix: str = "") -> str:
    """Each ranked model's board run (its printed row) and its highest reading at any budget."""
    runs = {r["id"]: r for r in b["runs"]}
    lines = ["<!-- generated by evals/v5_board.py: do not hand-edit -->", "",
             "| # | Model | Board run | Passed | SCORE | Highest reading by SCORE, any budget | Passed | SCORE | "
             "Its budget |",
             "|---:|---|---|---:|---:|---|---:|---:|---|"]
    for i, h in enumerate(b.get("highest", []), 1):
        rk, hi = runs[h["ranked"]], runs[h["highest"]]
        if hi["id"] == rk["id"]:
            tail = "the board run | — | — | — |"
        else:
            n = len(hi["lost"])
            lost = (f"; {n} unit{'s' * (n != 1)} lost to infrastructure, counted as "
                    f"{'fails' if n != 1 else 'a fail'}" if n else "")
            tail = (f"**{hi['id']}** | **{hi['passed']}/{hi['units']}** | **{hi['score']:.1f}** | "
                    f"{_reading_kind(hi)}{lost} |")
        lines.append(f"| {i} | {rk['display']} | {rk['id']} | {rk['passed']}/{rk['units']} | "
                     f"{rk['score']:.1f} | {tail}")
    return "\n".join(lines + ["", HIGHEST_NOTE])


def render_runs(b: dict, prefix: str = "") -> str:
    head = ("| Model | Weights | Host | Run | Configuration | Passed | SCORE | SOLVE | LANG | "
            + " | ".join(lbl for _, lbl in LANGS)
            + " | Mean / unit | " + EFF_HEAD + " | Units at once | Date | Result files | Status |")
    lines = ["<!-- generated by evals/v5_board.py: do not hand-edit -->", "",
             head, "|---|---|---|---|---|---:|---:|---:|---:|" + "---:|" * len(LANGS) + "---:|---:|---:|---|---|---|"]
    ordered = _runs_order(b["runs"])
    marks, notes = _footnotes(ordered)
    for r in ordered:
        m = marks.get(r["id"], "")
        run = r["id"] + (f" ({r['campaign_arm']})" if r["campaign_arm"] else "")
        files = ", ".join(f"[{f}]({prefix}evals/boards/v5/{f})" for f in r["files"])
        status = _status(r) + (f"; {r['note']}" if r.get("note") else "")
        if r["reference"]:
            status += f"; {r['passed_strict_wall']}/{r['units']} at the 1× wall"
        lines.append(f"| {r['display']} | {_weights_cell(r, prefix)} | {r['host'] or '—'} | {run} | {r['config']} | {r['passed']}/{r['units']}{m} | "
                     f"{r['score']:.1f} | {r['solve']:.1f} | {r['lang']:.1f} | "
                     + " | ".join(_langs(r)) + f" | {_mins(r['mean_s'])} | {_eff_cell(r)} | "
                     f"{_units_at_once(r)} | {r['date']} | {files} | {status} |")
    return _with_notes(lines, notes + _eff_notes(ordered) + _eff_foot(prefix, ordered))


def _rev(repo: str | None, rev: str | None) -> str:
    if not repo:
        return "—"
    if rev and _SHA.match(rev):
        return f"[`{repo}` @ `{rev}`](https://huggingface.co/{repo}/tree/{rev})"
    return f"`{repo}`" + (f" @ `{rev}`" if rev else "")


def render_weights(b: dict, prefix: str = "") -> str:
    """One table per weights entry a board run uses, in board order: exactly which
    file set, engine and serving setup each row measured."""
    order = []
    for r in b["best"] + b["runs"]:
        if r["weights_id"] not in order:
            order.append(r["weights_id"])
    lines = ["<!-- generated by evals/v5_board.py from evals/boards/v5/weights.json: do not hand-edit -->"]
    for wid in order:
        w = b["weights"][wid]
        if w["revision_kind"] == "hub":
            weights = _rev(w["repo"], w["revision"])
        elif w["revision_kind"] == "local":
            weights = (f"local pack `{w['local_id']}`, local revision `{w['revision']}` "
                       "(OpenBeast's content id: not a Hub commit"
                       + (f"; fingerprint `{w['fingerprint'][:16]}…`" if w.get("fingerprint") else "") + ")")
        elif w["revision_kind"] == "file-sha256" and not w["repo"]:
            weights = (f"local file `{w['file']}` (sha256 `{w['file_sha256']}`; built here, not on the Hub: "
                       "see Derived from)")
        elif w["revision_kind"] == "file-sha256":
            weights = f"`{w['repo']}`, file `{w['file']}` (sha256 `{w['file_sha256']}`)"
            if _SHA.match(str(w.get("revision"))):
                weights += f", checked at Hub revision `{w['revision']}`"
        else:
            weights = "not public (hosted)"
        rows = [("Weights", weights)]
        if w.get("derived_from"):
            d = w["derived_from"]
            rows.append(("Derived from", _rev(d["repo"], d.get("revision")) + f": {d['relation']}"))
        if w.get("base_model"):
            rows.append(("Base model", _rev(w["base_model"]["repo"], w["base_model"].get("revision"))))
        bpw = f"{w['bpw']:g} bpw" if w["bpw"] is not None else "—"
        rows += [("Format", f"{w['format']}, {bpw}" + (f" ({w['quant_detail']})" if w.get("quant_detail") else "")),
                 ("Variant", w["variant"]),
                 ("Stock or abliterated", "abliterated (an edit aimed at refusals)" if w["abliterated"] else "stock"),
                 ("Engine", f"{w['engine']}: {w['engine_version']}")]
        for key, name in (("image", "Image"), ("recipe", "Recipe")):
            if w.get(key):
                rows.append((name, w[key]))
        ctx = f"{w['context']:,} tokens" if w.get("context") else None
        rows += [("Speculative drafter", w["drafter"] or "none"),
                 ("KV cache", w["kv_dtype"] or "—"),
                 ("Context, streams", ", ".join(x for x in (ctx, f"{w['streams']} stream{'' if w['streams'] == 1 else 's'}" if w.get("streams") else None) if x) or "—"),
                 ("Hosts", w["hosts"])]
        if w.get("servings"):
            rows.append(("Serving per run", "; ".join(_serving_text(rid, w["servings"][rid]) for rid in w["runs"])))
        rows += [("Board runs", ", ".join(w["runs"])),
                 ("Evidence", w["evidence"])]
        lines += ["", f"**{w.get('display') or w['model']} · {w['label']}** (`{wid}`)", "", "| | |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in rows]
    return "\n".join(lines)


def _serving_text(rid: str, rec: dict) -> str:
    """One run's serving record in words (weights.json "servings")."""
    bits = []
    if rec["recipe_commit"] or rec["recipe_tag"]:
        bits.append("recipe " + " ".join(x for x in (rec["recipe_tag"], f"@ `{rec['recipe_commit']}`"
                                                    if rec["recipe_commit"] else None) if x))
    if rec["image_tag"]:
        bits.append(f"image `{rec['image_tag']}`")
    eng = f"engine `{rec['engine_commit'][:8]}`" if rec["engine_commit"] else "engine commit not recorded"
    bits.append(eng + (f" + {rec['patches']} patch{'es' * (rec['patches'] != 1)}" if rec["patches"] else ""))
    bits.append(f"{rec['ranks']} rank{'s' * (rec['ranks'] != 1)}")
    return f"{rid}: " + ", ".join(bits)


def _n(x: int | None) -> str:
    return "—" if x is None else f"{x:,}"


TOKENS_NOTE = """\
How to read it. **Prompt** and **completion** are what the serving engine reported
in each response's `usage`, added up over every request of every unit
(`agents/runner.py`; each result row's `tokens_prompt` and `tokens_completion`).
The agent re-sends its whole conversation every turn, so **prompt tokens re-count
the context on every turn**: they measure what the server was asked to read, not
unique text. A prompt-cache hit is still counted: every run's per-turn prompt is
full-context sized (medians 7.5K to 15K, never under ~4K, the system prompt and
task), and the runner keeps no cached count. **Completion includes thinking**: every turn in the kept agent logs that
hit the output cap with reasoning and no answer text reports exactly the cap in
`completion_tokens` (DeepSeek on TensorFold, Hy4-flash on vLLM, and Qwen3.8 on llama.cpp), so the
reasoning is in the count. GLM's thinking arms predate that log field: same
engine, unverified. **Per unit** is the total over the units with usage;
**per pass** is the total over the scored passes (the tokens spent for each
solved unit; the efficiency (generated tok/s per solved question) is a separate figure, in the next
section). **No usage**: units whose row recorded none
(wall-killed before the runner's partial-stats file of 2026-11-18; the reference
ledger records none at all), so that run's totals are an undercount. **Partial**:
wall-killed units counted to their last reply (the reply in flight is lost).
Only the board's merged rows count: a superseded infrastructure attempt is not
in the total. Each model counts with its own tokenizer and each engine reports its own
`usage`, so totals compare cleanly across runs of one model on one engine and
only roughly across models or engines. Single seed."""


def _hu(x: float, places: int = 0) -> str:
    """x rounded half up (decimal ROUND_HALF_UP on the float, as the website's
    Math.round) with thousands separators."""
    q = Decimal(repr(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return f"{q:,.{places}f}"


def _iqr(d: dict, scale: float = 1.0, places: int = 0, unit: str = "") -> str:
    """"median (p25–p75)" of a quartiles() ("—" when n == 0; "(IQR N/A)" when n == 1)."""
    if d["median"] is None:
        return "—"
    if d["p25"] is None:
        return f"{_hu(d['median'] / scale, places)} (IQR N/A){unit}"
    return (f"{_hu(d['median'] / scale, places)} ({_hu(d['p25'] / scale, places)}–"
            f"{_hu(d['p75'] / scale, places)}){unit}")


def _units_at_once(r: dict) -> str:
    j = r["efficiency"]["jobs"]
    return "—" if not j else str(j)


def _eff_cell(r: dict) -> str:
    """The board's efficiency cell: generated tok/s per solved question, median
    (IQR), † when solved units lack usage, ‡ when wall-killed passes are inside n."""
    e = r["efficiency"]
    if e["gen_tps"]["median"] is None:
        return _iqr(e["gen_tps"])
    return _iqr(e["gen_tps"]) + ("†" if e["n"] < e["solved"] else "") + ("‡" if e["partial"] else "")


def _eff_notes(rows: list[dict]) -> list[str]:
    """The † (solved units without usage) and ‡ (wall-killed passes, a lower
    bound) notes for the rows whose efficiency figure carries either mark."""
    out = []
    for r in rows:
        e = r["efficiency"]
        if e["gen_tps"]["median"] is not None and e["n"] < e["solved"]:
            k = e["solved"] - e["n"]
            out.append(f"† {r['display']}, {r['id']}: efficiency over {e['n']}/{e['solved']} solved units; "
                       f"{k} solved unit{'s' * (k != 1)} recorded no usage.")
    for r in rows:
        e = r["efficiency"]
        if e["gen_tps"]["median"] is not None and e["partial"]:
            k = e["partial"]
            out.append(f"‡ {r['display']}, {r['id']}: {k} of the {e['n']} measured solved units "
                       f"{'were wall-killed passes' if k != 1 else 'was a wall-killed pass'}, counted to the "
                       f"last reply over the full wall time, so {'their' if k != 1 else 'its'} tok/s is a lower bound.")
    return out


EFF_HEAD = "Efficiency, tok/s: median (IQR)"


_PLATFORM_ORDER = ("spark-pair", "rtx5090")


def _units_sentence(rows: list[dict]) -> str:
    """"4 on the DGX Spark pair, 1 on the RTX 5090 except its 6 rows at 4": the
    units at once each host's rows in this table ran with, derived from the
    rows (host_label of their hosts: a four-Spark row reads "4 on the 4× DGX
    Spark"), never a fixed string (reviews C08-16, U031-9, U035-7)."""
    per: dict[str, Counter] = {}
    order: dict[str, tuple] = {}
    for r in rows:
        label, j = host_label(r), r["efficiency"]["jobs"]
        if label and j:
            per.setdefault(label, Counter())[j] += 1
            p = platform_of(r)
            order[label] = (_PLATFORM_ORDER.index(p) if p in _PLATFORM_ORDER else len(_PLATFORM_ORDER), label)
    bits = []
    for label in sorted(per, key=order.__getitem__):
        (top, _), *rest = sorted(per[label].items(), key=lambda kv: (-kv[1], kv[0]))
        bit = f"{top} on the {label}"
        if rest:
            bit += " except its " + ", ".join(f"{n} row{'s' * (n != 1)} at {j}" for j, n in sorted(rest))
        bits.append(bit)
    return ", ".join(bits) or "none recorded"


def _eff_foot(prefix: str, rows: list[dict]) -> list[str]:
    return [f"{EFF_HEAD}: for each solved question, the tokens the model generated for it (completion, "
            "reasoning included) divided by the seconds it took to finish that question; the median over the "
            "solved questions, with the interquartile range (the middle half of them, p25–p75) in brackets. "
            "† some solved units recorded no usage (the figure is over n/solved); ‡ wall-killed passes are "
            "inside n (each counted to its last reply: a lower bound). Units at once: units the run ran "
            f"concurrently ({_units_sentence(rows)}). The generated tokens and the minutes "
            "per solved question, and the caveats: "
            f"[Efficiency]({prefix}docs/RESULTS.md#efficiency-per-solved-question)."]


# {units}: _units_sentence over the table's rows (render_efficiency), never a fixed string.
EFFICIENCY_NOTE = """\
How to read it. **Efficiency** is, for each question the model solved, the
tokens the model **generated** for it (the engine's completion tokens, reasoning
included) divided by the seconds it took to finish that question, in tokens per
second. A run's figure is the **median** over its solved questions, with the
**interquartile range** (IQR, p25–p75: the middle half of the solved questions)
in brackets. Beside it: the generated tokens and the minutes one solved question
took (each also median (IQR)). Per unit u: gen_u = tokens_completion, seconds_u =
elapsed_seconds (the agent process's wall time, start to finish), e_u = gen_u /
seconds_u. **n** (Measured) is the solved units with recorded usage and time (a
scored pass, after exclusions.json, whose row stands, is not from the result
cache and has tokens > 0 and elapsed > 0). Quartiles are linear
interpolation on the sorted values (numpy's default); the IQR is N/A when n < 2
and everything is N/A (—) when n = 0. **All units** is e_u over every measured
unit, pass or fail (withheld units and context overflows included; units lost to
infrastructure are in neither set). The IQR is the spread across questions inside
one run, not run-to-run noise and not a confidence interval. Why this shape: the
figure counts what the model wrote, not the prompt (which re-counts the whole
conversation every turn), and the median with its IQR is not pulled by the few
very long or very short questions; the earlier figure (prompt plus completion
tokens, mean ± SD, until 2026-12-17) had an SD of 41% to 120% of its mean, where
this IQR is 12% to 39% of its median. Caveats: each model counts with its own
tokenizer. Wall time includes tool execution (compiles, tests), sandbox overhead,
prompt processing and server queueing, so the figure is lower than the engine's
decode speed: it is the speed at which a solved answer arrives, not a decode
benchmark. Hardware and concurrency differ: **Units at once** (the column) is
the units the run ran concurrently, in this table {units}. At 1, e_u is the
whole host's (the card's) speed; above 1 it is one stream's share of the host;
never multiply by 4 (or by any units-at-once figure). **Wall-killed passes** count tokens to their last reply, so
their e_u is a lower bound; ‡ marks a run with any of them inside n (on the board
and run tables, and in a campaign report). † marks a run where some solved units
recorded no usage (wall-killed before the partial-stats file of 2026-11-18): the
figure is over n/solved. The reference ledger records no token usage (tok/s and
tokens N/A); its time per solved question is over its passes, run one at a time
in the Claude Code scaffold. Seed replicates and budget readings get the figures
and are never ranked. Single seed."""


def render_efficiency(b: dict, prefix: str = "") -> str:
    """Every run's efficiency quartiles, in the token table's order."""
    lines = ["<!-- generated by evals/v5_board.py: do not hand-edit -->", "",
             "| Model | Run | Units at once | Solved | Measured (n) | Efficiency, generated tok/s per solved "
             "question: median (IQR) | Generated tokens / solved question: median (IQR) | "
             "Minutes / solved question: median (IQR) | Wall-killed passes | "
             "All units, tok/s: median (IQR) (n) |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    ordered = sorted(b["runs"], key=lambda r: (r["reference"], r["model"], r["weights_id"],
                                               r["timestamp"], r["id"]))
    for r in ordered:
        e = r["efficiency"]
        run = r["id"] + (f" ({r['campaign_arm']})" if r["campaign_arm"] else "")
        if r["reference"]:
            lines.append(f"| {r['display']} | {run} | 1 (sequential, Claude Code scaffold) | {e['solved']} | 0/{e['solved']} | "
                         f"N/A: no token usage recorded | N/A | "
                         f"{_iqr(e['seconds'], 60, 1)} (n {e['seconds']['n']}) | — | — |")
            continue
        dag = "†" if e["n"] < e["solved"] else ""
        lines.append(f"| {r['display']} | {run} | {_units_at_once(r)} | {e['solved']} | {e['n']}/{e['solved']}{dag} | "
                     f"{_iqr(e['gen_tps'])} | {_iqr(e['gen_tokens'])} | "
                     f"{_iqr(e['seconds'], 60, 1)} | {e['partial']} | "
                     f"{_iqr(e['gen_tps_all'])} ({e['n_all']}) |")
    # † only: this table carries the wall-killed count in its own column
    notes = [n for n in _eff_notes(ordered) if n.startswith("†")]
    return "\n".join(lines + [""] + [n + "  " for n in notes[:-1]] + notes[-1:]
                     + ([""] if notes else [])
                     + [EFFICIENCY_NOTE.format(units=_units_sentence([r for r in ordered if not r["reference"]]))])


def render_tokens(b: dict, prefix: str = "") -> str:
    """Every run's token usage, in the runs table's order."""
    lines = ["<!-- generated by evals/v5_board.py: do not hand-edit -->", "",
             "| Model | Run | Prompt | Completion | Total | Units with usage | Per unit | Passed | Per pass | No usage | Partial |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    ordered = sorted(b["runs"], key=lambda r: (r["reference"], r["model"], r["weights_id"],
                                               r["timestamp"], r["id"]))
    for r in ordered:
        t = r["tokens"]
        run = r["id"] + (f" ({r['campaign_arm']})" if r["campaign_arm"] else "")
        if not t["units_with_data"]:
            lines.append(f"| {r['display']} | {run} | — | — | — | 0/{r['units']} | — | "
                         f"{r['passed']}/{r['units']} | — | {t['missing']} | 0 |")
            continue
        lines.append(f"| {r['display']} | {run} | {_n(t['prompt'])} | {_n(t['completion'])} | "
                     f"{_n(t['total'])} | {t['units_with_data']}/{r['units']} | {_n(t['per_unit'])} | "
                     f"{r['passed']}/{r['units']} | {_n(t['per_pass'])} | {t['missing']} | {t['partial']} |")
    return "\n".join(lines + ["", TOKENS_NOTE])


def render_defaults(b: dict, prefix: str = "") -> str:
    """The shipped default per platform (board.json "defaults"), with its measured row."""
    runs = {r["id"]: r for r in b["runs"]}
    lines = ["<!-- generated by evals/v5_board.py: do not hand-edit -->", "",
             "| Platform | Default model | Weights | Row | Board rank | Rank SCORE | Rank passed | "
             "Passed | SCORE | " + EFF_HEAD + " | Units at once | "
             "Agent setup | Since | Decision | Previous default |",
             "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|"]
    shown, tops = [], []
    avg = {x["id"]: x for x in b.get("best", []) if x.get("rank_basis")}
    for d in b.get("defaults", []):
        r = runs[d["run"]]
        prev = "; ".join(f"{runs[p['run']]['display']} (`{p['run']}`, `AGENT_PROFILE={p['agent_profile']}`), "
                         f"{p['from']} to {p['until']}" + (f", now the {p['role']}" if p.get("role") else "")
                         for p in d.get("previous", [])) or "—"
        ranked = avg.get(r["id"]) or next((x for x in avg.values()
                  if r.get("weights_id") and x.get("weights_id") == r["weights_id"]
                  and x["model"] == r["model"]), None)
        a_score, a_passed = _rank_cells(ranked or {})
        place = f"#{ranked['rank']} (tier {ranked['tier']})" if ranked else "—"
        lines.append(f"| {d['label']} | **{r['display']}** | {_weights_cell(r, prefix)} | `{r['id']}` | "
                     f"{place} | {a_score} | {a_passed} | "
                     f"{r['passed']}/{r['units']} | {r['score']:.1f} | {_eff_cell(r)} | {_units_at_once(r)} | "
                     f"`AGENT_PROFILE={d['agent_profile']}` | "
                     f"{d['since']} | [record]({prefix}{d['decision']}) | {prev} |")
        shown.append(r)
        tops.append(platform_top_note(b, d))
    legend = [b["seed_avg_legend"]] if b.get("seed_avg_legend") and any(x.get("seed_avg") for x in avg.values()) else []
    return _with_notes(lines, [rank_note(b)] + legend + [t for t in tops if t] + _eff_notes(shown)
                       + _eff_foot(prefix, shown) if shown else [])


def platform_top(b: dict, platform: str) -> dict | None:
    """The top-ranked row of a platform (platform_of its run), None without one."""
    runs = {r["id"]: r for r in b["runs"]}
    return next((r for r in b["best"] if not r["reference"] and platform_of(runs[r["id"]]) == platform), None)


def platform_top_note(b: dict, d: dict) -> str | None:
    """A line when a platform's top-ranked model is not its shipped default:
    the rank never switches a default (a human decision, board.json
    "defaults"), so the board says so and leaves the default as it is."""
    top = platform_top(b, d["platform"])
    runs = {r["id"]: r for r in b["runs"]}
    mine = runs[d["run"]]
    if top is None or (top["model"], top["weights_id"]) == (mine["model"], mine["weights_id"]):
        return None
    avg = top.get("seed_avg")
    label = seed_mark(avg["symbol"], avg["tooltip"]) if avg else top["rank_label"]
    return (f"{d['label']}: the top-ranked model, {top['display']} (#{top['rank']}, tier {top['tier']}, "
            f"{top['rank_score']:.1f} {label}), is not the shipped default ({mine['display']}); "
            "the default changes only by a decision recorded in board.json \"defaults\".")


def _study_role(r: dict) -> str:
    if r["reference"]:
        return "reference"
    role = (f"repeat of {r['replicate_of']}" if r.get("replicate_of") else
            f"budget reading of {r['budget_of']}" if r.get("budget_of") else
            "foreign harness, never ranked" if r.get("foreign_harness") else "arm")
    missing = sum(1 for why in r.get("lost", {}).values() if why == "missing")
    if missing:
        role += f" (partial: {r['units'] - missing} of {r['units']} units)"
    return role + ("; one-model reading" if r.get("model_specific") else "")


def render_study_rows(b: dict, prefix: str = "") -> str:
    """Appendix A of the ablation study: every board row, in board order, with
    its pass counts, scores, token sums, mean time per unit and role."""
    lines = ["<!-- generated by evals/v5_board.py: do not hand-edit -->", "",
             "| Row | Model | Passed | Raw | SCORE | SOLVE | LANG | Prompt tokens | Completion tokens | Mean s/unit | Role |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in b["runs"]:
        t = r.get("tokens") or {}
        secs = "—" if r["mean_s"] is None else f"{r['mean_s']:.1f}"
        lines.append(f"| {r['id']} | {r['display']} | {r['passed']}/{r['units']} | {r['passed_raw']} | "
                     f"{r['score']:.1f} | {r['solve']:.1f} | {r['lang']:.1f} | {_n(t.get('prompt'))} | "
                     f"{_n(t.get('completion'))} | {secs} | {_study_role(r)} |")
    return "\n".join(lines)


RENDER = {"machine_order": render_machine_order, "board": render_board, "solve_rate": render_solve_rate, "highest": render_highest, "runs": render_runs, "tokens": render_tokens,
          "efficiency": render_efficiency, "weights": render_weights, "defaults": render_defaults,
          "study_rows": render_study_rows}


def splice(text: str, name: str, body: str) -> str | None:
    """text with the block `name` replaced by body; None if the markers are absent."""
    start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
    i, j = text.find(start), text.find(end)
    if i < 0 or j < i:
        return None
    return text[:i + len(start)] + "\n" + body + "\n" + text[j:]


# The blocks each doc must carry. HANDBOOK.md shows the board and the highest readings;
# docs/RESULTS.md holds every generated block.
REQUIRED_BLOCKS = {"HANDBOOK.md": ("v5-board", "v5-solve-rate", "v5-highest"),
                   os.path.join("docs", "RESULTS.md"): tuple(n for n in BLOCKS if n != "v5-study-rows"),
                   STUDY: ("v5-study-rows",)}
_BLOCK_WHY = {"v5-solve-rate": " (the expected solve rate over repeated seeds, beside each ranked row)",
              "v5-highest": " (each ranked model's highest reading at any budget)",
              "v5-weights": " (the weights behind every row)",
              "v5-tokens": " (the token usage of every run)",
              "v5-efficiency": " (the efficiency of every run, generated tok/s per solved question, median (IQR))",
              "v5-runs": " (every run of every model)",
              "v5-defaults": " (the shipped default per platform)",
              "v5-study-rows": " (Appendix A, every row on the board)"}


def marker_problem(text: str, name: str) -> str | None:
    """"missing" when neither marker of block `name` is in text, "damaged"
    when they are not exactly one start followed by one end, else None."""
    start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
    ns, ne = text.count(start), text.count(end)
    if not ns and not ne:
        # a marker with a typo still names the block: damaged, not absent
        return "damaged" if re.search(rf"<!--\s*{re.escape(name)}:", text) else "missing"
    if ns != 1 or ne != 1 or text.find(end) < text.find(start):
        return "damaged"
    return None


def update_docs(b: dict, write: bool, root: str = REPO_ROOT) -> list[str]:
    """Regenerate every block present in DOCS. Returns the stale (doc, block)
    names; with write=True they are rewritten. A doc that lacks a block it
    must carry (REQUIRED_BLOCKS) is drift too, and so is a block whose
    markers are damaged (one of the pair gone or misspelled, a duplicate, end
    before start): splice() skips such a block, so without this a stale doc
    passed --check for ever (audit 2026-12-13). A doc with a marker problem is
    reported and never rewritten."""
    stale = []
    for rel, prefix in DOCS.items():
        path = os.path.join(root, rel)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        problems = []
        for name in BLOCKS:
            why = marker_problem(text, name)
            if why == "damaged":
                problems.append(f"{rel}: damaged {name} markers (need one "
                                f"<!-- {name}:start --> followed by one <!-- {name}:end -->)")
            elif why == "missing" and name in REQUIRED_BLOCKS.get(rel, ()):
                problems.append(f"{rel}: no {name} block{_BLOCK_WHY.get(name, '')}")
        if problems:
            stale += problems
            continue
        new = text
        for name, kind in BLOCKS.items():
            out = splice(new, name, RENDER[kind](b, prefix))
            if out is not None:
                new = out
        if new != text:
            stale.append(rel)
            if write:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(new)
    return stale


# --- --add ----------------------------------------------------------------------------

def add_run(board: dict, run_id: str, model: str, config: str, files: list[str],
            campaign_arm: str | None = None, note: str | None = None,
            reference: bool = False, host: str | None = None,
            board_dir: str = BOARD_DIR, weights_id: str | None = None,
            replicate_of: str | None = None, budget_of: str | None = None,
            budget: str | None = None, model_specific: str | None = None,
            serving_change: str | None = None,
            foreign_harness: str | None = None, copy_files: bool = True,
            hosts: dict | None = None) -> dict:
    """Copy files into board_dir and record the run (replacing one with the same id).
    hosts = {"class", "count"} (board.json runs[].hosts; required from
    HOSTS_REQUIRED_FROM on, see run_hosts).
    copy_files=False records the run only (add_run_checked validates it first).
    weights_id names the run's weights.json entry; build() refuses a run without one.

    Re-adding an existing id (to append a repair file, say) keeps every key the
    call does not give: a seed replicate stays a replicate_of row and a budget
    reading a budget_of row (and a model_specific or foreign_harness row stays
    one). Dropping the
    marker made the row rankable (audit 2026-12-13: re-adding DS-T2-H11-W8
    seated the 8x-wall reading)."""
    names = []
    for src in files:
        dst = os.path.join(board_dir, os.path.basename(src))
        if copy_files and os.path.abspath(src) != os.path.abspath(dst):
            shutil.copyfile(src, dst)
        names.append(os.path.basename(src))
    old = next((r for r in board["runs"] if r["id"] == run_id), None)
    run = dict(old or {})
    run.update({"id": run_id, "model": model, "config": config, "files": names})
    if weights_id:
        run["weights_id"] = weights_id
    for k, v in (("host", host), ("campaign_arm", campaign_arm), ("note", note),
                 ("replicate_of", replicate_of), ("serving_change", serving_change),
                 ("budget_of", budget_of), ("budget", budget),
                 ("model_specific", model_specific), ("foreign_harness", foreign_harness)):
        if v:
            run[k] = v
    if hosts:
        run["hosts"] = dict(hosts)
    if reference:
        run["reference"] = True
    board["runs"] = [r for r in board["runs"] if r["id"] != run_id] + [run]
    return board


def board_privacy_hits(path: str) -> list[str]:
    """Why a result file must not enter the board on privacy grounds ([] =
    clean): the repo-wide scan (evals/privacy_scan.py), plus two rules only a
    board file has. It records the tailnet as a placeholder base_url, so any
    .ts.net name is a leak, and no Claude scratchpad path belongs in one
    (review U091-1: 45 committed files carried home paths before the
    2026-12-26 scrub)."""
    hits = privacy_scan.scan_file(path)
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return hits
    if ".ts.net" in text:
        hits.append("a .ts.net name (a board file names the tailnet as a placeholder)")
    if re.search(r"/tmp/claude-\d+/", text):
        hits.append("a Claude scratchpad path")
    return hits


@contextlib.contextmanager
def staged_board_dir(files: list[str], board_dir: str = BOARD_DIR):
    """A scratch view of board_dir (symlinks) with `files` laid over it by
    basename: what the directory would hold after the add, without writing it."""
    tmp = tempfile.mkdtemp(prefix="v5-board-add-")
    try:
        root = os.path.abspath(board_dir)
        for name in os.listdir(root):
            os.symlink(os.path.join(root, name), os.path.join(tmp, name))
        for src in files:
            dst = os.path.join(tmp, os.path.basename(src))
            if os.path.lexists(dst):
                os.remove(dst)
            os.symlink(os.path.abspath(src), dst)
        yield tmp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def add_run_checked(board: dict, run_id: str, model: str, config: str, files: list[str],
                    board_dir: str = BOARD_DIR, build_kw: dict | None = None, **kw) -> dict:
    """add_run, validated BEFORE a file is copied or the board is changed: the
    new board is built against a staged view of board_dir, and a refusal
    (ValueError, or whatever a result file that does not load raises) leaves
    board_dir and `board` as they were. A refused --add used to leave its files
    behind, over a committed result file of the same basename (audit 2026-12-13)."""
    missing = [f for f in files if not os.path.isfile(f)]
    if missing:
        raise ValueError(f"not a file: {', '.join(missing)}")
    # A result file is laid into board_dir by basename: one that already belongs
    # to another run would rescore that run on the new bytes without a word
    # (review U031-8). The same bytes are fine (a shared file); run_id's own
    # files may be replaced (re-adding a run with a repaired file).
    owners = {f: r["id"] for r in board["runs"] if r["id"] != run_id for f in r.get("files", [])}
    for src in files:
        name = os.path.basename(src)
        dst = os.path.join(board_dir, name)
        if name in owners and not (os.path.isfile(dst) and filecmp.cmp(src, dst, shallow=False)):
            raise ValueError(f"{name} is already a result file of run {owners[name]}: "
                             "rename the new file (result names carry their run's timestamp)")
    for src in files:
        hits = board_privacy_hits(src)
        if hits:
            raise ValueError(f"{os.path.basename(src)} carries private data ({'; '.join(sorted(set(hits)))}): "
                             "scrub it (evals/CHANGELOG.md 2026-12-26 shows the mapping) and add it again")
    trial = add_run(copy.deepcopy(board), run_id, model, config, files,
                    board_dir=board_dir, copy_files=False, **kw)
    with staged_board_dir(files, board_dir) as tmp:
        # board_dir's own exclusions.json, so an add that drops a file an
        # exclusion names is refused before anything is written
        kw_build = {"exclusions": load_exclusions(os.path.join(board_dir, "exclusions.json")),
                    **(build_kw or {})}
        build(trial, base_dir=tmp, **kw_build)
    return add_run(board, run_id, model, config, files, board_dir=board_dir, **kw)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write", action="store_true", help="rewrite the generated blocks of every doc in DOCS")
    ap.add_argument("--check", action="store_true", help="exit 1 if a doc block is stale")
    ap.add_argument("--add", metavar="RUN_ID", help="record a new run from FILES (then --write)")
    ap.add_argument("--model")
    ap.add_argument("--weights-id", help="the run's entry in evals/boards/v5/weights.json (required with --add)")
    ap.add_argument("--config")
    ap.add_argument("--host")
    ap.add_argument("--hosts", metavar="CLASS:COUNT",
                    help="the machines that served the run, e.g. dgx-spark:4 or rtx5090:1 "
                         f"(classes: {', '.join(HOST_CLASSES)}); required for a run dated "
                         f"{HOSTS_REQUIRED_FROM} or later")
    ap.add_argument("--campaign-arm")
    ap.add_argument("--note")
    ap.add_argument("--reference", action="store_true", help="the run is a reference ledger (.jsonl)")
    ap.add_argument("--replicate-of", metavar="RUN_ID",
                    help="with --add: the run is a seed replicate of RUN_ID (listed, never ranked)")
    ap.add_argument("--serving-change", metavar="TEXT",
                    help="with --replicate-of: the repeat serves the same weights and switches differently "
                         "(the micro-batch, the units at once, a request field set in front of the server), "
                         "in one plain line; such a repeat is not of the same setup and never enters its mean")
    ap.add_argument("--budget-of", metavar="RUN_ID",
                    help="with --add: the run is a larger-budget reading of RUN_ID (listed, never ranked)")
    ap.add_argument("--budget", metavar="TEXT",
                    help="with --budget-of: its budget in one plain line, e.g. \"four times the unit wall; "
                         "turns and the 8,192-token per-turn cap unchanged\"")
    ap.add_argument("--model-specific", metavar="TEXT",
                    help="with --add: the run's setting depends on one model or engine, in one plain line "
                         "naming the setting and the evidence (a one-model reading, listed, never ranked)")
    ap.add_argument("--foreign-harness", metavar="TEXT",
                    help="the run was driven by an outside harness (evals/xharness): one line naming it, "
                         "its version and mode; listed, never ranked")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()

    if a.add:
        if not (a.model and a.config and a.weights_id and a.files):
            ap.error("--add needs --model, --weights-id, --config and at least one result file")
        hosts = None
        if a.hosts:
            cls, _, n = a.hosts.partition(":")
            if cls not in HOST_CLASSES or not n.isdigit() or int(n) < 1:
                ap.error(f"--hosts {a.hosts!r}: CLASS:COUNT, CLASS one of {', '.join(HOST_CLASSES)}")
            hosts = {"class": cls, "count": int(n)}
        # validated on a staged view first: a refused add copies nothing
        board = add_run_checked(load_board(), a.add, a.model, a.config, a.files,
                                campaign_arm=a.campaign_arm, note=a.note, reference=a.reference,
                                host=a.host, weights_id=a.weights_id,
                                replicate_of=a.replicate_of, serving_change=a.serving_change,
                                budget_of=a.budget_of, budget=a.budget,
                                model_specific=a.model_specific, foreign_harness=a.foreign_harness,
                                hosts=hosts)
        with open(BOARD_FILE, "w", encoding="utf-8") as f:
            json.dump(board, f, indent=2, ensure_ascii=False)
            f.write("\n")
        a.write = True

    try:
        b = build()
    except ValueError as e:
        if not a.check:
            raise
        # a refusal of build() (weights, exclusions, solve rate, ...) is a
        # finding of --check, not a traceback (review U031-11)
        for line in str(e).splitlines():
            print(f"  PROBLEM {line}", file=sys.stderr)
        return 1
    board_now = load_board()
    overflow = overflow_problems(board_now, load_overflow())
    voided = voided_problems(board_now, load_voided())
    for p in overflow:
        print(f"  OVERFLOW {p}", file=sys.stderr)
    for p in voided:
        print(f"  VOIDED {p}", file=sys.stderr)
    if a.check or a.write:
        for p in foreign_harness_warnings(board_now):
            print(f"  WARN {p}", file=sys.stderr)
    if a.check:
        stale = update_docs(b, write=False)
        for s in stale:
            print(f"  DRIFT {s}: run `python3 evals/v5_board.py --write`")
        if not stale:
            print("  OK   v5 board blocks in " + ", ".join(DOCS))
        if not overflow:
            print("  OK   every server_error row has a context-overflow verdict (overflow.json)")
        if not voided:
            print("  OK   every voided.json entry names a board file and units a later file of its run reran")
        # build() above refused an entry that names no run, file or unit of the board
        print("  OK   every exclusions.json entry names a run, file and unit of the board")
        return 1 if stale or overflow or voided else 0
    if a.write:
        bad = 0
        for s in update_docs(b, write=True):
            if s in DOCS:
                print(f"  wrote {s}")
            else:           # a missing or damaged block: nothing was written to that doc
                print(f"  NOT WRITTEN {s}", file=sys.stderr)
                bad = 1
        return bad
    if a.json:
        print(json.dumps(b, indent=2))
    else:
        print(render_board(b))
    return 0


if __name__ == "__main__":
    sys.exit(main())
