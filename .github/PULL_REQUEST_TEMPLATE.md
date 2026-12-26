## What & why

## Verification

CI is off, so these local runs are the gate: paste their results below
(how to run them: CONTRIBUTING.md, "CI is off: check locally before merging").

- [ ] `scripts/gate.sh` summary block pasted (it runs on a fresh worktree of
      the head commit: ruff, shellcheck, `suite_stats.py` / `v5_board.py
      --check`, pytest)
- [ ] Linux-only shell suites: `tests/run_tests.sh` in a temp clone on a
      Linux box, e.g. `scripts/gate.sh --linux` (pass counts pasted), or why
      this PR does not need them
- [ ] Requirements changed: `./scripts/pydeps.sh verify` and
      `scripts/gate.sh --audit`
- [ ] Docs changed: every `#anchor` link in the touched files resolves
- [ ] Docs updated in the same PR if behavior/surface changed
      (`docs/TOOLS.md` for tools, `docs/REFERENCE.md` for config,
      `python3 scripts/generate-skill-index.py` if skills changed)
- [ ] Eval task changes: reference passes validation, wrong impl fails it,
      `python3 tests/audit_variants.py` green (for variants)
- [ ] `./scripts/eval-era.sh` prints the same hash before and after, or the
      PR says why the eval era moves

<!-- Paste the gate.sh block here. Do not paste host names, addresses, keys or
     private paths: replace them with <host>, <addr>, <redacted>. -->

## Notes for the reviewer
