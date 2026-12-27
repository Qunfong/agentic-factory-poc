import contextlib, io, pathlib, subprocess, sys, tempfile, unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import merge_master  # noqa: E402


def block(base, ours, theirs):
    return f"<<<<<<< HEAD\n{ours}||||||| base\n{base}=======\n{theirs}>>>>>>> origin/master\n"


ROW = "| `POST /a` | 201 Created | 400: id blank. 409: taken |\n"
OURS = ROW.replace("id blank", "id blank or too long")
THEIRS = ROW.replace("409: taken", "409: already registered")
BOTH = ROW.replace("id blank", "id blank or too long").replace("409: taken", "409: already registered")
OTHER = "| `GET /b` | 200 OK | none |\n"


class ResolveTest(unittest.TestCase):
    def test_combines_changes_to_different_parts_of_a_row(self):
        text = "title\n" + block(ROW, OURS, THEIRS) + "end\n"
        self.assertEqual(merge_master.resolve(text), "title\n" + BOTH + "end\n")

    def test_combines_neighbouring_rows_changed_by_one_side_each(self):
        text = block(ROW + OTHER, OURS + OTHER, ROW + OTHER.replace("none", "404"))
        self.assertEqual(merge_master.resolve(text), OURS + OTHER.replace("none", "404"))

    def test_same_words_changed_differently_is_left(self):
        self.assertIsNone(merge_master.resolve(block(ROW, OURS, ROW.replace("id blank", "id empty"))))

    def test_two_different_additions_at_the_same_spot_are_left(self):
        ours = ROW.replace("taken |", "taken. 507: full |")
        theirs = ROW.replace("taken |", "taken. 413: large |")
        self.assertIsNone(merge_master.resolve(block(ROW, ours, theirs)))

    def test_text_outside_a_table_is_left(self):
        self.assertIsNone(merge_master.resolve(block("a b c d\n", "x b c d\n", "a b c y\n")))

    def test_two_rows_added_at_the_same_spot_are_left(self):
        self.assertIsNone(merge_master.resolve(block("", ROW, OTHER)))

    def test_rows_for_different_endpoints_are_left(self):
        self.assertIsNone(merge_master.resolve(block(ROW, OURS, OTHER)))


class RunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        self.origin, self.clone = root / "origin", root / "clone"
        self.origin.mkdir()
        self.git(self.origin, "init", "-q", "-b", "master")
        self.identify(self.origin)
        self.commit({"README.md": ROW, "other.txt": "one\n"})
        self.git(self.origin, "branch", "feature")
        self.verified = []

    def git(self, where, *args):
        return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True,
                              encoding="utf-8").stdout

    def identify(self, repo):
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
            self.git(repo, "config", key, value)

    def commit(self, files, branch="master"):
        if self.git(self.origin, "branch", "--list", branch):
            self.git(self.origin, "checkout", "-q", branch)
        for name, text in files.items():
            (self.origin / name).write_text(text, encoding="utf-8", newline="")
        self.git(self.origin, "add", "-A")
        self.git(self.origin, "commit", "-qm", "change")

    def run_tool(self, verify_ok=True):
        self.git(self.origin, "checkout", "-q", "--detach")
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.clone)], check=True)
        self.identify(self.clone)

        def verify(worktree, changed):
            self.verified.append(changed)
            return verify_ok

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = merge_master.run(self.clone, "feature", verify)
        return code, out.getvalue()

    def worktree(self, output):
        return pathlib.Path(output.split("worktree: ")[1].splitlines()[0])

    def test_resolves_commits_verifies_and_prints_push_without_pushing(self):
        self.commit({"README.md": OURS}, "feature")
        self.commit({"README.md": THEIRS})
        before = self.git(self.origin, "rev-parse", "feature")

        code, out = self.run_tool()

        self.assertEqual(code, 0, out)
        worktree = self.worktree(out)
        self.assertEqual((worktree / "README.md").read_text(encoding="utf-8"), BOTH)
        self.assertEqual(len(self.git(worktree, "rev-list", "--parents", "-n", "1", "HEAD").split()), 3)
        self.assertEqual(self.verified, [{"README.md"}])
        self.assertIn(f"git -C '{worktree}' push origin HEAD:feature", out)
        self.assertEqual(self.git(self.origin, "rev-parse", "feature"), before)

    def test_leaves_other_conflicts_to_a_human_and_names_them(self):
        self.commit({"README.md": OURS, "other.txt": "ours\n"}, "feature")
        self.commit({"README.md": THEIRS, "other.txt": "theirs\n"})

        code, out = self.run_tool()

        self.assertEqual(code, 1)
        self.assertIn("left to you: other.txt\n", out)
        self.assertNotIn("push origin", out)
        self.assertEqual(self.verified, [])

    def test_does_not_commit_when_verify_fails(self):
        self.commit({"README.md": OURS}, "feature")
        self.commit({"README.md": THEIRS})

        code, out = self.run_tool(verify_ok=False)

        self.assertEqual(code, 1)
        self.assertNotIn("push origin", out)
        self.assertEqual(self.git(self.worktree(out), "rev-parse", "HEAD"), self.git(self.origin, "rev-parse", "feature"))

    def test_nothing_to_merge(self):
        code, out = self.run_tool()

        self.assertEqual(code, 0)
        self.assertIn("already contains", out)


class ReadmeLinkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name).resolve()
        self.worktree, self.outside = root / "worktree", root / "outside.md"
        self.worktree.mkdir()
        self.conflict = block(ROW, OURS, THEIRS).encode("utf-8")

    def resolve_readme(self):
        out = io.StringIO()
        with mock.patch.object(merge_master, "git") as git, contextlib.redirect_stdout(out):
            merge_master.resolve_readme(self.worktree)
        git.assert_not_called()

    def test_readme_reported_as_a_link_is_neither_written_nor_added(self):
        readme = self.worktree / "README.md"
        readme.write_bytes(self.conflict)
        with mock.patch.object(pathlib.Path, "is_symlink", lambda path: path == readme):
            self.resolve_readme()
        self.assertEqual(readme.read_bytes(), self.conflict)

    def test_readme_linking_outside_the_worktree_leaves_the_target_alone(self):
        self.outside.write_bytes(self.conflict)
        try:
            (self.worktree / "README.md").symlink_to(self.outside)
        except OSError:
            self.skipTest("this account may not create symlinks")
        self.resolve_readme()
        self.assertEqual(self.outside.read_bytes(), self.conflict)


class VerifyCommandsTest(unittest.TestCase):
    def test_maven_runs_only_for_app_or_readme_changes(self):
        self.assertEqual(len(merge_master.verify_commands({"tools/x.py"})), 1)
        for path in ("README.md", "app/pom.xml"):
            self.assertIn("app/pom.xml", merge_master.verify_commands({path})[1])


if __name__ == "__main__":
    unittest.main()
