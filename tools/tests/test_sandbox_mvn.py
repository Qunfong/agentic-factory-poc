import os, pathlib, re, subprocess, sys, tempfile, unittest, unittest.mock, uuid

TOOLS = pathlib.Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import check_workflow_policy as policy  # noqa: E402
import sandbox_fetch  # noqa: E402
import sandbox_mvn  # noqa: E402
import tester_loop  # noqa: E402
import tester_model  # noqa: E402

SECRET_ENV_NAMES = ("CLAUDE_CODE_OAUTH_TOKEN", "AZURE_OPENAI_API_KEY", "GITHUB_TOKEN", "ACTIONS_RUNTIME_TOKEN")
COMPILE = ["-B", "-q", "-f", "app/pom.xml", "test-compile"]
PROBE = """
env
cat /proc/[0-9]*/environ
cat "$1" "$2"
grep -rsa factory-canary /src /tmp /home /root /var /run /mnt /m2
echo "routes: $(tail -n +2 /proc/net/route | wc -l)"
touch /src/app/written-by-probe
cat /src/app/marker
"""


def linux_docker():
    try:
        done = subprocess.run(["docker", "info", "--format", "{{.OSType}}"], capture_output=True, text=True,
                              timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.stdout.strip() == "linux"


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.app = self.root / "app"
        self.app.mkdir()


class PlantedSecretTest(Repo):
    def test_code_in_the_sandbox_sees_no_planted_secret_and_no_network(self):
        if not linux_docker():
            if os.environ.get("GITHUB_ACTIONS") == "true" and sys.platform == "linux":
                self.fail("no Linux docker in CI, so the canary cannot run")
            self.skipTest("needs Docker with Linux containers")
        secret = f"factory-canary-{uuid.uuid4().hex}"
        (self.app / "marker").write_text("probe-reached-the-end\n")
        key_file = self.root / "model-key"
        key_file.write_text(secret)
        git_config = self.root / ".git" / "config"
        git_config.parent.mkdir()
        git_config.write_text(secret)
        with unittest.mock.patch.dict(os.environ, {name: secret for name in SECRET_ENV_NAMES}):
            done = subprocess.run(
                sandbox_mvn.isolated(self.app, ["sh", "-c", PROBE, "sh", str(key_file), str(git_config)]),
                capture_output=True, text=True, timeout=600)
        seen = done.stdout + done.stderr
        self.assertIn("probe-reached-the-end", seen, seen[-2000:])
        self.assertNotIn(secret, seen)
        self.assertIn("routes: 0\n", done.stdout)
        self.assertFalse((self.app / "written-by-probe").exists())


class CommandTest(Repo):
    def test_no_network_no_environment_and_only_a_read_only_app_and_cache(self):
        command = sandbox_mvn.offline_maven(self.app, COMPILE)
        self.assertEqual(command[command.index("--network") + 1], "none")
        self.assertEqual(command[command.index("--user") + 1], "65534:65534")
        self.assertFalse({"-e", "--env", "--env-file", "-v", "--volume", "--privileged", "--pid"} & set(command))
        mounts = [command[i + 1] for i, word in enumerate(command) if word == "--mount"]
        self.assertEqual(len(mounts), 2)
        self.assertTrue(all(mount.endswith(",readonly") for mount in mounts), mounts)

    def test_callers_arguments_stay_behind_the_image(self):
        command = sandbox_mvn.offline_maven(self.app, ["--network=host", "-v", "/:/host"])
        self.assertEqual(command[command.index(sandbox_mvn.IMAGE):][-3:], ["--network=host", "-v", "/:/host"])
        self.assertEqual(command[command.index("--network") + 1], "none")

    def test_the_image_is_pinned_by_digest(self):
        self.assertRegex(sandbox_mvn.IMAGE, r"@sha256:[0-9a-f]{64}$")

    def test_a_missing_app_directory_starts_nothing(self):
        with unittest.mock.patch.object(sandbox_mvn.subprocess, "run") as run:
            with unittest.mock.patch.object(sandbox_mvn.pathlib.Path, "cwd", return_value=self.app):
                self.assertEqual(sandbox_mvn.main(COMPILE), 2)
        run.assert_not_called()

    def test_only_the_fetch_has_network(self):
        command = sandbox_fetch.fetch_command(self.app)
        self.assertEqual(command[command.index("--network") + 1], "bridge")


class TesterLoopUsesTheSandboxTest(unittest.TestCase):
    def run_with_exit(self, code):
        done = subprocess.CompletedProcess([], code, "", "")
        with unittest.mock.patch.object(tester_loop.subprocess, "run", return_value=done) as run:
            tester_loop.run_mvn(ROOT, COMPILE)
        return run.call_args.args[0]

    def test_run_mvn_goes_through_the_sandbox(self):
        self.assertEqual(self.run_with_exit(0), [sys.executable, str(TOOLS / "sandbox_mvn.py"), *COMPILE])

    def test_a_sandbox_that_cannot_start_is_not_reported_as_a_test_result(self):
        with self.assertRaises(tester_loop.ToolError):
            self.run_with_exit(125)


class HostMavenPolicyTest(unittest.TestCase):
    AGENT = {"uses": "anthropics/claude-code-action@v1"}

    def violations(self, *steps):
        return policy.agents_run_maven_only_in_the_sandbox({"x.yml": {"jobs": {"builder": {"steps": list(steps)}}}})

    def test_granting_an_agent_maven_on_the_runner_is_refused(self):
        self.assertTrue(self.violations({"run": 'tools="Read,Bash(mvn:*)"'}))
        self.assertTrue(self.violations({**self.AGENT, "with": {"claude_args": '--allowedTools "Bash(/usr/bin/mvn:*)"'}}))

    def test_the_sandbox_and_a_denial_are_allowed(self):
        self.assertEqual(self.violations(
            {"run": 'tools="Bash(sandbox-mvn:*)"'},
            {**self.AGENT, "with": {"claude_args": '--disallowedTools "Bash(mvn:*)"'}}), [])


class BuildWorkflowTest(unittest.TestCase):
    def setUp(self):
        import yaml
        self.text = (ROOT / ".github/workflows/30-build.yml").read_text(encoding="utf-8")
        self.jobs = yaml.safe_load(self.text)["jobs"]

    def test_every_action_is_pinned_to_a_commit(self):
        refs = re.findall(r"uses:\s*(\S+)", self.text)
        self.assertTrue(refs)
        self.assertEqual([r for r in refs if not r.startswith("./") and not re.search(r"@[0-9a-f]{40}$", r)], [])

    def test_the_builder_installs_the_sandbox_from_the_workflow_commit_before_the_agent(self):
        steps = self.jobs["builder"]["steps"]
        self.assertEqual(steps[0]["with"]["ref"], "${{ github.workflow_sha }}")
        self.assertIn("/usr/local/bin/sandbox-mvn", steps[1]["run"])
        self.assertIn("tools/sandbox_fetch.py", steps[1]["run"])
        self.assertLess(1, next(i for i, s in enumerate(steps) if policy.is_agent_step(s)))

    def test_the_tester_model_comes_from_models_yaml(self):
        self.assertNotIn("azure/gpt-5", self.text)
        self.assertEqual(self.jobs["publish-tests"]["with"]["tester_model"], "${{ needs.prepare.outputs.tester_model }}")


class TesterModelTest(unittest.TestCase):
    def test_reads_the_model_of_the_tester_role(self):
        import yaml
        config = yaml.safe_load((ROOT / "factory/models.yaml").read_text(encoding="utf-8"))
        self.assertEqual(tester_model.tester_model(), config["families"][config["roles"]["tester"]]["model"])


if __name__ == "__main__":
    unittest.main()
