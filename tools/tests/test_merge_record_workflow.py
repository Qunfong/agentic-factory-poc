import pathlib
import unittest

import yaml

WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"


def load(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def merge_record_step(job):
    return next(s for s in job["steps"] if "tools/check_merge_records.py" in s.get("run", ""))


class MergeRecordWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.workflow = load("55-merge-record.yml")
        self.job = self.workflow["jobs"]["merge-record"]

    def test_runs_on_every_push_to_master(self):
        self.assertEqual(self.workflow[True], {"push": {"branches": ["master"]}})

    def test_has_read_permissions_only(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read", "pull-requests": "read"})
        self.assertNotIn("permissions", self.job)

    def test_runs_the_same_check_as_the_release(self):
        release = merge_record_step(load("60-release.yml")["jobs"]["release-record"])
        step = merge_record_step(self.job)
        self.assertEqual((step["run"], step["env"]), (release["run"], release["env"]))

    def test_fetches_the_full_history(self):
        self.assertEqual(self.job["steps"][0]["with"], {"fetch-depth": 0, "persist-credentials": False})


if __name__ == "__main__":
    unittest.main()
