import contextlib, io, json, os, pathlib, sys, tempfile, time, types, unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import check_tester_output as cto  # noqa: E402
import tester_loop  # noqa: E402

PATH = "app/src/test/java/com/example/FooTest.java"


def reply(content=None, tool_calls=None):
    msg = {"role": "assistant", "content": content, "tool_calls": tool_calls}
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])


def write_call(path, content):
    return reply(tool_calls=[{"id": "1", "function": {
        "name": "write_file", "arguments": json.dumps({"path": path, "content": content})}}])


class CompletionLoopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.addCleanup(sys.modules.pop, "litellm", None)

    def model(self, *replies):
        queue = list(replies)
        sys.modules["litellm"] = types.SimpleNamespace(
            completion=lambda **_: queue.pop(0) if len(queue) > 1 else queue[0])

    def run_loop(self, check, max_turns=10):
        return tester_loop.run("p", {"model": "m"}, self.root, time.monotonic() + 30,
                               max_turns=max_turns, completion_check=check)

    def test_a_finding_sends_the_model_back_to_work(self):
        self.model(reply("done"), reply("fixed"))
        results = [[cto.Finding(PATH, "no-test-method", "no test method")], []]
        final, transcript, counts = self.run_loop(lambda root, written: results.pop(0))
        self.assertEqual(final, "fixed")
        self.assertEqual(counts["completion_rejections"], 1)
        self.assertIn(PATH, [m for m in transcript if m["role"] == "user"][-1]["content"])

    def test_the_check_receives_the_files_the_loop_wrote(self):
        self.model(write_call(PATH, "class FooTest {}"), reply("done"))
        seen = []
        self.run_loop(lambda root, written: seen.append(set(written)) or [])
        self.assertEqual(seen, [{PATH}])

    def test_a_limit_with_pending_findings_is_tests_incomplete(self):
        self.model(reply("done"))
        with self.assertRaises(tester_loop.TestsIncomplete) as raised:
            self.run_loop(lambda root, written: [cto.Finding(PATH, "no-test-method", "no test method")], max_turns=3)
        self.assertEqual(raised.exception.counts["completion_rejections"], 3)

    def test_a_limit_without_findings_stays_an_infra_failure(self):
        self.model(write_call("app/src/main/Nope.java", "x"))
        with self.assertRaises(tester_loop.InfraFailure):
            self.run_loop(lambda root, written: [], max_turns=2)

    def test_a_rejected_file_can_be_repaired_and_the_loop_then_succeeds(self):
        broken, repaired = "class FooTest {}", "class FooTest { @Test void a() {} }"
        self.model(write_call(PATH, broken), reply("done"), write_call(PATH, repaired), reply("repaired"))
        final, _, counts = self.run_loop(
            lambda root, written: cto.methodless_test_files(root, written, exempt_stubs=True))
        self.assertEqual((final, counts["completion_rejections"], counts["own_file_rewrites"]), ("repaired", 1, 1))
        self.assertEqual((self.root / PATH).read_text(encoding="utf-8"), repaired)

    def test_a_tool_that_raises_an_os_error_reports_back_to_the_model(self):
        self.model(write_call("app/src/test/java/a", "x"), write_call("app/src/test/java/a/B.java", "x"),
                   reply("done"))
        final, transcript, _ = self.run_loop(lambda root, written: [])
        self.assertEqual(final, "done")
        self.assertEqual(sum('"error"' in m["content"] for m in transcript if m["role"] == "tool"), 1)

    def test_a_completion_check_that_cannot_run_is_an_infra_failure(self):
        self.model(reply("done"))

        def missing_mvn(root, written):
            raise FileNotFoundError("mvn")

        with self.assertRaises(tester_loop.InfraFailure):
            self.run_loop(missing_mvn)

    def test_a_compile_that_cannot_finish_is_not_a_finding_for_the_model(self):
        def timed_out(root, args):
            raise tester_loop.ToolError("mvn timed out")

        with mock.patch.object(tester_loop, "run_mvn", timed_out), self.assertRaises(tester_loop.InfraFailure):
            tester_loop.compile_findings(self.root)

    def test_the_model_cannot_name_its_own_files(self):
        existing = self.root / PATH
        existing.parent.mkdir(parents=True)
        existing.write_text("original", encoding="utf-8")
        with self.assertRaises(tester_loop.ToolError):
            tester_loop.call_tool(self.root, "write_file", {"path": PATH, "content": "changed", "own": [PATH]})
        self.assertEqual(existing.read_text(encoding="utf-8"), "original")

    def test_a_helper_written_in_this_run_can_be_rewritten(self):
        helper = "app/src/test/java/com/example/Fixtures.java"
        self.model(write_call(helper, "one"), write_call(helper, "two"), reply("done"))
        self.run_loop(lambda root, written: [])
        self.assertEqual((self.root / helper).read_text(encoding="utf-8"), "two")

    def test_a_file_that_was_there_before_the_run_is_never_overwritten(self):
        existing = self.root / PATH
        existing.parent.mkdir(parents=True)
        existing.write_text("original", encoding="utf-8")
        self.model(write_call(PATH, "changed"), write_call(PATH, "changed again"), reply("done"))
        _, transcript, _ = self.run_loop(lambda root, written: [])
        self.assertEqual(existing.read_text(encoding="utf-8"), "original")
        self.assertIn("refuses to overwrite", transcript[-2]["content"])


class CompletionCheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        full = self.root / PATH
        full.parent.mkdir(parents=True)
        full.write_text("class FooTest { @Test void a() {} }", encoding="utf-8")
        real_run = tester_loop.run_keeping_tail
        self.addCleanup(setattr, tester_loop, "run_keeping_tail", real_run)

    def mvn_exits(self, code, stdout=""):
        self.env = {}

        def fake_run(cmd, cwd, env, timeout):
            self.env = env
            return types.SimpleNamespace(returncode=code, stdout=stdout, stderr="")

        tester_loop.run_keeping_tail = fake_run

    def test_compiling_tests_with_a_method_pass_without_the_model_key_in_env(self):
        self.mvn_exits(0)
        os.environ["AZURE_OPENAI_API_KEY"] = "super-secret"
        self.addCleanup(os.environ.pop, "AZURE_OPENAI_API_KEY", None)
        self.assertEqual(tester_loop.CompletionCheck()(self.root, {PATH}), [])
        self.assertNotIn("AZURE_OPENAI_API_KEY", self.env)

    def test_a_failed_test_compile_is_a_finding_with_the_output_tail(self):
        self.mvn_exits(1, "cannot find symbol")
        findings = tester_loop.CompletionCheck()(self.root, {PATH})
        self.assertEqual([f.kind for f in findings], ["test-compile-failed"])
        self.assertIn("cannot find symbol", tester_loop.rejection_message(findings))

class CompletionMvnRunsAreCountedTest(unittest.TestCase):
    def test_every_compile_of_the_completion_check_is_counted(self):
        self.addCleanup(sys.modules.pop, "litellm", None)
        replies = [write_call(PATH, "class FooTest { @Test void a() {} }"), reply("done"), reply("done again")]
        sys.modules["litellm"] = types.SimpleNamespace(completion=lambda **kwargs: replies.pop(0))
        exits = [1, 0]

        def fake_run(command, cwd, env, timeout):
            return types.SimpleNamespace(returncode=exits.pop(0), stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(tester_loop, "run_keeping_tail", fake_run):
            _, _, counts = tester_loop.run("s", {"model": "m"}, pathlib.Path(tmp), time.monotonic() + 60,
                                           completion_check=tester_loop.CompletionCheck())
        self.assertEqual(counts["mvn_runs"], 2)



class QuietOutputTest(unittest.TestCase):
    def test_tests_incomplete_is_reported_without_leaking_content(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "charter.yaml").write_text("limits: {max_active_minutes: 1}")
            (root / "models.yaml").write_text("roles: {tester: a}\nfamilies: {a: {secret: K}}")
            (root / "prompt.md").write_text("p")
            finding = cto.Finding(PATH, "test-compile-failed", "test-compile failed (exit 1)", "secretOutput")

            def fail(*_, **__):
                raise tester_loop.TestsIncomplete([finding], [], {"completion_rejections": 2})

            real_run, real_args = tester_loop.run, tester_loop.completion_args
            tester_loop.run, tester_loop.completion_args = fail, lambda family, env: {"model": "m"}
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    code = tester_loop.main(["--prompt-file", str(root / "prompt.md"),
                                             "--charter", str(root / "charter.yaml"),
                                             "--models-file", str(root / "models.yaml"),
                                             "--out", str(root / "out.json"), "--repo-root", d])
            finally:
                tester_loop.run, tester_loop.completion_args = real_run, real_args
        self.assertEqual(code, 1)
        self.assertIn("tester: result=tests-incomplete", out.getvalue())
        self.assertIn("completion_rejections=2", out.getvalue())
        self.assertNotIn("secretOutput", out.getvalue())


if __name__ == "__main__":
    unittest.main()
