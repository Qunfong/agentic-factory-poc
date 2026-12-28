import argparse, dataclasses, itertools, json, os, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import repo_slug  # noqa: E402
import solo_merge  # noqa: E402
from check_merge_records import approved_by_another  # noqa: E402
from unblock import parse_dependencies  # noqa: E402

RELEASE_WORKFLOW = "60-release.yml"
RELEASE_FAILURES = {"failure", "timed_out", "startup_failure"}
GATED_KINDS = {"feature", "design"}
RELEASE_PATH = f".github/workflows/{RELEASE_WORKFLOW}"
INTENT_GATE = "gate:intent-approved"
STUCK_LABELS = ("factory:builder-failed", "factory:tester-failed", "escalated", "infra-failure", "blocked")
PAGE_SIZE = 100
REASON = "sole maintainer, no second reviewer available"
RELEASE, DEPLOY, WORK_PR, OTHER_PR, STUCK, UNGATED, DEPENDENT = range(7)


@dataclasses.dataclass
class Item:
    rank: int
    number: int
    title: str
    why: str
    command: str


class GitHub(solo_merge.GitHub):
    def get(self, path):
        return json.loads(self._run("gh", "api", "--method", "GET", f"repos/{self.repo}/{path}"))

    def pages(self, path):
        return self._pages(path)


def labels_of(thing):
    return {label["name"] for label in thing["labels"]}


def clean(text, limit=90):
    printable = "".join(c if c.isprintable() else " " for c in text)
    return printable if len(printable) <= limit else printable[:limit - 3] + "..."


def all_runs(github, path):
    for page in itertools.count(1):
        runs = github.get(f"{path}per_page={PAGE_SIZE}&page={page}")["workflow_runs"]
        yield from runs
        if len(runs) < PAGE_SIZE:
            return


def failed_releases(github):
    items = []
    for run in all_runs(github, f"actions/workflows/{RELEASE_WORKFLOW}/runs?"):
        if run["conclusion"] == "success":
            break
        if run["conclusion"] in RELEASE_FAILURES:
            items.append(Item(RELEASE, run["id"], f"60 release run {run['id']} ({run['head_sha'][:12]})",
                              f"release ended as {run['conclusion']} and no later release succeeded",
                              f"gh run view {run['id']} -R {github.repo} --log-failed"))
    return items


def pending_production(github):
    items = []
    for run in list(all_runs(github, "actions/runs?status=waiting&")):
        for pending in github.get(f"actions/runs/{run['id']}/pending_deployments"):
            if pending["environment"]["name"] != "production":
                continue
            command = ("$why = Read-Host 'why approve production'; if ($why) { "
                       f"gh api -X POST repos/{github.repo}/actions/runs/{run['id']}/pending_deployments "
                       f"-F \"environment_ids[]={pending['environment']['id']}\" -f state=approved "
                       "-f \"comment=$why\" }")
            why = "built and on staging; production waits for your approval"
            if run.get("path", "").partition("@")[0] != RELEASE_PATH:
                why = f"workflow run '{run.get('name')}' waits for your production approval"
            if not pending["current_user_can_approve"]:
                why = "production waits for approval, but your account may not approve it"
                command = f"gh run view {run['id']} -R {github.repo} --web"
            items.append(Item(DEPLOY, run["id"], f"production deploy of {run['head_sha'][:12]}", why, command))
    return items


def solo_command(repo, number, findings=()):
    accepts = "".join(f" --accept \"{i}=\"" for i in findings)
    return f"python tools/solo_merge.py {number} --reason \"{REASON}\"{accepts} --repo {repo}"


def open_findings(github, number):
    mine = [c for c in github.comments(number)
            if c["user"]["login"] == solo_merge.REVIEW_AUTHOR and c["body"].startswith(solo_merge.MARKER)]
    return sorted(solo_merge.parse_review(mine[-1]["body"])[2], key=int) if mine else []


def approve_and_merge(github, pr, facts):
    number, head = pr["number"], facts["headRefOid"]
    merge = f"gh pr merge {number} -R {github.repo} --squash --match-head-commit {head}"
    conclusion = solo_merge.required_conclusion(facts)
    if conclusion != "SUCCESS":
        return f"'required' is {conclusion or 'not finished'}", f"gh pr checks {number} -R {github.repo}"
    findings = open_findings(github, number)
    note = f"; open review findings {', '.join('#' + i for i in findings)}, read them first" if findings else ""
    if approved_by_another(github.pages(f"pulls/{number}/reviews"), pr["user"]["login"], head):
        return "approved and green, only the merge is left" + note, merge
    return ("agent PR you did not push to: a normal approval works" + note,
            f"gh api -X POST repos/{github.repo}/pulls/{number}/reviews -f commit_id={head} -f event=APPROVE; "
            f"if ($?) {{ {merge} }}")


def solo_step(github, number, facts, tier, kind, behind, refusals):
    conclusion = solo_merge.required_conclusion(facts)
    if not behind and conclusion != "SUCCESS":
        return f"'required' is {conclusion or 'not finished'}", f"gh pr checks {number} -R {github.repo}"
    findings = open_findings(github, number) if refusals else []
    blocking = [r for r in refusals if not isinstance(r, solo_merge.OpenFinding)]
    if blocking and behind:
        return ("; ".join(blocking) + "; behind master, updating starts a new review",
                f"gh pr update-branch {number} -R {github.repo}")
    if blocking:
        return "; ".join(blocking), f"gh pr checks {number} -R {github.repo}"
    why = f"{kind}, tier {tier}" + (", behind master (the tool updates it)" if behind else "")
    if tier == "red":
        why += ", red tier: the tool asks you to type the PR number"
    if findings:
        why += f"; open findings {', '.join('#' + i for i in findings)}: write a reason after each = or fix them"
    return why, solo_command(github.repo, number, findings)


def pr_step(github, pr, facts):
    number = pr["number"]
    try:
        _, _, tier, kind, behind, refusals, _ = solo_merge.assess(github, number, {})
    except solo_merge.NoExceptionNeeded:
        return approve_and_merge(github, pr, facts)
    except solo_merge.SomeoneElsesWork as refusal:
        if github.behind(facts["headRefOid"]):
            return f"{refusal}; behind master", f"gh pr update-branch {number} -R {github.repo}"
        return str(refusal), f"gh pr view {number} -R {github.repo} --web"
    except solo_merge.Refused as refusal:
        return str(refusal), f"gh pr view {number} -R {github.repo} --web"
    return solo_step(github, number, facts, tier, kind, behind, refusals)


def consistent_pr_step(github, pr):
    number = pr["number"]
    facts = github.pr(number)
    step = pr_step(github, pr, facts)
    latest = github.pr(number)
    if any(latest[key] != facts[key] for key in ("headRefOid", "baseRefName")):
        return "the head or base moved while this was read, run again", "python tools/factory_status.py" + (
            "" if github.repo == repo_slug.default_repo() else f" --repo {github.repo}")
    return step


def own_branch(github, pr):
    return (pr["head"]["repo"] or {}).get("full_name", "").lower() == github.repo.lower()


def open_prs(github, pulls):
    items = []
    for pr in pulls:
        if pr["draft"]:
            continue
        number = pr["number"]
        try:
            why, command = consistent_pr_step(github, pr)
        except solo_merge.Refused as failure:
            why, command = str(failure), f"gh pr view {number} -R {github.repo} --web"
        rank = WORK_PR if pr["head"]["ref"].startswith("wi-") and own_branch(github, pr) else OTHER_PR
        items.append(Item(rank, number, f"PR #{number} {pr['title']}", why, command))
    return items


def stuck_work(github, issue, pr_by_head):
    number = issue["number"]
    stuck = [label for label in STUCK_LABELS if label in labels_of(issue)]
    why, rank = "labelled " + ", ".join(stuck), STUCK
    command = f"gh issue view {number} -R {github.repo} --comments"
    feature, deps = parse_dependencies(issue["body"])
    if pr := pr_by_head.get(f"wi-{number}"):
        why += f"; PR #{pr} is open for it, handle that first"
    elif stuck == ["blocked"] and any(issue["title"].startswith(f"{feature} {dep}:") for dep in deps):
        why += "; depends on itself, so it stays blocked"
    elif stuck == ["blocked"] and deps:
        why += f"; starts by itself once {', '.join(deps)} is merged"
        rank = DEPENDENT
    return Item(rank, number, f"work item #{number} {issue['title']}", why, command)


def open_issues(github, pulls):
    pr_by_head = {pr["head"]["ref"]: pr["number"] for pr in pulls if own_branch(github, pr)}
    items = []
    for issue in github.pages("issues?state=open&per_page=100"):
        if "pull_request" in issue:
            continue
        number, labels = issue["number"], labels_of(issue)
        if "work-item" in labels and labels.intersection(STUCK_LABELS):
            items.append(stuck_work(github, issue, pr_by_head))
        elif labels & GATED_KINDS and not any(label.startswith("gate:") for label in labels):
            kind = "design" if "design" in labels else "feature"
            items.append(Item(UNGATED, number, f"{kind} #{number} {issue['title']}",
                              f"no gate label, so the {kind} writer never starts; read it, then approve the intent",
                              f"gh issue edit {number} -R {github.repo} --add-label {INTENT_GATE}"))
    return items


def collect(github):
    pulls = github.pages("pulls?state=open&per_page=100")
    items = [*failed_releases(github), *pending_production(github), *open_prs(github, pulls),
             *open_issues(github, pulls)]
    return sorted(items, key=lambda item: (item.rank, item.number))


def render(items):
    if not items:
        return "nothing waits for you"
    return "\n\n".join(f"{n}. {clean(item.title)}\n   {clean(item.why, 300)}\n   {item.command}"
                       for n, item in enumerate(items, 1))


def main(argv=None, github=None):
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--repo")
    a = p.parse_args(argv)
    if github is None:
        a.repo = a.repo or repo_slug.default_repo()
        if not a.repo:
            p.error("no GITHUB_REPOSITORY and no github.com origin remote: pass --repo OWNER/NAME")
        os.chdir(pathlib.Path(__file__).resolve().parents[1])
        github = GitHub(a.repo)
    try:
        print(render(collect(github)))
    except solo_merge.Refused as failure:
        print(f"could not read GitHub: {failure}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
