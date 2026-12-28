import contextlib, io, json, os, pathlib, re, shutil, signal, subprocess, sys, tempfile, unittest, unittest.mock, uuid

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
echo "memory: $(cat /sys/fs/cgroup/memory.max)"
cat README.md
cat /src/app/marker
"""


def linux_docker():
    try:
        done = subprocess.run(["docker", "info", "--format", "{{.OSType}}"], capture_output=True, text=True,
                              timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.stdout.strip() == "linux"


DOWNLOAD_FAILED = re.compile(
    r"Could not transfer (?:artifact|metadata) [^\n]*?"
    r"(?:status(?: code)?: (?:429|5\d\d)\b|Connect(?:ion)? (?:timed out|reset|refused)|Read timed out|"
    r"Temporary failure in name resolution|Unknown host)")


def fetch_dependencies(test, command):
    fetched = subprocess.run(command, capture_output=True, text=True, timeout=240)
    output = fetched.stdout + fetched.stderr
    failure = DOWNLOAD_FAILED.search(output) if fetched.returncode else None
    if failure:
        reason = f"offline build not checked, the Maven repository was unavailable: {failure.group(0)[-200:]}"
        print(f"::warning::{reason}", flush=True)
        test.skipTest(reason)
    test.assertEqual(fetched.returncode, 0, output[-2000:])


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.app = self.root / "app"
        self.app.mkdir()


class DockerRepo(Repo):
    def setUp(self):
        super().setUp()
        if not linux_docker():
            if os.environ.get("GITHUB_ACTIONS") == "true" and sys.platform == "linux":
                self.fail("no Linux docker in CI, so the sandbox tests cannot run")
            self.skipTest("needs Docker with Linux containers")


class OfflineBuildTest(DockerRepo):
    def test_the_fetched_cache_is_enough_for_an_offline_build_under_the_limits(self):
        shutil.copy(ROOT / "app/pom.xml", self.app / "pom.xml")
        for path, source in ((sandbox_fetch.MAIN_FILE, sandbox_fetch.MAIN_SOURCE),
                             (sandbox_fetch.TEST_FILE, sandbox_fetch.TEST_SOURCE),
                             ("app/src/test/java/prime/OtherTest.java",
                              sandbox_fetch.TEST_SOURCE.replace("PrimeTest", "OtherTest"))):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(source)
        broken = self.app / "src/main/java/prime/Broken.java"
        broken.write_text("does not compile")
        fetch_dependencies(self, sandbox_fetch.fetch_command(self.app))
        broken.unlink()
        for goals in (["clean", "verify"], ["test", "-Dtest=OtherTest#primes"]):
            done = subprocess.run(sandbox_mvn.offline_maven(self.app, ["-B", "-q", "-f", "app/pom.xml", *goals]),
                                  capture_output=True, text=True, timeout=240)
            self.assertEqual(done.returncode, 0, (done.stdout + done.stderr)[-2000:])


class PlantedSecretTest(DockerRepo):
    def test_code_in_the_sandbox_sees_no_planted_secret_and_no_network(self):
        secret = f"factory-canary-{uuid.uuid4().hex}"
        (self.app / "marker").write_text("probe-reached-the-end\n")
        (self.root / "README.md").write_text("readme-reached-the-sandbox\n")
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
        self.assertIn("readme-reached-the-sandbox", done.stdout)
        self.assertIn("routes: 0\n", done.stdout)
        self.assertIn(f"memory: {6 * 1024 ** 3}\n", done.stdout)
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

    def test_the_readme_the_project_tests_read_is_mounted_read_only(self):
        (self.root / "README.md").write_text("x")
        (self.root / "secret.txt").write_text("x")
        command = sandbox_mvn.offline_maven(self.app, COMPILE)
        mounts = [command[i + 1] for i, word in enumerate(command) if word == "--mount"]
        self.assertEqual(len(mounts), 3)
        self.assertIn("target=/src/README.md,readonly", " ".join(mounts))
        self.assertNotIn("secret.txt", " ".join(command))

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

    def test_memory_and_writable_storage_are_capped(self):
        command = sandbox_mvn.offline_maven(self.app, COMPILE)
        self.assertEqual(command[command.index("--memory") + 1], command[command.index("--memory-swap") + 1])
        self.assertIn("--read-only", command)
        self.assertIn("size=", command[command.index("--tmpfs") + 1])
        self.assertIn("timeout --kill-after=", sandbox_mvn.COPY_THEN_RUN)

    def test_a_build_past_the_host_deadline_has_its_container_removed(self):
        command = sandbox_mvn.offline_maven(self.app, COMPILE)
        expired = subprocess.TimeoutExpired(command, 1)
        with unittest.mock.patch.object(sandbox_mvn.subprocess, "run", side_effect=[expired, subprocess.CompletedProcess([], 0, "", "")]) as run:
            self.assertEqual(sandbox_mvn.run_with_deadline(command), 124)
        self.assertEqual(run.call_args.args[0],
                         ["docker", "rm", "--force", command[command.index("--name") + 1]])

    def test_the_inner_deadline_fires_before_the_host_ones(self):
        self.assertLess(sandbox_mvn.TIMEOUT_S + sandbox_mvn.KILL_AFTER_S, sandbox_mvn.HOST_DEADLINE_S)
        self.assertLess(sandbox_mvn.HOST_DEADLINE_S + sandbox_mvn.CLEANUP_TIMEOUT_S, tester_loop.MVN_TIMEOUT_S)

    def test_a_cleanup_that_hangs_is_still_reported_as_a_limit(self):
        command = sandbox_mvn.offline_maven(self.app, COMPILE)
        expired = subprocess.TimeoutExpired(command, 1)
        with unittest.mock.patch.object(sandbox_mvn.subprocess, "run", side_effect=[expired, expired]):
            self.assertEqual(sandbox_mvn.run_with_deadline(command), 124)

    def run_past_the_deadline(self, removal):
        command = sandbox_mvn.offline_maven(self.app, COMPILE)
        expired = subprocess.TimeoutExpired(command, 1)
        stderr = io.StringIO()
        with unittest.mock.patch.object(sandbox_mvn.subprocess, "run", side_effect=[expired, removal]), \
                contextlib.redirect_stderr(stderr):
            code = sandbox_mvn.run_with_deadline(command)
        return code, stderr.getvalue()

    def test_a_removal_that_docker_rejects_is_reported(self):
        code, said = self.run_past_the_deadline(subprocess.CompletedProcess([], 1, "", "daemon is not running"))
        self.assertEqual(code, 124)
        self.assertIn("could not be removed", said)

    def test_a_removal_that_cannot_start_is_reported(self):
        code, said = self.run_past_the_deadline(OSError("no docker"))
        self.assertEqual(code, 124)
        self.assertIn("could not be removed", said)

    def test_a_container_that_is_already_gone_is_not_a_failed_removal(self):
        code, said = self.run_past_the_deadline(
            subprocess.CompletedProcess([], 1, "", "Error response from daemon: No such container: x"))
        self.assertEqual(code, 124)
        self.assertNotIn("could not be removed", said)

    def test_a_stopped_wrapper_still_removes_its_container(self):
        command = sandbox_mvn.offline_maven(self.app, COMPILE)
        removed = subprocess.CompletedProcess([], 0, "", "")
        with unittest.mock.patch.object(sandbox_mvn.subprocess, "run", side_effect=[SystemExit(124), removed]) as run, \
                self.assertRaises(SystemExit):
            sandbox_mvn.run_with_deadline(command)
        self.assertEqual(run.call_args.args[0][:3], ["docker", "rm", "--force"])

    def test_a_termination_signal_unwinds_the_wrapper(self):
        with self.assertRaises(SystemExit) as stopped:
            sandbox_mvn.stop_on_signal(signal.SIGTERM, None)
        self.assertEqual(stopped.exception.code, 124)

    def test_only_the_fetch_has_network(self):
        command = sandbox_fetch.fetch_command(self.app)
        self.assertEqual(command[command.index("--network") + 1], "bridge")

class CancellationTest(Repo):
    def test_an_absent_container_after_a_cancellation_is_warned_about(self):
        command = sandbox_mvn.offline_maven(self.app, COMPILE)
        gone = subprocess.CompletedProcess([], 1, "", "Error response from daemon: No such container: x")
        stderr = io.StringIO()
        with unittest.mock.patch.object(sandbox_mvn.subprocess, "run", side_effect=[SystemExit(124), gone]), \
                contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
            sandbox_mvn.run_with_deadline(command)
        self.assertIn("may still be starting", stderr.getvalue())

    def test_a_termination_signal_cannot_abort_the_removal(self):
        command = sandbox_mvn.offline_maven(self.app, COMPILE)
        before = signal.getsignal(signal.SIGTERM)
        during = []

        def run(args, **kwargs):
            if args[1] == "run":
                raise subprocess.TimeoutExpired(args, 1)
            during.append(signal.getsignal(signal.SIGTERM))
            return subprocess.CompletedProcess(args, 0, "", "")

        with unittest.mock.patch.object(sandbox_mvn.subprocess, "run", run), \
                contextlib.redirect_stderr(io.StringIO()):
            sandbox_mvn.run_with_deadline(command)
        self.assertEqual(during, [signal.SIG_IGN])
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)

    def test_the_gone_message_inside_another_error_is_still_a_failed_removal(self):
        other = subprocess.CompletedProcess([], 1, "", "permission denied while handling 'No such container' lookup")
        with unittest.mock.patch.object(sandbox_mvn.subprocess, "run", return_value=other), \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            sandbox_mvn.remove_or_report(sandbox_mvn.offline_maven(self.app, COMPILE))
        self.assertIn("could not be removed", stderr.getvalue())

    def test_the_output_readers_are_joined_even_when_the_process_cannot_be_stopped(self):
        stuck = tester_loop.ToolError("stuck")
        real_drained, joined = tester_loop.drained, []
        started = []
        real_popen = subprocess.Popen

        def popen(*args, **kwargs):
            started.append(real_popen(*args, **kwargs))
            return started[-1]

        def cannot_stop(proc):
            proc.kill()
            proc.wait()
            raise stuck

        with unittest.mock.patch.object(tester_loop.subprocess, "Popen", popen), \
                unittest.mock.patch.object(tester_loop, "stop_tree", cannot_stop), \
                unittest.mock.patch.object(tester_loop, "drained",
                                           lambda readers: joined.append(real_drained(readers))), \
                self.assertRaises(tester_loop.ToolError):
            tester_loop.run_keeping_tail([sys.executable, "-c", "import time; time.sleep(60)"], ROOT,
                                         dict(os.environ), 1)
        self.assertEqual(joined, [True])


THROTTLED = ("[ERROR] Plugin org.apache.maven.plugins:maven-clean-plugin:3.4.0 or one of its dependencies could not "
             "be resolved: Could not transfer artifact org.apache.maven.plugins:maven-clean-plugin:pom:3.4.0 from/to "
             "central (https://repo.maven.apache.org/maven2): status code: 429, reason phrase: Too Many Requests (429)")


class DependencyDownloadTest(unittest.TestCase):
    def fetch(self, code, output):
        done = subprocess.CompletedProcess([], code, output, "")
        stdout = io.StringIO()
        with unittest.mock.patch.object(subprocess, "run", return_value=done), contextlib.redirect_stdout(stdout):
            try:
                fetch_dependencies(self, ["docker"])
            except unittest.SkipTest as skipped:
                return str(skipped), stdout.getvalue()
        return None, stdout.getvalue()

    def test_an_unavailable_repository_skips_with_a_visible_warning(self):
        for output in (THROTTLED, THROTTLED.replace("429, reason phrase: Too Many Requests (429)", "503"),
                       "Could not transfer artifact a:b:pom:1 from/to central (x): Connect timed out"):
            with self.subTest(output=output[-60:]):
                skipped, said = self.fetch(1, output)
                self.assertIn("offline build not checked", skipped)
                self.assertTrue(said.startswith("::warning::"), said)

    def test_any_other_fetch_failure_still_fails(self):
        for output in ("[ERROR] COMPILATION ERROR", THROTTLED.replace("429", "404"),
                       "Tests failed: expected status code: 503"):
            with self.subTest(output=output[-60:]), self.assertRaises(AssertionError):
                self.fetch(1, output)

    def test_a_successful_fetch_goes_on(self):
        self.assertEqual(self.fetch(0, ""), (None, ""))



class TesterLoopUsesTheSandboxTest(unittest.TestCase):
    def run_with_exit(self, code):
        done = subprocess.CompletedProcess([], code, "", "")
        with unittest.mock.patch.object(tester_loop, "run_keeping_tail", return_value=done) as run:
            tester_loop.run_mvn(ROOT, COMPILE)
        return run.call_args.args[0]

    def test_run_mvn_goes_through_the_installed_sandbox(self):
        self.assertEqual(self.run_with_exit(0), [str(tester_loop.SANDBOX), *COMPILE])

    def test_the_wrapper_is_the_one_the_workflow_installs_outside_any_checkout(self):
        self.assertEqual(tester_loop.SANDBOX.as_posix(), "/usr/local/bin/sandbox-mvn")
        self.assertFalse(tester_loop.SANDBOX.resolve().is_relative_to(ROOT.resolve()))

    def test_a_wrapper_that_resolves_inside_the_checkout_is_never_started(self):
        inside = TOOLS / "sandbox_mvn.py"
        with unittest.mock.patch.object(tester_loop, "SANDBOX", inside), \
                unittest.mock.patch.object(tester_loop, "run_keeping_tail") as run, \
                self.assertRaisesRegex(tester_loop.ToolError, "inside the checkout"):
            tester_loop.run_mvn(ROOT, COMPILE)
        run.assert_not_called()

    def test_a_missing_wrapper_is_not_reported_as_a_test_result(self):
        with unittest.mock.patch.object(tester_loop, "SANDBOX", ROOT.parent / "no-such-sandbox"), \
                self.assertRaisesRegex(tester_loop.ToolError, "could not start"):
            tester_loop.run_mvn(ROOT, COMPILE)

    def test_a_sandbox_that_cannot_start_or_hits_a_limit_is_not_reported_as_a_test_result(self):
        for code in (124, 125, 137):
            with self.subTest(code=code), self.assertRaises(tester_loop.ToolError):
                self.run_with_exit(code)


class OutputTailTest(unittest.TestCase):
    def run_python(self, code, timeout=60):
        return tester_loop.run_keeping_tail([sys.executable, "-c", code], ROOT, dict(os.environ), timeout)

    def test_only_the_end_of_each_stream_is_kept(self):
        done = self.run_python("import sys\n"
                               "for stream, end in ((sys.stdout, 'out-end'), (sys.stderr, 'err-end')):\n"
                               "    stream.write('x' * 2_000_000 + end)\n"
                               "sys.exit(3)")
        self.assertEqual(done.returncode, 3)
        for text, end in ((done.stdout, "out-end"), (done.stderr, "err-end")):
            self.assertEqual(len(text), tester_loop.OUTPUT_TAIL_CHARS)
            self.assertTrue(text.endswith(end))

    def test_the_buffer_never_grows_past_its_bound(self):
        sizes = []

        class Recording(bytearray):
            def __delitem__(self, key):
                super().__delitem__(key)
                sizes.append(len(self))

        tester_loop.keep_tail(io.BytesIO(b"x" * 1_000_000), Recording())
        self.assertEqual(max(sizes), tester_loop.OUTPUT_TAIL_BYTES)

    def test_a_process_past_the_timeout_is_stopped(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_python("import time; time.sleep(60)", timeout=1)


class StoppingTheSandboxTest(unittest.TestCase):
    def stop(self, waits):
        proc = unittest.mock.Mock()
        proc.wait.side_effect = waits
        with unittest.mock.patch.object(tester_loop, "signal_tree") as sent:
            tester_loop.stop_tree(proc)
        return proc, [call.args[1] for call in sent.call_args_list]

    def test_the_wrapper_is_asked_to_stop_before_it_is_killed(self):
        proc, sent = self.stop([0, 0])
        self.assertEqual(sent, [signal.SIGTERM, tester_loop.KILL_SIGNAL])
        self.assertGreater(proc.wait.call_args_list[0].args[0], sandbox_mvn.CLEANUP_TIMEOUT_S)

    def test_no_wait_is_unbounded(self):
        expired = subprocess.TimeoutExpired([], 1)
        proc = unittest.mock.Mock()
        proc.wait.side_effect = [expired, expired]
        with unittest.mock.patch.object(tester_loop, "signal_tree"), \
                self.assertRaisesRegex(tester_loop.ToolError, "could not be stopped"):
            tester_loop.stop_tree(proc)
        self.assertTrue(all(call.args[0] > 0 for call in proc.wait.call_args_list))

    @unittest.skipUnless(hasattr(os, "killpg"), "needs POSIX process groups")
    def test_a_timed_out_process_gets_to_clean_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = pathlib.Path(tmp) / "cleaned"
            code = ("import pathlib, signal, sys, time\n"
                    "def clean(*_):\n"
                    f"    pathlib.Path({str(marker)!r}).write_text('yes')\n"
                    "    sys.exit(0)\n"
                    "signal.signal(signal.SIGTERM, clean)\n"
                    "time.sleep(60)")
            with self.assertRaises(subprocess.TimeoutExpired):
                tester_loop.run_keeping_tail([sys.executable, "-c", code], ROOT, dict(os.environ), 2)
            self.assertTrue(marker.exists())

    def test_output_that_never_closes_is_not_reported_as_a_result(self):
        code = ("import subprocess, sys\n"
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(10)'])")
        with unittest.mock.patch.object(tester_loop, "DRAIN_TIMEOUT_S", 1), \
                self.assertRaisesRegex(tester_loop.ToolError, "did not close"):
            tester_loop.run_keeping_tail([sys.executable, "-c", code], ROOT, dict(os.environ), 30)


class ShellGrantPolicyTest(unittest.TestCase):
    AGENT = {"uses": "anthropics/claude-code-action@v1"}

    def violations(self, *steps):
        return policy.agents_get_no_shell_but_the_sandbox({"x.yml": {"jobs": {"builder": {"steps": list(steps)}}}})

    def claude(self, args):
        return {**self.AGENT, "with": {"claude_args": args}}

    def test_any_other_shell_grant_is_refused(self):
        for grant in ("Bash(mvn:*)", "Bash(./mvnw:*)", "Bash(mvnDebug:*)", "Bash(/usr/bin/mvn:*)", "Bash(git diff:*)",
                      "Bash(git status)", "Bash(sh:*)", "Bash(*)", "Bash"):
            with self.subTest(grant=grant):
                self.assertTrue(self.violations({"run": f'tools="Read,{grant}"'}))
                self.assertTrue(self.violations(self.claude(f'--allowedTools "Read,{grant}" --disallowedTools "x"')))
        self.assertTrue(self.violations(self.claude("--allowedTools Bash")))
        self.assertTrue(self.violations(self.claude("--dangerously-skip-permissions")))
        self.assertTrue(self.violations(self.claude("--permission-mode bypassPermissions")))
        self.assertTrue(self.violations({**self.AGENT, "with": {"settings": '{"permissions":{"allow":["Bash"]}}'}}))

    def test_the_sandbox_and_a_denial_are_allowed(self):
        self.assertEqual(self.violations(
            {"run": 'tools="Read,Bash(sandbox-mvn:*)"'},
            self.claude('--allowedTools "Read,Bash(sandbox-mvn:*)" --disallowedTools "Bash(git:*),Bash"')), [])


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

    def test_the_tester_installs_the_sandbox_from_the_workflow_commit_before_the_branch_checkout(self):
        steps = self.jobs["tester"]["steps"]
        self.assertEqual(steps[0]["with"]["ref"], "${{ github.workflow_sha }}")
        self.assertIn("sudo -n install -m 755 tools/sandbox_mvn.py /usr/local/bin/sandbox-mvn", steps[1]["run"])
        self.assertEqual(steps[2]["with"]["ref"], "${{ needs.prepare.outputs.base_sha }}")

    def test_both_agent_jobs_fetch_from_the_workflow_commit(self):
        for job in ("tester", "builder"):
            steps = self.jobs[job]["steps"]
            self.assertEqual(steps[0]["with"]["ref"], "${{ github.workflow_sha }}", job)
            self.assertIn("tools/sandbox_fetch.py", steps[1]["run"], job)

    def test_the_tester_model_comes_from_models_yaml(self):
        self.assertNotIn("azure/gpt-5", self.text)
        self.assertEqual(self.jobs["publish-tests"]["with"]["tester_model"], "${{ needs.prepare.outputs.tester_model }}")


class ClaudeAgentShellTest(unittest.TestCase):
    def claude_steps(self):
        import yaml
        for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
            for job_id, job in (yaml.safe_load(path.read_text(encoding="utf-8")).get("jobs") or {}).items():
                for step in job.get("steps") or []:
                    if str(step.get("uses", "")).startswith("anthropics/claude-code-action@"):
                        yield f"{path.name}:{job_id}", step["with"]["claude_args"]

    def test_the_writers_that_need_no_shell_are_denied_the_whole_tool(self):
        writers = {name: args for name, args in self.claude_steps() if not name.startswith("30-build.yml")}
        self.assertEqual(len(writers), 2)
        for name, args in writers.items():
            with self.subTest(name):
                self.assertIn("Bash", args.partition('--disallowedTools "')[2].partition('"')[0].split(","))

    def test_every_claude_agent_is_denied_every_shell_grant_of_the_project_settings(self):
        settings = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
        granted = [re.split(r"[ :)]", g[len("Bash("):])[0] for g in settings["permissions"]["allow"]
                   if g.startswith("Bash(")]
        found = list(self.claude_steps())
        self.assertEqual({name.split(":")[0] for name, _ in found}, {"08-design.yml", "10-spec.yml", "30-build.yml"})
        for name, args in found:
            with self.subTest(name):
                denied = set(re.findall(r"Bash\((\S+?):\*\)", args.partition("--disallowedTools")[2]))
                self.assertEqual(sorted(set(granted) - denied), [])
                self.assertLessEqual({"git", "gh", "mvn"}, denied)


class TesterModelTest(unittest.TestCase):
    def test_reads_the_model_of_the_tester_role(self):
        import yaml
        config = yaml.safe_load((ROOT / "factory/models.yaml").read_text(encoding="utf-8"))
        self.assertEqual(tester_model.tester_model(), config["families"][config["roles"]["tester"]]["model"])

    def test_an_unknown_family_fails_with_one_error_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            (pathlib.Path(tmp) / "factory").mkdir()
            (pathlib.Path(tmp) / "factory/models.yaml").write_text(
                "families:\n  openai:\n    model: m\nroles:\n  tester: gpt\n")
            with self.assertRaisesRegex(SystemExit, "^::error::.*'gpt'"):
                tester_model.main(pathlib.Path(tmp))


if __name__ == "__main__":
    unittest.main()
