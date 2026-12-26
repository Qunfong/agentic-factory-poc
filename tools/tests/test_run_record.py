import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "run_record.py"


class RunRecordReasonTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = pathlib.Path(directory.name)

    def reason(self, status, patch=None):
        args = [sys.executable, str(TOOL), "--role", "builder", "--status", status]
        if patch is not None:
            (self.cwd / "changes.patch").write_bytes(patch)
            args += ["--patch", "changes.patch"]
        subprocess.run(args, cwd=self.cwd, capture_output=True, check=True, env=self.env())
        return json.loads((self.cwd / "run-record.json").read_text(encoding="utf-8"))["reason"]

    def env(self):
        import os
        return {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}

    def test_successful_job_with_empty_patch_is_no_changes(self):
        self.assertEqual("no-changes", self.reason("success", b""))

    def test_successful_job_with_a_patch_is_success(self):
        self.assertEqual("success", self.reason("success", b"diff --git a/x b/x\n"))

    def test_failed_job_keeps_its_own_reason_without_a_patch(self):
        self.assertEqual("failure", self.reason("failure"))

    def test_successful_job_with_a_missing_patch_writes_no_record(self):
        result = subprocess.run([sys.executable, str(TOOL), "--status", "success", "--patch", "absent"],
                                cwd=self.cwd, capture_output=True, env=self.env())
        self.assertNotEqual(0, result.returncode)
        self.assertFalse((self.cwd / "run-record.json").exists())


class BuilderRecordWorkflowTest(unittest.TestCase):
    def test_builder_record_passes_the_builder_patch(self):
        workflow = ROOT / ".github" / "workflows" / "30-build.yml"
        steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["builder-record"]["steps"]
        downloads = [s["with"]["name"] for s in steps if "download-artifact" in s.get("uses", "")]
        self.assertEqual(["patch-builder"], downloads)
        self.assertTrue(any("--patch" in s.get("run", "") for s in steps))


if __name__ == "__main__":
    unittest.main()
