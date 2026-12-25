import contextlib, io, pathlib, subprocess, sys, tempfile, unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import classify_failures as cf  # noqa: E402

PREFIX = "/home/runner/work/repo/repo/"
OLD = "app/src/test/java/com/example/OldTest.java"
NEW = "app/src/test/java/com/example/NewTest.java"
MAIN = "app/src/main/java/com/example/Service.java"
SUREFIRE_GOAL = "[ERROR] Failed to execute goal org.apache.maven.plugins:maven-surefire-plugin:3.5.3:test (default-test)"
COMPILER_GOAL = "[ERROR] Failed to execute goal org.apache.maven.plugins:maven-compiler-plugin:3.14.0:testCompile (x)"


def stamped(*lines):
    return "\n".join(f"2026-11-24T19:09:21.8248089Z {line}" for line in lines)


def surefire(cls, marker, *trace, errors=1, failures=0):
    return stamped(
        f"[ERROR] Tests run: 1, Failures: {failures}, Errors: {errors}, Skipped: 0, Time elapsed: 0.1 s "
        f"<<< FAILURE! -- in {cls}",
        f"[ERROR] {cls}.does_it -- Time elapsed: 0.002 s <<< {marker}!",
        *trace,
        f"[ERROR] Tests run: 1, Failures: {failures}, Errors: {errors}, Skipped: 0",
        SUREFIRE_GOAL)


def compile_error(path):
    return stamped("[ERROR] COMPILATION ERROR : ",
                   f"[ERROR] {PREFIX}{path}:[5,1] cannot find symbol SECRETTEXT",
                   "[ERROR]   symbol: class Foo",
                   COMPILER_GOAL)


def parse(log):
    return cf.parse_log(log, (PREFIX,))


class ParseLogTest(unittest.TestCase):
    def test_context_load_failure(self):
        log = surefire("com.example.OldTest", "ERROR",
                       "java.lang.IllegalStateException: Failed to load ApplicationContext for [x]")
        self.assertEqual(parse(log), [cf.Failure(OLD, "context load failure")])

    def test_assertion_failure_in_a_nested_class(self):
        log = surefire("com.example.OldTest$Inner", "FAILURE", "org.opentest4j.AssertionFailedError: x",
                       errors=0, failures=1)
        self.assertEqual(parse(log), [cf.Failure(OLD, "assertion failure")])

    def test_compile_error(self):
        self.assertEqual(parse(compile_error(MAIN)), [cf.Failure(MAIN, "compile error")])

    def test_green_log_has_no_failures(self):
        self.assertEqual(parse(stamped("[INFO] BUILD SUCCESS")), [])

    def test_anything_unattributed_is_unparsed(self):
        for log in (
            surefire("com.example.OldTest", "ERROR", "java.lang.NullPointerException"),
            compile_error("../../etc/Passwd.java"),
            compile_error("app/pom.xml"),
            stamped("[ERROR] Failed to execute goal org.apache.maven.plugins:maven-jar-plugin:3.4:jar (x)"),
            stamped(SUREFIRE_GOAL),
            stamped(COMPILER_GOAL),
            surefire("com.example.OldTest", "ERROR", "Failed to load ApplicationContext", errors=2),
        ):
            self.assertIsNone(parse(log), log)


class ClassifyTest(unittest.TestCase):
    base = {OLD, MAIN}
    head = {OLD, MAIN, NEW}

    def decide(self, failures, declared=(), green=True):
        d = cf.classify(failures, self.base, self.head, list(declared), green)
        return d.action, d.reason

    def test_only_undeclared_pre_existing_tests_escalate(self):
        self.assertEqual(self.decide([cf.Failure(OLD, "assertion failure")]),
                         ("escalate", "undeclared-pre-existing-only"))

    def test_everything_else_dispatches(self):
        old = cf.Failure(OLD, "assertion failure")
        self.assertEqual(self.decide([old, cf.Failure(MAIN, "compile error")]), ("dispatch", "owned-or-main"))
        self.assertEqual(self.decide([old, cf.Failure(NEW, "assertion failure")]), ("dispatch", "owned-or-main"))
        self.assertEqual(self.decide([old], declared=[OLD]), ("dispatch", "owned-or-main"))
        self.assertEqual(self.decide(None), ("dispatch", "unparsed"))
        self.assertEqual(self.decide([]), ("dispatch", "no-test-failure"))
        self.assertEqual(self.decide([old], green=False), ("dispatch", "other-job-failed"))
        self.assertEqual(self.decide([cf.Failure("app/src/test/java/Gone.java", "compile error")]),
                         ("dispatch", "unparsed"))


class MainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.git("init", "-q")
        full = self.root / OLD
        full.parent.mkdir(parents=True)
        full.write_text("x", encoding="utf-8")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "base")
        self.sha = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def run_main(self, log, sha=None):
        (self.root / "log").write_text(log, encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            return cf.main(["--log", str(self.root / "log"), "--base-sha", sha or self.sha, "--head-sha", self.sha,
                            "--paths", "app/src/main/X.java", "--other-jobs-green", "true", "--run-id", "42",
                            "--out", str(self.root / "out"), "--repo-root", str(self.root),
                            "--checkout-prefix", PREFIX])

    def test_escalation_writes_a_comment_with_paths_and_kinds_only(self):
        log = surefire("com.example.OldTest", "ERROR", "Failed to load ApplicationContext for SECRETTEXT")
        self.assertEqual(self.run_main(log), 0)
        self.assertEqual((self.root / "out/decision").read_text(), "escalate")
        comment = (self.root / "out/comment.md").read_text(encoding="utf-8")
        self.assertTrue(comment.startswith("<!-- factory:fix-round-classifier run=42 -->"))
        self.assertIn(f"- `{OLD}`: context load failure", comment)
        self.assertNotIn("SECRETTEXT", comment)

    def test_an_oversized_log_dispatches(self):
        real = cf.MAX_LOG_BYTES
        cf.MAX_LOG_BYTES = 10
        self.addCleanup(setattr, cf, "MAX_LOG_BYTES", real)
        self.assertEqual(self.run_main(surefire("com.example.OldTest", "FAILURE")), 0)
        self.assertEqual((self.root / "out/decision").read_text(), "dispatch")

    def test_a_git_error_exits_1(self):
        self.assertEqual(self.run_main("", sha="0" * 40), 1)


if __name__ == "__main__":
    unittest.main()
