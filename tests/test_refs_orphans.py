"""Every file at the evals/refs/ root is a reference some unit reaches.

The root once held ~40 copies of per-task refs that no unit read (a task's
ref_stem/dest declaration always wins), and two of them had drifted from
the live copies, so a fix made by grepping the flat name landed in a dead
file. A root file must now be reached by tests/audit_variants.ref_target()
for some unit: a ref_stem/dest declaration, a LEGACY_TARGETS stem whose
unit declares nothing, or a V4_ONLY_REFS entry."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import audit_variants as av  # noqa: E402

# Root files that are not references.
ALLOW = {"README.md"}


def _units():
    return av._harness.load_tasks(None)


def _reached():
    reached = {}
    for t in _units():
        target = av.ref_target(t)
        if target:
            reached.setdefault(os.path.realpath(target[0]), []).append(t["id"])
    return reached


def test_every_root_ref_is_reached_by_a_unit():
    reached = _reached()
    orphans = sorted(p.name for p in av.REFS.iterdir()
                     if p.is_file() and p.name not in ALLOW
                     and os.path.realpath(p) not in reached)
    assert not orphans, ("files at the evals/refs/ root that no unit reads (delete them, "
                         "or move them into the task's own directory): " + ", ".join(orphans))


def test_no_task_declares_a_bare_root_stem():
    """New refs live in evals/refs/<task_id>/; a bare stem would put a
    sealed answer key back at the root."""
    bare = sorted({t["id"] for t in _units() if t.get("ref_stem") and "/" not in t["ref_stem"]})
    assert not bare, bare


def test_every_legacy_row_still_serves_a_unit():
    """A LEGACY_TARGETS row whose units all declare ref_stem/dest is dead,
    and would silently audit a stale flat copy if a declaration were dropped."""
    used = set()
    for t in _units():
        if t.get("ref_stem") and t.get("dest"):
            continue
        used.update(k for k in (t.get("base_id"), t["id"]) if k in av.LEGACY_TARGETS)
    assert set(av.LEGACY_TARGETS) == used, sorted(set(av.LEGACY_TARGETS) - used)


def test_v4_only_refs_name_existing_frozen_single_unit_tasks():
    by_id = {}
    for t in _units():
        by_id.setdefault(t.get("base_id") or t["id"], []).append(t)
    for tid, (name, dest) in av.V4_ONLY_REFS.items():
        assert tid in by_id, f"{tid}: no such task"
        (t,) = by_id[tid]                               # single unit, no variants
        assert not (t.get("ref_stem") or t.get("dest")), f"{tid} declares its ref: drop the row"
        assert (av.REFS / name).is_file(), f"{tid}: no ref {name}"
        assert dest in t["task"], f"{tid}: the task never names {dest}"
        assert tid not in av.LEGACY_TARGETS
        assert av.ref_target(t) == (str(av.REFS / name), dest)


def test_the_v4_karatsuba_sources_are_not_prover_arms():
    """The v4 karat.py/karat.go sit in a subdir so prove_task's sibling globs
    (same directory only) never pick them up as arms."""
    v4 = av.REFS / "158_karatsuba_bytes" / "v4"
    assert sorted(p.name for p in v4.iterdir()) == ["karat.go", "karat.py"]
    sys.path.insert(0, str(ROOT / "evals"))
    import suite_manifest as M
    import prove_task
    for t in av._harness.load_tasks(["158_karatsuba_bytes"]):
        spec = prove_task.discover(t, M, str(av.REFS))
        if not spec:
            continue
        arms = [spec["ref"], *(s for s, _ in spec["slow"]), spec["leak"], *spec["also_pass"],
                *(w for w, _ in spec["wrong"])]
        assert not [a for a in arms if a and "/v4/" in a], t["id"]
