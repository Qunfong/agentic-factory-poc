import contextlib, io, json, os, pathlib, subprocess, sys, tempfile, time, types, unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import review  # noqa: E402
import tester_loop  # noqa: E402

DECLARED = "app/src/test/java/com/example/OldTest.java"
UNDECLARED = "app/src/test/java/com/example/OtherTest.java"
BASE_HELPER = "app/src/test/java/com/example/AbstractTest.java"
MAIN = "app/src/main/java/com/example/Old.java"
TWO_TESTS = "class OldTest {\n  @Test void a() {}\n  @Test void b() {}\n}\n"
ONE_TEST = "class OldTest {\n  @Test void a() {}\n}\n"


def repository(case):
    directory = tempfile.TemporaryDirectory()
    case.addCleanup(directory.cleanup)
    root = pathlib.Path(directory.name).resolve()
    files = {DECLARED: TWO_TESTS, UNDECLARED: TWO_TESTS, BASE_HELPER: "abstract class AbstractTest {}\n",
             MAIN: "class Old {}\n"}
    for path, content in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(content, encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "base"]):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    return root


class ModifiableTestsTest(unittest.TestCase):
    def setUp(self):
        self.root = repository(self)

    def test_only_declared_existing_test_files_are_modifiable(self):
        declared = ", ".join([DECLARED, MAIN, "app/src/test/java/com/example/NewTest.java", "app/src/test/**"])
        self.assertEqual(tester_loop.modifiable_tests(self.root, declared + "\r"), frozenset({DECLARED}))

    def test_a_declared_existing_test_file_can_be_written(self):
        tester_loop.write_file(self.root, DECLARED, ONE_TEST, modifiable=frozenset({DECLARED}))
        self.assertEqual((self.root / DECLARED).read_text(encoding="utf-8"), ONE_TEST)

    def test_an_undeclared_existing_test_file_stays_refused(self):
        with self.assertRaises(tester_loop.ToolError):
            tester_loop.write_file(self.root, UNDECLARED, ONE_TEST, modifiable=frozenset({DECLARED}))

    def test_a_production_file_stays_refused_even_when_listed_as_modifiable(self):
        with self.assertRaises(tester_loop.ToolError):
            tester_loop.write_file(self.root, MAIN, "class Old {}", modifiable=frozenset({MAIN}))


class CompletionCheckTest(unittest.TestCase):
    def setUp(self):
        self.root = repository(self)
        patcher = mock.patch.object(tester_loop, "compile_findings", return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)

    def findings(self, path, content):
        (self.root / path).write_text(content, encoding="utf-8")
        return tester_loop.CompletionCheck(frozenset({path}))(self.root, {path})

    def test_a_modified_test_with_fewer_test_methods_is_not_done(self):
        found = self.findings(DECLARED, ONE_TEST)
        self.assertEqual([f.path for f in found], [DECLARED])
        self.assertIn("dropped from 2 to 1", found[0].detail)

    def test_a_modified_test_that_keeps_its_test_methods_is_done(self):
        self.assertEqual(self.findings(DECLARED, TWO_TESTS + "// changed\n"), [])

    def test_a_modified_file_that_never_had_a_test_method_is_done(self):
        self.assertEqual(self.findings(BASE_HELPER, "abstract class AbstractTest { int x; }\n"), [])


class LoopWritesDeclaredTest(unittest.TestCase):
    def test_the_models_write_to_a_declared_test_reaches_the_file(self):
        root = repository(self)
        call = {"id": "1", "function": {"name": "write_file",
                                        "arguments": json.dumps({"path": DECLARED, "content": ONE_TEST})}}
        replies = iter([{"role": "assistant", "tool_calls": [call]}, {"role": "assistant", "content": "done"}])

        class Session:
            def __init__(self, *_):
                pass

            def ask(self):
                return next(replies)

            def add_tool_result(self, *_):
                pass

        with mock.patch.dict(tester_loop.SESSIONS, {"chat": Session}):
            tester_loop.run("prompt", {}, root, time.monotonic() + 10, modifiable=frozenset({DECLARED}))
        self.assertEqual((root / DECLARED).read_text(encoding="utf-8"), ONE_TEST)


class MainHandsDeclaredTestsToTheLoopTest(unittest.TestCase):
    def test_issue_paths_reach_the_write_guard_and_the_completion_check(self):
        root = repository(self)
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        out = pathlib.Path(outside.name)
        (out / "prompt.md").write_text("prompt", encoding="utf-8")
        (out / "charter.yaml").write_text("role: tester\n", encoding="utf-8")
        (out / "models.yaml").write_text("roles: {tester: f}\nfamilies: {f: {model: m, secret: NO_SUCH_KEY}}\n",
                                         encoding="utf-8")
        seen = {}

        def fake_run(*args, **kwargs):
            seen.update(kwargs)
            return "done", [], {}

        with mock.patch.multiple(tester_loop, run=fake_run, completion_args=lambda *_: {"model": "m"}), \
                mock.patch.object(tester_loop.responses_api, "tools_api", return_value="chat"), \
                contextlib.redirect_stdout(io.StringIO()):
            tester_loop.main(["--prompt-file", str(out / "prompt.md"), "--charter", str(out / "charter.yaml"),
                              "--models-file", str(out / "models.yaml"), "--out", str(out / "t.json"),
                              "--repo-root", str(root), "--issue-paths", f"{MAIN}, {DECLARED}"])
        self.assertEqual(seen["modifiable"], frozenset({DECLARED}))
        self.assertEqual(seen["completion_check"].modifiable, frozenset({DECLARED}))


class WorkflowPassesDeclaredPathsTest(unittest.TestCase):
    def test_the_tester_step_passes_the_paths_line_to_the_loop(self):
        workflow = (ROOT / ".github/workflows/30-build.yml").read_text(encoding="utf-8")
        self.assertIn("""ISSUE_PATHS=$(jq -r '.body' "$RUNNER_TEMP/wi-input/issue.json" | sed -n 's/^Paths: //p')""",
                      workflow)
        self.assertIn('--issue-paths "$ISSUE_PATHS"', workflow)


def changed(status, filename, previous=None):
    return {"status": status, "filename": filename, **({"previous_filename": previous} if previous else {})}


class ModifiesExistingTestTest(unittest.TestCase):
    def test_modified_removed_and_renamed_tests_count(self):
        for file in (changed("modified", DECLARED), changed("removed", DECLARED), changed("changed", DECLARED),
                     changed("renamed", "docs/OldTest.java", DECLARED)):
            with self.subTest(file=file):
                self.assertTrue(review.modifies_existing_test([file]))

    def test_new_tests_and_production_changes_do_not_count(self):
        files = [changed("added", UNDECLARED), changed("copied", UNDECLARED, DECLARED), changed("modified", MAIN)]
        self.assertFalse(review.modifies_existing_test(files))


class ReviewHoldsChangedTestsTest(unittest.TestCase):
    def run_review(self, pr_labels, files, tier="amber"):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        (pathlib.Path(directory.name) / "factory").mkdir()
        (pathlib.Path(directory.name) / "factory/models.yaml").write_text(
            "families:\n  one: {model: m1}\n  two: {model: m2}\n"
            "review:\n  green: {reviewers: []}\n  amber: {reviewers: [one, two]}\n", encoding="utf-8")
        pr = {"number": 7, "labels": [{"name": n} for n in pr_labels], "body": ""}

        def fake_gh(*args, check=True):
            if args[0] == "api" and args[1].endswith("/files"):
                return "".join(json.dumps(f) + "\n" for f in files)
            return ""

        calls = tuple({"role": "reviewer", "family": f, "model": m, "result": "ok", "findings": 0,
                       "tokens_in": 0, "tokens_out": 0, "seconds": 0} for f, m in (("one", "m1"), ("two", "m2")))
        output = pathlib.Path(directory.name) / "output"
        labelled, posted = [], []
        previous = os.getcwd()
        os.chdir(directory.name)
        self.addCleanup(os.chdir, previous)
        with mock.patch.dict(sys.modules, {"litellm": types.SimpleNamespace(completion=None)}), \
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r", "GITHUB_OUTPUT": str(output)}), \
                mock.patch.multiple(review, gh=fake_gh, find_pr=lambda repo: (pr, "a" * 40),
                                    tier_of=lambda *_: tier, available_families=lambda *_: {"one", "two"},
                                    review=lambda *a: review.Result(calls, []),
                                    add_labels=lambda repo, n, labels: labelled.extend(labels),
                                    post=lambda repo, n, body: posted.append(body)), \
                contextlib.redirect_stdout(io.StringIO()):
            review.main()
        os.chdir(previous)
        merge = output.read_text(encoding="utf-8") if output.exists() else ""
        return labelled, merge, "".join(posted)

    def test_a_work_item_pr_that_changes_an_existing_test_is_held(self):
        labelled, merge, body = self.run_review(["agent"], [changed("modified", DECLARED)])
        self.assertIn(review.HUMAN_REVIEW, labelled)
        self.assertIn("merge_pr=\n", merge)
        self.assertIn("existed before", body)

    def test_a_work_item_pr_with_only_new_tests_still_merges(self):
        labelled, merge, _ = self.run_review(["agent"], [changed("added", UNDECLARED)])
        self.assertEqual(labelled, [])
        self.assertIn("merge_pr=7\n", merge)

    def test_a_tier_without_ai_review_still_labels_the_pr(self):
        labelled, _, _ = self.run_review(["agent"], [changed("modified", DECLARED)], tier="green")
        self.assertEqual(labelled, [review.HUMAN_REVIEW])


if __name__ == "__main__":
    unittest.main()
