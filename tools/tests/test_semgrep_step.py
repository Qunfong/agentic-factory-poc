import pathlib, re, unittest

import yaml

WORKFLOW = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows" / "40-verify.yml"
BASE = "${{ github.event.pull_request.base.sha || github.event.merge_group.base_sha }}"


class SemgrepStepTest(unittest.TestCase):
    def setUp(self):
        self.steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["static"]["steps"]
        self.scan = next(s for s in self.steps if "semgrep scan" in s.get("run", ""))

    def test_no_code_from_the_checkout_runs_before_the_scan(self):
        self.assertEqual(self.steps.index(self.scan), 1)
        self.assertTrue(self.steps[0]["uses"].startswith("actions/checkout@"))

    def test_every_tools_file_comes_from_the_base_commit(self):
        run = self.scan["run"]
        self.assertIn('git show "$BASE_SHA:tools/canonical_semgrep_rules.py"', run)
        self.assertEqual([], re.findall(r"(?<!\$BASE_SHA:)\btools/\S+", run))
        self.assertEqual(self.scan["env"]["BASE_SHA"], BASE)

    def test_a_missing_base_commit_fails_instead_of_reading_the_checkout_index(self):
        run = self.scan["run"]
        self.assertLess(run.index('[[ "$BASE_SHA" =~ ^[0-9a-f]{40}$ ]]'), run.index("git show"))

    def test_python_never_imports_from_the_checkout(self):
        calls = re.findall(r"(?:python3|/bin/python)\"?\s+(\S+)", self.scan["run"])
        self.assertTrue(calls)
        self.assertEqual({"-I"}, set(calls))


if __name__ == "__main__":
    unittest.main()
