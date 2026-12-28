import contextlib, io, pathlib, sys, unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import factory_status as status  # noqa: E402
import solo_merge  # noqa: E402

HEAD = "a" * 40
ME = "maintainer"


def review_body(commit=HEAD, findings=()):
    rows = "".join(f"| reviewer | {r} | `m` | ok | 1 | 1/1 | 1 |\n" for r in ("openai", "deepseek"))
    open_lines = "".join(f"**#{i} · major · `f:1` · x**\n" for i in findings)
    return f"<!-- factory-ai-review -->\n{rows}{open_lines}<details></details>\n<sub>commit {commit[:12]} · run 1</sub>"


def pull(number=5, branch="wi-9", author="app/bot", draft=False, source="o/r"):
    return {"number": number, "title": f"title {number}", "draft": draft,
            "head": {"ref": branch, "repo": {"full_name": source}},
            "user": {"login": author}}


def issue(number, *labels, body="", title="t"):
    return {"number": number, "title": title, "body": body, "labels": [{"name": n} for n in labels]}


class FakeGitHub:
    repo = "o/r"

    def __init__(self, pulls=(), issues=(), runs=(), waiting=(), tier="amber", bot=True, author="app/bot",
                 behind=False, required="SUCCESS", pushed=(), body=None, reviews=()):
        self.pulls, self.issues, self.runs, self.waiting = list(pulls), list(issues), list(runs), list(waiting)
        self.facts = {"state": "OPEN", "isDraft": False, "isCrossRepository": False, "baseRefName": "master",
                      "headRefOid": HEAD, "author": {"login": author, "is_bot": bot},
                      "statusCheckRollup": [{"name": "required", "conclusion": required}]}
        self.tier_name, self.is_behind, self.pushed, self.reviews = tier, behind, set(pushed), list(reviews)
        self.body = review_body() if body is None else body

    def page_of(self, runs, path):
        number = int(path.rsplit("page=", 1)[1])
        return {"workflow_runs": runs[(number - 1) * 100:number * 100]}

    def get(self, path):
        if path.startswith("actions/workflows/"):
            return self.page_of(self.runs, path)
        if path.startswith("actions/runs?status=waiting"):
            return self.page_of(self.waiting, path)
        return [{"environment": {"name": "production", "id": 77}, "current_user_can_approve": True}]

    def pages(self, path):
        if path.startswith("pulls?"):
            return self.pulls
        return self.reviews if path.endswith("/reviews") else self.issues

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
        return [{"user": {"login": "github-actions[bot]"}, "body": self.body}]

    def covers(self, head, reviewed):
        return head.startswith(reviewed)


def only(**facts):
    items = status.collect(FakeGitHub(pulls=[pull()], **facts))
    assert len(items) == 1
    return items[0]


class PullRequestStepTest(unittest.TestCase):
    def test_agent_pr_not_pushed_by_me_is_approved_and_merged(self):
        command = only().command
        self.assertIn(f"repos/o/r/pulls/5/reviews -f commit_id={HEAD} -f event=APPROVE; if ($?) {{", command)
        self.assertIn(f"--match-head-commit {HEAD}", command)

    def test_approved_agent_pr_only_needs_the_merge(self):
        approval = {"user": {"login": ME}, "state": "APPROVED", "author_association": "OWNER", "commit_id": HEAD}
        self.assertTrue(only(reviews=[approval]).command.startswith("gh pr merge 5 "))

    def test_agent_pr_with_red_check_shows_the_checks(self):
        self.assertEqual("gh pr checks 5 -R o/r", only(required="FAILURE").command)

    def test_behind_agent_pr_goes_through_solo_merge(self):
        self.assertTrue(only(behind=True).command.startswith("python tools/solo_merge.py 5 --reason "))

    def test_agent_pr_i_pushed_to_goes_through_solo_merge(self):
        self.assertIn("solo_merge.py 5", only(pushed=[ME]).command)

    def test_open_findings_are_passed_as_empty_accepts(self):
        item = only(pushed=[ME], body=review_body(findings=[2]))
        self.assertTrue(item.command.endswith('--accept "2=" --repo o/r'))
        with self.assertRaises(solo_merge.Refused):
            solo_merge.parse_accepted(["2="])

    def test_behind_pr_with_stale_review_is_updated_first(self):
        item = only(behind=True, body=review_body(commit="c" * 40))
        self.assertEqual("gh pr update-branch 5 -R o/r", item.command)

    def test_stale_review_on_current_branch_shows_the_checks(self):
        item = only(pushed=[ME], body=review_body(commit="c" * 40))
        self.assertEqual("gh pr checks 5 -R o/r", item.command)

    def test_someone_elses_behind_pr_is_updated(self):
        item = only(bot=False, author="stranger", behind=True)
        self.assertEqual("gh pr update-branch 5 -R o/r", item.command)

    def test_solo_merge_command_always_names_the_repo(self):
        self.assertTrue(only(pushed=[ME]).command.endswith(" --repo o/r"))
        with mock.patch.object(status.repo_slug, "default_repo", return_value="own/repo"):
            self.assertTrue(status.solo_command("own/repo", 5).endswith(" --repo own/repo"))

    def test_a_moved_head_prints_no_approval_or_merge(self):
        github = FakeGitHub(pulls=[pull()])
        reads = iter([github.facts, github.facts, {**github.facts, "headRefOid": "b" * 40}])
        github.pr = lambda number: next(reads)
        self.assertEqual("python tools/factory_status.py --repo o/r", status.collect(github)[0].command)

    def test_a_retargeted_pr_prints_no_approval_or_merge(self):
        github = FakeGitHub(pulls=[pull()])
        reads = iter([github.facts, github.facts, {**github.facts, "baseRefName": "other"}])
        github.pr = lambda number: next(reads)
        self.assertEqual("python tools/factory_status.py --repo o/r", status.collect(github)[0].command)

    def refused_with(self, refusal, **facts):
        with mock.patch.object(solo_merge, "assess", side_effect=refusal):
            return only(**facts).command

    def test_the_next_step_does_not_depend_on_refusal_wording(self):
        self.assertIn("-f event=APPROVE", self.refused_with(solo_merge.NoExceptionNeeded("reworded")))
        self.assertEqual("gh pr update-branch 5 -R o/r",
                         self.refused_with(solo_merge.SomeoneElsesWork("reworded"), behind=True))
        self.assertEqual("gh pr view 5 -R o/r --web", self.refused_with(solo_merge.SomeoneElsesWork("reworded")))
        assessed = (None, ME, "amber", solo_merge.AGENT_PR, False, [solo_merge.OpenFinding("reworded")], [])
        with mock.patch.object(solo_merge, "assess", return_value=assessed):
            self.assertIn("solo_merge.py 5", only().command)

    def test_drafts_do_not_wait(self):
        self.assertEqual([], status.collect(FakeGitHub(pulls=[pull(draft=True)])))


class ReleaseTest(unittest.TestCase):
    def run_of(self, number, conclusion):
        return {"id": number, "conclusion": conclusion, "head_sha": HEAD}

    def test_only_failures_after_the_last_success_count(self):
        runs = [self.run_of(3, None), self.run_of(2, "failure"), self.run_of(1, "success"), self.run_of(0, "failure")]
        self.assertEqual([2], [i.number for i in status.collect(FakeGitHub(runs=runs))])

    def test_waiting_production_prints_the_approval_call(self):
        item = status.collect(FakeGitHub(waiting=[{"id": 4, "head_sha": HEAD}]))[0]
        self.assertIn("repos/o/r/actions/runs/4/pending_deployments", item.command)
        self.assertIn('"environment_ids[]=77"', item.command)
        self.assertTrue(item.command.startswith("$why = Read-Host"))
        self.assertIn('"comment=$why" }', item.command)

    def waiting_why(self, path):
        run = {"id": 4, "head_sha": HEAD, "path": path, "name": "nightly"}
        return status.collect(FakeGitHub(waiting=[run]))[0].why

    def test_only_the_release_workflow_is_described_as_on_staging(self):
        self.assertIn("on staging", self.waiting_why(".github/workflows/60-release.yml"))
        other = self.waiting_why(".github/workflows/nightly.yml")
        self.assertNotIn("staging", other)
        self.assertIn("nightly", other)

    def test_runs_beyond_the_first_page_are_read(self):
        runs = [self.run_of(n, None) for n in range(100)] + [self.run_of(100, "failure")]
        self.assertEqual([100], [i.number for i in status.collect(FakeGitHub(runs=runs))])
        waiting = [{"id": n, "head_sha": HEAD} for n in range(101)]
        self.assertEqual(101, len(status.collect(FakeGitHub(waiting=waiting))))


class IssueTest(unittest.TestCase):
    def test_ungated_feature_prints_the_gate_command_and_gated_is_silent(self):
        items = status.collect(FakeGitHub(issues=[issue(1, "feature"), issue(2, "design", "gate:intent-approved")]))
        self.assertEqual(["gh issue edit 1 -R o/r --add-label gate:intent-approved"], [i.command for i in items])

    def test_work_item_waiting_on_a_dependency_ranks_last(self):
        issues = [issue(1, "work-item", "blocked", body="Spec: docs/specs/F1/x.md\nDepends on: WI-1"),
                  issue(2, "feature"), issue(3, "work-item", "factory:builder-failed")]
        self.assertEqual([3, 2, 1], [i.number for i in status.collect(FakeGitHub(issues=issues))])

    def test_work_item_depending_on_itself_is_not_shown_as_starting_automatically(self):
        body = "Spec: docs/specs/F1/x.md\nDepends on: WI-2"
        item = status.collect(FakeGitHub(issues=[issue(4, "work-item", "blocked", body=body, title="F1 WI-2: b")]))[0]
        self.assertNotIn("starts by itself", item.why)
        self.assertIn("depends on itself", item.why)
        self.assertEqual(status.STUCK, item.rank)

    def test_a_fork_branch_does_not_stand_in_for_the_work_pr(self):
        pulls = [pull(5, draft=True), pull(6, draft=True, source="stranger/r")]
        item = status.collect(FakeGitHub(pulls=pulls, issues=[issue(9, "work-item", "escalated")]))[0]
        self.assertIn("PR #5 is open", item.why)

    def test_pull_requests_in_the_issue_list_are_ignored(self):
        listed = {**issue(1, "feature"), "pull_request": {}}
        self.assertEqual([], status.collect(FakeGitHub(issues=[listed])))


class OutputTest(unittest.TestCase):
    def test_release_comes_before_pull_requests_and_titles_lose_control_characters(self):
        github = FakeGitHub(pulls=[pull()], runs=[{"id": 1, "conclusion": "failure", "head_sha": HEAD}],
                            issues=[issue(2, "feature", title="bad\x1b[31m\ntitle")])
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, status.main(["--repo", "o/r"], github))
        out.seek(0)
        text = out.read()
        self.assertLess(text.index("60 release"), text.index("PR #5"))
        self.assertNotIn("\x1b", text)

    def test_only_get_calls_are_made(self):
        calls = []

        def fake(self, *cmd, stdin=None):
            calls.append(cmd)
            return '{"workflow_runs": []}' if "actions/" in cmd[-1] else "[]"

        with mock.patch.object(status.GitHub, "_run", fake):
            status.collect(status.GitHub("o/r"))
        self.assertEqual(4, len(calls))
        self.assertFalse([c for c in calls if {"POST", "PATCH", "PUT", "DELETE", "-f", "-F"} & set(c)])


if __name__ == "__main__":
    unittest.main()
