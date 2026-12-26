import contextlib, io, json, os, pathlib, sys, tempfile, time, types, unittest, unittest.mock, urllib.error

TOOLS = pathlib.Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import bench_reviewer  # noqa: E402
import check_model  # noqa: E402
import responses_api  # noqa: E402
import review  # noqa: E402
import tester_loop  # noqa: E402

ARGS = {"model": "openai/sol", "api_base": "https://x/openai/v1", "api_key": "k", "timeout": 5}
REASONING = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "ENC"}


def reply(*items, status="completed"):
    return {"status": status, "output": list(items)}


def call(name="list_files", arguments='{"path": "app"}', call_id="c1"):
    return {"type": "function_call", "call_id": call_id, "name": name, "arguments": arguments}


def said(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


class Stub:
    def __init__(self, *replies):
        self.replies, self.bodies = list(replies), []

    def __call__(self, body, timeout):
        self.bodies.append(json.loads(json.dumps(body)))
        return self.replies.pop(0)


class TesterOnResponsesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        (self.root / "app").mkdir()
        (self.root / "app/A.java").write_text("x")

    def run_loop(self, stub, **model_args):
        with unittest.mock.patch.object(responses_api, "sender", return_value=stub):
            return tester_loop.run("system", {**ARGS, **model_args}, self.root, time.monotonic() + 10, api="responses")

    def test_a_tool_call_is_run_and_its_result_goes_back_with_the_reasoning(self):
        stub = Stub(reply(REASONING, call()), reply(said("done")))
        text, transcript, counts = self.run_loop(stub)
        self.assertEqual((text, counts["turns"], counts["tool_calls"]), ("done", 2, 1))
        first, second = stub.bodies
        self.assertEqual((first["model"], first["store"], first["include"]), ("sol", False, ["reasoning.encrypted_content"]))
        self.assertEqual({t["name"] for t in first["tools"]}, {"read_file", "list_files", "write_file", "run_mvn"})
        self.assertEqual(second["input"][2:4], [REASONING, call()])
        self.assertEqual(second["input"][4]["type"], "function_call_output")
        self.assertEqual(second["input"][4]["call_id"], "c1")
        self.assertIn("app/A.java", second["input"][4]["output"])
        self.assertNotIn("ENC", json.dumps(transcript))

    def test_reasoning_effort_is_sent_in_the_responses_shape(self):
        stub = Stub(reply(said("done")))
        self.run_loop(stub, extra_body={"reasoning_effort": "low"})
        self.assertEqual(stub.bodies[0]["reasoning"], {"effort": "low"})

    def test_an_answer_that_did_not_complete_is_an_infra_failure(self):
        with self.assertRaises(review.InfraFailure):
            self.run_loop(Stub(reply(said("half"), status="incomplete")))


class ConfigTest(unittest.TestCase):
    FAMILY = {"model": "openai/sol", "secret": "K", "api_base_env": "AZURE_AI_V1_ENDPOINT"}

    def test_chat_is_the_default_and_responses_needs_the_v1_shape(self):
        self.assertEqual(responses_api.tools_api(self.FAMILY), "chat")
        self.assertEqual(responses_api.tools_api(dict(self.FAMILY, tools_api="responses")), "responses")
        for bad in ({"tools_api": "respones"}, {"tools_api": "responses", "model": "azure/sol"},
                    {"tools_api": "responses", "api_base_env": None}):
            with self.assertRaises(ValueError):
                responses_api.tools_api(dict(self.FAMILY, **bad))

    def test_the_configured_tester_family_is_valid(self):
        import yaml
        cfg = yaml.safe_load((ROOT / "factory/models.yaml").read_text(encoding="utf-8"))
        responses_api.tools_api(cfg["families"][cfg["roles"]["tester"]])

    def test_the_build_workflow_passes_the_tester_both_endpoints(self):
        step = (ROOT / ".github/workflows/30-build.yml").read_text(encoding="utf-8").split("- name: Tester (")[1]
        step = step.split("run: |")[0]
        for name in ("AZURE_OPENAI_ENDPOINT", "AZURE_AI_V1_ENDPOINT"):
            self.assertIn(f"{name}: ${{{{ vars.{name} }}}}", step)


class HttpErrorTest(unittest.TestCase):
    def raised_by(self, error):
        with unittest.mock.patch("urllib.request.urlopen", side_effect=error):
            try:
                responses_api.sender("https://x/openai/v1", "responses", "k")({}, 5)
            except Exception as e:  # noqa: BLE001
                return e

    def test_failures_are_classified_for_the_backoff(self):
        busy = urllib.error.HTTPError("u", 429, "busy", {"Retry-After": "7"}, io.BytesIO(b"slow down"))
        refused = urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b"use /v1/responses"))
        throttled, rejected = self.raised_by(busy), self.raised_by(refused)
        self.assertTrue(review.is_transient(throttled))
        self.assertEqual(review.retry_after(throttled), 7.0)
        self.assertFalse(review.is_transient(rejected))
        self.assertIn("use /v1/responses", str(rejected))
        self.assertTrue(review.named(self.raised_by(urllib.error.URLError(TimeoutError())), review.TIMEOUT_ERRORS))
        self.assertTrue(review.is_transient(self.raised_by(urllib.error.URLError("unreachable"))))

    def test_an_endpoint_pasted_with_its_api_path_still_works(self):
        for pasted in ("https://x/openai/v1/responses", "https://x/openai/v1/chat/completions/",
                       "https://x/openai/v1/"):
            with unittest.mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b"{}")) as opened:
                responses_api.sender(pasted, "responses", "k")({}, 5)
            self.assertEqual(opened.call_args.args[0].full_url, "https://x/openai/v1/responses", pasted)

    def test_the_benchmark_accepts_the_same_pasted_endpoints(self):
        for pasted in ("https://x/openai/v1/responses", "https://x/openai/v1"):
            with unittest.mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b"{}")) as opened:
                bench_reviewer.sender(pasted, "k")({}, 5)
            self.assertEqual(opened.call_args.args[0].full_url, "https://x/openai/v1/chat/completions", pasted)

    def test_the_key_is_never_sent_in_clear(self):
        with self.assertRaises(ValueError):
            responses_api.sender("http://x/openai/v1", "responses", "k")


class SettingsTest(unittest.TestCase):
    def settings(self, env, gh_output="", gh_code=0):
        done = types.SimpleNamespace(stdout=gh_output, returncode=gh_code)
        with unittest.mock.patch.dict(os.environ, env, clear=True), \
                unittest.mock.patch("subprocess.run", return_value=done) as gh, \
                unittest.mock.patch("builtins.input", return_value="https://typed"), \
                unittest.mock.patch("getpass.getpass", return_value="typed-key"), \
                contextlib.redirect_stdout(io.StringIO()):
            return responses_api.settings(), gh

    def test_the_endpoint_comes_from_the_repository_variable(self):
        (endpoint, key), gh = self.settings({"AZURE_OPENAI_API_KEY": "k"}, "https://repo/openai/v1\n")
        self.assertEqual((endpoint, key), ("https://repo/openai/v1", "k"))
        self.assertEqual(gh.call_args.args[0], ["gh", "variable", "get", "AZURE_AI_V1_ENDPOINT"])

    def test_the_environment_wins_and_gh_is_not_asked(self):
        (endpoint, _), gh = self.settings({"AZURE_AI_V1_ENDPOINT": "https://env", "AZURE_OPENAI_API_KEY": "k"})
        self.assertEqual(endpoint, "https://env")
        gh.assert_not_called()

    def test_what_is_not_configured_is_asked(self):
        (endpoint, key), _ = self.settings({}, gh_code=1)
        self.assertEqual((endpoint, key), ("https://typed", "typed-key"))


class CheckModelTest(unittest.TestCase):
    def check(self, chat, responses):
        def sender(endpoint, path, key):
            def send(body, timeout):
                answer = chat if path == "chat/completions" else responses
                if isinstance(answer, Exception):
                    raise answer
                return answer
            return send

        env = {"AZURE_AI_V1_ENDPOINT": "https://x/openai/v1", "AZURE_OPENAI_API_KEY": "secret-key"}
        out = io.StringIO()
        with unittest.mock.patch.object(responses_api, "sender", sender), \
                unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
            code = check_model.main(["sol"])
        self.assertNotIn("secret-key", out.getvalue())
        return code, out.getvalue()

    def test_a_model_that_only_takes_tools_on_responses_gets_that_setting(self):
        code, out = self.check(responses_api.ApiError(400, "not supported"), reply(call("ping", "{}")))
        self.assertEqual(code, 0)
        self.assertIn("tools_api: responses", out)
        self.assertIn("model: openai/sol", out)

    def test_chat_is_preferred_when_it_works(self):
        chat = {"choices": [{"message": {"tool_calls": [{"id": "c"}]}}]}
        code, out = self.check(chat, reply(call("ping", "{}")))
        self.assertEqual((code, "tools_api: chat" in out), (0, True))

    def test_a_model_without_tool_calls_fails(self):
        code, out = self.check({"choices": [{"message": {}}]}, responses_api.ApiError(404, "no such model"))
        self.assertEqual(code, 1)
        self.assertNotIn("tools_api:", out)


if __name__ == "__main__":
    unittest.main()
