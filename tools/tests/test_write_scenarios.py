import contextlib, io, json, os, pathlib, sys, tempfile, unittest, unittest.mock

TOOLS = pathlib.Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import responses_api  # noqa: E402
import write_scenarios as w  # noqa: E402

TITLE = "GET /x returns the thing"
BODY = """### Problem and user

AC-9: not a criterion, this is the problem text.

### Acceptance criteria

AC-1: `GET /x` returns 200.
- AC-2: an unknown id returns 404.

### Out of scope

AC-3: nothing.
"""
README = "# t\n\n## HTTP API\n\n| `GET /x` | 200 |\n\n## Flow\n\nsecret process text\n"
JAVA = """package com.example.acceptance;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.net.URI;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;

class F7AcceptanceTest {
    static final String APP = System.getProperty("app.url", "http://localhost:8080");

    @Test
    @Tag("AC-F7-1")
    void one() {
        assertEquals("x", URI.create(APP + "/x").getPath());
    }

    @Test
    @Tag("AC-F7-2")
    void two() {
        assertEquals(1, 1);
    }
}
"""
IDS = ["AC-F7-1", "AC-F7-2"]
FAMILIES = {"anthropic": {"model": "claude", "secret": "T"},
            "openai": {"model": "openai/sol", "secret": "K", "api_base_env": "AZURE_AI_V1_ENDPOINT"},
            "old": {"model": "azure/gpt", "secret": "K", "api_base_env": "AZURE_OPENAI_ENDPOINT"}}


class ParseTest(unittest.TestCase):
    def test_only_the_criteria_section_gives_the_ids(self):
        self.assertEqual(w.criteria(BODY, 7), [("AC-F7-1", "`GET /x` returns 200."),
                                               ("AC-F7-2", "an unknown id returns 404.")])

    def test_an_issue_without_criteria_is_refused(self):
        with self.assertRaises(ValueError):
            w.criteria("### Problem and user\n\nAC-1: x\n", 7)

    def test_only_the_api_section_of_the_readme_reaches_the_model(self):
        section = w.api_section(README)
        self.assertIn("GET /x", section)
        self.assertNotIn("secret process text", section)

    def test_the_java_is_taken_from_the_fenced_block(self):
        self.assertEqual(w.source_of(f"Here:\n```java\n{JAVA}```\nbye"), JAVA)


class ProblemsTest(unittest.TestCase):
    def test_a_clean_draft_has_none(self):
        self.assertEqual(w.problems(JAVA, 7, IDS), [])

    def test_every_criterion_needs_its_tag_and_no_other_is_allowed(self):
        self.assertIn("AC-F7-2", " ".join(w.problems(JAVA.replace('@Tag("AC-F7-2")', ""), 7, IDS)))
        self.assertIn("AC-F7-9", " ".join(w.problems(JAVA.replace('"AC-F7-2")', '"AC-F7-2")\n    @Tag("AC-F7-9")'), 7, IDS)))

    def test_code_that_reaches_beyond_http_is_refused(self):
        for bad in ('new ProcessBuilder("sh").start();', 'System.getenv("ACCEPTANCE_REPO_TOKEN");',
                    'java.nio.file.Files.readString(null);', 'Runtime.getRuntime();', 'Class.forName("x");',
                    'URI.create("https://evil.example/x");', 'String s = "\\u0041";', 'System.exit(0);'):
            self.assertNotEqual(w.problems(JAVA.replace("assertEquals(1, 1);", bad), 7, IDS), [], bad)
        self.assertNotEqual(w.problems(JAVA.replace("import java.net.URI;", "import java.io.File;"), 7, IDS), [])
        self.assertNotEqual(w.problems(JAVA.replace("class F7AcceptanceTest", "class Other"), 7, IDS), [])


class HardeningTest(unittest.TestCase):
    def test_a_criterion_wrapped_over_lines_reaches_the_model_whole(self):
        body = "### Acceptance criteria\n\nAC-1: an unknown id returns 404\n  as problem json.\n\nAC-2: two\n"
        self.assertEqual(w.criteria(body, 7), [("AC-F7-1", "an unknown id returns 404 as problem json."),
                                               ("AC-F7-2", "two")])

    def test_a_tag_that_junit_never_sees_does_not_count(self):
        for hidden in ('// @Tag("AC-F7-2")', '/* @Tag("AC-F7-2") */'):
            self.assertNotEqual(w.problems(JAVA.replace('@Tag("AC-F7-2")', hidden), 7, IDS), [], hidden)

    def test_a_qualified_name_outside_the_allow_list_is_refused(self):
        for bad in ("java.sql.DriverManager.getDrivers();", "javax.naming.InitialContext.doLookup(null);"):
            self.assertNotEqual(w.problems(JAVA.replace("assertEquals(1, 1);", bad), 7, IDS), [], bad)
        self.assertEqual(w.problems(JAVA.replace("assertEquals(1, 1);", "java.util.List.of();"), 7, IDS), [])


class ArithmeticTest(unittest.TestCase):
    def test_decimal_arithmetic_is_allowed_imported_and_qualified(self):
        for line in ("import java.math.BigDecimal;", "import static java.math.RoundingMode.HALF_UP;"):
            self.assertIsNotNone(w.ALLOWED_IMPORT.match(line.removeprefix("import ").rstrip(";")), line)
        self.assertEqual(w.unlisted_names("Object x = new java.math.BigDecimal(\"1\");"), [])


class PromptTest(unittest.TestCase):
    def test_the_writer_is_told_it_may_use_decimal_arithmetic(self):
        self.assertIn("java.math", w.SYSTEM)

    def test_the_writer_is_told_that_unicode_escapes_are_refused(self):
        self.assertIn("no \\u escapes", w.SYSTEM)


class FamilyTest(unittest.TestCase):
    def cfg(self, **roles):
        return {"families": FAMILIES, "roles": {"builder": "anthropic", "tester": "openai", **roles}}

    def test_the_writer_is_the_scenario_writer_role_else_the_tester(self):
        self.assertEqual(w.writer_family(self.cfg()), FAMILIES["openai"])

    def test_an_explicit_writer_needs_no_tester_role(self):
        cfg = {"families": FAMILIES, "roles": {"builder": "anthropic", "scenario-writer": "openai"}}
        self.assertEqual(w.writer_family(cfg), FAMILIES["openai"])

    def test_the_builders_family_and_the_old_endpoint_are_refused(self):
        for name in ("anthropic", "old"):
            with self.assertRaises(ValueError):
                w.writer_family(self.cfg(**{"scenario-writer": name}))


class MainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = pathlib.Path(tmp.name)
        (self.repo / "pom.xml").write_text("<project/>")
        self.target = self.repo / "src/test/java/com/example/acceptance/F7AcceptanceTest.java"
        self.sent = []

    def run_main(self, answer=JAVA, compiles=True, repo=None, extra=(), then=()):
        answers = [answer, *then]

        def send(body, timeout):
            self.sent.append(body)
            drafted = answers[min(len(self.sent), len(answers)) - 1]
            return {"choices": [{"message": {"content": f"```java\n{drafted}```"}}]}

        out = io.StringIO()
        with unittest.mock.patch.object(w, "issue_body", return_value=BODY), \
                unittest.mock.patch.object(w, "issue_title", return_value=TITLE), \
                unittest.mock.patch.object(w, "public_readme", return_value=README), \
                unittest.mock.patch.object(w, "compiles", compiles if callable(compiles) else lambda repo: compiles), \
                unittest.mock.patch.object(responses_api, "settings", return_value=("https://x/openai/v1", "key")), \
                unittest.mock.patch.object(responses_api, "sender", return_value=send), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = w.main(["7", "--repo-dir", str(repo or self.repo), *extra])
        return code, out.getvalue()

    def test_a_good_draft_is_written_and_never_shown(self):
        code, out = self.run_main()
        self.assertEqual((code, self.target.read_text(encoding="utf-8")), (0, JAVA))
        self.assertNotIn("assertEquals", out)
        asked = json.dumps(self.sent[0])
        self.assertIn("AC-F7-2", asked)
        self.assertIn(f"Feature title: {TITLE}", asked)
        self.assertNotIn("secret process text", asked)
        self.assertNotIn("not a criterion", asked)

    def test_the_model_key_is_gone_before_the_draft_is_compiled_or_run(self):
        seen = []
        with unittest.mock.patch.dict(os.environ, {"AZURE_OPENAI_API_KEY": "key"}):
            self.run_main(compiles=lambda repo: seen.append("AZURE_OPENAI_API_KEY" in os.environ) or True)
        self.assertEqual(seen, [False])

    def test_an_existing_scenario_file_is_never_overwritten(self):
        self.target.parent.mkdir(parents=True)
        self.target.write_text("mine")
        code, _ = self.run_main()
        self.assertEqual((code, self.target.read_text(), self.sent), (1, "mine", []))

    def test_a_refused_or_uncompilable_draft_leaves_no_file(self):
        for kwargs in ({"answer": JAVA.replace('@Tag("AC-F7-2")', "")}, {"compiles": False}):
            code, _ = self.run_main(**kwargs)
            self.assertEqual((code, self.target.exists()), (1, False), kwargs)

    def test_a_refused_draft_is_asked_again_with_the_reasons_of_the_previous_attempt_only(self):
        untagged = JAVA.replace('@Tag("AC-F7-2")', "")
        exits = JAVA.replace("assertEquals(1, 1);", "System.exit(0);")
        code, _ = self.run_main(answer=untagged, then=[exits, JAVA])
        self.assertEqual((code, self.target.read_text(encoding="utf-8"), len(self.sent)), (0, JAVA, 3))
        first, second, third = (body["messages"] for body in self.sent)
        self.assertEqual((second[:2], third[:2], len(first), len(second), len(third)), (first, first, 2, 3, 3))
        self.assertIn("no test tagged AC-F7-2", second[2]["content"])
        self.assertIn("forbidden pattern", third[2]["content"])
        self.assertNotIn("no test tagged", third[2]["content"])

    def test_after_the_third_refusal_nothing_is_written_and_every_attempts_reasons_are_shown(self):
        code, out = self.run_main(answer=JAVA.replace('@Tag("AC-F7-1")', ""),
                                  then=[JAVA.replace('@Tag("AC-F7-2")', ""),
                                        JAVA.replace("class F7AcceptanceTest", "class Other"), JAVA])
        self.assertEqual((code, self.target.exists(), len(self.sent)), (1, False, 3))
        for reason in ("attempt 1:\n  no test tagged AC-F7-1", "attempt 2:\n  no test tagged AC-F7-2",
                       "attempt 3:\n  class is not F7AcceptanceTest"):
            self.assertIn(reason, out)
        self.assertNotIn("assertEquals", out)

    def test_an_uncompilable_draft_is_not_retried(self):
        code, _ = self.run_main(compiles=False)
        self.assertEqual((code, len(self.sent)), (1, 1))

    def test_a_fresh_draft_is_never_run_before_someone_read_it(self):
        with unittest.mock.patch.object(w, "maven") as runner:
            code, _ = self.run_main(extra=["--app-url", "http://localhost:8080"])
        self.assertEqual((code, runner.called, self.target.exists()), (1, False, False))

    def test_an_existing_draft_runs_against_the_app_without_asking_a_model(self):
        self.target.parent.mkdir(parents=True)
        self.target.write_text(JAVA)
        with unittest.mock.patch.object(w, "maven"), \
                unittest.mock.patch.object(w.acceptance_run, "run_scope", return_value={}) as ran:
            code, _ = self.run_main(extra=["--app-url", "http://localhost:8080"])
        self.assertEqual((code, ran.call_args.args[0], self.sent), (0, IDS, []))

    def test_a_compile_that_blows_up_leaves_no_file(self):
        def blow_up(repo):
            raise SystemExit("mvn not found")

        with self.assertRaises(SystemExit):
            self.run_main(compiles=blow_up)
        self.assertFalse(self.target.exists())

    def test_scenarios_never_go_into_the_factory_repository(self):
        code, out = self.run_main(repo=ROOT / "acceptance-repo-example")
        self.assertEqual((code, self.sent), (1, []))
        self.assertIn("outside", out)


if __name__ == "__main__":
    unittest.main()
