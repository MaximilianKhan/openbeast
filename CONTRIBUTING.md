# Contributing to OpenBeast

OpenBeast is a self-hosted AI workstation: llama.cpp serving, a 19-tool
agent arsenal (two surfaces — the identity tool server for the browser, the
MCP server for the terminal), browser + terminal frontends, RBAC, and an eval suite (the current one
is v5.0: 71 scored units over 34 base tasks; `python3 evals/suite_stats.py`
prints the counts). Contributions welcome — here's how to
land one cleanly.

**It also splits across machines.** The **rig** runs the full stack; any
Mac/Linux box can install **client mode** (`scripts/setup-client.sh`), which
runs the same tool arsenal *locally* and sends only inference to the rig over
Tailscale — mediated by the versioned `/api/slot` discovery contract and,
optionally, **beast-gate** (`agents/edge.py`), the identity-aware inference
edge. So `agents/tools.py`, `agents/mcp_server.py`, and `scripts/client*.sh`
are **client-facing**: a change there ships to other people's laptops, not just
the rig. Read [`docs/BEAST_SLOT.md`](docs/BEAST_SLOT.md) and
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) before touching them.

By participating you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).
Found a security issue? Do **not** open a public issue — see
[SECURITY.md](SECURITY.md).

## Dev setup

```bash
git clone https://github.com/MaximilianKhan/openbeast && cd openbeast
./scripts/pydeps.sh install  # the hash-pinned Python deps
pip install pytest           # the only extra the CPU-only test suite needs
```

Most development doesn't need a GPU at all: the test suite is CPU-only.
`./bootstrap.sh --minimal` is not a dev setup: it skips only Docker, still
builds llama.cpp and downloads the ~20 GB default weight, refuses macOS and
hard-fails under 24 GB VRAM. Use it only on a rig.

## Before you open a PR

Run what CI runs, so nothing surprises you in review:

```bash
# Tests (the CI 'test' job)
./tests/run_tests.sh                 # every shell suite + the named pytest blocks + the rest of
                                     #   pytest, each file once; --timeout=300 when pytest-timeout
                                     #   is installed; partial and NOT RUN suites listed at the end
./tests/run_tests.sh --strict        # ...and a skipped dependency is a FAILURE (a box with every
                                     #   dependency installed: the rig, the Linux test image)
python3 -m pytest tests/ -q          # full suite (6,000+ tests, CPU-only)

# Quality gates (the CI 'PR quality' jobs) — install once:
#   pip install --user ruff pip-audit shellcheck-py
ruff check agents evals tests scripts extensions --select E9,F   # syntax + undefined names
git ls-files -z '*.sh' | xargs -0 shellcheck -S error           # every tracked shell script
git ls-files -z '*.sh' | xargs -0 -n1 bash -n                    # ...and its syntax under bash (CI's sweep)
pip-audit -r agents/requirements.txt  --disable-pip --no-deps  # dependency CVEs — the direct pins
pip-audit -r agents/requirements.lock --disable-pip --no-deps  # …and the whole hash-pinned closure
./scripts/pydeps.sh verify            # the lock is current against requirements.txt
python3 evals/suite_stats.py --check  # docs cite the generated eval counts
```

Two workflows gate every PR when GitHub Actions is on (it is off for now;
see [CI is off](#ci-is-off-check-locally-before-merging) below):

- **`ci.yml`** — installs the hash-pinned closure (`pip --require-hashes -r
  agents/requirements.lock`) and checks the lock is current
  (`pydeps.sh verify`), then the full pytest + structure suite, the
  doc-count check, the variant-spec audit, and a repo-wide `bash -n` sweep.
- **`pr-quality.yml`** — ShellCheck (error severity), Ruff (E9,F),
  pip-audit, and "Lock matches a fresh resolve". The audit
  (`.github/scripts/audit_all.sh --pr`, judged by
  `.github/scripts/audit_gate.py`) audits each requirements file at the PR
  head and, for a file the PR changes, at its base too, and goes red only on
  an advisory the change **introduces**; an advisory already present on the
  base, against a pin this PR does not touch, is a warning. A PR whose base
  commit cannot be fetched fails the check (re-run it) instead of passing
  ungated.

A weekly `dependency-audit.yml` (Mondays, and on manual dispatch,
`audit_all.sh --scheduled`) audits the same files and fails only on a
finding that has a fix. Both take their list from `audit_all.sh --list`:
every tracked `*requirements*.txt` / `*requirements*.lock`, today the
agents pins and lock (`agents/requirements.{txt,lock}`), CI's own tool pins
(`.github/ci-requirements/{audit,lint,test}.txt`), Open-Jev
(`scripts/instinct/openjev/requirements.txt`), Project Maya
(`scripts/engines/maya/requirements.{txt,lock}`) and the xharness lock
(`evals/xharness/mini-requirements.lock`). A dependency pip-audit cannot
audit (not on PyPI) is a warning, never silently clean. The weekly
workflow is the one left active while CI is off; run the same audit
locally on demand with `scripts/gate.sh --audit` (online).

Dependabot (`.github/dependabot.yml`) proposes a release only after it has
been public for **14 days**, the rule every hand-picked pin here follows;
security updates are not delayed. It watches `agents/requirements.txt` and
the workflows' actions; container images are digest-pinned and bumped by
hand (`scripts/update.sh --images`, [`docs/UPDATING.md`](docs/UPDATING.md)).

**While CI is off, `/agents` version updates are switched off**
(`open-pull-requests-limit: 0`; security updates still open). Dependabot
edits only `requirements.txt`, and the workflow that regenerates
`agents/requirements.lock` on its PR branch (`dependabot-relock.yml`) does
not run, so every such PR was born lock-stale and closed by hand. Python
bumps land as **one manual bundle PR**: edit the pins in
`agents/requirements.txt` (each release at least 14 days old), run
`./scripts/pydeps.sh lock`, `bash tests/test_supply_chain.sh` and
`scripts/gate.sh`, and commit both files together (`update.sh --python`
bumps to the newest release, which can be inside the 14 days). A security-update PR from Dependabot is
re-landed the same way. `./scripts/land-dependabot.sh` refuses at once while
Actions or any of `ci.yml`, `pr-quality.yml`, `dependabot-relock.yml` is
disabled.

With Actions on, the chain is automatic: `dependabot-relock.yml` runs only
on Dependabot's PRs, regenerates the lock for the bumped `requirements.txt`
and pushes it to the PR branch, and `./scripts/land-dependabot.sh` lands
the PRs one at a time (rebase → relock → approve the held CI runs → merge).
With no arguments it takes only the PRs that touch
`agents/requirements.txt`; pass a PR number to land any other (a
github-actions bump has no lock, so it waits for the rebase only, then the
same checks and merge) — see [`docs/UPDATING.md`](docs/UPDATING.md). Set
the pip entry's `open-pull-requests-limit` back to 5 when CI returns.
**Never bump `requirements.txt` without the lock**: `update.sh --python`
regenerates it, and CI goes red on a commit that moves one without the
other.

### CI is off: check locally before merging

**Since 2026-11-17, GitHub Actions is turned off for this repo (cost).** The
workflows above are still the definition of "green", but nothing runs them,
so the author runs them before merging. Until a free local runner replaces
this (`docs/TODO.md`, "A free local CI runner"):

1. **On the Mac (or any dev box), the PR's head commit, in a clean tree:**
   `scripts/gate.sh`, with a Python ≥ 3.11 that has the locked deps (the
   eval venv works: `~/.local/opt/openbeast-eval-venv/bin/python`):

   ```bash
   PY=~/.local/opt/openbeast-eval-venv/bin/python scripts/gate.sh            # full: ruff E9,F, shellcheck -S error, suite_stats/v5_board --check, pytest tests/
   PY=~/.local/opt/openbeast-eval-venv/bin/python scripts/gate.sh --quick    # a docs-only PR: the doc-pinning tests instead of the whole pytest run
   scripts/gate.sh --linux                                                   # the same commit in the Linux test image (docker): tests/run_tests.sh, then a hash-checked dry run of the lock there (ONLINE; --offline skips it). On Apple Silicon the image is aarch64 Linux: the Sparks' platform, CI's ubuntu-24.04-arm leg
   PY=~/.local/opt/openbeast-eval-venv/bin/python scripts/gate.sh --audit    # adds the weekly dependency audit (ONLINE, opt-in; needs pip-audit from .github/ci-requirements/audit.txt)
   ```

   **Never run the checks in your working checkout only.** `gate.sh` makes a
   fresh `git worktree add --detach` of the commit, so a file that exists in
   your checkout but not in the commit (untracked, or hidden by
   `.gitignore`) cannot make it pass: #314 merged a `main` on which 17 Basalt
   tests failed, because its profile was ignored by `*.env` and only the
   author's tree had it. The Mac baseline is **0 failed**: tests that need
   Linux (`/proc`, GNU `stat`/`sed`/`grep -P`, bash ≥ 4) carry the
   `linux_only` marker (`tests/conftest.py`) and skip there, so any failure
   is new. Paste the summary block (commit, one line per step) into the PR
   body.

   For a docs change, also check that every `#anchor` link in the files you
   touched resolves (the doc-pinning tests do not cover every page).

2. **The Linux-only shell suites on spark-2, in a temp clone.** Several
   suites need GNU userland (`grep -z`, util-linux `flock`, GNU `sed`),
   `netplan`, or other things macOS lacks, and they must run from a real
   repository checkout, not a copied tree (`test_uninstall.sh` and others
   fail from a non-repo copy). spark-2 runs no OpenBeast service, so a
   scratch clone there disturbs nothing:

   ```bash
   ssh spark-2.<tailnet>.ts.net 'set -e; d=$(mktemp -d); trap "rm -rf $d" EXIT
     git clone -q --branch <pr-branch> https://github.com/MaximilianKhan/openbeast "$d/ob"
     cd "$d/ob" && ./tests/run_tests.sh'
   ```

   `tests/run_tests.sh` runs the shell suites the CI shell jobs ran, plus the
   tool tests and pytest. `./tests/run_tests.sh --strict` makes a skipped
   dependency a failure (`tests/lib/skip.sh`), as CI=true does: a box with
   every dependency installed should skip only what depends on the host
   itself (an OS, a kernel feature, root), and those stay skips. Never run
   it in spark-1's `~/openbeast`: that checkout is the live command center. Offline, clone from a bundle instead
   of GitHub.

3. **Merge with admin rights, results in the PR body.** Put what you ran and
   what it printed (pass counts, `OK` lines, any skip and why) in the PR
   description, then:

   ```bash
   gh pr merge <N> --merge --admin
   ```

   `--admin` is only for the missing status checks. It is not a licence to
   merge a red local run: a failing check is fixed, or the PR body says
   exactly why it is unrelated (with the same failure shown on `main`).

House rules the suite enforces (so you don't discover them in review):

- **Shell**: `set -euo pipefail` on entry points; no command substitution
  of a fallible pipeline without `|| true`; no hardcoded `0.0.0.0` (bind
  comes from `lib/conf.sh`); weights paths go through `lib/weights.sh`.
- **Subprocesses in Python**: never bare `subprocess.run(shell=True,
  timeout=...)` — use `run_reaped` (whole-process-group kill, output
  capping, rlimits). History: an orphaned grandchild once ate 122 GB of
  RAM + all swap. See `docs/TODO.md` post-mortem.
- **Tool changes**: `agents/tools.py` is the single source of truth for the
  primitives; `agents/mcp_server.py` wraps it and adds the MCP-only tools
  (skill, agent control, artifacts, `language_reference`, `platform_docs`).
  `docs/TOOLS.md` pins the count (19) and `tests/test_tools.py` asserts it, so a new tool is
  a doc change in the same PR. Note the two era-hashed files (`tools.py`,
  `runner.py`): touching either rolls the eval cache era (`scripts/eval-era.sh`),
  which is why the artifact and language tools live in `mcp_server.py`.
- **New config key**: it lands in **three** places in the *same* change —
  `scripts/lib/conf.sh` (the resolver, and the only authority on defaults),
  `openbeast.conf.example` (commented, with the env override named), and the
  configuration table in `docs/REFERENCE.md`. A key that exists in only one or
  two of those is how the table went twelve keys stale. Mind the export
  discipline already in `conf.sh`: only export when non-empty, because an
  exported empty string still reads as "set" downstream.
- **`/api/slot` is a versioned contract**, not an internal JSON blob —
  `tests/test_beast_slot.py` pins its field names and the `ctx_shared` /
  `ctx_total` capacity math. Adding a field is *additive*: bump `beast_slot`,
  leave `min_client` alone. **Renaming or repurposing** a field breaks every
  deployed client and forces an explicit decision to raise `min_client` —
  make that call in the PR description, not in a test edit. Same rule for
  `.run/clients.json`, the registry schema shared with `agents/edge.py`.
- **Skills**: after editing any `skills/*/SKILL.md`, run
  `python3 scripts/generate-skill-index.py` (CI fails on a stale index). A
  new skill written here must also be named in `skills/IN_HOUSE_SKILLS.txt`,
  or `skill-import.sh verify` fails (see `skills/README.md`).

## Adding an eval task

Follow `skills/eval-task-author/SKILL.md` — it encodes the pitfalls that
actually burned us (substring lints, input-type ambiguity, unpinned
randomness). Every task needs a reference implementation that passes
validation and a wrong implementation that fails it. Multi-language
variants: `skills/eval-variant-porter/SKILL.md`, then
`python3 tests/audit_variants.py`.

Don't change existing task specs/validations casually: the leaderboard
in `docs/RESULTS.md` is only comparable across runs of identical tasks.
Spec changes ship in batches, with a note in `docs/RESULTS.md` that
prior scores predate them.

## Hardware profiles

Own a GPU tier we haven't measured (4090, 2x3090, AMD)? The most valuable
contribution available: run `scripts/measure-vram.sh` sweeps and submit
your measured contexts — see `docs/HARDWARE_PROFILES.md` Phase 2.

## Commit style

Imperative subject, body explains *why*. Small, atomic commits.
`skills/git-discipline/SKILL.md` is the house methodology.

## License

Apache-2.0. By contributing you agree your work lands under it (see
`LICENSE` and `NOTICE`).
