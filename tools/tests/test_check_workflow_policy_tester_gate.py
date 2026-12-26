import pathlib, sys, unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import check_workflow_policy as policy  # noqa: E402

GATE = {"permissions": {}, "steps": [
    {"uses": "actions/checkout@v4", "with": {"persist-credentials": False}},
    {"run": 'python3 "$RUNNER_TEMP/trusted/check_tester_output.py" --base x --test-compile'}]}


def violations(job):
    workflows = {policy.PUBLISH_FILE: {"jobs": {"tester-gate": job}}}
    return (policy.publish_jobs_that_run_maven_hold_no_credential(workflows)
            + policy.publish_uses_only_the_pinned_app_token(workflows))


class TesterGatePolicyTest(unittest.TestCase):
    def test_a_credential_less_gate_needs_no_app_token(self):
        self.assertEqual(violations(GATE), [])

    def test_any_credential_in_the_maven_job_is_a_violation(self):
        checkout, gate = GATE["steps"]
        for job in (
            {**GATE, "permissions": {"contents": "write"}},
            {"steps": GATE["steps"]},
            {**GATE, "env": {"K": "${{ secrets.FACTORY_APP_PRIVATE_KEY }}"}},
            {**GATE, "env": {"GH_TOKEN": "${{ github.token }}"}},
            {**GATE, "steps": [{"uses": "actions/checkout@v4"}, gate]},
            {**GATE, "steps": [checkout, gate, {"uses": "actions/create-github-app-token@v3"}]},
        ):
            self.assertTrue(violations(job), job)


if __name__ == "__main__":
    unittest.main()
