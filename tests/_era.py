"""The era-locked files, for the tests that guard them.

One list instead of hand-kept copies: the files hashed into the eval era
(evals/cache.py CONTEXT_FILES, the source of truth) plus the two era files
that are no longer hashed but must still not change under a feature branch
(system-prompt-tools.md and opencode.json). A new file in CONTEXT_FILES is
picked up here without anyone remembering to copy it.

evals/cache.py is loaded from its path under a private module name, so the
tests that import `cache` from evals/ keep their own module object.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# Era files that evals/cache.py stopped hashing (its comment above
# CONTEXT_FILES says why) but that stay locked.
NOT_HASHED = ("system-prompt-tools.md", "opencode.json")


def _cache_module():
    spec = importlib.util.spec_from_file_location("_era_evals_cache",
                                                  REPO / "evals" / "cache.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def era_locked_files() -> list[str]:
    """Repo-relative paths, hashed ones first, no duplicates."""
    hashed = [Path(p).resolve().relative_to(REPO).as_posix()
              for p in _cache_module().CONTEXT_FILES]
    out: list[str] = []
    for rel in [*hashed, *NOT_HASHED]:
        if rel not in out:
            out.append(rel)
    return out


ERA_LOCKED = era_locked_files()
