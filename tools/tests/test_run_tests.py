import contextlib, io, pathlib, sys, tempfile, unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import run_tests  # noqa: E402

PASSING = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n    def test_b(self):\n        pass\n"
FAILING = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.fail('boom-marker')\n"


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

    def test_verify_runs_the_tools_tests_with_the_runner(self):
        workflow = (ROOT / ".github/workflows/40-verify.yml").read_text(encoding="utf-8")
        self.assertIn("run: python3 tools/run_tests.py", workflow)
        self.assertNotIn("unittest discover", workflow)


if __name__ == "__main__":
    unittest.main()
