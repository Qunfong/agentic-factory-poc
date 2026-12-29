import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "60-release.yml"
STEP = "Refuse a release that master has moved past"
BASH = shutil.which("bash")


def production_job():
    return WORKFLOW.read_text(encoding="utf-8").split("\n  production:\n", 1)[1]


def step_script():
    after_name = production_job().split(STEP, 1)[1]
    block = re.search(r"run: \|\n((?:(?: {10}.*)?\n)+)", after_name).group(1)
    return textwrap.dedent(block)


class ReleaseSupersededTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = pathlib.Path(self.tmp.name)
        self.git("init", "-q")
        self.released = self.commit("app/Main.java", "one")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=self.repo,
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, path, content):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        self.git("add", path)
        self.git("commit", "-q", "-m", path)
        return self.git("rev-parse", "HEAD")

    def run_step(self, sha):
        return subprocess.run([BASH, "-c", step_script()], cwd=self.repo, capture_output=True, text=True,
                              env={**os.environ, "GITHUB_SHA": sha})

    def test_the_latest_app_commit_deploys(self):
        self.assertEqual(self.run_step(self.released).returncode, 0)

    def test_a_later_commit_outside_app_does_not_block_the_release(self):
        self.commit("README.md", "docs")
        self.assertEqual(self.run_step(self.released).returncode, 0)

    def test_an_older_release_is_refused_once_app_has_moved_on(self):
        self.commit("app/Main.java", "two")
        result = self.run_step(self.released)
        self.assertEqual(result.returncode, 1)
        self.assertIn("approve the newer release", result.stdout)

    def test_an_unknown_commit_is_refused(self):
        self.assertEqual(self.run_step("0" * 40).returncode, 1)

    def test_the_check_reads_master_and_runs_before_the_deploy(self):
        job = production_job()
        self.assertIn("ref: master", job.split(STEP, 1)[0])
        self.assertLess(job.index(STEP), job.index("Deploy $IMAGE to production"))


if __name__ == "__main__":
    unittest.main()
