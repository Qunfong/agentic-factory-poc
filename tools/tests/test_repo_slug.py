import contextlib, importlib, io, os, pathlib, subprocess, sys, tempfile, unittest, unittest.mock

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import repo_slug  # noqa: E402
import solo_merge  # noqa: E402
import write_scenarios  # noqa: E402


class FromUrlTest(unittest.TestCase):
    def test_github_remote_forms_give_the_slug(self):
        for url in ("https://github.com/acme/factory.git\n", "https://github.com/acme/factory",
                    "https://token@github.com/acme/factory.git", "git@github.com:acme/factory.git",
                    "ssh://git@github.com/acme/factory.git", "ssh://git@ssh.github.com:443/acme/factory.git"):
            with self.subTest(url=url):
                self.assertEqual(repo_slug.from_url(url), "acme/factory")

    def test_a_dot_in_the_name_is_kept(self):
        self.assertEqual(repo_slug.from_url("git@github.com:acme/factory.io.git"), "acme/factory.io")

    def test_other_hosts_and_local_paths_give_nothing(self):
        for url in ("", "https://gitlab.com/acme/factory.git", "https://notgithub.com/acme/factory",
                    "https://example.com/github.com/acme/factory", "/srv/git/factory.git",
                    "https://evil.example/x@github.com/acme/factory", "/srv//github.com/acme/factory",
                    "https://evil.example/a//github.com/acme/factory.git"):
            with self.subTest(url=url):
                self.assertEqual(repo_slug.from_url(url), "")


class DefaultRepoTest(unittest.TestCase):
    def checkout(self, url=None):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        subprocess.run(["git", "init", "-q", directory.name], check=True)
        if url:
            subprocess.run(["git", "-C", directory.name, "remote", "add", "origin", url], check=True)
        return pathlib.Path(directory.name)

    def test_the_environment_wins_over_the_remote(self):
        with unittest.mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "env/repo"}):
            self.assertEqual(repo_slug.default_repo(self.checkout("git@github.com:acme/factory.git")), "env/repo")

    def test_the_origin_remote_is_used_without_the_environment(self):
        with unittest.mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": ""}):
            self.assertEqual(repo_slug.default_repo(self.checkout("git@github.com:acme/factory.git")), "acme/factory")

    def test_no_environment_and_no_remote_gives_nothing(self):
        with unittest.mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": ""}):
            self.assertEqual(repo_slug.default_repo(self.checkout()), "")


class LazyDefaultRepoTest(unittest.TestCase):
    def resolved(self, main, argv):
        with unittest.mock.patch.object(repo_slug, "default_repo", return_value="acme/factory") as resolve:
            with contextlib.redirect_stderr(io.StringIO()):
                with unittest.mock.patch.object(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="utf-8")):
                    main(argv)
        return resolve.call_count

    def test_importing_solo_merge_resolves_nothing(self):
        self.addCleanup(importlib.reload, solo_merge)
        with unittest.mock.patch.object(repo_slug, "default_repo") as resolve:
            importlib.reload(solo_merge)
        resolve.assert_not_called()

    def test_solo_merge_resolves_only_without_the_flag(self):
        with unittest.mock.patch.object(solo_merge, "run"), unittest.mock.patch.object(solo_merge, "GitHub") as github:
            self.assertEqual(self.resolved(solo_merge.main, ["7", "--reason", "x", "--repo", "given/repo"]), 0)
            self.assertEqual(self.resolved(solo_merge.main, ["7", "--reason", "x"]), 1)
        self.assertEqual([call.args for call in github.call_args_list], [("given/repo",), ("acme/factory",)])

    def test_write_scenarios_resolves_only_without_the_flag(self):
        with unittest.mock.patch.object(write_scenarios, "write") as write:
            self.assertEqual(self.resolved(write_scenarios.main, ["7", "--repo-dir", "x", "--repo", "given/repo"]), 0)
            self.assertEqual(self.resolved(write_scenarios.main, ["7", "--repo-dir", "x"]), 1)
        self.assertEqual([call.args[0].repo for call in write.call_args_list], ["given/repo", "acme/factory"])


class NoRepoTest(unittest.TestCase):
    def run_without_repo(self, main, argv):
        err = io.StringIO()
        with unittest.mock.patch.object(repo_slug, "default_repo", return_value=""):
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stopped:
                main(argv)
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn("--repo", err.getvalue())

    def test_solo_merge_asks_for_the_repo(self):
        with unittest.mock.patch.object(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="utf-8")):
            self.run_without_repo(solo_merge.main, ["7", "--reason", "x"])

    def test_write_scenarios_asks_for_the_repo(self):
        self.run_without_repo(write_scenarios.main, ["7", "--repo-dir", "x"])


if __name__ == "__main__":
    unittest.main()
