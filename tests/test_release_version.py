#!/usr/bin/env python3
"""The product release a box reports (X12-16).

The root VERSION file is the release; each release PR bumps it, and it must
equal the newest docs/RELEASE_NOTES_vX.Y.Z.md, so a release cannot ship with
notes the box would not name. scripts/lib/release.sh turns VERSION + git
into the one line start.sh --version, doctor's "Release" row and
`openbeast-client version` print; extensions/dashboard publishes the same
two values as /api/slot `release` (tests/test_beast_slot.py).

Run: pytest tests/test_release_version.py
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(REPO, "scripts", "lib", "release.sh")
_NOTES = re.compile(r"^RELEASE_NOTES_v(\d+)\.(\d+)\.(\d+)\.md$")
_GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def _sh(script, *args, cwd=None):
    env = {**os.environ, **_GIT_ENV}
    r = subprocess.run(["bash", "-c", f'. "{LIB}"; {script}', "_", *args],
                       capture_output=True, text=True, cwd=cwd, env=env, timeout=30)
    return r.stdout.strip()


def _git(d, *args):
    subprocess.run(["git", "-C", d, *args], check=True, capture_output=True,
                   env={**os.environ, **_GIT_ENV}, timeout=30)


class TestVersionFile(unittest.TestCase):
    def test_version_is_semver_on_one_line(self):
        with open(os.path.join(REPO, "VERSION")) as fh:
            text = fh.read()
        self.assertRegex(text, r"^\d+\.\d+\.\d+\n$")

    def test_version_matches_the_newest_release_notes(self):
        found = [tuple(map(int, m.groups()))
                 for m in (_NOTES.match(f) for f in os.listdir(os.path.join(REPO, "docs")))
                 if m]
        self.assertTrue(found)
        newest = ".".join(map(str, max(found)))
        with open(os.path.join(REPO, "VERSION")) as fh:
            self.assertEqual(fh.read().strip(), newest,
                             "a release PR bumps VERSION and adds its notes together "
                             "(CONTRIBUTING.md, 'Cutting a release')")


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestReleaseLib(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def _repo(self, version="2.0.0"):
        with open(os.path.join(self.d, "VERSION"), "w") as fh:
            fh.write(version + "\n")
        _git(self.d, "init", "-q", "-b", "main")
        _git(self.d, "add", "-A")
        _git(self.d, "commit", "-qm", "one")

    def _head(self):
        return subprocess.run(["git", "-C", self.d, "rev-parse", "--short=12", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()

    def test_on_the_tag(self):
        self._repo()
        _git(self.d, "tag", "v2.0.0")
        self.assertEqual(_sh('ob_release_line "$1"', self.d),
                         f"release 2.0.0, {self._head()}")

    def test_commits_past_the_tag_are_counted(self):
        self._repo()
        _git(self.d, "tag", "v2.0.0")
        for i in range(3):
            _git(self.d, "commit", "-q", "--allow-empty", "-m", f"c{i}")
        self.assertEqual(_sh('ob_release_line "$1"', self.d),
                         f"release 2.0.0 + 3 commits, {self._head()}")
        _git(self.d, "reset", "-q", "--hard", "HEAD~2")
        self.assertEqual(_sh('ob_release_line "$1"', self.d),
                         f"release 2.0.0 + 1 commit, {self._head()}")

    def test_no_tag_shows_version_and_commit(self):
        # A shallow client copy carries no tags.
        self._repo()
        self.assertEqual(_sh('ob_release_line "$1"', self.d),
                         f"release 2.0.0, {self._head()}")

    def test_no_git_falls_back_to_the_recorded_commit(self):
        with open(os.path.join(self.d, "VERSION"), "w") as fh:
            fh.write("2.0.0\n")
        rec = os.path.join(self.d, "source-commit")
        self.assertEqual(_sh('ob_release_line "$1" "$2"', self.d, rec),
                         "release 2.0.0 (commit unknown)")
        with open(rec, "w") as fh:
            fh.write("8ee95cd5a1b2c3d4e5f6\n")
        self.assertEqual(_sh('ob_release_line "$1" "$2"', self.d, rec),
                         "release 2.0.0, 8ee95cd5a1b2")
        with open(rec, "w") as fh:
            fh.write("not a sha; rm -rf /\n")
        self.assertEqual(_sh('ob_release_commit "$1" "$2"', self.d, rec), "")

    def test_a_copy_inside_another_repo_does_not_borrow_its_commit(self):
        # git walks up; a copy without its own .git under a repo (a dotfiles
        # repo in $HOME) must use the recorded commit, not the parent's.
        self._repo()
        sub = os.path.join(self.d, "copy")
        os.mkdir(sub)
        with open(os.path.join(sub, "VERSION"), "w") as fh:
            fh.write("2.0.0\n")
        rec = os.path.join(self.d, "rec")
        self.assertEqual(_sh('ob_release_line "$1" "$2"', sub, rec),
                         "release 2.0.0 (commit unknown)")
        with open(rec, "w") as fh:
            fh.write("8ee95cd5a1b2c3d4\n")
        self.assertEqual(_sh('ob_release_line "$1" "$2"', sub, rec),
                         "release 2.0.0, 8ee95cd5a1b2")

    def test_missing_or_garbage_version_is_unknown(self):
        self.assertEqual(_sh('ob_release_version "$1"', self.d), "unknown")
        with open(os.path.join(self.d, "VERSION"), "w") as fh:
            fh.write("$(id)\n")
        self.assertEqual(_sh('ob_release_version "$1"', self.d), "unknown")


class TestStartVersion(unittest.TestCase):
    def test_start_sh_version_reads_only_version_and_git(self):
        # Before the root guard and conf.sh: nothing is created, any user.
        for flag in ("--version", "version"):
            r = subprocess.run([os.path.join(REPO, "start.sh"), flag],
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(REPO, "VERSION")) as fh:
                v = fh.read().strip()
            self.assertTrue(r.stdout.startswith(f"OpenBeast {v}"), r.stdout)


if __name__ == "__main__":
    unittest.main()
