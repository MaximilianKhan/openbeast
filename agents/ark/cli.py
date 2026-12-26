#!/usr/bin/env python3
"""beast-ark — pinned open-source software in cold storage. scripts/ark.sh is the entry point.

  list    [--category C] [--profile core] [--from DIR] [--json]
  plan    [--category C] [--only a,b] [--platform P] [--profile core] [--json]
  lint                                  the catalog schema check (CI runs it)
  lock    [--only a,b] [--category C] [--refresh [--accept-image-moves]] [--from DIR] [--dry-run]   (online)
  update  [--only a,b] [--category C] [--write]                              (online)
  fetch   --to DIR [--platform P ...] [--only a,b] [--category C] [--profile core]
          [--kinds file,oci,git,pip,npm,gomod,cargo] [--no-git] [--allow-unverified] [--allow-cross-pip]
          [--recheck] [--dry-run]                                            (online)
  verify  DIR [--deep | --quick] [--jobs N] [--json]   re-hash everything; never dials
          (signature keys come from --catalog, not from the drive's ark.lock)
  prune   DIR [--dry-run]               remove files ark.lock no longer lists (superseded versions)
  restore NAME --from DIR [--platform P] [--prefix ~/.local/opt] [--bin ~/.local/bin]
          [--src ~/src] [--registry HOST:PORT | --docker | --podman] [--kinds ...]
          [--python PATH] [--force]                                          (offline)
          --force replaces an existing ~/src/<entry>, and bin links over files
          that are not restore's own
  serve   DIR [--bind ADDR | --tailnet] [--port 8780]                        (offline)

Exit codes: 0 ok · 1 verification failed (mismatch, corruption, missing) ·
2 usage / catalog error · 3 offline refusal · 4 incomplete (some items failed; for
lock / update also a pin that moved upstream, a commit not found, a failed lookup).
Design: docs/BEAST_ARK.md.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "ark"  # noqa: A001

from ark import catalog as C            # noqa: E402
from ark import fetch as F              # noqa: E402
from ark import net, oci, pins          # noqa: E402
from ark import restore as R            # noqa: E402
from ark import store as S              # noqa: E402
from ark import verify as V             # noqa: E402

GiB = float(1 << 30)


def _err(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)


def _csv(vals) -> list:
    out = []
    for v in vals or []:
        out += [x.strip() for x in v.split(",") if x.strip()]
    return out


def _fmt(n: int, est: bool = False) -> str:
    if n == 0:
        return "?"
    s = f"{n / GiB:.2f} GiB" if n >= (1 << 30) else f"{n / (1 << 20):.0f} MiB" if n >= (1 << 20) else f"{n >> 10} KiB"
    return ("~" + s) if est else s


def _platforms(vals) -> list:
    ps = _csv(vals)
    if not ps or ps == ["all"]:
        return list(C.PLATFORMS)
    if ps == ["host"]:
        return [R.host_platform()]
    bad = [p for p in ps if p not in C.PLATFORMS]
    if bad:
        raise C.CatalogError(f"unknown platform {bad}; one of {C.PLATFORMS}, 'all' or 'host'")
    return ps


def _entries(cat: C.Catalog, a) -> list:
    only = _csv(getattr(a, "only", None))
    unknown = [o for o in only if o not in cat.entries]
    if unknown:
        raise C.CatalogError(f"no such entry: {', '.join(unknown)} (ark list shows them)")
    return cat.select(only=only, category=_csv(getattr(a, "category", None)),
                      profile=getattr(a, "profile", "full") or "full")


# ── list / plan ──────────────────────────────────────────────────────────

def gpg_without_keyring(cat: C.Catalog) -> list:
    """The gpg-signed artifacts whose entry has no pinned keyring in the repo."""
    keys = os.path.join(C.REPO_DIR, "agents", "ark", "keys")
    return [x for x in cat.artifacts
            if x.signature_kind == "gpg" and not os.path.isfile(os.path.join(keys, f"{x.entry}.gpg"))]


def cmd_list(cat: C.Catalog, a) -> int:
    if a.from_dir:
        lock = S.Drive(a.from_dir).read_lock()
        by = {}
        for k, it in lock["items"].items():
            by.setdefault(it["entry"], []).append((k, it))
        if a.json:
            print(json.dumps(by, indent=1))
            return 0
        for name in sorted(by):
            its = by[name]
            print(f"{name:22} {its[0][1].get('version', ''):18} "
                  f"{', '.join(sorted({it['kind'] + ':' + it['platform'] for _k, it in its}))}")
        return 0
    rows = []
    for e in _entries(cat, a):
        kinds = sorted({x.kind for x in e.artifacts} | ({"git"} if e.git else set()))
        unv = sum(1 for x in e.artifacts if x.verified in ("unverified", ""))
        rows.append({"name": e.name, "category": e.category, "version": e.version, "core": e.core,
                     "license": e.license, "kinds": kinds, "artifacts": len(e.artifacts),
                     "unverified": unv, "commit": e.commit[:12], "description": e.description})
    if a.json:
        print(json.dumps(rows, indent=1))
        return 0
    cur = None
    for r in sorted(rows, key=lambda r: (r["category"], r["name"])):
        if r["category"] != cur:
            cur = r["category"]
            print(f"\n[{cur}]")
        flag = "*" if r["core"] else " "
        unv = f"  ({r['unverified']} unverified)" if r["unverified"] else ""
        print(f" {flag} {r['name']:22} {r['version']:20} {r['license']:28} {'+'.join(r['kinds'])}{unv}")
    print(f"\n{len(rows)} entries (* = core profile). Details: docs/BEAST_ARK.md")
    return 0


def plan_table(cat: C.Catalog, entries, platforms) -> dict:
    """{category: {platform: [bytes, unknown, estimated]}, ...} plus git and totals."""
    cats: dict = {}
    git = [0, 0]
    union = [0, 0]
    for e in entries:
        row = cats.setdefault(e.category, {p: [0, 0, 0] for p in platforms})
        if e.git:
            if e.git_size:
                git[0] += e.git_size
            else:
                git[1] += 1
        for x in e.artifacts:
            sz = x.sizes()
            seen = False
            for p in platforms:
                if p not in sz:
                    continue
                n = sz[p]
                cell = row[p]
                if n:
                    cell[0] += n
                    if x.is_estimate():
                        cell[2] += 1
                else:
                    cell[1] += 1
                seen = True
            if seen:                         # one drive holding every selected platform
                if x.kind == "oci":
                    per = {}
                    for item in x.platform_sizes:
                        k, _, v = item.partition("=")
                        per[k] = int(v) if v.isdigit() else 0
                    want = {C.OCI_FOR[p] for p in platforms} & set(x.platforms)
                    tot = sum(per.get(p, 0) for p in want)
                    union[0] += tot
                    union[1] += 0 if tot else 1
                else:
                    n = next(iter(sz.values()), 0)
                    union[0] += n
                    union[1] += 0 if n else 1
    for e in entries:
        cats[e.category]["_n"] = cats[e.category].get("_n", 0) + 1
    return {"categories": cats, "git": git, "union": union}


def cmd_plan(cat: C.Catalog, a) -> int:
    plats = _platforms(a.platform)
    profiles = ["full", "core"] if a.profile == "both" else [a.profile or "full"]
    out = {}
    for prof in profiles:
        a.profile = prof
        ents = _entries(cat, a)
        out[prof] = plan_table(cat, ents, plats)
        out[prof]["entries"] = len(ents)
    if a.json:
        print(json.dumps(out, indent=1, default=str))
        return 0
    for prof, t in out.items():
        print(f"beast-ark plan — profile {prof}: {t['entries']} entries\n")
        w = 16
        print(f"{'category':16} {'entries':>7} " + " ".join(f"{p:>{w}}" for p in plats))
        tot = {p: [0, 0, 0] for p in plats}
        for c in sorted(t["categories"]):
            row = t["categories"][c]
            cells = []
            for p in plats:
                n, unk, est = row[p]
                tot[p][0] += n
                tot[p][1] += unk
                tot[p][2] += est
                cells.append(f"{_fmt(n, est > 0) + (f' +{unk}?' if unk else ''):>{w}}")
            print(f"{c:16} {row.get('_n', 0):>7} " + " ".join(cells))
        print("-" * (25 + (w + 1) * len(plats)))
        print(f"{'artifacts':16} {'':>7} " + " ".join(
            f"{_fmt(tot[p][0], tot[p][2] > 0) + (f' +{tot[p][1]}?' if tot[p][1] else ''):>{w}}" for p in plats))
        g = t["git"]
        print(f"{'git (source)':16} {'':>7} " + " ".join(
            f"{('≤' + _fmt(g[0])) + (f' +{g[1]}?' if g[1] else ''):>{w}}" for p in plats))
        u = t["union"]
        print(f"\none drive holding {'+'.join(plats)}: {_fmt(u[0])} of artifacts"
              f"{f' (+{u[1]} of unknown size)' if u[1] else ''} + ≤{_fmt(g[0])} of git")
        print("  ? = size unknown until `ark lock` / a fetch; ~ = includes estimates (package sets);")
        print("  ≤ = git: GitHub's full-repository size, an upper bound for a shallow pin\n")
    return 0


# ── verify ───────────────────────────────────────────────────────────────

def verify_drive(drive: S.Drive, deep: bool = False, quick: bool = False, jobs: int = 1,
                 catalogs: Optional[List[Tuple[C.Catalog, bool]]] = None) -> dict:
    """quick: presence and size only (minutes, not hours, on a full drive) —
    NOT an integrity check, and the output says so.

    catalogs: [(catalog, trusted)] searched in order for each signed item's
    pinned key (by artifact id = the lock key). The key is taken from the
    catalog, never from ark.lock, which sits on the drive it describes; a
    lock that names another key, or records no checked signature where the
    catalog pins a minisign / ed25519-sums one, is a BAD_SIGNATURE. With no catalog holding
    the item, the lock's key is used and the item is named in
    `lock_keys` (it proves the signature file was not damaged, not who made it).

    jobs: files hashed at once. hashlib releases the GIL, so on storage
    faster than one core's sha256 (~1.8 GB/s: internal NVMe, a USB4 SSD)
    4 jobs is ~4x. Keep 1 on a spinning disk, where parallel reads seek."""
    lock = drive.read_lock()
    res = {"ok": 0, "missing": [], "corrupt": [], "bad_signature": [], "unlisted": [], "tofu": [],
           "stored_signatures": 0, "items": len(lock["items"]),
           "untrusted_keys": {}, "lock_keys": []}
    ids = [(cat.by_id(), tr, cat.path) for cat, tr in (catalogs or [])]
    hashes: dict = {}
    if not quick:
        todo = sorted({f["path"] for it in lock["items"].values() for f in it.get("files", [])
                       if os.path.isfile(drive.p(f["path"]))})

        def one(rel: str):
            try:
                return rel, net.sha256_file(drive.p(rel))
            except OSError:
                return rel, ""
        if jobs > 1:
            with ThreadPoolExecutor(max_workers=jobs) as pool:
                hashes = dict(pool.map(one, todo))
        else:
            hashes = dict(map(one, todo))
    for key, it in sorted(lock["items"].items()):
        for f in it.get("files", []):
            p = drive.p(f["path"])
            if not os.path.isfile(p):
                res["missing"].append(f["path"])
                continue
            if os.path.getsize(p) != f["size"] or (not quick and hashes.get(f["path"]) != f["sha256"]):
                res["corrupt"].append(f["path"])
                continue
            res["ok"] += 1
        if "tofu" in it.get("verified", ""):
            res["tofu"].append(key)
        sig = it.get("signature") or {}
        if sig.get("status") == "stored":
            res["stored_signatures"] += 1
        if not quick:
            art, trusted, src = _catalog_artifact(key, ids)
            pinned = art is not None and art.signature_url and art.signature_kind in ("minisign", "ed25519-sums")
            if sig.get("status") == "verified" and sig.get("kind") in ("minisign", "ed25519-sums"):
                _recheck_signature(drive, key, it, sig, art, trusted, src, res)
            elif pinned:
                # a lock that drops the signature (status "none"/"stored", or another kind)
                # would otherwise skip the re-check the catalog's key exists for
                res["bad_signature"].append(
                    f"{key}: the catalog pins a {art.signature_kind} signature, ark.lock records "
                    f"{sig.get('kind') or 'none'} ({sig.get('status') or 'none'})")
        prim = it.get("primary", "")
        if deep and it.get("kind") == "oci" and prim and prim not in res["corrupt"] \
                and os.path.isfile(drive.p(prim)):
            # a primary already CORRUPT (size or sha) is not opened again; a
            # truncated or garbled archive is one corrupt item, never a traceback
            try:
                arc = oci.OciArchive(drive.p(prim))
                try:
                    for b in arc.verify():
                        res["corrupt"].append(f"{prim}:{b}")
                finally:
                    arc.close()
            except (tarfile.TarError, OSError, ValueError, KeyError, EOFError, IndexError, oci.OciError) as e:
                res["corrupt"].append(f"{prim}: unreadable archive ({type(e).__name__}: {e})")
    res["unlisted"] = unlisted_files(drive)          # one definition, shared with `prune`
    return res


def _catalog_artifact(key: str, ids):
    """(artifact, trusted, catalog path) from the first catalog holding the item."""
    for by_id, tr, path in ids:
        art = by_id.get(key)
        if art is not None:
            return art, tr, path
    return None, False, ""


def _recheck_signature(drive: S.Drive, key: str, it: dict, sig: dict, art, trusted: bool, src: str,
                       res: dict) -> None:
    """Re-check one minisign / ed25519-sums signature with the CATALOG's key."""
    if art is not None:
        if (art.signature_kind, art.signature_key) != (sig.get("kind"), sig.get("key", "")):
            res["bad_signature"].append(
                f"{key}: ark.lock names {sig.get('kind')} key {sig.get('key', '')[:60]!r}, the catalog "
                f"pins {art.signature_kind or 'no signature'} key {art.signature_key[:60]!r}")
            return
        kind, pub, prefix = art.signature_kind, art.signature_key, art.signature_prefix
        if not trusted:                              # {catalog path: [item keys]}
            res["untrusted_keys"].setdefault(src, []).append(key)
    else:
        kind, pub, prefix = sig["kind"], sig.get("key", ""), sig.get("prefix", "")
        res["lock_keys"].append(key)
    try:
        V.check_signature(kind, pub, C.REPO_DIR, drive.p(sig["target"]), drive.p(sig["path"]),
                          prefix, it["entry"])
    except (V.VerifyError, OSError, KeyError, ValueError, S.StoreError) as e:
        res["bad_signature"].append(f"{key}: {e}")


def unlisted_files(drive: S.Drive) -> list:
    """Files under files/ git/ oci/ pkgs/ that no ark.lock item lists: what
    `verify` reports as unlisted and `prune` removes."""
    lock = drive.read_lock()
    listed = {f["path"] for it in lock["items"].values() for f in it.get("files", [])}
    out = []
    for top in ("files", "git", "oci", "pkgs"):
        for root, _d, files in os.walk(os.path.join(drive.root, top)):
            for fn in files:
                rel = os.path.relpath(os.path.join(root, fn), drive.root).replace(os.sep, "/")
                if rel not in listed:
                    out.append(rel)
    return sorted(out)


def cmd_prune(a) -> int:
    """Remove superseded versions: every file under files/ git/ oci/ pkgs/
    that ark.lock no longer lists (an old release after a version bump, an
    image archive under an old tag, a planted file). Never part of fetch: a
    cold-storage drive loses bytes only when asked. --dry-run lists them.
    Not while a fetch writes to the same drive: its in-flight .part files
    are unlisted too."""
    drive = S.Drive(a.dir)
    if not os.path.isfile(drive.lock_path):
        _err(f"{drive.root} has no ark.lock — not a beast-ark drive")
        return 2
    gone = unlisted_files(drive)
    total = 0
    for rel in gone:
        p = drive.p(rel)
        try:
            n = os.lstat(p).st_size
        except OSError:
            continue
        total += n
        print(f"  {'would remove' if a.dry_run else 'remove'} {rel} ({_fmt(n) if n else '0 B'})")
        if not a.dry_run:
            os.remove(p)
    if not a.dry_run:                               # the directories they leave empty
        for top in ("files", "git", "oci", "pkgs"):
            for root, dirs, files in os.walk(os.path.join(drive.root, top), topdown=False):
                if root != os.path.join(drive.root, top) and not os.listdir(root):
                    os.rmdir(root)
    verb = "would free" if a.dry_run else "freed"
    print(f"prune {drive.root}: {len(gone)} unlisted file(s), {verb} {_fmt(total) if total else '0 B'}"
          f"{' (--dry-run: nothing removed)' if a.dry_run else ''}")
    return 0


def verify_catalogs(drive: S.Drive, path: Optional[str]) -> list:
    """[(catalog, trusted, why)] for verify's signature keys. First the one
    `--catalog` / $ARK_CATALOG / the tool's own names; then the drive's
    catalog.toml for items the first does not hold. Either is untrusted when
    it lives on the drive being verified (`./ark verify .` runs the tool, and
    so its catalog, from the drive itself)."""
    out = []
    seen = set()
    for p, label in ((path or os.environ.get("ARK_CATALOG") or C.DEFAULT_CATALOG, "the given catalog"),
                     (os.path.join(drive.root, "catalog.toml"), "the drive's catalog.toml")):
        if not os.path.isfile(p):
            if p == path:
                raise C.CatalogError(f"--catalog {path}: no such file")
            continue
        real = os.path.realpath(p)
        if real in seen:
            continue
        seen.add(real)
        try:
            cat = C.load(p)
        except C.CatalogError as e:
            print(f"  NOTE: {p} does not load ({e}); its keys are not used", file=sys.stderr)
            continue
        on_drive = R._inside(drive.root, real)
        out.append((cat, not on_drive, "it is on the drive being verified" if on_drive else label))
    return out


def cmd_verify(a) -> int:
    drive = S.Drive(a.dir)
    if not os.path.isfile(drive.lock_path):
        _err(f"{drive.root} has no ark.lock — not a beast-ark drive")
        return 2
    cats = verify_catalogs(drive, a.catalog)
    r = verify_drive(drive, a.deep, a.quick, max(1, a.jobs), [(c, t) for c, t, _n in cats])
    if a.json:
        print(json.dumps(r, indent=1))
    else:
        what = "present with the right size (--quick: NOT re-hashed)" if a.quick else "OK"
        print(f"verify {drive.root}: {r['ok']} files {what} across {r['items']} items")
        for k in ("missing", "corrupt", "bad_signature"):
            for x in r[k]:
                print(f"  {k.upper()}: {x}")
        if r["unlisted"]:
            print(f"  {len(r['unlisted'])} file(s) on the drive that ark.lock does not list (never served or restored):")
            for x in r["unlisted"][:20]:
                print(f"    {x}")
        if r["tofu"]:
            print(f"  {len(r['tofu'])} item(s) trusted on first use (no upstream checksum existed): "
                  f"{', '.join(r['tofu'][:8])}{' …' if len(r['tofu']) > 8 else ''}")
        if r["stored_signatures"]:
            print(f"  {r['stored_signatures']} gpg/cosign signature(s) kept but not checked here (docs/BEAST_ARK.md §11)")
        for c, _t, why in cats:
            if r["untrusted_keys"].get(c.path):
                print(f"  NOTE: {len(r['untrusted_keys'][c.path])} signature(s) re-checked with keys from {c.path}: "
                      f"{why} — a drive-supplied catalog, not a trust root "
                      f"(ark.sh --catalog REPO/agents/ark/catalog.toml verify …)")
        if r["lock_keys"]:
            print(f"  NOTE: {len(r['lock_keys'])} signature(s) re-checked with the key ark.lock names (no catalog "
                  f"holds the item): the signature file is intact, not proof of who signed it")
    bad = r["missing"] or r["corrupt"] or r["bad_signature"]
    if not a.json:
        print("RESULT: " + ("FAILED" if bad else "OK"))
    return 1 if bad else 0


# ── main ─────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ark.sh", description="beast-ark: pinned software in cold storage")
    ap.add_argument("--catalog", default=None, help="catalog file (default agents/ark/catalog.toml, or $ARK_CATALOG)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def sel(p, prof=True, profiles=("full", "core")):
        p.add_argument("--only", action="append")
        p.add_argument("--category", action="append")
        if prof:
            p.add_argument("--profile", default="full", choices=list(profiles))

    p = sub.add_parser("list")
    sel(p)
    p.add_argument("--from", dest="from_dir")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("plan")
    sel(p, profiles=("full", "core", "both"))         # only plan prints both side by side
    p.add_argument("--platform", action="append")
    p.add_argument("--json", action="store_true")
    sub.add_parser("lint")
    p = sub.add_parser("lock")
    sel(p, prof=False)
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--accept-image-moves", action="store_true",
                   help="with --refresh: take the new digest of an image tag that moved (file hashes and "
                        "commits are never moved; blank them by hand)")
    p.add_argument("--from", dest="from_dir")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-sizes", action="store_true")
    p.add_argument("--no-git-sizes", action="store_true")
    p = sub.add_parser("update")
    sel(p, prof=False)
    p.add_argument("--write", action="store_true")
    p = sub.add_parser("fetch")
    sel(p)
    p.add_argument("--to", required=True)
    p.add_argument("--platform", action="append")
    p.add_argument("--kinds", action="append")
    p.add_argument("--no-git", action="store_true")
    p.add_argument("--allow-unverified", action="store_true")
    p.add_argument("--allow-cross-pip", action="store_true")
    p.add_argument("--recheck", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("prune")
    p.add_argument("dir")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("verify")
    p.add_argument("dir")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--deep", action="store_true")
    g.add_argument("--quick", action="store_true")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("restore")
    p.add_argument("name")
    p.add_argument("--from", dest="from_dir", required=True)
    p.add_argument("--platform", default="")
    p.add_argument("--prefix", default="")
    p.add_argument("--bin", default="")
    p.add_argument("--src", default="")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--registry", default="")
    g.add_argument("--docker", action="store_true")
    g.add_argument("--podman", action="store_true")
    p.add_argument("--kinds", action="append")
    p.add_argument("--python", default="")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("serve")
    p.add_argument("dir")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--bind", default="127.0.0.1")
    g.add_argument("--tailnet", action="store_true")
    p.add_argument("--port", type=int, default=8780)
    a = ap.parse_args(argv)

    try:
        if a.cmd == "verify":
            return cmd_verify(a)
        if a.cmd == "prune":
            return cmd_prune(a)
        if a.cmd in ("restore", "serve"):
            d = a.from_dir if a.cmd == "restore" else a.dir
            drive = S.Drive(d)
            if not os.path.isfile(drive.lock_path):
                _err(f"{drive.root} has no ark.lock — not a beast-ark drive")
                return 2
            if a.cmd == "restore":
                dcat = os.path.join(drive.root, "catalog.toml")
                cat = C.load(dcat) if os.path.isfile(dcat) else None
                eng = "docker" if a.docker else "podman" if a.podman else ""
                for line in R.restore(cat, drive, a.name, a.platform, a.prefix, a.bin, a.src, a.registry, eng,
                                      _csv(a.kinds), a.python, a.force):
                    print(line)
                return 0
            from ark import serve as SV  # noqa: PLC0415
            bind = SV.tailnet_ip() if a.tailnet else a.bind
            if bind in ("0.0.0.0", "::"):
                print("WARNING: binding every interface — the whole LAN can read this drive", file=sys.stderr)
            httpd = SV.serve(drive, bind, a.port)
            ix_note = f"http://{bind}:{a.port}/"
            print(f"beast-ark serving {drive.root} at {ix_note} (read-only; Ctrl-C stops)", flush=True)
            print(f"  images: {bind}:{a.port}/<repo>:<tag>   pip: {ix_note}pypi/simple/   "
                  f"npm: {ix_note}npm/   go: {ix_note}goproxy", flush=True)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
            return 0

        cat = C.load(a.catalog)
        if a.cmd == "lint":
            errs = C.lint(cat)
            for e in errs:
                print(f"  {e}")
            n_art = len(cat.artifacts)
            pinned = sum(1 for x in cat.artifacts if x.pinned())
            print(f"lint {cat.path}: {len(cat.entries)} entries, {n_art} artifacts "
                  f"({pinned} hash/digest-pinned), {len(errs)} problem(s)")
            nokey = gpg_without_keyring(cat)
            if nokey:                                # a known gap, not a lint failure (docs/BEAST_ARK.md §14)
                ents = sorted({x.entry for x in nokey})
                print(f"  note: {len(nokey)} gpg signature(s) in {len(ents)} entries have no vendored keyring "
                      f"(agents/ark/keys/<entry>.gpg), so they are stored, never checked: "
                      f"{', '.join(ents[:8])}{' …' if len(ents) > 8 else ''}")
            return 1 if errs else 0
        if a.cmd == "list":
            return cmd_list(cat, a)
        if a.cmd == "plan":
            return cmd_plan(cat, a)
        if a.cmd in ("lock", "update"):
            ents = _entries(cat, a)
            if a.cmd == "lock":
                drv = S.Drive(a.from_dir) if a.from_dir else None
                ed, rep = pins.lock(cat, ents, a.refresh, drv, sizes=not a.no_sizes,
                                    git_sizes=not a.no_git_sizes, accept_image_moves=a.accept_image_moves)
                write_it = not a.dry_run
            else:
                ed, rep = pins.update(cat, ents)
                write_it = a.write
            for line in ([] if isinstance(rep, pins.Report) else rep):
                print(line, file=sys.stderr)
            # 4 = incomplete, as for fetch: an item that FAILED, a commit not
            # found, a pin upstream moved, a version lookup that failed. The
            # good edits are still shown (and written) first.
            nfail = getattr(rep, "failures", 0)
            rc = 4 if nfail else 0
            if nfail:
                print(f"{a.cmd}: {nfail} item(s) failed or changed upstream (see above) — exit 4", file=sys.stderr)
            if not len(ed):
                print(f"{a.cmd}: nothing to change", file=sys.stderr)
                return rc
            new = ed.apply(cat)
            diff = pins.show_diff(cat.text, new, os.path.relpath(cat.path))
            print(diff)
            if write_it:
                pins.write(cat, new)
                print(f"{a.cmd}: wrote {len(ed)} change(s) to {cat.path} — review `git diff` and commit", file=sys.stderr)
                if a.cmd == "update":
                    print("next: ./scripts/ark.sh lock   (re-derives the cleared hashes from upstream)", file=sys.stderr)
            else:
                print(f"{a.cmd}: {len(ed)} change(s) NOT written ({'--write' if a.cmd == 'update' else 'drop --dry-run'} applies them)",
                      file=sys.stderr)
            return rc
        if a.cmd == "fetch":
            net.require_online("ark fetch")       # refuse first: no point linting what cannot be fetched
            errs = C.lint(cat)
            if errs:
                _err(f"the catalog has {len(errs)} lint problem(s); fix them first (ark lint)")
                return 2
            plats = _platforms(a.platform)
            kinds = _csv(a.kinds) or None
            items = F.plan_items(cat, _entries(cat, a), plats, kinds, with_git=not a.no_git)
            print(f"fetch {len(items)} item(s) for {', '.join(plats)} into {os.path.abspath(a.to)}", file=sys.stderr)
            return F.run(cat, S.Drive(a.to), items, plats, a.allow_unverified, a.recheck, a.dry_run,
                         a.allow_cross_pip)
    except net.OfflineError as e:
        _err(str(e))
        return 3
    except (C.CatalogError, S.StoreError, R.RestoreError, oci.OciError, V.VerifyError, net.HTTPFailure,
            RuntimeError) as e:
        _err(str(e))
        return 1 if isinstance(e, (R.RestoreError, V.VerifyError)) else 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
