"""A fix round whose build dispatch fails is not used up (45-fix-round.yml, 46-feedback.yml)."""
import os, pathlib, re, shutil, subprocess, tempfile, textwrap, unittest

WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"
BASH = shutil.which("bash")
RUN_BLOCK = re.compile(r"^( +)(?:- )?run: \|\n((?:\1 .*\n|\n)+)", re.M)
FAKE_GH = '''gh() {
  echo "$*" >> calls
  case "$1 $2" in
    "issue view") echo 0 ;;
    "workflow run") return "$DISPATCH_EXIT" ;;
  esac
}
'''


def dispatch_script(workflow):
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    return next(textwrap.dedent(m.group(2)) for m in RUN_BLOCK.finditer(text) if 'gh workflow run "30 build"' in m.group(2))


def run(workflow, dispatch_exit):
    env = {**os.environ, "BRANCH": "wi-7", "PR": "9", "DECISION": "fix", "RUN_ID": "1",
           "GITHUB_REPOSITORY": "o/r", "DISPATCH_EXIT": str(dispatch_exit)}
    with tempfile.TemporaryDirectory() as tmp:
        done = subprocess.run([BASH, "-e", "-c", FAKE_GH + dispatch_script(workflow)], cwd=tmp, env=env,
                              capture_output=True, encoding="utf-8")
        calls = (pathlib.Path(tmp) / "calls").read_text(encoding="utf-8").splitlines()
    return done.returncode, calls


@unittest.skipIf(BASH is None, "bash is not installed")
class FixRoundDispatchTest(unittest.TestCase):
    def test_a_failed_dispatch_returns_the_round_and_fails_the_job(self):
        for workflow in ("45-fix-round.yml", "46-feedback.yml"):
            with self.subTest(workflow):
                code, calls = run(workflow, 1)
                self.assertNotEqual(code, 0)
                self.assertIn("issue edit 7 -R o/r --remove-label round:1", calls)
                self.assertFalse([c for c in calls if "Fix round 1 started" in c])

    def test_a_dispatched_round_stays_counted(self):
        for workflow in ("45-fix-round.yml", "46-feedback.yml"):
            with self.subTest(workflow):
                code, calls = run(workflow, 0)
                self.assertEqual(code, 0)
                self.assertIn("issue edit 7 -R o/r --add-label round:1", calls)
                self.assertFalse([c for c in calls if "--remove-label" in c])


if __name__ == "__main__":
    unittest.main()
