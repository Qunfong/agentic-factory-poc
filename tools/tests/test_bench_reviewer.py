import io, json, pathlib, sys, unittest, urllib.error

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


if __name__ == "__main__":
    unittest.main()
