"""Shared cache-provenance fingerprint for the resumable research tools.

The B8 defect (review/adversarial-code.md): a tool that resumes from a
per-tensor cache keyed by tensor name alone will silently mix results from
a different base, reference, imatrix, Gram capture or flag set. Every
resumable cache here writes one fingerprint the first time and refuses to
run against a cache whose fingerprint differs.

The fingerprint names inputs by CONTENT, never by path: a sha256 prefix of
each GGUF / imatrix, and of a Gram dir's manifest (grams.json /
gradgrams.json). An absolute path would publish the operator's home
directory when the meta.json is committed, and would make a legitimate
resume from a moved checkout fail.

Users: 07-allocation/pass1_cache.py (+ emit_alloc.py, which prints it),
13-rerounder/e13_reround.py, 24-yaqa-lite/e13b_yaqa.py,
26-lloyd-gauge/e26_lloyd.py, 27-bf16-rederivation/e27_extract.py.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

FORMAT = 2          # 1 = the path-based block e13b/e26 wrote before 2026-12-26
_CHUNK = 1 << 24    # 16 MiB: the 27B inputs are 11-55 GB, never read whole


def file_sha(path, n=16):
    """sha256 hex prefix of a file's content, read in chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(_CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()[:n]


def manifest_sha(gram_dir, manifest="grams.json"):
    """content hash of a Gram dir's manifest, or None for no dir."""
    if not gram_dir:
        return None
    return file_sha(Path(gram_dir) / manifest)


def make(algo, **fields):
    """-> the fingerprint dict: format, algo tag, then the given fields."""
    fp = {"fp_format": FORMAT, "algo": algo}
    fp.update(fields)
    # round-trip through JSON so the comparison sees what the file holds
    # (tuples become lists, int keys become strings)
    return json.loads(json.dumps(fp, sort_keys=True))


def check_or_write(cache_dir, fp, label, fname="meta.json",
                   legacy_glob=None):
    """Write fp to cache_dir/fname on a fresh cache; exit on a mismatch.

    legacy_glob: a cache written before this fingerprint existed has
    cached files but no fingerprint; refuse it too instead of trusting it.
    """
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    mfile = cache / fname
    if mfile.exists():
        old = json.loads(mfile.read_text())
        if old == fp:
            return fp
        if not isinstance(old, dict) or old.get("fp_format") != FORMAT:
            sys.exit(f"[{label}] {mfile} is a cache from an older "
                     f"fingerprint format; delete {cache} or pass a new "
                     f"{label} (no published number depends on it)")
        diff = sorted(k for k in set(old) | set(fp) if old.get(k) != fp.get(k))
        sys.exit(f"[{label}] fingerprint mismatch vs {mfile} on {diff}:\n"
                 f"  cached: {old}\n  now:    {fp}\n"
                 "refusing to mix caches across inputs/flags")
    if legacy_glob and any(cache.glob(legacy_glob)):
        sys.exit(f"[{label}] {cache} holds cached files but no {fname}: a "
                 f"cache from before the fingerprint; delete it or pass a "
                 f"new {label}")
    # atomic: parallel workers (e26 --only) may start on one fresh dir
    tmp = mfile.with_name(f".{fname}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(fp, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, mfile)
    return fp


def read(cache_dir, fname="meta.json"):
    """-> the stored fingerprint, or None."""
    mfile = Path(cache_dir) / fname
    if not mfile.exists():
        return None
    return json.loads(mfile.read_text())
