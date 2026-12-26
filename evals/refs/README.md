# evals/refs — reference solutions

Canonical-correct solutions for the eval units, and the negative arms that
prove each v5 unit's validator. Two tools read them:

- `tests/prove_task.py` — the full v5 authoring gate (every arm, the leak
  probe, `--scale 2.0`, the lint). The arms and what each must show are
  listed in [`evals/README.md`](../README.md) ("Arm | Required"), not here.
- `tests/audit_variants.py` — the quick smoke: it drops each unit's
  reference at its destination and runs the harness's own setup,
  validation and cleanup.

This tree is sealed: eval agents cannot read it, and its contents (and what
a validator checks) stay out of public docs, the website and pull requests.
The seal rules are in [`evals/README.md`](../README.md).

## Layout

### Declared units: `evals/refs/<task_id>/`

Every v5 unit, and every v4 task upgraded for v5, declares its reference
in the task JSON: `ref_stem` (a path under `evals/refs/` without the
extension; the unit's language picks it) and `dest` (where the task says
the solution lives). A declaration always wins. The directory holds the
reference, its negative arms, `prove.json` and, for the families the
generic prover cannot run, a `prove.py`. New references always go here.

`158_karatsuba_bytes/v4/` keeps the v4 `karat.py` and `karat.go` for
provenance (the 158 note says why); no prover glob looks in a subdir.

### v4 flat files at this root

`{stem}.{ext}` files for the frozen v4 tasks whose JSON declares nothing
(adding `ref_stem`/`dest` to them would change `evals/cache.py` task_hash
and orphan their cached results). `tests/audit_variants.py` resolves them
through two frozen maps; do not add entries to either:

- `LEGACY_TARGETS` — the multi-language Phase A and Phase B tasks:
  task -> (stem, fixture dir).
- `V4_ONLY_REFS` — the single-language v4 tasks: task -> (file, dest),
  explicit because several files are not named after their destination
  (`vasicek.py` is dropped as `vsk.py`).

`tests/test_refs_orphans.py` fails on a root file that no unit reads, on
a task that declares a bare root stem, and on a map row that no unit uses.

## Coverage

| Group | Tasks | Languages | Route |
|---|---|---|---|
| Declared | the 35 per-task directories | as each task declares | `ref_stem` / `dest` |
| Phase A | 19, 31, 51, 52, 61, 65, 73, 74, 148, 155; 158 and 159 for the zig unit only (their other units are declared) | py, go, c, cpp, rs, zig | `LEGACY_TARGETS` |
| Phase B | 18 tasks; 36 and 123 are now declared, so 16 stay in the map: 11, 20, 27, 32, 38, 54, 62, 63, 71, 82, 92, 100, 115, 127, 136, 137 | py, go, c, cpp, rs, zig | `LEGACY_TARGETS` |
| v4 single-language | 21, 22, 23, 24, 25, 26, 28, 33, 35, 106, 108, 112, 116, 118, 119, 120, 125, 129, 131, 132, 133, 134, 138, 139, 140 | python; 129 and 131 are RISC-V assembly | `V4_ONLY_REFS` |

122 is declared per task too (five languages, no Python). The
single-language group was first audited on 2026-12-25: 24 of 25 passed;
23 needs Flask on the host, which its validator imports, and was not
proven in that run.

## To run the audit

```bash
python3 tests/audit_variants.py                       # every declared or mapped task
python3 tests/audit_variants.py 31_is_power_of_two    # one task
python3 tests/audit_variants.py --advisory            # report, but exit 0
python3 tests/prove_task.py --unit 158_karatsuba_bytes_a   # the full v5 gate, one unit
python3 tests/prove_task.py --suite v5                  # every v5 unit that declares refs
```

With no task ids the audit runs `declared_task_ids()`: every map entry
plus every task that declares `ref_stem`/`dest`. It exits 1 when any unit
is `[FAIL]` (setup or validation failed, or the toolchain is missing) or
`[MISS]` (no reference file) or `[BUSY]` (another eval, sweep or prover on
this host holds the unit's `/tmp/eval_*` fixture lock, so the unit was not
run and its dirs were not touched; rerun when it finishes), unless
`--advisory` is given; CI passes
`--advisory`, and under GitHub Actions each failure becomes a warning
annotation. A unit with nothing declared or mapped is `[SKIP]` and does not
fail the run. The zig tutoring lint it prints is notes only: the gate for
v5 units is `tests/test_v5_suite.py`.
