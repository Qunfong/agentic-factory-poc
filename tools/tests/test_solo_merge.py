import contextlib, io, os, pathlib, subprocess, sys, tempfile, unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import check_merge_records as records  # noqa: E402
import solo_merge  # noqa: E402

HEAD = "a" * 40
NEW_HEAD = "b" * 40
ME = "maintainer"


def review_body(commit=HEAD, reviewers=("openai", "deepseek"), findings=(), rejected=()):
    rows = "".join(f"| reviewer | {r} | `m` | ok | 1 | 1/1 | 1 |\n" for r in reviewers)
    open_lines = "".join(f"**#{i} · {severity} · `f:1` · x**\n" for i, severity in findings)
    hidden = "".join(f"**#{i} · blocker · `f:1` · x**\n" for i in rejected)
    return (f"<!-- factory-ai-review -->\n{rows}#### Strong\n{open_lines}<details>\n{hidden}</details>\n"
            f"<sub>commit {commit[:12]} · run 1</sub>")


class FakeGitHub:
    def __init__(self, tier="amber", bot=True, author="app/bot", behind=False, required="SUCCESS",
                 pushed=(ME,), body=None, review_author="github-actions[bot]"):
        self.facts = {"state": "OPEN", "isDraft": False, "isCrossRepository": False, "baseRefName": "master",
                      "headRefOid": HEAD, "author": {"login": author, "is_bot": bot},
                      "statusCheckRollup": [{"name": "required", "conclusion": required}]}
        self.tier_name, self.is_behind, self.pushed = tier, behind, set(pushed)
        self.body, self.review_author = body if body is not None else review_body(), review_author
        self.actions = []
        self.head_after_update, self.tier_after_update = NEW_HEAD, tier

    def me(self):
        return ME

    def pr(self, number):
        return self.facts

    def tier(self, number):
        return self.tier_name

    def behind(self, head):
        return self.is_behind

    def commit_logins(self, number):
        return self.pushed

    def comments(self, number):
        return [{"user": {"login": self.review_author}, "body": self.body}]

    def covers(self, head, reviewed):
        return head.startswith(reviewed) or head == NEW_HEAD

    def update_branch(self, number):
        self.actions.append("update")
        self.facts = {**self.facts, "headRefOid": self.head_after_update}
        self.tier_name = self.tier_after_update

    def comment(self, number, body):
        self.actions.append("comment")
        self.record = body

    def merge(self, number, head):
        self.actions.append(f"merge {head[:1]}")


class SoloMergeTest(unittest.TestCase):
    def merge(self, github, *extra, typed="7"):
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with contextlib.redirect_stdout(out):
            code = solo_merge.main(["7", "--reason", "fixed the test", *extra], github=github, confirm=lambda _: typed)
        out.seek(0)
        return code, out.read()

    def assert_refused(self, github, why, *extra, **kwargs):
        code, out = self.merge(github, *extra, **kwargs)
        self.assertEqual(code, 1, out)
        self.assertIn(why, out)
        self.assertEqual(github.actions, [])

    def test_refusals_the_status_tool_reads_are_typed(self):
        with self.assertRaises(solo_merge.NoExceptionNeeded):
            solo_merge.assess(FakeGitHub(pushed=()), 7, {})
        with self.assertRaises(solo_merge.SomeoneElsesWork):
            solo_merge.assess(FakeGitHub(bot=False, author="stranger"), 7, {})
        github = FakeGitHub(body=review_body(findings=[(2, "major")]))
        refusals = solo_merge.assess(github, 7, {})[5]
        self.assertEqual([True], [isinstance(r, solo_merge.OpenFinding) for r in refusals])

    def test_a_ready_pr_is_recorded_then_merged(self):
        github = FakeGitHub()
        self.assertEqual(self.merge(github)[0], 0)
        self.assertEqual(github.actions, ["comment", "merge a"])
        found = list(records.records_in([{"user": {"login": ME}, "body": github.record}], ME))
        self.assertEqual((found[0]["head"], found[0]["class"]), (HEAD, solo_merge.AGENT_PR))

    def test_a_behind_branch_is_updated_and_the_new_head_is_recorded_and_merged(self):
        github = FakeGitHub(behind=True)
        self.assertEqual(self.merge(github)[0], 0)
        self.assertEqual(github.actions, ["update", "comment", "merge b"])
        self.assertIn(NEW_HEAD, github.record)

    def test_a_push_while_waiting_is_not_merged_unreviewed(self):
        github = FakeGitHub(behind=True)
        github.head_after_update = "c" * 40
        code, out = self.merge(github)
        self.assertEqual((code, github.actions), (1, ["update"]), out)
        self.assertIn("not for head cccccccccccc", out)

    def test_a_tier_change_while_waiting_is_refused(self):
        github = FakeGitHub(tier="green", bot=False, author=ME, behind=True)
        github.head_after_update, github.tier_after_update = "c" * 40, "red"
        code, out = self.merge(github)
        self.assertEqual((code, github.actions), (1, ["update"]), out)
        self.assertIn("tier changed from green to red", out)

    def test_dry_run_changes_nothing(self):
        github = FakeGitHub(behind=True)
        self.assertEqual(self.merge(github, "--dry-run")[0], 0)
        self.assertEqual(github.actions, [])

    def test_red_required_check_is_refused(self):
        self.assert_refused(FakeGitHub(required="FAILURE"), "not green")

    def test_a_stale_review_is_refused(self):
        self.assert_refused(FakeGitHub(body=review_body(commit="c" * 40)), "not for head")

    def test_one_reviewer_is_not_enough(self):
        self.assert_refused(FakeGitHub(body=review_body(reviewers=("openai",))), "incomplete")

    def test_a_review_comment_from_someone_else_does_not_count(self):
        self.assert_refused(FakeGitHub(review_author="stranger"), "no AI review")

    def test_open_findings_need_a_reason_and_rejected_ones_do_not(self):
        body = review_body(findings=[(3, "major"), (4, "minor")], rejected=[9])
        self.assert_refused(FakeGitHub(body=body), "--accept 3=REASON")
        github = FakeGitHub(body=body)
        self.assertEqual(self.merge(github, "--accept", "3=false positive")[0], 0)
        self.assertIn("#3: false positive", github.record)

    def test_red_tier_needs_the_pr_number_typed(self):
        self.assert_refused(FakeGitHub(tier="red"), "confirmation", typed="y")
        self.assertEqual(self.merge(FakeGitHub(tier="red"))[0], 0)

    def test_an_untouched_agent_pr_gets_no_exception(self):
        self.assert_refused(FakeGitHub(pushed=()), "approve it and merge normally")

    def test_someone_elses_pr_gets_no_exception(self):
        self.assert_refused(FakeGitHub(bot=False, author="stranger"), "normal review")

    def test_docs_only_needs_no_ai_review(self):
        github = FakeGitHub(tier="green", bot=False, author=ME, review_author="stranger")
        self.assertEqual(self.merge(github)[0], 0)


def api_for(merger="maintainer", reviews=(), comments=(), pulls=True):
    answers = {
        "commits/c/pulls": [{"number": 1, "merge_commit_sha": "c"}] if pulls else [],
        "pulls/1": {"merged_by": {"login": merger}, "user": {"login": "author"}, "head": {"sha": HEAD}},
        "pulls/1/reviews": list(reviews),
        "issues/1/comments": list(comments),
    }
    return answers.__getitem__


def approval_by(login, association="OWNER", commit=HEAD):
    return {"user": {"login": login}, "state": "APPROVED", "author_association": association, "commit_id": commit}


def record_by(login, head=HEAD):
    return {"user": {"login": login}, "body": records.record_marker({"head": head, "reason": "a --> b"})}


class MergeRecordTest(unittest.TestCase):
    def problem(self, **kwargs):
        return records.problem_with("c", api_for(**kwargs), "factory[bot]")

    def test_an_approval_by_another_person_the_bot_merge_or_a_record_pass(self):
        self.assertIsNone(self.problem(reviews=[approval_by("maintainer")]))
        self.assertIsNone(self.problem(merger="factory[bot]"))
        self.assertIsNone(self.problem(comments=[record_by("maintainer")]))

    def test_a_bypass_without_a_record_fails(self):
        self.assertIn("without an approval", self.problem())

    def test_the_failure_names_a_repair_that_the_check_then_accepts(self):
        message = self.problem()
        self.assertIn("PR #1 ", message)
        self.assertIn("maintainer posts this comment on PR #1", message)
        self.assertIn("re-run", message)
        body = records.RECORD_RE.search(message).group(0)
        self.assertIsNone(self.problem(comments=[{"user": {"login": "maintainer"}, "body": body}]))

    def test_an_approval_that_could_not_satisfy_the_ruleset_does_not_count(self):
        for review in (approval_by("stranger", association="NONE"),
                       approval_by("passer-by", association="CONTRIBUTOR"),
                       approval_by("maintainer", commit=NEW_HEAD),
                       approval_by("author")):
            self.assertIsNotNone(self.problem(reviews=[review]), review)

    def test_a_later_change_request_cancels_the_approval(self):
        rejected = {**approval_by("maintainer"), "state": "CHANGES_REQUESTED"}
        self.assertIsNotNone(self.problem(reviews=[approval_by("maintainer"), rejected]))

    def test_a_record_for_another_head_or_from_someone_else_fails(self):
        self.assertIsNotNone(self.problem(comments=[record_by("maintainer", head=NEW_HEAD)]))
        self.assertIsNotNone(self.problem(comments=[record_by("stranger")]))

    def test_a_commit_without_a_pull_request_fails(self):
        self.assertEqual(self.problem(pulls=False), "no pull request")


class CoversTest(unittest.TestCase):
    def setUp(self):
        old = os.getcwd()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, old)
        os.chdir(tmp.name)
        self.git("init", "-q", "-b", "master")
        self.commit("a.txt", "one")
        self.git("checkout", "-q", "-b", "feature")
        self.reviewed = self.commit("b.txt", "feature")
        self.git("checkout", "-q", "master")
        self.commit("c.txt", "base moved")
        self.git("update-ref", "refs/remotes/origin/master", "master")
        self.git("checkout", "-q", "feature")
        self.git("merge", "-q", "--no-edit", "master")
        self.github = solo_merge.GitHub("o/r")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                              capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, name, text):
        pathlib.Path(name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "-m", name)
        return self.git("rev-parse", "HEAD")

    def covers_head(self):
        return self.github.covers(self.git("rev-parse", "HEAD"), self.reviewed[:12])

    def test_a_clean_merge_of_the_base_keeps_the_review(self):
        self.assertTrue(self.covers_head())

    def test_a_change_after_the_review_does_not(self):
        self.commit("d.txt", "new work")
        self.assertFalse(self.covers_head())

    def test_a_merge_that_slips_in_a_change_does_not(self):
        pathlib.Path("b.txt").write_text("changed inside the merge")
        self.git("add", "b.txt")
        self.git("commit", "-q", "--amend", "--no-edit")
        self.assertFalse(self.covers_head())

if __name__ == "__main__":
    unittest.main()
