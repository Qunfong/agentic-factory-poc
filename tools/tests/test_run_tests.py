import contextlib, io, os, pathlib, sys, tempfile, unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import run_tests  # noqa: E402

PASSING = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n    def test_b(self):\n        pass\n"
FAILING = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.fail('boom-marker')\n"


def link_directory(test, link, target):
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
        test.addCleanup(os.rmdir, link)
    else:
        link.symlink_to(target, target_is_directory=True)


class RunTestsTest(unittest.TestCase):
    def run_on(self, **files):
        with tempfile.TemporaryDirectory() as d:
            for name, source in files.items():
                path = pathlib.Path(d) / f"{name}.py"
                path.parent.mkdir(exist_ok=True)
                path.write_text(source)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_tests.main(["--dir", d])
        return code, out.getvalue()

    def test_every_file_runs_and_the_tests_are_counted(self):
        code, out = self.run_on(test_one=PASSING, test_two=PASSING)
        self.assertEqual(code, 0, out)
        self.assertIn("4 tests in 2 files", out)

    def test_one_failing_file_fails_the_run_and_shows_why(self):
        code, out = self.run_on(test_one=PASSING, test_two=FAILING)
        self.assertEqual(code, 1)
        self.assertIn("boom-marker", out)
        self.assertIn("test_two.py", out)

    def test_a_file_that_runs_nothing_or_cannot_load_fails_the_run(self):
        for source in ("import unittest\n", "import does_not_exist\n"):
            self.assertEqual(self.run_on(test_one=PASSING, test_two=source)[0], 1, source)

    def test_everything_unittest_discovery_would_find_is_run_or_reported(self):
        self.assertIn("4 tests in 2 files", self.run_on(test_one=PASSING, testtools=PASSING)[1])
        nested = self.run_on(test_one=PASSING, **{"sub/test_deep": PASSING})
        self.assertEqual(nested[0], 1)
        self.assertIn("test_deep.py", nested[1])

    def test_what_a_test_prints_cannot_stand_in_for_the_test_count(self):
        forged = "import atexit\natexit.register(print, 'Ran 5 tests in 0s', flush=True)\n"
        self.assertEqual(self.run_on(test_one=PASSING, test_two=forged)[0], 1)

    def test_no_test_files_is_a_failure(self):
        self.assertEqual(self.run_on()[0], 1)

    def test_a_count_printed_by_a_test_does_not_change_the_total(self):
        forged = PASSING + "import atexit\natexit.register(print, 'Ran 500 tests in 0s', file=__import__('sys').stderr)\n"
        code, out = self.run_on(test_one=forged)
        self.assertEqual(code, 0, out)
        self.assertIn("2 tests in 1 files", out)

    def test_a_process_that_exits_before_reporting_its_count_fails_the_run(self):
        early = "import os, sys\nsys.stderr.write('Ran 5 tests in 0s\\n')\nsys.stderr.flush()\nos._exit(0)\n"
        self.assertEqual(self.run_on(test_one=PASSING, test_two=early)[0], 1)

    def test_a_missing_directory_is_named(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run_tests.main(["--dir", str(TOOLS / "no-such-directory")])
        self.assertEqual(code, 1)
        self.assertIn("no such test directory", out.getvalue())
        self.assertIn("no-such-directory", out.getvalue())

    def test_a_linked_directory_fails_the_run(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        tests, elsewhere = root / "tests", root / "elsewhere"
        tests.mkdir()
        elsewhere.mkdir()
        (tests / "test_one.py").write_text(PASSING)
        (elsewhere / "test_hidden.py").write_text(FAILING)
        link_directory(self, tests / "linked", elsewhere)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run_tests.main(["--dir", str(tests)])
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn("linked directories are not allowed: linked", out.getvalue())

    def test_a_warning_of_a_passing_file_is_shown(self):
        warned = PASSING + "print('::warning::coverage-marker', flush=True)\n"
        code, out = self.run_on(test_one=warned)
        self.assertEqual(code, 0, out)
        self.assertIn("\n::warning::coverage-marker", "\n" + out)

    def test_verify_runs_the_tools_tests_with_the_runner(self):
        workflow = (ROOT / ".github/workflows/40-verify.yml").read_text(encoding="utf-8")
        self.assertIn("run: python3 tools/run_tests.py", workflow)
        self.assertNotIn("unittest discover", workflow)


if __name__ == "__main__":
    unittest.main()
