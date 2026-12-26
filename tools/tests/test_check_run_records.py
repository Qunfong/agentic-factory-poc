import contextlib, io, os, pathlib, subprocess, sys, tempfile, unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import check_run_records  # noqa: E402

BOT = "1+agentic-factory-bot-x[bot]@users.noreply.github.com"


class CheckRunRecordsTest(unittest.TestCase):
    def setUp(self):
        old = os.getcwd()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, old)
        os.chdir(tmp.name)
        self.git("init", "-q")
        self.commit("person@example.invalid", "base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout

    def commit(self, email, message):
        self.git("-c", "user.name=t", "-c", f"user.email={email}", "commit", "-q", "--allow-empty", "-m", message)

    def check(self, since=None):
        with contextlib.redirect_stdout(io.StringIO()):
            return check_run_records.main(["--since", since or self.base])

    def test_a_bot_commit_without_any_trailer_fails(self):
        for email in (BOT, "factory-bot@users.noreply.github.com"):
            self.git("reset", "-q", "--hard", self.base)
            self.commit(email, "feat: x")
            self.assertEqual(self.check(), 1, email)

    def test_bot_commit_with_a_run_and_a_person_without_one_pass(self):
        self.commit(BOT, "feat: x\n\nFactory-Run: 1")
        self.commit("person@example.invalid", "fix: y")
        self.assertEqual(self.check(), 0)

    def test_assisted_by_without_a_run_still_fails(self):
        self.commit("person@example.invalid", "fix: y\n\nAssisted-by: m")
        self.assertEqual(self.check(), 1)

    def test_zero_sha_checks_all_history_and_an_unknown_base_fails(self):
        self.commit(BOT, "feat: x")
        self.assertEqual(self.check("0" * 40), 1)
        self.assertEqual(self.check("1" * 40), 1)


if __name__ == "__main__":
    unittest.main()
