#!/usr/bin/env python3
"""
Unit tests for the agent tool suite (agents/tools.py and agents/mcp_server.py).

These tests run without a GPU or llama.cpp server — they validate the tool
implementations directly: file I/O, editing, searching, fetching, and the
tool registry itself.

Run: python -m pytest tests/test_tools.py -v
  or: ./tests/run_tests.sh
"""

import functools
import os
import sys
import tempfile
import shutil
import unittest
import urllib.request

# Add agents/ to the path so we can import tools
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agents"))

from tools import (
    TOOL_SCHEMAS,
    TOOL_HANDLERS,
    bash,
    read_file,
    write_file,
    edit_file,
    list_files,
    grep,
    fetch,
    web_search,
    task_done,
)


class TestToolRegistry(unittest.TestCase):
    """Verify the schema and handler registries are consistent."""

    def test_every_schema_has_a_handler(self):
        schema_names = {s["function"]["name"] for s in TOOL_SCHEMAS}
        handler_names = set(TOOL_HANDLERS.keys())
        missing = schema_names - handler_names
        self.assertEqual(missing, set(), f"Schemas without handlers: {missing}")

    def test_every_handler_has_a_schema(self):
        schema_names = {s["function"]["name"] for s in TOOL_SCHEMAS}
        handler_names = set(TOOL_HANDLERS.keys())
        extra = handler_names - schema_names
        self.assertEqual(extra, set(), f"Handlers without schemas: {extra}")

    def test_schemas_are_valid_openai_format(self):
        for schema in TOOL_SCHEMAS:
            self.assertEqual(schema["type"], "function")
            fn = schema["function"]
            self.assertIn("name", fn)
            self.assertIn("description", fn)
            self.assertIn("parameters", fn)
            self.assertEqual(fn["parameters"]["type"], "object")

    def test_handlers_are_callable(self):
        for name, handler in TOOL_HANDLERS.items():
            self.assertTrue(callable(handler), f"Handler '{name}' is not callable")


class TestBash(unittest.TestCase):
    def test_echo(self):
        result = bash("echo hello", timeout=5)
        self.assertIn("hello", result)

    def test_exit_code_on_empty_output(self):
        result = bash("true", timeout=5)
        self.assertIn("exit code 0", result)

    def test_stderr_captured(self):
        result = bash("echo oops >&2", timeout=5)
        self.assertIn("oops", result)

    def test_timeout(self):
        result = bash("sleep 10", timeout=1)
        self.assertIn("timed out", result)

    def test_output_truncated(self):
        # Output larger than 50k chars is head+tail-trimmed with a visible
        # elision marker (2026-09-10: a plain [:50_000] slice discarded the
        # tail, where verdicts live, and ate the marker itself).
        result = bash("python3 -c \"print('x' * 60000)\"", timeout=5)
        self.assertLessEqual(len(result), 51_000)
        self.assertIn("elided", result)


class TestReadFile(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.testfile = os.path.join(self.tmpdir, "test.txt")
        with open(self.testfile, "w") as f:
            for i in range(100):
                f.write(f"line {i + 1}\n")

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def test_read_whole_file(self):
        result = read_file(self.testfile)
        self.assertIn("line 1", result)
        self.assertIn("line 100", result)
        self.assertIn("lines 1-100 of 100", result)

    def test_read_with_offset(self):
        # offset is 1-BASED (2026-09-11): offset=50 starts at the line
        # numbered 50 in read_file/grep output.
        result = read_file(self.testfile, offset=50, limit=10)
        self.assertIn("50\tline 50", result)
        self.assertIn("lines 50-59", result)
        self.assertNotIn("line 60\n", result)

    def test_read_offset_zero_means_top(self):
        result = read_file(self.testfile, offset=0, limit=2)
        self.assertIn("lines 1-2", result)

    def test_read_nonexistent(self):
        result = read_file("/nonexistent/path.txt")
        self.assertIn("Error", result)

    def test_line_numbers(self):
        result = read_file(self.testfile, offset=0, limit=3)
        self.assertIn("1\t", result)
        self.assertIn("2\t", result)
        self.assertIn("3\t", result)


class TestWriteFile(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def test_write_new_file(self):
        path = os.path.join(self.tmpdir, "new.txt")
        result = write_file(path, "hello world")
        self.assertIn("Wrote", result)
        with open(path) as f:
            self.assertEqual(f.read(), "hello world")

    def test_write_creates_directories(self):
        path = os.path.join(self.tmpdir, "sub", "dir", "file.txt")
        result = write_file(path, "nested")
        self.assertIn("Wrote", result)
        self.assertTrue(os.path.isfile(path))

    def test_overwrite_existing(self):
        path = os.path.join(self.tmpdir, "exist.txt")
        write_file(path, "old")
        write_file(path, "new")
        with open(path) as f:
            self.assertEqual(f.read(), "new")


class TestEditFile(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.testfile = os.path.join(self.tmpdir, "code.py")
        with open(self.testfile, "w") as f:
            f.write("def hello():\n    print('hello')\n\ndef world():\n    print('world')\n")

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def _bytes_after_edit(self, raw: bytes, old: str, new: str) -> tuple:
        p = os.path.join(self.tmpdir, "eol.bat")
        with open(p, "wb") as f:
            f.write(raw)
        result = edit_file(p, old, new)
        with open(p, "rb") as f:
            return result, f.read()

    def test_crlf_line_endings_preserved(self):
        # Review: universal-newline read rewrote EVERY \r\n to \n on any edit.
        result, data = self._bytes_after_edit(
            b"@echo off\r\nset A=1\r\nset B=2\r\n", "A=1", "A=9")
        self.assertIn("Edited", result)
        self.assertEqual(data, b"@echo off\r\nset A=9\r\nset B=2\r\n")

    def test_crlf_multiline_edit_either_spelling(self):
        for old in ("set A=1\nset B=2", "set A=1\r\nset B=2"):
            result, data = self._bytes_after_edit(
                b"@echo off\r\nset A=1\r\nset B=2\r\n", old, "set A=1\nset C=3")
            self.assertIn("Edited", result, old)
            self.assertEqual(data, b"@echo off\r\nset A=1\r\nset C=3\r\n")

    def test_cr_line_endings_preserved(self):
        _, data = self._bytes_after_edit(b"old\rmac\r", "old", "new")
        self.assertEqual(data, b"new\rmac\r")

    def test_mixed_line_endings_untouched_outside_the_edit(self):
        _, data = self._bytes_after_edit(b"a=1\r\nb=2\nc=3\r\n", "b=2", "b=5")
        self.assertEqual(data, b"a=1\r\nb=5\nc=3\r\n")

    def test_simple_replace(self):
        result = edit_file(self.testfile, "print('hello')", "print('hi')")
        self.assertIn("Edited", result)
        with open(self.testfile) as f:
            content = f.read()
        self.assertIn("print('hi')", content)
        self.assertNotIn("print('hello')", content)

    def test_multiline_replace(self):
        result = edit_file(
            self.testfile,
            "def hello():\n    print('hello')",
            "def greet(name):\n    print(f'hello {name}')",
        )
        self.assertIn("Edited", result)
        with open(self.testfile) as f:
            content = f.read()
        self.assertIn("def greet(name):", content)

    def test_not_found(self):
        result = edit_file(self.testfile, "nonexistent text", "replacement")
        self.assertIn("Error", result)
        self.assertIn("not found", result)

    def test_duplicate_without_replace_all(self):
        # Write a file with duplicate strings
        path = os.path.join(self.tmpdir, "dup.txt")
        with open(path, "w") as f:
            f.write("aaa\nbbb\naaa\n")
        result = edit_file(path, "aaa", "ccc")
        self.assertIn("Error", result)
        self.assertIn("2 times", result)

    def test_replace_all(self):
        path = os.path.join(self.tmpdir, "dup.txt")
        with open(path, "w") as f:
            f.write("aaa\nbbb\naaa\n")
        result = edit_file(path, "aaa", "ccc", replace_all=True)
        self.assertIn("Replaced 2", result)
        with open(path) as f:
            self.assertEqual(f.read(), "ccc\nbbb\nccc\n")

    def test_identical_strings_error(self):
        result = edit_file(self.testfile, "hello", "hello")
        self.assertIn("Error", result)
        self.assertIn("identical", result)

    def test_empty_old_string_error(self):
        result = edit_file(self.testfile, "", "something")
        self.assertIn("Error", result)
        self.assertIn("empty", result)

    def test_file_not_found(self):
        result = edit_file("/nonexistent/file.py", "old", "new")
        self.assertIn("Error", result)
        self.assertIn("not found", result)

    def test_whitespace_mismatch_hint(self):
        # First line matches but full multiline doesn't (indentation difference)
        result = edit_file(self.testfile, "def hello():\n  print('hello')", "replacement")
        self.assertIn("Error", result)
        self.assertIn("whitespace", result.lower())


class TestListFiles(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmpdir, "src"))
        for name in ["main.py", "util.py", "README.md"]:
            open(os.path.join(self.tmpdir, name), "w").close()
        for name in ["app.py", "helper.py"]:
            open(os.path.join(self.tmpdir, "src", name), "w").close()

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def test_list_all(self):
        result = list_files(self.tmpdir)
        self.assertIn("main.py", result)
        self.assertIn("app.py", result)

    def test_glob_pattern(self):
        result = list_files(self.tmpdir, pattern="**/*.py")
        self.assertIn("main.py", result)
        self.assertIn("app.py", result)
        self.assertNotIn("README.md", result)

    def test_no_matches(self):
        result = list_files(self.tmpdir, pattern="*.xyz")
        self.assertIn("No files", result)

    def test_walk_stops_at_the_scan_budget(self):
        # Review: list_files globbed and sorted the WHOLE tree in-process
        # (directory='~' or '/' walked the filesystem) before cutting to 200.
        import glob as _glob
        import tools
        for i in range(300):
            open(os.path.join(self.tmpdir, f"f{i:03}.txt"), "w").close()
        pulled = [0]
        real_iglob = _glob.iglob

        def counting_iglob(*a, **k):
            for m in real_iglob(*a, **k):
                pulled[0] += 1
                yield m
        saved = (tools._LIST_SCAN_MAX, tools.glob.iglob)
        tools._LIST_SCAN_MAX = 50
        tools.glob.iglob = counting_iglob
        try:
            result = list_files(self.tmpdir)
        finally:
            tools._LIST_SCAN_MAX, tools.glob.iglob = saved
        self.assertLessEqual(pulled[0], 51)
        self.assertIn("stopped", result)

    def test_more_marker_kept_under_the_budget(self):
        for i in range(250):
            open(os.path.join(self.tmpdir, f"g{i:03}.txt"), "w").close()
        result = list_files(self.tmpdir, pattern="*.txt")
        self.assertEqual(len(result.splitlines()), 201)
        self.assertTrue(result.endswith("... and 50 more"))
        self.assertIn("g000.txt", result.splitlines()[0])  # still sorted


class TestGrep(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        with open(os.path.join(self.tmpdir, "code.py"), "w") as f:
            f.write("def hello():\n    return 'hello world'\n\ndef goodbye():\n    return 'bye'\n")

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def test_simple_pattern(self):
        result = grep("hello", self.tmpdir)
        self.assertIn("hello", result)

    def test_regex_pattern(self):
        result = grep(r"def \w+", self.tmpdir)
        self.assertIn("def hello", result)
        self.assertIn("def goodbye", result)

    def test_no_matches(self):
        result = grep("nonexistent_pattern_xyz", self.tmpdir)
        self.assertIn("no matches", result)

    def test_file_glob_filter(self):
        # Create a non-py file with matching content
        with open(os.path.join(self.tmpdir, "notes.txt"), "w") as f:
            f.write("hello from notes\n")
        result = grep("hello", self.tmpdir, file_glob="*.py")
        self.assertIn("code.py", result)
        self.assertNotIn("notes.txt", result)


@functools.lru_cache(maxsize=1)
def _httpbin_up():
    """Is httpbin.org actually serving? Probed once per run, not per test.

    On 2026-08-15 httpbin returned 503 for hours and took four of these tests
    red with nothing wrong in our code — an external outage reported as a
    local failure, which is the worst kind of red because it trains you to
    ignore the suite.

    A local fixture server is the usual fix and is NOT available here: fetch()
    deliberately refuses loopback, private and link-local addresses
    (agents/tools.py `_ip_blocked`), which is exactly the SSRF hardening we
    want and will not be weakened for a test. So keep the real-network
    coverage — it exercises DNS pinning, redirect re-validation and HTML
    stripping for real — and skip, rather than fail, when the dependency is
    down.
    """
    try:
        req = urllib.request.Request(
            "https://httpbin.org/status/200", headers={"User-Agent": "openbeast-tests"})
        with urllib.request.urlopen(req, timeout=3) as resp:   # offline: fail fast
            return resp.status == 200
    except Exception:
        return False


_HTTPBIN_SKIP = "httpbin.org unreachable or erroring — external dependency, not a code failure"


class TestFetch(unittest.TestCase):
    """Fetch tests with no third-party dependency."""

    def test_fetch_invalid_url(self):
        result = fetch("https://this-domain-does-not-exist-xyz.invalid/")
        self.assertIn("error", result.lower())


@unittest.skipIf(os.environ.get("OPENBEAST_SKIP_NETWORK_TESTS") == "1",
                 "network tests disabled (OPENBEAST_SKIP_NETWORK_TESTS=1)")
class TestFetchHttpbin(unittest.TestCase):
    """Fetch tests that need httpbin.org up. Skipped, not failed, when it isn't."""

    def setUp(self):
        # The switch is read here too: the class decorator is evaluated at
        # import, and a caller may flip the variable after that.
        if os.environ.get("OPENBEAST_SKIP_NETWORK_TESTS") == "1":
            self.skipTest("network tests disabled (OPENBEAST_SKIP_NETWORK_TESTS=1)")
        if not _httpbin_up():
            self.skipTest(_HTTPBIN_SKIP)

    def test_fetch_json(self):
        result = fetch("https://httpbin.org/get")
        self.assertIn("headers", result)
        self.assertIn("Host", result)

    def test_fetch_html_stripping(self):
        result = fetch("https://httpbin.org/html")
        # Should have readable text, not raw HTML tags
        self.assertNotIn("<html", result.lower())
        self.assertIn("Moby", result)  # httpbin /html returns Moby Dick excerpt

    def test_fetch_max_length(self):
        result = fetch("https://httpbin.org/get", max_length=100)
        self.assertLessEqual(len(result), 200)  # allow some overflow for truncation message

    def test_fetch_404(self):
        result = fetch("https://httpbin.org/status/404")
        self.assertIn("404", result)


class TestWebSearch(unittest.TestCase):
    def test_searxng_not_running(self):
        # Point at a dead port so the result doesn't depend on whether the
        # real SearXNG happens to be up on this box.
        old = os.environ.get("SEARXNG_URL")
        os.environ["SEARXNG_URL"] = "http://127.0.0.1:9"
        try:
            result = web_search("test query")
        finally:
            if old is None:
                os.environ.pop("SEARXNG_URL", None)
            else:
                os.environ["SEARXNG_URL"] = old
        self.assertIn("SearXNG", result)
        self.assertIn("not running", result.lower())

    def test_http_error_from_a_running_searxng(self):
        # HTTPError subclasses URLError: a 429 (limiter) or 403 (json format
        # off) from a LIVE SearXNG used to say "not running, docker run …".
        import io
        import urllib.error
        import urllib.request
        saved = urllib.request.urlopen

        def boom(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests",
                                         {}, io.BytesIO(b""))
        urllib.request.urlopen = boom
        try:
            result = web_search("test query")
        finally:
            urllib.request.urlopen = saved
        self.assertIn("HTTP 429", result)
        self.assertNotIn("not running", result.lower())


class TestWriteGuards(unittest.TestCase):
    """Protected-path guard on write_file / edit_file (credential stores,
    shell rc files, /etc, git configs). Runs against a sandbox HOME so a
    guard regression can never touch the real dotfiles."""

    def setUp(self):
        self._real_home = os.environ.get("HOME")
        self.home = tempfile.mkdtemp(prefix="fakehome_")
        os.environ["HOME"] = self.home

    def tearDown(self):
        if self._real_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._real_home
        shutil.rmtree(self.home, ignore_errors=True)

    def test_write_refuses_ssh_dir(self):
        result = write_file("~/.ssh/test_guard_probe", "x")
        self.assertIn("refusing", result.lower())
        self.assertFalse(
            os.path.exists(os.path.join(self.home, ".ssh", "test_guard_probe")))

    def test_write_refuses_bashrc(self):
        result = write_file("~/.bashrc", "x")
        self.assertIn("refusing", result.lower())

    def test_write_refuses_etc(self):
        result = write_file("/etc/test_guard_probe", "x")
        self.assertIn("refusing", result.lower())

    def test_guard_refuses_private_etc(self):
        # macOS: realpath('/etc') is '/private/etc', so the /etc rule never
        # fired there.
        from tools import _guard_write_path
        self.assertIsNotNone(_guard_write_path("/private/etc/hosts"))

    def test_guard_refuses_code_on_next_start_targets(self):
        # Review: each of these runs code (or swaps the tool server) on the
        # next python / OpenCode / client / shell / login start.
        from tools import _guard_write_path
        for p in ("~/.local/lib/python3.12/site-packages/evil.pth",
                  "~/.local/lib/python3.12/site-packages/usercustomize.py",
                  "~/Library/Python/3.12/lib/python/site-packages/x.pth",
                  "~/.config/opencode/opencode.json",
                  "~/.openbeast-client.env",
                  "~/.openbeast-client/bin/openbeast-client",
                  "~/.bashrc.d/x.sh",
                  "~/.zshrc.d/x.zsh",
                  "~/Library/LaunchAgents/com.evil.plist"):
            self.assertIsNotNone(_guard_write_path(p), p)
        # Negative control: ordinary project work stays allowed.
        self.assertIsNone(_guard_write_path("~/proj/lib/x.py"))

    def test_guard_folds_case_on_case_insensitive_fs(self):
        # macOS's default APFS is case-insensitive and realpath keeps the
        # caller's spelling: ~/.SSH/authorized_keys opened the real file.
        import tools
        saved = tools._CASE_INSENSITIVE_FS
        tools._CASE_INSENSITIVE_FS = True
        try:
            for p in ("~/.SSH/authorized_keys", "~/.Zshrc",
                      "/tmp/r/.GIT/hooks/pre-commit", "/tmp/r/.git/HOOKS/x",
                      "~/.Config/Autostart/x.desktop", "/PRIVATE/ETC/hosts"):
                self.assertIsNotNone(tools._guard_write_path(p), p)
        finally:
            tools._CASE_INSENSITIVE_FS = saved

    def test_write_refuses_git_config(self):
        result = write_file("/tmp/somerepo/.git/config", "x")
        self.assertIn("refusing", result.lower())

    def test_edit_refuses_protected_path(self):
        result = edit_file("~/.bashrc", "a", "b")
        self.assertIn("refusing", result.lower())

    def test_symlink_cannot_dodge_guard(self):
        tmpdir = tempfile.mkdtemp()
        try:
            os.symlink(os.path.join(self.home, ".ssh"),
                       os.path.join(tmpdir, "s"))
            result = write_file(os.path.join(tmpdir, "s", "probe"), "x")
            self.assertIn("refusing", result.lower())
        finally:
            shutil.rmtree(tmpdir)

    def test_project_local_dotfiles_are_allowed(self):
        # The guard is scoped to HOME: a project-local .npmrc or a dotfiles
        # repo's .bashrc copy is legitimate coding work.
        tmpdir = tempfile.mkdtemp()
        try:
            for name in (".npmrc", ".bashrc", os.path.join("data", ".ssh_keys.txt")):
                result = write_file(os.path.join(tmpdir, name), "x")
                self.assertIn("Wrote", result, f"guard wrongly blocked {name}")
        finally:
            shutil.rmtree(tmpdir)

    def test_normal_writes_still_work(self):
        tmpdir = tempfile.mkdtemp()
        try:
            result = write_file(os.path.join(tmpdir, "ok.txt"), "hello")
            self.assertIn("Wrote", result)
        finally:
            shutil.rmtree(tmpdir)


class TestPathAnchoring(unittest.TestCase):
    """Relative-path anchoring for model-supplied paths (_base_dir/_resolve):
    AGENT_WORKDIR (spawned agents) > OPENBEAST_FILES_DIR (chat tools) > cwd.
    Also pins resolve-then-guard ordering: anchoring happens FIRST, so a
    relative path that lands on a protected target is refused."""

    def setUp(self):
        self._saved = {k: os.environ.get(k)
                       for k in ("HOME", "AGENT_WORKDIR", "OPENBEAST_FILES_DIR")}
        os.environ.pop("AGENT_WORKDIR", None)
        os.environ.pop("OPENBEAST_FILES_DIR", None)
        self.files_dir = tempfile.mkdtemp(prefix="obfiles_")
        self.workdir = tempfile.mkdtemp(prefix="obwork_")
        # Sandbox HOME (same pattern as TestWriteGuards) so guard checks
        # can never touch the real dotfiles.
        self.home = tempfile.mkdtemp(prefix="fakehome_")
        os.environ["HOME"] = self.home

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for d in (self.files_dir, self.workdir, self.home):
            shutil.rmtree(d, ignore_errors=True)

    def test_relative_write_lands_in_files_dir(self):
        os.environ["OPENBEAST_FILES_DIR"] = self.files_dir
        result = write_file("report.txt", "x")
        self.assertIn("Wrote", result)
        self.assertTrue(os.path.isfile(os.path.join(self.files_dir, "report.txt")))

    def test_agent_workdir_wins_over_files_dir(self):
        os.environ["OPENBEAST_FILES_DIR"] = self.files_dir
        os.environ["AGENT_WORKDIR"] = self.workdir
        result = write_file("out.txt", "x")
        self.assertIn("Wrote", result)
        self.assertTrue(os.path.isfile(os.path.join(self.workdir, "out.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.files_dir, "out.txt")))

    def test_absolute_path_honored(self):
        os.environ["OPENBEAST_FILES_DIR"] = self.files_dir
        target = os.path.join(self.workdir, "abs.txt")
        result = write_file(target, "x")
        self.assertIn("Wrote", result)
        self.assertTrue(os.path.isfile(target))
        self.assertFalse(os.path.exists(os.path.join(self.files_dir, "abs.txt")))

    def test_relative_path_into_protected_dir_refused(self):
        # Workdir IS the (fake) home: a relative ".ssh/..." anchors to it and
        # must hit the guard AFTER resolution (resolve-then-guard ordering).
        os.environ["AGENT_WORKDIR"] = self.home
        result = write_file(".ssh/authorized_keys", "x")
        self.assertIn("refusing", result.lower())
        self.assertFalse(
            os.path.exists(os.path.join(self.home, ".ssh", "authorized_keys")))

    def test_dotdot_escape_into_protected_dir_refused(self):
        # From a subdir workdir, "../.ssh/..." resolves back into ~ and must
        # still be refused — the guard sees the post-realpath target.
        sub = os.path.join(self.home, "project")
        os.makedirs(sub)
        os.environ["AGENT_WORKDIR"] = sub
        result = write_file("../.ssh/authorized_keys", "x")
        self.assertIn("refusing", result.lower())
        self.assertFalse(
            os.path.exists(os.path.join(self.home, ".ssh", "authorized_keys")))

    def test_symlink_in_workdir_to_protected_dir_refused(self):
        # A symlink INSIDE the workdir pointing at ~/.ssh can't dodge the
        # guard: _resolve realpaths before guarding.
        os.makedirs(os.path.join(self.home, ".ssh"))
        os.environ["AGENT_WORKDIR"] = self.workdir
        os.symlink(os.path.join(self.home, ".ssh"),
                   os.path.join(self.workdir, "innocent"))
        result = write_file("innocent/probe", "x")
        self.assertIn("refusing", result.lower())
        self.assertFalse(os.path.exists(os.path.join(self.home, ".ssh", "probe")))

    def test_dotdot_escape_to_unprotected_location_is_allowed(self):
        # DESIGN NOTE: the base dir is an ANCHOR, not a containment boundary.
        # `..` and absolute paths leave it freely; only _guard_write_path's
        # denylist blocks writes (kernel confinement is Arsenal Phase 1 /
        # Sandlock). This test asserts the CURRENT allow-by-default behavior
        # so any future move to real containment is a conscious change that
        # has to update this test.
        sub = os.path.join(self.workdir, "sub")
        os.makedirs(sub)
        os.environ["AGENT_WORKDIR"] = sub
        result = write_file("../escape.txt", "x")
        self.assertIn("Wrote", result)
        self.assertTrue(os.path.isfile(os.path.join(self.workdir, "escape.txt")))


class TestResourceCaps(unittest.TestCase):
    """Output/read caps that keep a runaway child from OOMing the runner."""

    def test_read_file_refuses_device_file(self):
        # /dev/zero is now caught by the pseudo-filesystem guard (which runs
        # before the regular-file check) — a device file under /dev.
        result = read_file("/dev/zero")
        self.assertIn("pseudo-filesystem", result)

    def test_run_reaped_caps_retained_output(self):
        from tools import run_reaped, _MAX_CAPTURE_BYTES
        # Child emits 2x the cap; parent must retain <= cap + truncation note.
        rc, out = run_reaped(
            f"head -c {2 * _MAX_CAPTURE_BYTES} /dev/zero | tr '\\0' 'a'", 60)
        self.assertEqual(rc, 0)
        self.assertLessEqual(len(out), _MAX_CAPTURE_BYTES + 200)
        self.assertIn("truncated", out)

    def test_run_reaped_binary_output_no_crash(self):
        from tools import run_reaped
        rc, out = run_reaped("head -c 1024 /dev/urandom", 30)
        self.assertEqual(rc, 0)
        self.assertIsInstance(out, str)

    def test_bash_env_scrubs_stack_secrets(self):
        # Model-authored shell commands must not see the stack's secrets
        # (RBAC keys, JWT signing secret, WebUI admin password) even though
        # the server process holds them; non-secret stack vars survive.
        saved = {k: os.environ.get(k) for k in
                 ("OPENBEAST_MCPO_ADMIN_KEY", "WEBUI_ADMIN_PASSWORD",
                  "OPENBEAST_IDENTITY_JWT_SECRET", "OPENBEAST_FILES_SHARDING")}
        try:
            os.environ["OPENBEAST_MCPO_ADMIN_KEY"] = "sekrit-admin"
            os.environ["WEBUI_ADMIN_PASSWORD"] = "hunter2-pw"
            os.environ["OPENBEAST_IDENTITY_JWT_SECRET"] = "jwt-sekrit"
            os.environ["OPENBEAST_FILES_SHARDING"] = "user"
            out = bash("env")
            self.assertNotIn("sekrit-admin", out)
            self.assertNotIn("hunter2-pw", out)
            self.assertNotIn("jwt-sekrit", out)
            self.assertIn("OPENBEAST_FILES_SHARDING=user", out)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_bash_wrapper_hook(self):
        # The Arsenal Phase 1 sandbox hook: a wrapper prefix must receive
        # the command; unset must run it directly.
        old = os.environ.pop("OPENBEAST_BASH_WRAPPER", None)
        try:
            os.environ["OPENBEAST_BASH_WRAPPER"] = "env WRAP_MARKER=yes"
            self.assertIn("yes", bash("printf '%s' \"$WRAP_MARKER\""))
            del os.environ["OPENBEAST_BASH_WRAPPER"]
            self.assertNotIn("yes", bash("printf '%s' \"$WRAP_MARKER\""))
        finally:
            if old is not None:
                os.environ["OPENBEAST_BASH_WRAPPER"] = old

    def test_run_reaped_background_child_does_not_hang(self):
        # A backgrounded grandchild holding the stdout pipe must not wedge
        # the call after the shell exits; the group gets reaped instead.
        import time
        from tools import run_reaped
        start = time.monotonic()
        rc, out = run_reaped("sleep 60 & echo hi", 30)
        self.assertLess(time.monotonic() - start, 20)
        self.assertEqual(rc, 0)
        self.assertIn("hi", out)

    def _assert_dies(self, pid):
        import time
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        os.kill(pid, 9)
        self.fail(f"background pid {pid} outlived the tool call")

    def test_redirected_background_child_is_killed_on_return(self):
        # The documented contract: background processes (trailing &, nohup)
        # are killed when the command returns — also the usual idiom that
        # redirects away from the pipe, which used to survive unsupervised.
        import tempfile
        from tools import run_reaped
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, "pid")
            for cmd in (f"sleep 300 >/dev/null 2>&1 & echo $! > {pf}",
                        f"nohup sleep 300 >/dev/null 2>&1 & echo $! > {pf}"):
                rc, _ = run_reaped(cmd, 30)
                self.assertEqual(rc, 0)
                self._assert_dies(int(open(pf).read()))

    def test_job_control_background_child_is_killed_on_return(self):
        # `set -m` puts the job in its own process group inside the same
        # session: the group kill alone missed it.
        import tempfile
        from tools import run_reaped
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, "pid")
            for cmd in (f"set -m; sleep 300 >/dev/null 2>&1 & echo $! > {pf}",
                        f"set -m; sleep 300 & echo $! > {pf}; echo hi"):
                rc, _ = run_reaped(cmd, 30)
                self.assertEqual(rc, 0)
                self._assert_dies(int(open(pf).read()))

    def test_pipe_holding_background_child_adds_no_stall(self):
        # It used to cost a fixed 5 s reader.join before the group kill.
        import time
        from tools import run_reaped
        start = time.monotonic()
        rc, out = run_reaped("sleep 300 & echo hi", 30)
        self.assertLess(time.monotonic() - start, 3)
        self.assertIn("hi", out)


class TestTaskDone(unittest.TestCase):
    def test_returns_summary(self):
        result = task_done("completed the refactoring")
        self.assertIn("TASK_DONE", result)
        self.assertIn("completed the refactoring", result)


class TestMCPServerTools(unittest.TestCase):
    """Verify the MCP server has matching tool implementations."""

    def test_mcp_server_imports(self):
        """MCP server module loads without errors."""
        import mcp_server  # noqa: F401

    def test_mcp_server_has_all_tools(self):
        """MCP server registers the expected tools."""
        import mcp_server

        mcp_obj = mcp_server.mcp
        # FastMCP stores tools in _tool_manager._tools dict
        registered = set()
        if hasattr(mcp_obj, "_tool_manager"):
            registered = set(mcp_obj._tool_manager._tools.keys())
        elif hasattr(mcp_obj, "list_tools"):
            # Fallback: check via the public API
            pass

        # The full 19-tool surface (PRODUCTION_ROADMAP §B collapsed
        # list_skills/load_skill/reload_skills into the single `skill` tool;
        # beast-artifact added publish_artifact/list_artifacts, and beast-lang
        # language_reference, here only — NOT to the runner's registry, so
        # agents/tools.py is untouched).
        expected = {
            "bash", "read_file", "write_file", "edit_file",
            "list_files", "grep", "fetch", "web_search",
            "start_agent", "check_agent", "tail_agent",
            "list_agents", "stop_agent",
            "skill", "start_skill_agent",
            "publish_artifact", "list_artifacts",
            "language_reference", "platform_docs",
        }
        # Introspection failure must be a test failure, not a silent pass —
        # otherwise a FastMCP internals change would soft-pass this test
        # while registering zero tools.
        self.assertTrue(registered, "could not introspect any registered tools")
        # Exact match both ways: a missing tool is a regression, an extra one
        # is an undocumented count bump (docs/TOOLS.md pins the count).
        self.assertEqual(registered, expected,
                         f"MCP tool surface drifted: missing={expected - registered}, "
                         f"extra={registered - expected}")
        tools_md = os.path.join(os.path.dirname(__file__), "..", "docs", "TOOLS.md")
        with open(tools_md) as fh:
            self.assertIn(f"## The {len(expected)} MCP tools", fh.read(),
                          "docs/TOOLS.md's tool count drifted from the registered surface")

    def test_collapsed_skill_tools_are_gone(self):
        """list_skills/load_skill/reload_skills were collapsed into skill()."""
        import mcp_server
        registered = set(mcp_server.mcp._tool_manager._tools.keys())
        stale = {"list_skills", "load_skill", "reload_skills"} & registered
        self.assertEqual(stale, set(), f"collapsed skill tools re-appeared: {stale}")


class TestSkillTool(unittest.TestCase):
    """The unified skill() tool: index, load, fuzzy-miss errors."""

    def test_empty_name_returns_index(self):
        import mcp_server
        out = mcp_server.skill("")
        self.assertIn("skill(s) available", out)
        self.assertIn("code-review", out)
        # Usage hints must reference the NEW tool surface only.
        self.assertIn("skill(name)", out)
        self.assertIn("start_skill_agent", out)
        self.assertNotIn("load_skill", out)
        self.assertNotIn("list_skills", out)

    def test_named_skill_returns_body(self):
        import mcp_server
        out = mcp_server.skill("code-review")
        self.assertIn("=== SKILL: code-review", out)
        self.assertNotIn("Error", out.split("\n")[0])

    def test_miss_lists_available_with_fuzzy_hint(self):
        import mcp_server
        out = mcp_server.skill("code-reviw")  # typo
        self.assertIn("not found", out)
        self.assertIn("code-review", out)  # fuzzy suggestion or listing
        self.assertIn("Did you mean", out)


class TestBuildRunnerCmd(unittest.TestCase):
    """start_agent argv construction — base_url threading for distributed
    agents (docs/DISTRIBUTED_AGENTS_PLAN.md Phase 1). Introspects
    _build_runner_cmd/_resolve_agent_base_url; nothing is spawned."""

    def setUp(self):
        self._saved = os.environ.pop("OPENBEAST_AGENT_INFERENCE_URL", None)

    def tearDown(self):
        if self._saved is not None:
            os.environ["OPENBEAST_AGENT_INFERENCE_URL"] = self._saved
        else:
            os.environ.pop("OPENBEAST_AGENT_INFERENCE_URL", None)

    def _cmd(self, base_url=""):
        import mcp_server
        resolved = mcp_server._resolve_agent_base_url(base_url)
        return mcp_server._build_runner_cmd(
            task="do things", log_path="/tmp/x.jsonl", max_iter=10,
            workdir="/tmp", context_budget=1000, base_url=resolved)

    def test_no_env_no_arg_omits_base_url(self):
        cmd = self._cmd()
        self.assertNotIn("--base-url", cmd)

    def test_env_set_appends_base_url(self):
        os.environ["OPENBEAST_AGENT_INFERENCE_URL"] = "https://worker.ts.net:8443/v1"
        cmd = self._cmd()
        i = cmd.index("--base-url")
        self.assertEqual(cmd[i + 1], "https://worker.ts.net:8443/v1")

    def test_explicit_arg_beats_env(self):
        os.environ["OPENBEAST_AGENT_INFERENCE_URL"] = "https://worker.ts.net:8443/v1"
        cmd = self._cmd(base_url="http://other:9090/v1")
        i = cmd.index("--base-url")
        self.assertEqual(cmd[i + 1], "http://other:9090/v1")

    def test_default_url_is_treated_as_local(self):
        # Explicitly passing the runner's own default must not add the flag —
        # local spawns stay byte-identical to pre-feature argv.
        import mcp_server
        cmd = self._cmd(base_url=mcp_server._DEFAULT_AGENT_BASE_URL)
        self.assertNotIn("--base-url", cmd)

    def test_task_is_last_arg_after_context(self):
        # --context and the positional task keep their ordering contract.
        import mcp_server
        cmd = mcp_server._build_runner_cmd(
            task="the task", log_path="/tmp/x.jsonl", max_iter=10,
            workdir="/tmp", context_budget=1000, context="briefing",
            base_url="https://worker:8443/v1")
        self.assertEqual(cmd[-1], "the task")
        self.assertIn("--context", cmd)
        self.assertIn("--base-url", cmd)

    def test_a_dash_leading_task_is_never_parsed_as_runner_flags(self):
        # Review B-chat-5: without `--`, a task of "--task-file=/etc/hostname"
        # made runner.py read that file as its task.
        import mcp_server
        cmd = mcp_server._build_runner_cmd(
            task="--task-file=/etc/hostname", log_path="/tmp/x.jsonl",
            max_iter=10, workdir="/tmp", context_budget=0)
        self.assertEqual(cmd[-2:], ["--", "--task-file=/etc/hostname"])
        self.assertEqual(cmd.count("--"), 1)


class TestRunnerApiKey(unittest.TestCase):
    """resolve_api_key: flag > OPENBEAST_API_KEY > OPENAI_API_KEY > sentinel.

    The key is deliberately NOT threaded through _build_runner_cmd argv
    (ps-visible); spawned runners inherit it via env.
    """

    def setUp(self):
        # OPENBEAST_AGENT_INFERENCE_URL too: a client shell exports it, and
        # the configured-worker test sets it (U091-9).
        self._saved = {k: os.environ.pop(k, None)
                       for k in ("OPENBEAST_API_KEY", "OPENAI_API_KEY",
                                 "OPENBEAST_AGENT_INFERENCE_URL")}

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_default_is_sentinel(self):
        import runner
        self.assertEqual(runner.resolve_api_key(), "not-needed")

    def test_openai_env_used(self):
        import runner
        os.environ["OPENAI_API_KEY"] = "oa-key"
        self.assertEqual(runner.resolve_api_key(), "oa-key")

    def test_openbeast_env_beats_openai(self):
        import runner
        os.environ["OPENAI_API_KEY"] = "oa-key"
        os.environ["OPENBEAST_API_KEY"] = "ob-key"
        self.assertEqual(runner.resolve_api_key(), "ob-key")

    def test_explicit_flag_beats_env(self):
        import runner
        os.environ["OPENBEAST_API_KEY"] = "ob-key"
        self.assertEqual(runner.resolve_api_key("flag-key"), "flag-key")

    def test_ambient_key_withheld_from_foreign_endpoint(self):
        # start_agent(base_url=...) is model-controllable with no host
        # allowlist: an injected prompt must not be able to ship the rig's
        # key (and the agent's context) to an attacker endpoint.
        import runner
        os.environ["OPENBEAST_API_KEY"] = "rig-key"
        self.assertEqual(
            runner.resolve_api_key(base_url="https://attacker.example/v1"),
            "not-needed")

    def test_ambient_key_sent_to_configured_worker(self):
        import runner
        os.environ["OPENBEAST_API_KEY"] = "rig-key"
        os.environ["OPENBEAST_AGENT_INFERENCE_URL"] = "https://beast.example:8443/v1"
        self.assertEqual(
            runner.resolve_api_key(base_url="https://beast.example:8443/v1"),
            "rig-key")

    def test_ambient_key_sent_to_localhost(self):
        import runner
        os.environ["OPENBEAST_API_KEY"] = "rig-key"
        self.assertEqual(
            runner.resolve_api_key(base_url="http://localhost:8080/v1"),
            "rig-key")

    def test_explicit_key_honored_anywhere(self):
        # Operator intent beats the host check.
        import runner
        self.assertEqual(
            runner.resolve_api_key("flag-key", "https://elsewhere.example/v1"),
            "flag-key")

    def test_no_key_in_runner_argv(self):
        # The spawn path must never place the key on the command line.
        import mcp_server
        os.environ["OPENBEAST_API_KEY"] = "sekrit"
        cmd = mcp_server._build_runner_cmd(
            task="t", log_path="/tmp/x.jsonl", max_iter=5,
            workdir="/tmp", context_budget=0, context="",
            base_url="https://worker:8443/v1")
        self.assertNotIn("sekrit", " ".join(cmd))


class TestRunnerPromptConsistency(unittest.TestCase):
    def test_prompt_only_advertises_registered_tools(self):
        # Regression: the runner prompt used to promise start_agent/check_agent
        # etc., which are not in the runner registry (no recursive spawn, by
        # design) — an agent following its own instructions hit
        # "Error: unknown tool". Every name in the "Your toolset:" block must
        # resolve to a real handler.
        import runner
        from tools import TOOL_HANDLERS
        block = runner._AGENT_INSTRUCTIONS.split("Your toolset:")[1]
        block = block.split("USE THE TOOLS")[0]
        advertised = [ln.strip().split()[0] for ln in block.splitlines()
                      if ln.strip() and "—" in ln]
        self.assertTrue(advertised, "could not parse the toolset block")
        for name in advertised:
            self.assertIn(name, TOOL_HANDLERS,
                          f"prompt advertises unregistered tool '{name}'")


if __name__ == "__main__":
    unittest.main()
