"""The hash-pinned lock: parsing, staleness, and what a bad wheelhouse looks like.

Every test here is OFFLINE and uses a SYNTHETIC lock. That is deliberate:
resolving the real closure needs PyPI, and a test that reaches the network
fails for reasons that have nothing to do with the code — on the day this
lock landed (2026-09-15, PR #79) the repo was bitten four times by checks that
read the ambient environment instead of constructing their own case.

What is worth pinning about this module:

  * the parser must read the file pip actually reads. A lock verified in one
    representation and installed from another is two artifacts, and only one
    of them was checked.
  * a requirement with NO hash must be a hard problem, because
    `--require-hashes` refuses the whole file over one unhashed line — a
    silent omission would turn "hash-pinned" into "not installable".
  * a version drift between requirements.txt and the lock must be caught: the
    lock going stale is the normal failure, not tampering.
  * a wheelhouse file the lock does not name must fail the audit. That is
    what a tampered USB stick looks like, and `--no-index` means no index will
    ever contradict it.
"""
import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts", "lib"))

import pydeps_lock as L        # noqa: E402

H1 = "a" * 64
H2 = "b" * 64
H3 = "c" * 64


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return str(path)


GOOD = f"""# a comment
# another

openai==3.9.0 \\
    --hash=sha256:{H1} \\
    --hash=sha256:{H2}
httpx==0.28.1 \\
    --hash=sha256:{H3}
"""


# --------------------------------------------------------------------------
# parsing the file pip reads
# --------------------------------------------------------------------------

def test_parse_reads_pins_and_every_hash(tmp_path):
    p = _write(tmp_path / "l.lock", GOOD)
    pkgs = L.parse(p)
    assert set(pkgs) == {"openai", "httpx"}
    assert pkgs["openai"]["version"] == "3.9.0"
    assert pkgs["openai"]["hashes"] == [H1, H2]
    assert pkgs["httpx"]["hashes"] == [H3]


def test_parse_normalises_names_the_way_pypi_does(tmp_path):
    """`huggingface_hub` and `huggingface-hub` are ONE package. A lock that
    treats them as two silently loses a pin, and the loss looks like a
    missing dependency much later."""
    p = _write(tmp_path / "l.lock",
               f"huggingface_hub==1.31.0 \\\n    --hash=sha256:{H1}\n")
    pkgs = L.parse(p)
    assert "huggingface-hub" in pkgs
    assert L._norm("huggingface_hub") == L._norm("Huggingface.Hub") == "huggingface-hub"


def test_parse_refuses_a_line_it_does_not_understand(tmp_path):
    """Skipping an unknown line is how a lock quietly stops covering
    something. pip would not skip it, so neither may the parser."""
    p = _write(tmp_path / "l.lock", GOOD + "\n-e ./some/editable\n")
    with pytest.raises(L.LockError) as e:
        L.parse(p)
    assert "neither a pin nor a hash" in str(e.value)


def test_parse_refuses_a_hash_with_no_requirement(tmp_path):
    p = _write(tmp_path / "l.lock", f"    --hash=sha256:{H1}\n")
    with pytest.raises(L.LockError):
        L.parse(p)


def test_parse_refuses_a_lock_that_pins_nothing(tmp_path):
    p = _write(tmp_path / "l.lock", "# only comments\n\n")
    with pytest.raises(L.LockError) as e:
        L.parse(p)
    assert "pins nothing" in str(e.value)


def test_a_truncated_hash_is_not_accepted_as_a_hash(tmp_path):
    """64 hex characters or it is not a sha256. A short hash would be a line
    pip rejects, discovered at install time on the box that can least afford
    it."""
    p = _write(tmp_path / "l.lock",
               "openai==3.9.0 \\\n    --hash=sha256:deadbeef\n")
    with pytest.raises(L.LockError):
        L.parse(p)


# --------------------------------------------------------------------------
# verify: staleness and unhashed requirements
# --------------------------------------------------------------------------

def test_verify_accepts_a_lock_that_covers_every_direct_pin(tmp_path):
    lock = _write(tmp_path / "l.lock", GOOD)
    req = _write(tmp_path / "r.txt", "openai==3.9.0\nhttpx==0.28.1\n")
    assert L.verify(lock, [req], []) == []


def test_verify_catches_a_stale_lock(tmp_path):
    """The NORMAL failure: somebody bumps requirements.txt and forgets the
    lock. The message has to say which way round it is, or the reader cannot
    tell whether to regenerate the lock or revert the bump."""
    lock = _write(tmp_path / "l.lock", GOOD)
    req = _write(tmp_path / "r.txt", "openai==3.10.0\nhttpx==0.28.1\n")
    problems = L.verify(lock, [req], [])
    assert len(problems) == 1
    assert "pins 3.10.0" in problems[0] and "lock pins 3.9.0" in problems[0]
    assert "stale" in problems[0]


def test_verify_catches_a_requirement_the_lock_never_pinned(tmp_path):
    lock = _write(tmp_path / "l.lock", GOOD)
    req = _write(tmp_path / "r.txt", "openai==3.9.0\nhttpx==0.28.1\nmcp==2.2.0\n")
    problems = L.verify(lock, [req], [])
    assert any("mcp" in p and "does not pin" in p for p in problems)


def test_verify_catches_an_unhashed_requirement(tmp_path):
    """One unhashed line makes pip refuse the WHOLE file, so this is not a
    cosmetic gap — it is the difference between a lock and a paperweight."""
    lock = _write(tmp_path / "l.lock", "openai==3.9.0\n")
    req = _write(tmp_path / "r.txt", "openai==3.9.0\n")
    problems = L.verify(lock, [req], [])
    assert any("NO hash" in p for p in problems)


def test_verify_catches_a_duplicate_hash(tmp_path):
    lock = _write(tmp_path / "l.lock",
                  f"openai==3.9.0 \\\n    --hash=sha256:{H1} \\\n"
                  f"    --hash=sha256:{H1}\n")
    req = _write(tmp_path / "r.txt", "openai==3.9.0\n")
    assert any("duplicate" in p for p in L.verify(lock, [req], []))


def test_verify_requires_the_extras_bootstrap_installs_by_name(tmp_path):
    """huggingface_hub is installed by bootstrap and is deliberately absent
    from requirements.txt. If the lock does not pin it, a locked install is
    missing the one tool that fetches weights."""
    lock = _write(tmp_path / "l.lock", GOOD)
    req = _write(tmp_path / "r.txt", "openai==3.9.0\nhttpx==0.28.1\n")
    problems = L.verify(lock, [req], ["huggingface_hub"])
    assert any("huggingface_hub" in p for p in problems)


def test_verify_tolerates_an_unpinned_line_in_requirements(tmp_path):
    """requirements.txt may carry a name with no `==` (presence is all that
    can be checked); the lock must still pin it, but no version comparison is
    possible and inventing one would be a false failure."""
    lock = _write(tmp_path / "l.lock", GOOD)
    req = _write(tmp_path / "r.txt", "openai\nhttpx==0.28.1\n")
    assert L.verify(lock, [req], []) == []


def test_verify_reports_a_missing_file_instead_of_raising(tmp_path):
    problems = L.verify(str(tmp_path / "nope.lock"), [], [])
    assert problems and "nope.lock" in problems[0]


# --------------------------------------------------------------------------
# audit: what a bad wheelhouse looks like
# --------------------------------------------------------------------------

def _wheelhouse(tmp_path, contents: dict):
    d = tmp_path / "wh"
    d.mkdir()
    for name, body in contents.items():
        with open(d / name, "wb") as fh:
            fh.write(body)
    return str(d)


def _lock_for(tmp_path, files: dict):
    """A lock naming the sha256 of each given body."""
    import hashlib
    lines = []
    for i, (name, body) in enumerate(sorted(files.items())):
        h = hashlib.sha256(body).hexdigest()
        lines.append(f"pkg{i}==1.0 \\\n    --hash=sha256:{h}")
    return _write(tmp_path / "l.lock", "\n".join(lines) + "\n")


def test_audit_accepts_a_wheelhouse_whose_every_file_is_named(tmp_path):
    files = {"a-1.0-py3-none-any.whl": b"AAA", "b-1.0-py3-none-any.whl": b"BBB"}
    lock = _lock_for(tmp_path, files)
    wh = _wheelhouse(tmp_path, files)
    matched, problems = L.audit_dir(lock, wh)
    assert sorted(matched) == sorted(files)
    assert problems == []


def test_audit_catches_a_tampered_file(tmp_path):
    """One byte. This is the tampered-USB-stick case, and `--no-index` means
    no index will ever contradict what the directory claims."""
    files = {"a-1.0-py3-none-any.whl": b"AAA"}
    lock = _lock_for(tmp_path, files)
    wh = _wheelhouse(tmp_path, {"a-1.0-py3-none-any.whl": b"AAB"})
    matched, problems = L.audit_dir(lock, wh)
    assert matched == []
    # Two problems now, and both are right: the file's hash is in no lock
    # entry, AND the package it should have provided is uncovered — an empty
    # or incomplete wheelhouse used to report success, so coverage is checked
    # as well as content.
    assert any("is in no lock entry" in p for p in problems), problems
    assert any("have NO file" in p for p in problems), problems


def test_audit_catches_an_extra_file_the_lock_never_named(tmp_path):
    files = {"a-1.0-py3-none-any.whl": b"AAA"}
    lock = _lock_for(tmp_path, files)
    wh = _wheelhouse(tmp_path, dict(files, **{"evil-9-py3-none-any.whl": b"X"}))
    matched, problems = L.audit_dir(lock, wh)
    assert matched == ["a-1.0-py3-none-any.whl"]
    assert any("evil" in p for p in problems)


def test_audit_ignores_only_the_named_benign_dotfiles(tmp_path):
    """A `.DS_Store` from a Mac-mounted USB stick is not a supply-chain event,
    and failing on it would train an operator to ignore the audit. But
    exempting EVERY dotfile let anything hidden ride in unaudited — so the
    exemption is a short explicit list, not a rule about leading dots."""
    files = {"a-1.0-py3-none-any.whl": b"AAA"}
    lock = _lock_for(tmp_path, files)
    wh = _wheelhouse(tmp_path, dict(files, **{".DS_Store": b"junk"}))
    os.mkdir(os.path.join(wh, "subdir"))
    matched, problems = L.audit_dir(lock, wh)
    assert matched == ["a-1.0-py3-none-any.whl"]
    assert problems == []
    # ...and an UNLISTED hidden file is audited like anything else
    with open(os.path.join(wh, ".index.html"), "wb") as fh:
        fh.write(b"<a href=...>")
    _m, problems = L.audit_dir(lock, wh)
    assert any(".index.html" in p for p in problems), problems


def test_audit_tolerates_appledouble_sidecars_by_magic_not_by_name(tmp_path):
    """macOS writes `._<name>` next to every xattr-carrying file on a FAT
    stick, so a Mac-browsed wheelhouse grows one per wheel — and
    scripts/lib/bundle_manifest.py tolerates them, so this audit must too or
    `bundle install` dies at the wheels step on a bundle `verify` accepted.
    By MAGIC NUMBER, so the rule cannot hide a payload."""
    files = {"a-1.0-py3-none-any.whl": b"AAA"}
    lock = _lock_for(tmp_path, files)
    sidecar = b"\x00\x05\x16\x07" + b"\x00" * 40
    wh = _wheelhouse(tmp_path, dict(files, **{"._a-1.0-py3-none-any.whl": sidecar}))
    matched, problems = L.audit_dir(lock, wh)
    assert matched == ["a-1.0-py3-none-any.whl"]
    assert problems == []
    # NEGATIVE CONTROL: the same NAME with zip content is audited and refused
    with open(os.path.join(wh, "._evil-9-py3-none-any.whl"), "wb") as fh:
        fh.write(b"PK\x03\x04payload")
    _m, problems = L.audit_dir(lock, wh)
    assert any("._evil" in p and "in no lock entry" in p for p in problems), problems


def test_audit_refuses_a_symlink_in_a_wheelhouse(tmp_path):
    """The audit hashes what the link POINTS AT, which is not what travelled
    and can change after the audit. A wheelhouse holds files."""
    files = {"a-1.0-py3-none-any.whl": b"AAA"}
    lock = _lock_for(tmp_path, files)
    wh = _wheelhouse(tmp_path, files)
    target = tmp_path / "elsewhere.whl"
    with open(target, "wb") as fh:
        fh.write(b"AAA")            # same bytes: the hash would MATCH
    os.symlink(str(target), os.path.join(wh, "b-1.0-py3-none-any.whl"))
    _m, problems = L.audit_dir(lock, wh)
    assert any("symlink" in p for p in problems), problems


# --------------------------------------------------------------------------
# rendering: what pip will be handed
# --------------------------------------------------------------------------

def test_render_round_trips_through_the_parser():
    """The generator writes the file; the verifier reads it. If those two
    disagree the lock is unverifiable, which is why `build` round-trips
    before it writes anything."""
    lock = {
        "resolver": "pip 26.2.1", "python": "3.14",
        "requirement_files": ["agents/requirements.txt"],
        "resolved_from": ["huggingface_hub"],
        "packages": [
            {"name": "openai", "version": "3.9.0",
             "files": [{"filename": "a.whl", "sha256": H1},
                       {"filename": "b.tar.gz", "sha256": H2}]},
            {"name": "httpx", "version": "0.28.1",
             "files": [{"filename": "c.whl", "sha256": H3}]},
        ],
    }
    text = L.render(lock)
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".lock", delete=False) as fh:
        fh.write(text)
        path = fh.name
    try:
        pkgs = L.parse(path)
    finally:
        os.unlink(path)
    assert set(pkgs) == {"openai", "httpx"}
    assert pkgs["openai"]["hashes"] == [H1, H2]
    # the header must record HOW it was made — a generated file that cannot
    # say what generated it is not reproducible
    assert "pip 26.2.1" in text and "3.14" in text
    assert "Regenerate" in text


def test_render_carries_no_absolute_path():
    """The lock is committed. A resolver banner like `pip 26.2.1 from
    /usr/lib/python3.14/site-packages/pip` would put one machine's filesystem
    layout into the repo — the same leak as zig's std_dir in the L1 artifacts.
    """
    lock = {"resolver": "pip 26.2.1", "python": "3.14",
            "requirement_files": ["agents/requirements.txt"],
            "resolved_from": [],
            "packages": [{"name": "x", "version": "1",
                          "files": [{"filename": "x.whl", "sha256": H1}]}]}
    text = L.render(lock)
    assert not _ABS_PATH.search(text), _ABS_PATH.search(text)


# --------------------------------------------------------------------------
# the committed lock itself
# --------------------------------------------------------------------------

#: An absolute path into one machine's filesystem, at the start of a token
#: (so a relative `agents/requirements.txt` or an `https://` URL never
#: matches): a Linux or Spark home, a Mac account, /opt, /root, a temp dir,
#: an interpreter under /usr, a Windows drive.
_ABS_PATH = re.compile(
    r"""(?:^|[\s"'=(,])(?:/(?:home|Users|root|opt|private|tmp|var|usr|mnt|srv|Volumes)/"""
    r"""|[A-Za-z]:\\)""", re.M)


def test_the_path_pattern_catches_each_kind_and_spares_relative_paths():
    for leak in ("from /usr/lib/python3.14/site-packages/pip", "at /Users/a/x",
                 "  /opt/venv/bin/pip", "(/root/.cache)", "C:\\Python\\pip",
                 "/home/u/lock"):
        assert _ABS_PATH.search(leak), leak
    for fine in ("# from: agents/requirements.txt", "./scripts/pydeps.sh lock",
                 "https://files.pythonhosted.org/packages/x.whl", "x-1-py3-none-any.whl"):
        assert not _ABS_PATH.search(fine), fine


def _repo(*parts):
    return os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), *parts)


def test_the_committed_lock_is_parseable_and_covers_requirements():
    lock, req = _repo("agents", "requirements.lock"), _repo("agents", "requirements.txt")
    # committed and required: bootstrap.sh refuses to install without it, so a
    # missing lock is a failure here, never a skip
    assert os.path.exists(lock), "agents/requirements.lock is committed and bootstrap needs it"
    problems = L.verify(lock, [req], ["huggingface_hub"])
    assert problems == [], problems
    pkgs = L.parse(lock)
    # A closure of four would mean the lock only re-states requirements.txt.
    assert len(pkgs) > 20, len(pkgs)
    # and it must list more than one file per platform-specific package, or
    # the cross-platform claim in its own header is false
    multi = [p for p in pkgs.values() if len(p["hashes"]) > 1]
    assert len(multi) > 5, f"only {len(multi)} packages list multiple files"


def test_the_committed_lock_has_no_machine_specific_path():
    lock = _repo("agents", "requirements.lock")
    assert os.path.exists(lock), "agents/requirements.lock is committed and bootstrap needs it"
    text = open(lock, encoding="utf-8").read()
    assert not _ABS_PATH.search(text), _ABS_PATH.search(text)
    assert os.path.expanduser("~") not in text


# --------------------------------------------------------------------------
# requirement parsing (adversarial review, 2026-09-15 — SHIPPED fail-open)
# --------------------------------------------------------------------------
# The old pattern was `^(name)\s*==\s*(\S+)$`, and pip's two ordinary
# decorations broke it in OPPOSITE directions: an extra or a spaced marker
# yielded version=None, which made verify's comparison a no-op while it still
# printed "every direct pin matches" (a silent fail-open in the install gate);
# a tight marker was swallowed INTO the version, producing a permanent "the
# lock is stale" that no regeneration could clear. All three reproduced.

def _one_req(tmp_path, line):
    return _write(tmp_path / "r.txt", line + "\n")


@pytest.mark.parametrize("line,want", [
    ("uvicorn==0.52.4", "0.52.4"),
    ("uvicorn[standard]==0.52.4", "0.52.4"),
    ("uvicorn == 0.52.4", "0.52.4"),
    ('uvicorn==0.52.4 ; python_version >= "3.9"', "0.52.4"),
    ('uvicorn==0.52.4;python_version>="3.9"', "0.52.4"),
    ('uvicorn[standard]==0.52.4 ; sys_platform == "linux"', "0.52.4"),
])
def test_a_pinned_requirement_is_read_whatever_pip_decorations_it_carries(
        tmp_path, line, want):
    pins, unparsed = L.direct_pins(_one_req(tmp_path, line))
    assert unparsed == [], unparsed
    assert pins == {"uvicorn": want}, (line, pins)


def test_a_decorated_stale_pin_is_caught_not_skipped(tmp_path):
    """The fail-open itself: with the old parser this printed OK."""
    lock = _write(tmp_path / "l.lock",
                  f"uvicorn==0.52.4 \\\n    --hash=sha256:{H1}\n")
    for line in ("uvicorn[standard]==0.99.9",
                 'uvicorn==0.99.9 ; python_version >= "3.9"'):
        req = _one_req(tmp_path, line)
        problems = L.verify(lock, [req], [])
        assert any("the lock is stale" in p for p in problems), (line, problems)


def test_a_tight_marker_does_not_brick_verify(tmp_path):
    """The mirror image: `==0.52.4;marker` was read as the VERSION, so a
    correct lock reported stale forever and no regeneration could clear it."""
    lock = _write(tmp_path / "l.lock",
                  f"uvicorn==0.52.4 \\\n    --hash=sha256:{H1}\n")
    req = _one_req(tmp_path, 'uvicorn==0.52.4;python_version>="3.9"')
    assert L.verify(lock, [req], []) == []


def test_an_unpinned_requirement_is_not_a_parse_failure(tmp_path):
    """A name with no `==` is legitimate — presence is all that can be
    checked — and must not be reported as unreadable."""
    lock = _write(tmp_path / "l.lock",
                  f"uvicorn==0.52.4 \\\n    --hash=sha256:{H1}\n")
    req = _one_req(tmp_path, "uvicorn")
    pins, unparsed = L.direct_pins(req)
    assert pins == {"uvicorn": None} and unparsed == []
    assert L.verify(lock, [req], []) == []


def test_a_line_the_parser_cannot_read_becomes_a_PROBLEM(tmp_path):
    """The old signature could not express "I could not check this", so it
    said nothing. A pinned line that does not parse must be reported, not
    silently treated as unversioned."""
    lock = _write(tmp_path / "l.lock",
                  f"uvicorn==0.52.4 \\\n    --hash=sha256:{H1}\n")
    for bad in ("uvicorn==", "uvicorn===0.1", "uvicorn==0.1 extra junk"):
        req = _one_req(tmp_path, bad)
        problems = L.verify(lock, [req], [])
        assert any("NOT checked" in p for p in problems), (bad, problems)


def test_audit_does_not_call_an_empty_wheelhouse_verified(tmp_path):
    """SHIPPED FAIL-OPEN. "every file present matches the lock" was reported
    as success for an EMPTY directory — 0 matched, 0 wrong, rc 0 — so
    "nothing to check" read as "verified" and `install --from` accepted it,
    failing later inside pip on the box that can least afford it."""
    files = {"a-1.0-py3-none-any.whl": b"AAA"}
    lock = _lock_for(tmp_path, files)
    empty = tmp_path / "empty"
    empty.mkdir()
    matched, problems = L.audit_dir(lock, str(empty))
    assert matched == []
    assert any("have NO file" in p for p in problems), problems


def test_audit_names_the_packages_a_short_wheelhouse_is_missing(tmp_path):
    """An incomplete wheelhouse — one built for another platform, or a
    half-finished copy — passed the gate when every file that WAS present
    happened to match. The question an offline install has is coverage."""
    files = {"a-1.0-py3-none-any.whl": b"AAA", "b-1.0-py3-none-any.whl": b"BBB"}
    lock = _lock_for(tmp_path, files)
    wh = _wheelhouse(tmp_path, {"a-1.0-py3-none-any.whl": b"AAA"})
    matched, problems = L.audit_dir(lock, wh)
    assert matched == ["a-1.0-py3-none-any.whl"]
    assert any("1 of 2 locked package(s) have NO file" in p for p in problems), \
        problems


def _lock_one_pkg(tmp_path, bodies):
    """ONE package whose release has several files (the real lock's shape)."""
    import hashlib
    hashes = " \\\n".join(f"    --hash=sha256:{hashlib.sha256(b).hexdigest()}"
                          for b in bodies)
    return _write(tmp_path / "l.lock", f"pkgx==1.0 \\\n{hashes}\n")


# A platform no interpreter that runs this suite can install.
FOREIGN = "pkgx-1.0-cp99-cp99-plan9_mips.whl"


def test_audit_coverage_refuses_a_wheelhouse_built_for_another_platform(tmp_path):
    """Install-supply-chain finding: the lock lists EVERY file of each
    release, so a wheelhouse built entirely on a Mac (or an aarch64 Spark)
    covered every package by name, passed the audit, and the x86_64 rig
    learned otherwise only inside pip --no-index."""
    lock = _lock_one_pkg(tmp_path, [b"FOREIGN", b"NATIVE"])
    wh = _wheelhouse(tmp_path, {FOREIGN: b"FOREIGN"})
    matched, problems = L.audit_dir(lock, wh)
    assert matched == [FOREIGN]
    assert any("NONE this python/platform can install" in p for p in problems), problems
    assert L.main(["audit", "--lock", lock, "--dir", wh]) == 1


def test_audit_any_platform_accepts_a_deliberately_foreign_wheelhouse(tmp_path):
    """`pydeps.sh wheelhouse ... --platform X` fills for ANOTHER target; that
    box's tags are the wrong question there."""
    lock = _lock_one_pkg(tmp_path, [b"FOREIGN", b"NATIVE"])
    wh = _wheelhouse(tmp_path, {FOREIGN: b"FOREIGN"})
    assert L.audit_dir(lock, wh, tags=None)[1] == []
    assert L.main(["audit", "--lock", lock, "--dir", wh, "--any-platform"]) == 0


def test_negative_control_a_pure_wheel_or_sdist_covers_on_any_host(tmp_path):
    lock = _lock_one_pkg(tmp_path, [b"FOREIGN", b"PURE"])
    wh = _wheelhouse(tmp_path, {FOREIGN: b"FOREIGN", "pkgx-1.0-py3-none-any.whl": b"PURE"})
    assert L.audit_dir(lock, wh)[1] == []
    lock2 = _lock_one_pkg(tmp_path, [b"SDIST"])
    wh2 = tmp_path / "wh2"
    wh2.mkdir()
    (wh2 / "pkgx-1.0.tar.gz").write_bytes(b"SDIST")
    assert L.audit_dir(lock2, str(wh2))[1] == []


def test_wheel_tags_expands_compressed_tag_sets():
    assert L.wheel_tags("a-1.0-py2.py3-none-any.whl") == {"py2-none-any", "py3-none-any"}
    assert L.wheel_tags("a-1.0.tar.gz") is None


# --------------------------------------------------------------------------
# 2026-10-09 review, supply S1: what `verify` waved through
# --------------------------------------------------------------------------

def test_a_hash_on_the_pin_line_is_refused(tmp_path):
    """`openai==3.9.0 --hash=sha256:<theirs> \\` parsed as a clean pin: the
    extra hash was invisible to verify and accepted by pip."""
    bad = GOOD.replace("openai==3.9.0 \\", f"openai==3.9.0 --hash=sha256:{H3} \\")
    assert bad != GOOD
    p = _write(tmp_path / "l.lock", bad)
    with pytest.raises(L.LockError, match="neither a pin nor a hash"):
        L.parse(p)
    req = _write(tmp_path / "requirements.txt", "openai==3.9.0\nhttpx==0.28.1\n")
    assert L.verify(p, [req], []), "verify accepted a hash smuggled onto the pin line"
    assert L.main(["verify", "--lock", p, "--req", req]) == 1


def test_negative_control_the_rendered_shapes_still_parse(tmp_path):
    # with the continuation, with trailing blanks, and bare (no hash follows)
    for line in ("openai==3.9.0 \\", "openai==3.9.0   \\  ", "openai==3.9.0"):
        assert L.LOCK_LINE.match(line), line
    assert set(L.parse(_write(tmp_path / "l.lock", GOOD))) == {"openai", "httpx"}


class _Dist:
    def __init__(self, version, requires):
        self.version, self.requires = version, requires


def _installed(monkeypatch, table):
    """Stand in for the installed closure: {name: (version, [Requires-Dist])}."""
    import importlib.metadata as md

    def distribution(name):
        try:
            return _Dist(*table[L._norm(name)])
        except KeyError:
            raise md.PackageNotFoundError(name) from None
    monkeypatch.setattr(md, "distribution", distribution)


EXTRA_PKG = GOOD + f"evil-pkg==6.6.6 \\\n    --hash=sha256:{H1}\n"


def test_a_locked_package_nothing_requires_fails_verify(tmp_path, monkeypatch):
    """pip installs every line of the lock, so a well-formed extra entry is a
    package on the box that no requirement asked for."""
    _installed(monkeypatch, {
        "openai": ("3.9.0", ['httpx<1,>=0.23 ; extra == "x"']),
        "httpx": ("0.28.1", []),
        "evil-pkg": ("6.6.6", []),
    })
    p = _write(tmp_path / "l.lock", EXTRA_PKG)
    req = _write(tmp_path / "requirements.txt", "openai==3.9.0\n")
    problems = L.verify(p, [req], [])
    assert any("evil-pkg==6.6.6" in x and "nothing" in x for x in problems), problems
    assert not any("httpx" in x for x in problems), problems
    assert L.main(["verify", "--lock", p, "--req", req]) == 1


def test_negative_control_a_fully_required_closure_passes(tmp_path, monkeypatch, capsys):
    _installed(monkeypatch, {
        "openai": ("3.9.0", ["httpx<1,>=0.23"]),
        "httpx": ("0.28.1", []),
    })
    p = _write(tmp_path / "l.lock", GOOD)
    req = _write(tmp_path / "requirements.txt", "openai==3.9.0\n")
    assert L.verify(p, [req], []) == []
    assert L.main(["verify", "--lock", p, "--req", req]) == 0
    assert "every locked package is required" in capsys.readouterr().out


def test_extras_cannot_be_decided_without_the_installed_closure(tmp_path, monkeypatch, capsys):
    """Absent, or present at another version: the edges are unknown, and the
    answer is 'not checked' out loud — neither a false alarm nor a pass."""
    p = _write(tmp_path / "l.lock", EXTRA_PKG)
    req = _write(tmp_path / "requirements.txt", "openai==3.9.0\n")
    for table in ({"openai": ("3.9.0", []), "httpx": ("0.28.1", [])},      # one absent
                  {"openai": ("3.8.0", []), "httpx": ("0.28.1", []),
                   "evil-pkg": ("6.6.6", [])}):                           # one drifted
        _installed(monkeypatch, table)
        assert L.unreachable(L.parse(p), ["openai"]) == (False, [])
        assert L.verify(p, [req], []) == []
        assert L.main(["verify", "--lock", p, "--req", req]) == 0
        assert "not checked" in capsys.readouterr().out


def test_the_resolver_never_builds_an_sdist(tmp_path, monkeypatch):
    """Resolving from an sdist runs its build backend inside the job that
    writes the lock."""
    seen = {}

    def run(argv, **kw):
        seen["argv"] = list(argv)
        report = argv[argv.index("--report") + 1]
        _write(report, '{"install": [{"metadata": {"name": "foo", "version": "1.0"}}]}')

        class P:
            returncode, stdout, stderr = 0, "", ""
        return P()
    monkeypatch.setattr(L.subprocess, "run", run)
    assert L.resolve([str(tmp_path / "r.txt")], [], ["pip"])[0]["name"] == "foo"
    i = seen["argv"].index("--only-binary")
    assert seen["argv"][i + 1] == ":all:"


# --------------------------------------------------------------------------
# install-supply-chain finding: `check` called "certifi shipped" STALE, the
# same word (and exit) as "the lock carries a package nothing requires"
# --------------------------------------------------------------------------

def _fake_index(monkeypatch, newest):
    """A resolver + PyPI: unconstrained, every package resolves to `newest`;
    with `-c`, to the constrained version."""
    import hashlib

    def resolve(req_files, extra, pip, constraints=None):
        want = dict(newest)
        if constraints:
            for ln in open(constraints, encoding="utf-8"):
                n, _, v = ln.strip().partition("==")
                if n in want:
                    want[n] = v
        return [{"name": n, "version": v, "pip_sha256": None, "pip_url": None}
                for n, v in sorted(want.items())]

    def release_files(name, version):
        sha = hashlib.sha256(f"{name}-{version}".encode()).hexdigest()
        return [{"filename": f"{name}-{version}-py3-none-any.whl",
                 "sha256": sha, "kind": "bdist_wheel"}]
    monkeypatch.setattr(L, "resolve", resolve)
    monkeypatch.setattr(L, "release_files", release_files)
    monkeypatch.setattr(L, "_pip_version", lambda pip: "pip 0")


def _check_world(tmp_path, monkeypatch, locked, newest, extra_text=""):
    req = _write(tmp_path / "requirements.txt", f"openai=={locked['openai']}\n")
    _fake_index(monkeypatch, locked)
    lock = _write(tmp_path / "l.lock",
                  L.render(L.build([req], [], ["pip"])) + extra_text)
    _fake_index(monkeypatch, newest)
    return lock, req


def test_check_current_when_both_resolves_agree(tmp_path, monkeypatch, capsys):
    v = {"openai": "3.9.0", "httpx": "0.28.1"}
    lock, req = _check_world(tmp_path, monkeypatch, v, v)
    assert L.main(["check", "--lock", lock, "--req", req]) == 0
    assert "CURRENT" in capsys.readouterr().out


def test_check_calls_an_upstream_release_OUTDATED_not_wrong(tmp_path, monkeypatch, capsys):
    """The lock is a correct closure; httpx merely shipped 0.28.2."""
    lock, req = _check_world(tmp_path, monkeypatch,
                             {"openai": "3.9.0", "httpx": "0.28.1"},
                             {"openai": "3.9.0", "httpx": "0.28.2"})
    assert L.main(["check", "--lock", lock, "--req", req]) == 4
    out = capsys.readouterr().out
    assert "OUTDATED" in out and "httpx: locked 0.28.1, newest 0.28.2" in out
    assert "WRONG" not in out


def test_check_calls_an_extra_package_WRONG_even_when_the_index_moved(
        tmp_path, monkeypatch, capsys):
    import hashlib
    evil = (f"evil-pkg==6.6.6 \\\n    --hash=sha256:"
            f"{hashlib.sha256(b'evil').hexdigest()}\n")
    lock, req = _check_world(tmp_path, monkeypatch,
                             {"openai": "3.9.0", "httpx": "0.28.1"},
                             {"openai": "3.9.0", "httpx": "0.28.2"}, evil)
    assert L.main(["check", "--lock", lock, "--req", req]) == 1
    out = capsys.readouterr().out
    assert "WRONG" in out and "-evil-pkg==6.6.6" in out


# ---------------------------------------------------------------------------
# The python floor (X07-7): `pydeps.sh install` names a too-old python
# ---------------------------------------------------------------------------

def _fake_python(tmp_path, version):
    """A python that answers only the version probe; anything else fails loudly."""
    fake = tmp_path / "python"
    fake.write_text(
        "#!/bin/sh\n"
        'case "$*" in *version_info*) echo %s; exit 0 ;; esac\n'
        "echo 'fake python: no further call expected' >&2; exit 97\n" % version)
    fake.chmod(0o755)
    return fake


def _install_with(fake):
    script = os.path.join(_repo("scripts"), "pydeps.sh")
    env = dict(os.environ, OPENBEAST_PYTHON=str(fake))
    return subprocess.run(["bash", script, "install"], env=env,
                          capture_output=True, text=True, timeout=60)


def test_install_refuses_a_python_below_the_311_floor(tmp_path):
    r = _install_with(_fake_python(tmp_path, "3.9"))
    assert r.returncode == 1, (r.returncode, r.stderr)
    assert "Python 3.9" in r.stderr and "3.11 or newer" in r.stderr
    assert "venv" in r.stderr
    assert "no further call expected" not in r.stderr, "it went on to use the old python"


def test_install_lets_a_311_python_past_the_floor(tmp_path):
    r = _install_with(_fake_python(tmp_path, "3.11"))
    assert "3.11 or newer" not in r.stderr
    # it went on to the next step (the lock verify), which the fake refuses
    assert "no further call expected" in r.stderr
