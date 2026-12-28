"""ADR-0021: the single way a solo maintainer uses the admin bypass. It refuses a merge that is not
ready, brings the branch up to date, records the exception on the PR and merges that exact head.

Usage: tools/solo_merge.py PR --reason TEXT [--accept FINDING=REASON]... [--dry-run] [--repo OWNER/NAME]
"""
import argparse, json, pathlib, re, subprocess, sys, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from check_merge_records import record_marker  # noqa: E402
from check_tier import diff_tier, parse_risk_map  # noqa: E402
import repo_slug  # noqa: E402
from review import MARKER, QUORUM  # noqa: E402

BASE = "master"
REVIEW_AUTHOR = "github-actions[bot]"
REQUIRED_CHECK = "required"
AGENT_PR, OWN_PR, DOCS_PR = "E1-agent-pr-pushed-by-maintainer", "E2-maintainer-pr", "E3-docs-only"
WAIT_SECONDS, POLL_SECONDS = 20 * 60, 15
REVIEWED_COMMIT_RE = re.compile(r"<sub>commit ([0-9a-f]{12}) ")
OPEN_FINDING_RE = re.compile(r"^\*\*#(\d+)(?:, #\d+)* · (blocker|major) · ")


class Refused(Exception):
    pass


class NoExceptionNeeded(Refused):
    pass


class SomeoneElsesWork(Refused):
    pass


class OpenFinding(str):
    pass


def parse_review(body):
    reviewed = REVIEWED_COMMIT_RE.findall(body)
    answered = {cells[2].strip() for cells in (line.split("|") for line in body.splitlines())
                if len(cells) > 4 and cells[1].strip() == "reviewer" and cells[4].strip() == "ok"}
    findings = {}
    for line in body.split("<details>")[0].splitlines():
        if match := OPEN_FINDING_RE.match(line):
            findings[match.group(1)] = match.group(2)
    return (reviewed[-1] if reviewed else ""), sorted(answered), findings


def exception_class(tier, author, me):
    if tier == "green":
        return DOCS_PR
    if author["is_bot"]:
        return AGENT_PR
    if author["login"] == me:
        return OWN_PR
    raise SomeoneElsesWork(f"PR is by {author['login']}: someone else's work gets a normal review, not an exception")


def review_refusals(comments, head, covers, accepted):
    mine = [c for c in comments if c["user"]["login"] == REVIEW_AUTHOR and c["body"].startswith(MARKER)]
    if not mine:
        return ["no AI review on this PR"], []
    reviewed, answered, findings = parse_review(mine[-1]["body"])
    out = []
    if not reviewed or not covers(head, reviewed):
        out.append(f"AI review is for commit {reviewed or 'unknown'}, not for head {head[:12]}")
    if len(answered) < QUORUM:
        out.append(f"AI review is incomplete: {len(answered)} reviewer(s) answered, {QUORUM} needed")
    out += [OpenFinding(f"open {severity} finding #{i}: pass --accept {i}=REASON")
            for i, severity in sorted(findings.items())
            if i not in accepted]
    return out, answered


def assess(github, number, accepted):
    pr = github.pr(number)
    me = github.me()
    if pr["state"] != "OPEN" or pr["isDraft"] or pr["isCrossRepository"] or pr["baseRefName"] != BASE:
        raise Refused(f"PR must be open, not a draft, from this repository and into {BASE}")
    tier = github.tier(number)
    kind = exception_class(tier, pr["author"], me)
    behind = github.behind(pr["headRefOid"])
    if kind == AGENT_PR and not behind and me not in github.commit_logins(number):
        raise NoExceptionNeeded("no exception needed: you did not push to this agent PR, "
                                "so approve it and merge normally")
    refusals, answered = [], []
    if kind != DOCS_PR:
        refusals, answered = review_refusals(github.comments(number), pr["headRefOid"], github.covers, accepted)
    return pr, me, tier, kind, behind, refusals, answered


def required_conclusion(pr):
    found = [c for c in pr["statusCheckRollup"] if c.get("name") == REQUIRED_CHECK]
    return found[-1].get("conclusion") or "" if found else ""


def wait_for_required(github, number, old_head, sleep):
    for _ in range(WAIT_SECONDS // POLL_SECONDS):
        pr = github.pr(number)
        if pr["headRefOid"] != old_head:
            conclusion = required_conclusion(pr)
            if conclusion == "SUCCESS":
                return
            if conclusion:
                raise Refused(f"'{REQUIRED_CHECK}' ended as {conclusion}")
        sleep(POLL_SECONDS)
    raise Refused(f"'{REQUIRED_CHECK}' did not finish within {WAIT_SECONDS // 60} minutes")


def head_after_update(github, number, accepted, tier):
    pr, _, new_tier, _, _, refusals, _ = assess(github, number, accepted)
    if new_tier != tier:
        refusals = [f"tier changed from {tier} to {new_tier}", *refusals]
    if required_conclusion(pr) != "SUCCESS":
        refusals = [f"'{REQUIRED_CHECK}' is not green", *refusals]
    if refusals:
        raise Refused("after the branch update: " + "; ".join(refusals))
    return pr["headRefOid"]


def record_comment(record):
    rows = "".join(f"| {key} | {' '.join(str(value).split()).replace('|', '/')} |\n" for key, value in record.items())
    return f"{record_marker(record)}\n### Solo-maintainer exception (ADR-0021)\n\n| Field | Value |\n| --- | --- |\n{rows}"


def run(github, number, reason, accepted, dry_run, confirm, sleep=time.sleep):
    pr, me, tier, kind, behind, refusals, answered = assess(github, number, accepted)
    head = pr["headRefOid"]
    print(f"PR #{number}: class {kind}, tier {tier}, head {head[:12]}, {'behind' if behind else 'up to date with'} {BASE}")
    if refusals:
        raise Refused("; ".join(refusals))
    if not behind and required_conclusion(pr) != "SUCCESS":
        raise Refused(f"'{REQUIRED_CHECK}' is not green on {head[:12]}")
    if dry_run:
        print("dry run: would " + ("update the branch, wait for 'required', " if behind else "") + "record and merge")
        return
    if tier == "red" and confirm(f"Red tier. Read the diff, then type {number} to merge: ").strip() != str(number):
        raise Refused("red-tier confirmation not given")
    if behind:
        github.update_branch(number)
        wait_for_required(github, number, head, sleep)
        head = head_after_update(github, number, accepted, tier)
    record = {"class": kind, "tier": tier, "head": head, "by": me, "reason": reason,
              "reviewers": ", ".join(answered) or "not required",
              "accepted_findings": "; ".join(f"#{i}: {why}" for i, why in sorted(accepted.items())) or "none"}
    github.comment(number, record_comment(record))
    github.merge(number, head)
    print(f"merged PR #{number} and recorded the exception")


class GitHub:
    def __init__(self, repo):
        self.repo = repo

    def _run(self, *cmd, stdin=None):
        done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", input=stdin)
        if done.returncode:
            raise Refused(f"{' '.join(cmd[:4])} failed: {done.stderr.strip()[:300]}")
        return done.stdout

    def _pages(self, path):
        pages = json.loads(self._run("gh", "api", "--paginate", "--slurp", f"repos/{self.repo}/{path}"))
        return [item for page in pages for item in page]

    def me(self):
        return self._run("gh", "api", "user", "--jq", ".login").strip()

    def pr(self, number):
        fields = "state,isDraft,isCrossRepository,baseRefName,headRefOid,author,statusCheckRollup"
        return json.loads(self._run("gh", "pr", "view", str(number), "-R", self.repo, "--json", fields))

    def tier(self, number):
        import yaml
        self._run("git", "fetch", "-q", "origin", BASE, f"pull/{number}/head")
        rules, default = parse_risk_map(yaml.safe_load(self._run("git", "show", f"origin/{BASE}:factory/risk-map.yaml")))
        files = self._pages(f"pulls/{number}/files")
        paths = [p for f in files for p in (f["filename"], f.get("previous_filename")) if p]
        return diff_tier(paths, rules, default)

    def behind(self, head):
        self._run("git", "fetch", "-q", "origin", BASE)
        return int(self._run("git", "rev-list", "--count", f"{head}..origin/{BASE}")) > 0

    def commit_logins(self, number):
        return {(c.get(role) or {}).get("login") for c in self._pages(f"pulls/{number}/commits")
                for role in ("author", "committer")}

    def comments(self, number):
        return self._pages(f"issues/{number}/comments")

    def covers(self, head, reviewed):
        while not head.startswith(reviewed):
            parents = self._run("git", "rev-list", "--parents", "-n", "1", head).split()[1:]
            if len(parents) != 2:
                return False
            ours, theirs = parents
            on_base = subprocess.run(["git", "merge-base", "--is-ancestor", theirs, f"origin/{BASE}"]).returncode == 0
            merged = subprocess.run(["git", "merge-tree", "--write-tree", ours, theirs], capture_output=True, text=True)
            tree = self._run("git", "rev-parse", f"{head}^{{tree}}").strip()
            if not on_base or merged.returncode or merged.stdout.strip() != tree:
                return False
            head = ours
        return True

    def update_branch(self, number):
        self._run("gh", "pr", "update-branch", str(number), "-R", self.repo)

    def comment(self, number, body):
        self._run("gh", "pr", "comment", str(number), "-R", self.repo, "--body-file", "-", stdin=body)

    def merge(self, number, head):
        self._run("gh", "pr", "merge", str(number), "-R", self.repo, "--squash", "--admin", "--match-head-commit", head)


def parse_accepted(values):
    accepted = {}
    for value in values:
        finding, _, why = value.partition("=")
        if not finding.isdigit() or not why.strip():
            raise Refused(f"--accept needs FINDING=REASON, got {value!r}")
        accepted[finding] = why.strip()
    return accepted


def main(argv=None, github=None, confirm=input):
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("pr", type=int)
    p.add_argument("--reason", required=True)
    p.add_argument("--accept", action="append", default=[])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--repo")
    a = p.parse_args(argv)
    if github is None:
        a.repo = a.repo or repo_slug.default_repo()
    if github is None and not a.repo:
        p.error("no GITHUB_REPOSITORY and no github.com origin remote: pass --repo OWNER/NAME")
    try:
        if not a.reason.strip():
            raise Refused("--reason may not be empty")
        run(github or GitHub(a.repo), a.pr, a.reason.strip(), parse_accepted(a.accept), a.dry_run, confirm)
    except Refused as e:
        print(f"refused: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
