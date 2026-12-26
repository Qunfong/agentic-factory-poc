import pathlib
import subprocess
import sys
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "route_work_item.py"


def route(body):
    result = subprocess.run([sys.executable, str(TOOL)], input=body.encode("utf-8"), capture_output=True, check=True)
    return result.stdout.decode("utf-8").strip()


class RouteWorkItemTest(unittest.TestCase):
    def test_paths_only_under_tools_are_manual(self):
        self.assertEqual("true", route("Spec: s\nPaths: tools/a.py, tools/tests/test_a.py\nDepends on: -"))

    def test_one_tools_path_among_app_paths_is_manual(self):
        self.assertEqual("true", route("Paths: app/src/main/java/A.java, tools/a.py"))

    def test_app_and_docs_paths_are_not_manual(self):
        self.assertEqual("false", route("Paths: app/src/main/**, docs/a.md, *.md"))

    def test_missing_or_empty_paths_are_not_manual(self):
        self.assertEqual("false", route("Spec: s\nmentions tools/a.py in prose"))
        self.assertEqual("false", route("Paths: \nDepends on: -"))

    def test_disguised_tools_paths_are_manual(self):
        for path in ("./tools/a.py", "`tools/a.py`", "Tools/a.py", "**", "**/*.py", "t*/a.py", "tools"):
            with self.subTest(path=path):
                self.assertEqual("true", route(f"Paths: {path}"))

    def test_crlf_and_repeated_paths_lines_are_read(self):
        self.assertEqual("true", route("Paths: app/src/main/**\r\nPaths: tools/a.py\r\n"))


class BuildWorkflowRoutingTest(unittest.TestCase):
    def setUp(self):
        workflow = ROOT / ".github" / "workflows" / "30-build.yml"
        self.jobs = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]

    def test_prepare_starts_only_for_items_routed_to_agents(self):
        self.assertIn("route", self.jobs["prepare"]["needs"])
        self.assertEqual("needs.route.outputs.manual == 'false'", self.jobs["prepare"]["if"])

    def test_only_prepare_may_read_pull_requests_for_fix_round_feedback(self):
        self.assertEqual("read", self.jobs["prepare"]["permissions"].get("pull-requests"))
        self.assertNotIn("pull-requests", self.jobs["route"]["permissions"])

    def test_route_runs_the_tool_from_the_workflow_commit_after_authorize(self):
        route_job = self.jobs["route"]
        self.assertEqual("authorize", route_job["needs"])
        self.assertEqual("${{ github.workflow_sha }}", route_job["steps"][0]["with"]["ref"])


if __name__ == "__main__":
    unittest.main()
