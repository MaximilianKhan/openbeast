#!/usr/bin/env python3
"""Audit variant tasks. Drops a reference impl into the right path, runs
the validation script through the HARNESS's own setup/validation/cleanup
(evals/run_eval.py: same 30 s x scale timeouts, same rlimits), reports
pass/fail.

Where the reference comes from: the unit's task JSON declares it —
`ref_stem` (path under evals/refs/, no extension; the language picks it)
and `dest` (where the task says the solution lives). LEGACY_TARGETS is the
v4 hand map, kept only for v4 tasks that declare nothing; a declaration in
the JSON always wins, and a task that is neither declared nor mapped is
reported [SKIP]. The full v5 gate (wrong solutions with asserted failure
classes, leak probe, slow arm, --scale 2.0) is tests/prove_task.py; this is
the quick all-variants smoke.

V4_ONLY_REFS covers the frozen single-language v4 tasks (no variants, no
declaration, and their JSON must not change: a new key changes
evals/cache.py task_hash): each maps to an explicit reference file and
destination, because several refs are not named after their destination.

Every unit holds run_eval.fixture_lock for its fixed /tmp/eval_* dirs and
is reported [BUSY] (not run, never rm -rf'd) while a sweep or prover on this
host holds them.

Exit 1 when any unit is [FAIL], [MISS] or [BUSY]; --advisory keeps exit 0 (CI
passes it; under GitHub Actions each failure becomes a warning annotation).
With no task ids it runs declared_task_ids(). Every file in evals/refs/ must
be reachable through one of these routes (tests/test_refs_orphans.py).

Also prints the ZIG TUTORING BAN LINT as notes. v4 REQUIRED zig prompts to
carry the stdio API recipe (`&fr.interface`, `init.io`, `takeDelimiter`,
flush), which made a "packs OFF" arm assisted anyway: every zig unit was
tutored. v5 inverts the rule — a zig prompt states the contract (Zig 0.16,
the entry point the validator builds, the compile command) and teaches no
API. Zig guidance belongs only to the treatment arms (--packs, BEAST_ASSIST,
--escalate). The lint here never fails the run: the dropped v4 zig prompts
keep their text for history, and tests/test_v5_suite.py is the gate that
enforces the ban on every v5 unit."""
import sys, shutil, os, time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TASKS_DIR = REPO / 'evals' / 'tasks'
REFS = REPO / 'evals' / 'refs'
LANG_EXT = {'python': 'py', 'go': 'go', 'c': 'c', 'cpp': 'cpp', 'rust': 'rs', 'zig': 'zig',
            'shell': 'sh'}

sys.path.insert(0, str(REPO / 'evals'))
sys.path.insert(0, str(REPO / 'agents'))
import run_eval as _harness  # noqa: E402
import suite_manifest as _manifest  # noqa: E402

# The harness's validator budget (30 s x timeout_scale). The audit used to
# allow 120 s, so it could pass a unit the harness times out.
VALIDATION_TIMEOUT_S = _harness.VALIDATION_TIMEOUT_S

# Phrases a v5 zig prompt must NOT contain (the v4 tutoring recipe).
SPEC_BANNED = {'zig': list(_manifest.ZIG_TUTORING_BANNED)}


def lint_zig_tutoring(task_ids):
    """Zig prompts that still carry the banned API tutoring. Returns the
    findings [(unit id, [phrases])] and prints them as notes: the gate is
    tests/test_v5_suite.py, and the dropped v4 zig prompts keep their text
    for history."""
    findings = []
    for tid in task_ids:
        for t in _harness.load_tasks([tid]):
            banned = SPEC_BANNED.get(_manifest.norm_lang(t.get('language')))
            if not banned:
                continue
            hit = [p for p in banned if p in t.get('task', '')]
            if hit:
                findings.append((t['id'], hit))
    if findings:
        print("\nZIG TUTORING BAN LINT — notes (the v5 gate is tests/test_v5_suite.py):")
        for tid, hit in findings:
            print(f"  note {tid}: {hit}")
        print("  (v5: state the contract, teach no API — see skills/eval-variant-porter/SKILL.md)")
    else:
        print("\nZIG TUTORING BAN LINT — clean.")
    return findings


# Back-compat name for callers of the v4 lint.
lint_spec_completeness = lint_zig_tutoring

# v4 hand map: task -> (ref stem under evals/refs/, fixture dir). Used only
# for units whose JSON declares no ref_stem/dest. Do not add entries: declare
# `ref_stem` and `dest` in the task JSON instead. 158 and 159 stay for their
# zig unit f only (out of v5, no dest); their other units are declared.
LEGACY_TARGETS = {
    '31_is_power_of_two': ('pow2', '/tmp/eval_pow2'),
    '73_count_vowels':    ('vowels', '/tmp/eval_vowels'),
    '74_palindrome':      ('pal', '/tmp/eval_pal'),
    '19_three_way_quicksort': ('qs', '/tmp/eval_qs'),
    '51_toposort':        ('topo', '/tmp/eval_topo'),
    '52_unionfind':       ('uf', '/tmp/eval_uf'),
    '61_extgcd':          ('xgcd', '/tmp/eval_xgcd'),
    '65_miller_rabin':    ('mr', '/tmp/eval_mr'),
    '148_convex_hull':         ('hull', '/tmp/eval_hull'),
    '155_tonelli_shanks':      ('ts', '/tmp/eval_tonelli'),
    '158_karatsuba_bytes':     ('karat', '/tmp/eval_karat'),
    '159_ntt_convolution':     ('ntt', '/tmp/eval_ntt'),
    # Phase B — easy
    '32_dot_product':              ('dot', '/tmp/eval_dot'),
    '71_reverse_list':             ('rev', '/tmp/eval_rev'),
    '82_sigmoid':                  ('sig', '/tmp/eval_sig'),
    '92_popcount':                 ('pop', '/tmp/eval_pop'),
    '100_constant_time_compare':   ('ct', '/tmp/eval_ct'),
    # Phase B — medium
    '11_bst':                ('bst', '/tmp/eval_bst'),
    '20_priority_queue':     ('pq', '/tmp/eval_pq'),
    '54_astar':              ('astar', '/tmp/eval_astar'),
    '38_monte_carlo_pi':     ('mcpi', '/tmp/eval_mcpi'),
    '62_crt':                ('crt', '/tmp/eval_crt'),
    '63_det':                ('det', '/tmp/eval_det'),
    '136_gf256':             ('gf', '/tmp/eval_gf'),
    # Phase B — hard
    '27_brainfuck_interpreter': ('bf', '/tmp/eval_bf'),
    '115_fft':                  ('fft', '/tmp/eval_fft'),
    '127_aes_keysched':         ('aes', '/tmp/eval_aes'),
    '137_pollard_rho':          ('prho', '/tmp/eval_prho'),
}

# Frozen single-language v4 tasks: task -> (file under evals/refs/, dest).
# These JSONs cannot gain ref_stem/dest (task_hash would change and orphan
# their cached results), and several refs are not named after their dest,
# so the map carries both paths. Do not add entries for new tasks.
V4_ONLY_REFS = {
    '21_race_condition':       ('race_counter.py', '/tmp/eval_race/counter.py'),
    '22_optimize_quadratic':   ('dupes.py', '/tmp/eval_perf/dupes.py'),
    '23_sql_injection':        ('sqli_app.py', '/tmp/eval_sqli/app.py'),
    '24_reentrant_lock':       ('rlock.py', '/tmp/eval_rlock/rlock.py'),
    '25_memory_leak':          ('leak_bus.py', '/tmp/eval_leak/bus.py'),
    '26_ipv4_regex':           ('ipv4.py', '/tmp/eval_regex/ipv4.py'),
    '28_tcp_state_machine':    ('tcp.py', '/tmp/eval_tcp/tcp.py'),
    '33_compound_interest':    ('compound.py', '/tmp/eval_compound/compound.py'),
    '35_descriptive_stats':    ('stats.py', '/tmp/eval_stats/stats.py'),
    '106_debouncer':           ('deb.py', '/tmp/eval_deb/deb.py'),
    '108_hmac_verify':         ('hm.py', '/tmp/eval_hm/hm.py'),
    '112_american_option':     ('amer.py', '/tmp/eval_amer/amer.py'),
    '116_durand_kerner':       ('dk.py', '/tmp/eval_dk/dk.py'),
    '118_distributed_lock':    ('dl.py', '/tmp/eval_dl/dl.py'),
    '119_vector_clock':        ('vc.py', '/tmp/eval_vc/vc.py'),
    '120_2pc':                 ('tpc.py', '/tmp/eval_2pc/tpc.py'),
    '125_wave_fdtd':           ('wave_fdtd.py', '/tmp/eval_wave/wave.py'),
    '129_riscv_array_sum':     ('riscv_array_sum.s', '/tmp/eval_rvsum/code.s'),
    '131_riscv_bitrev':        ('riscv_bitrev.s', '/tmp/eval_rvbrev/code.s'),
    '132_vdw_ferroelectric':   ('vdw_ferroelectric.py', '/tmp/eval_vdwfe/fe.py'),
    '133_quantum_superposition': ('quantum_superposition.py', '/tmp/eval_qubit/qb.py'),
    '134_newton_raphson':      ('newton_raphson.py', '/tmp/eval_nr/nr.py'),
    '138_bsgs':                ('bsgs.py', '/tmp/eval_bsgs/bsgs.py'),
    '139_yield_curve':         ('yield_curve.py', '/tmp/eval_yc/yc.py'),
    '140_vasicek':             ('vasicek.py', '/tmp/eval_vsk/vsk.py'),
}

TARGETS = LEGACY_TARGETS            # old name, still imported by tests
load_tasks = _harness.load_tasks


def ref_target(t: dict, requested: str | None = None) -> tuple[str, str] | None:
    """(reference file, destination path) for one unit: the JSON
    declaration (`ref_stem` / `dest`), else the legacy hand map, else the
    v4 single-language map, else None."""
    keys = (t.get('base_id'), requested, t['id'])
    one = next((k for k in keys if k in V4_ONLY_REFS), None)
    if one is not None and not (t.get('ref_stem') and t.get('dest')):
        name, dest = V4_ONLY_REFS[one]
        return str(REFS / name), dest
    lang = _manifest.norm_lang(t.get('language'))
    ext = LANG_EXT.get(lang)
    if ext is None:
        return None
    if t.get('ref_stem') and t.get('dest'):
        base = REFS / t['ref_stem']
        ref = base if base.is_file() else REFS / f"{t['ref_stem']}.{ext}"
        return str(ref), t['dest']
    tid = next((k for k in keys if k in LEGACY_TARGETS), None)
    if tid is not None:
        stem, dest_dir = LEGACY_TARGETS[tid]
        return str(REFS / f'{stem}.{ext}'), f'{dest_dir}/{stem}.{ext}'
    return None


def declared_task_ids() -> list[str]:
    """Every base task with a ref declaration or a legacy mapping."""
    ids = set(LEGACY_TARGETS) | set(V4_ONLY_REFS)
    for t in _harness.load_tasks(None):
        if t.get('ref_stem') and t.get('dest'):
            ids.add(t.get('base_id') or t['id'])
    return sorted(ids)


def audit(task_ids):
    """Returns the lines of every variant that did not pass ([FAIL]: setup or
    validation failed; [MISS]: no reference implementation to audit with;
    [BUSY]: another harness on this host holds the unit's fixture, so it was
    not run)."""
    import builtins
    bad = []

    def print(line):                       # noqa: A001 — record what is reported
        builtins.print(line)
        if line.lstrip().startswith(("[FAIL]", "[MISS]", "[BUSY]")):
            bad.append(line.strip())

    quiet = lambda *_: None  # noqa: E731
    for tid in task_ids:
        tasks = load_tasks([tid])
        if not tasks:
            print(f"  [SKIP] {tid}: no such task"); continue
        for t in tasks:
            lang = _manifest.norm_lang(t.get('language'))
            target = ref_target(t, tid)
            if target is None:
                print(f"  [SKIP] {t['id']}: no ref_stem/dest declared and no legacy mapping"); continue
            ref_path, dest = target
            if not os.path.exists(ref_path):
                print(f"  [MISS] {t['id']} ({lang}): no ref at {ref_path}"); continue
            # The unit's fixed /tmp/eval_* dirs are shared with any sweep or
            # prover on this host, and cleanup is `rm -rf` on them: refuse
            # rather than delete them under a live unit (run_eval.fixture_lock,
            # as tests/prove_task.py does).
            try:
                with _harness.fixture_lock(t, wait=False, log=print):
                    _audit_one(t, lang, ref_path, dest, print, quiet)
            except _harness.FixtureBusy as e:
                print(f"  [BUSY] {t['id']} ({lang}): fixture busy: {e}")
    return bad


def _audit_one(t, lang, ref_path, dest, print, quiet):    # noqa: A002
    _harness.run_cleanup(t, log=quiet)
    if not _harness.run_setup(t, log=quiet):
        print(f"  [FAIL] {t['id']} ({lang}): setup failed")
        return
    os.makedirs(os.path.dirname(dest) or '.', exist_ok=True)
    shutil.copy(ref_path, dest)
    _harness.run_pre_validate(t, log=quiet)
    start = time.time()
    ok, out = _harness.run_validation(t, timeout_scale=1.0)
    elapsed = time.time() - start
    tail = (out or '').strip()[-150:]
    mark = '[PASS]' if ok else '[FAIL]'
    print(f'  {mark} {t["id"]:35s} ({lang:6s})  {elapsed:5.2f}s  {"" if ok else tail}')
    _harness.run_cleanup(t, log=quiet)

if __name__ == '__main__':
    # EXIT 1 when a variant fails. This script used to print [FAIL] and exit 0
    # whatever happened, so the CI step that runs it could not go red.
    # --advisory keeps the old exit code (CI passes it until the runner's
    # toolchains are known to pass every variant; there is no zig there) and
    # turns each failure into a warning annotation instead.
    args = [a for a in sys.argv[1:] if a != '--advisory']
    advisory = '--advisory' in sys.argv[1:]
    task_ids = args or declared_task_ids()
    bad = audit(task_ids)
    lint_zig_tutoring(task_ids)
    if bad:
        print(f"\n{len(bad)} variant(s) did not pass the audit" + (" (advisory: exit 0)" if advisory else ""))
        if advisory and os.environ.get('GITHUB_ACTIONS') == 'true':
            for line in bad:
                print(f"::warning title=variant audit::{line[:200]}")
        sys.exit(0 if advisory else 1)
