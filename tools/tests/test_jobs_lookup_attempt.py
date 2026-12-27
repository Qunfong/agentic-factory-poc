"""A workflow_run job reads the jobs of the attempt that fired it, not of whatever attempt is latest."""
import os, pathlib, re, shutil, subprocess, tempfile, unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
BASH = shutil.which("bash")
ATTEMPT_EXPRESSION = "${{ github.event.workflow_run.run_attempt }}"
LOOKUPS = [("45-fix-round.yml", "gate"), ("45-fix-round.yml", "classify"), ("50-review.yml", "authorize")]
RUN_JOBS_URL = re.compile(r"actions/runs/[^\s\"']*/jobs")
FAKE_GH = """gh() {
  for arg in "$@"; do
    case "$arg" in repos/o/r/actions/runs/7/attempts/1/jobs) printf '%b' "$ATTEMPT_ONE_JOBS" ;; esac
  done
}
"""


def lookup_step(workflow, job):
    steps = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))["jobs"][job]["steps"]
    return next(s for s in steps if RUN_JOBS_URL.search(s.get("run", "")))


def run_lookup(workflow, job, jobs, attempt="1"):
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, RUN_ID="7", RUN_ATTEMPT=attempt, GITHUB_REPOSITORY="o/r",
                   GITHUB_OUTPUT="output", ATTEMPT_ONE_JOBS=jobs)
        result = subprocess.run([BASH, "-ec", FAKE_GH + lookup_step(workflow, job)["run"]],
                                cwd=tmp, env=env, capture_output=True, text=True)
        output = pathlib.Path(tmp, "output")
        return result.returncode, output.read_text().strip() if output.exists() else ""


class JobsLookupSourceTest(unittest.TestCase):
    def test_every_run_jobs_lookup_names_the_firing_attempt(self):
        sources = [*WORKFLOWS.glob("*.yml"), *(ROOT / "tools").glob("*.py"), *(ROOT / "tools").glob("*.sh")]
        urls = [(p.name, url) for p in sources for url in RUN_JOBS_URL.findall(p.read_text(encoding="utf-8"))]
        self.assertEqual(sorted(urls), sorted(
            (workflow, "actions/runs/$RUN_ID/attempts/$RUN_ATTEMPT/jobs") for workflow, _ in LOOKUPS))

    def test_the_attempt_reaches_the_script_through_env(self):
        for workflow, job in LOOKUPS:
            with self.subTest(workflow=workflow, job=job):
                self.assertEqual(lookup_step(workflow, job)["env"].get("RUN_ATTEMPT"), ATTEMPT_EXPRESSION)


@unittest.skipIf(BASH is None, "bash is not installed")
class RequiredJobLookupTest(unittest.TestCase):
    def test_review_reads_the_firing_attempt(self):
        self.assertEqual(run_lookup("50-review.yml", "authorize", "success\\n"), (0, "passed=true"))
        self.assertEqual(run_lookup("50-review.yml", "authorize", "failure\\n"), (0, "passed=false"))

    def test_fix_round_reads_the_firing_attempt(self):
        self.assertEqual(run_lookup("45-fix-round.yml", "gate", "required\\tfailure\\n"), (0, "failed=true"))

    def test_zero_or_two_required_jobs_fail_closed(self):
        cases = {("50-review.yml", "authorize"): ("", "success\\nsuccess\\n"),
                 ("45-fix-round.yml", "gate"): ("", "required\\tfailure\\nrequired\\tfailure\\n")}
        for (workflow, job), listings in cases.items():
            for jobs in listings:
                with self.subTest(workflow=workflow, jobs=jobs):
                    code, output = run_lookup(workflow, job, jobs)
                    self.assertNotEqual(code, 0)
                    self.assertEqual(output, "")

    def test_an_attempt_that_is_not_a_number_is_rejected(self):
        for workflow, job in LOOKUPS:
            for attempt in ("", "0", "1/../2"):
                with self.subTest(workflow=workflow, job=job, attempt=attempt):
                    code, output = run_lookup(workflow, job, "required\\tfailure\\n", attempt)
                    self.assertNotEqual(code, 0)
                    self.assertEqual(output, "")


if __name__ == "__main__":
    unittest.main()
