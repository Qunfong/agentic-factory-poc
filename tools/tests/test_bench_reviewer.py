import contextlib, io, json, os, pathlib, sys, tempfile, unittest, unittest.mock, urllib.error

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import bench_reviewer as b  # noqa: E402

FINDING = {"file": "A.java", "line_start": 1, "line_end": 1, "category": "correctness", "severity": "major",
           "problem": "p", "fix": "f"}


def answer(findings, reasoning=None):
    usage = {"prompt_tokens": 10, "completion_tokens": 3}
    if reasoning is not None:
        usage["completion_tokens_details"] = {"reasoning_tokens": reasoning}
    return {"choices": [{"message": {"content": json.dumps({"findings": findings})}}], "usage": usage}


class Sender:
    def __init__(self, reply):
        self.reply, self.bodies = reply, []

    def __call__(self, body, timeout):
        self.bodies.append(body)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class BenchTest(unittest.TestCase):
    def test_a_configuration_is_a_model_with_an_optional_effort(self):
        self.assertEqual(b.parse_config("grok-4.7"), ("grok-4.7", None))
        self.assertEqual(b.parse_config("grok-4.7:low"), ("grok-4.7", "low"))
        for bad in ("", ":low", "grok-4.7:fast"):
            with self.assertRaises(ValueError, msg=bad):
                b.parse_config(bad)

    def test_the_request_carries_the_effort_only_when_given(self):
        send = Sender(answer([]))
        b.run_once(("m", None), "system", "user", send, 5)
        b.run_once(("m", "low"), "system", "user", send, 5)
        self.assertNotIn("reasoning_effort", send.bodies[0])
        self.assertEqual(send.bodies[1]["reasoning_effort"], "low")
        self.assertEqual([m["role"] for m in send.bodies[0]["messages"]], ["system", "user"])

    def test_a_good_answer_reports_tokens_and_findings(self):
        row = b.run_once(("m", "low"), "s", "u", Sender(answer([FINDING], reasoning=7)), 5)
        self.assertEqual((row["result"], row["tokens_in"], row["tokens_out"], row["reasoning_tokens"]),
                         ("ok", 10, 3, 7))
        self.assertEqual([f["problem"] for f in row["findings"]], ["p"])

    def test_a_refused_parameter_shows_the_status_and_the_providers_words(self):
        error = urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b"unknown reasoning_effort"))
        row = b.run_once(("m", "low"), "s", "u", Sender(error), 5)
        self.assertEqual(row["result"], "HTTP 400: unknown reasoning_effort")

    def test_a_timeout_or_unusable_answer_is_a_result_not_a_crash(self):
        self.assertEqual(b.run_once(("m", None), "s", "u", Sender(TimeoutError()), 5)["result"], "timeout")
        junk = {"choices": [{"message": {"content": "no json"}}]}
        self.assertIn("unusable", b.run_once(("m", None), "s", "u", Sender(junk), 5)["result"])

    def test_a_connect_timeout_wrapped_by_urllib_still_counts_as_a_timeout(self):
        wrapped = urllib.error.URLError(TimeoutError())
        self.assertEqual(b.run_once(("m", None), "s", "u", Sender(wrapped), 5)["result"], "timeout")
        refused = urllib.error.URLError(ConnectionRefusedError("refused"))
        self.assertIn("unusable", b.run_once(("m", None), "s", "u", Sender(refused), 5)["result"])

    def test_the_key_is_only_sent_over_https(self):
        with self.assertRaises(ValueError):
            b.sender("http://example.com/openai/v1", "k")


DIFF = """diff --git a/src/A.java b/src/A.java
new file mode 100644
--- /dev/null
+++ b/src/A.java
@@ -0,0 +1,4 @@
+class A {
+    int first;
+    int second;
+}
"""
ROOT = pathlib.Path(__file__).resolve().parents[2]
EVAL = ROOT / "tools/reviewer_eval"


def at(line, file="src/A.java"):
    return {"file": file, "line_start": line, "line_end": line}


class ScoreTest(unittest.TestCase):
    def test_a_defect_is_located_by_the_one_added_line_that_holds_its_marker(self):
        found = b.locate(DIFF, [{"id": "d1", "file": "src/A.java", "marker": "int second"}])
        self.assertEqual(found, [{"id": "d1", "file": "src/A.java", "line": 3}])

    def test_a_marker_that_is_missing_or_ambiguous_is_refused(self):
        for marker in ("nope", "int "):
            with self.assertRaisesRegex(ValueError, "d1", msg=marker):
                b.locate(DIFF, [{"id": "d1", "file": "src/A.java", "marker": marker}])

    def test_a_marker_is_looked_up_in_added_lines_only(self):
        diff = DIFF.replace("@@ -0,0 +1,4 @@\n+class A {\n", "@@ -1 +1,4 @@\n class A {\n")
        with self.assertRaisesRegex(ValueError, "d1"):
            b.locate(diff, [{"id": "d1", "file": "src/A.java", "marker": "class A"}])
        self.assertEqual(b.locate(diff, [{"id": "d2", "file": "src/A.java", "marker": "int first"}])[0]["line"], 2)

    def test_the_prefixes_models_put_on_paths_do_not_hide_a_catch(self):
        defects = [{"id": "d1", "file": "src/A.java", "line": 2}]
        for name in ("b/src/A.java", "a/src/A.java", "./src/A.java"):
            self.assertEqual(b.score([at(2, name)], defects), (["d1"], 0), name)

    def test_expected_defects_only_go_with_diff_files(self):
        base = ["--config", "m", "--expected", "e.json"]
        for sources in (["--repo", "o/r", "--pr", "1"], ["--repo", "o/r", "--pr", "1", "--diff-file", "d.diff"]):
            env = {"AZURE_AI_V1_ENDPOINT": "http://not-https", "AZURE_OPENAI_API_KEY": "k"}
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()), \
                    unittest.mock.patch.dict(os.environ, env):
                b.main(base + sources)

    def test_findings_near_a_defect_catch_it_once_and_the_rest_are_extra(self):
        defects = [{"id": "d1", "file": "src/A.java", "line": 10}, {"id": "d2", "file": "src/A.java", "line": 40}]
        caught, extra = b.score([at(12), at(9), at(25), at(10, "src/B.java")], defects)
        self.assertEqual((caught, extra), (["d1"], 2))

    def test_a_short_file_name_still_matches(self):
        defects = [{"id": "d1", "file": "src/main/A.java", "line": 2}]
        self.assertEqual(b.score([at(2, "A.java")], defects), (["d1"], 0))
        self.assertEqual(b.score([at(2, "BA.java")], defects), ([], 1))

    def test_every_seeded_defect_is_in_the_seeded_diff_and_far_enough_apart(self):
        defects = b.locate((EVAL / "seeded.diff").read_text(encoding="utf-8"),
                           json.loads((EVAL / "expected.json").read_text(encoding="utf-8")))
        self.assertEqual(len(defects), 4)
        lines = sorted(d["line"] for d in defects)
        self.assertTrue(all(b_ - a > 2 * b.LINE_TOLERANCE for a, b_ in zip(lines, lines[1:])), lines)

    def test_a_run_on_a_diff_file_prints_what_was_caught_and_missed(self):
        reply = answer([dict(FINDING, file="A.java", line_start=3, line_end=3)])
        with tempfile.TemporaryDirectory() as tmp:
            t = pathlib.Path(tmp)
            (t / "d.diff").write_text(DIFF, encoding="utf-8")
            (t / "e.json").write_text(json.dumps([{"id": "d1", "file": "src/A.java", "marker": "int second"},
                                                  {"id": "d2", "file": "src/A.java", "marker": "class A"}]),
                                      encoding="utf-8")
            out, cwd = io.StringIO(), os.getcwd()
            env = {"AZURE_AI_V1_ENDPOINT": "https://x/openai/v1", "AZURE_OPENAI_API_KEY": "k"}
            os.chdir(ROOT)
            try:
                with unittest.mock.patch.dict(os.environ, env), \
                        unittest.mock.patch.object(b, "sender", lambda *a: Sender(reply)), \
                        contextlib.redirect_stdout(out):
                    code = b.main(["--diff-file", str(t / "d.diff"), "--expected", str(t / "e.json"),
                                   "--config", "m", "--out", str(t / "r.json")])
            finally:
                os.chdir(cwd)
        self.assertEqual(code, 0)
        self.assertIn("caught 2/2", out.getvalue())

class OversizeInputTest(unittest.TestCase):
    def test_a_diff_longer_than_the_model_gets_is_not_scored(self):
        with tempfile.TemporaryDirectory() as tmp:
            diff, expected = pathlib.Path(tmp, "big.diff"), pathlib.Path(tmp, "expected.json")
            diff.write_text("+++ b/A.java\n@@ -0,0 +1,2 @@\n+planted\n+" + "x" * b.MAX_DIFF + "\n", encoding="utf-8")
            expected.write_text(json.dumps([{"id": "d1", "file": "A.java", "marker": "planted"}]), encoding="utf-8")
            with unittest.mock.patch.object(b, "settings", return_value=("https://x.invalid", "k")), \
                    unittest.mock.patch.object(b, "run_once") as call, \
                    unittest.mock.patch.object(b.pathlib.Path, "read_text", autospec=True,
                                               side_effect=read_real_or_prompt), \
                    contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaisesRegex(SystemExit, "big.diff.*longer than"):
                b.main(["--diff-file", str(diff), "--expected", str(expected), "--config", "m",
                        "--out", str(pathlib.Path(tmp, "r.json"))])
        call.assert_not_called()


REAL_READ_TEXT = pathlib.Path.read_text


def read_real_or_prompt(path, *args, **kwargs):
    if path.as_posix() == "factory/prompts/review.md":
        return "system"
    return REAL_READ_TEXT(path, *args, **kwargs)


if __name__ == "__main__":
    unittest.main()
