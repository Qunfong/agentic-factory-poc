"""Release check (ADR-0021): every commit since the policy was adopted reached master with an approval,
by the factory bot's own auto-merge, or with a solo-merge record written by the person who merged it.

Usage: tools/check_merge_records.py --repo OWNER/NAME --sha SHA
"""
import argparse, json, os, re, subprocess, sys

POLICY_FILE = "tools/check_merge_records.py"
RECORD_RE = re.compile(r"<!-- factory:solo-merge (\{.*?\}) -->")
TRUSTED_ASSOCIATIONS = ("OWNER", "MEMBER", "COLLABORATOR")


def record_marker(record):
    safe = json.dumps(record, sort_keys=True).replace("<", "\\u003c").replace(">", "\\u003e")
    return f"<!-- factory:solo-merge {safe} -->"


def records_in(comments, author):
    for comment in comments:
        if comment["user"]["login"] != author:
            continue
        for found in RECORD_RE.findall(comment["body"]):
            try:
                yield json.loads(found)
            except json.JSONDecodeError:
                continue


def approved_by_another(reviews, author, head):
    latest = {r["user"]["login"]: r for r in reviews
              if r["state"] in ("APPROVED", "CHANGES_REQUESTED") and r["author_association"] in TRUSTED_ASSOCIATIONS}
    return any(r["state"] == "APPROVED" and r["commit_id"] == head and login != author
               for login, r in latest.items())


def problem_with(sha, api, factory_bot):
    pulls = [p for p in api(f"commits/{sha}/pulls") if p["merge_commit_sha"] == sha]
    if not pulls:
        return "no pull request"
    number = pulls[0]["number"]
    pr = api(f"pulls/{number}")
    merger = pr["merged_by"]["login"]
    if factory_bot and merger == factory_bot:
        return None
    if approved_by_another(api(f"pulls/{number}/reviews"), pr["user"]["login"], pr["head"]["sha"]):
        return None
    if any(r.get("head") == pr["head"]["sha"] for r in records_in(api(f"issues/{number}/comments"), merger)):
        return None
    return (f"PR #{number} merged by {merger} without an approval or a solo-merge record for {pr['head']['sha'][:12]}. "
            f"{repair(number, merger, pr['head']['sha'])}")


def repair(number, merger, head):
    marker = record_marker({"head": head, "reason": "REASON"})
    return (f"Repair (ADR-0021): {merger} posts this comment on PR #{number}, with REASON filled in: {marker} "
            "then re-run this run and any release it blocked.")


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", check=True).stdout.split()


def commits_under_policy(sha):
    adopted = git("log", "--diff-filter=A", "--format=%H", sha, "--", POLICY_FILE)
    if not adopted:
        raise ValueError(f"{POLICY_FILE} has no adding commit in the fetched history; fetch-depth must be 0")
    return git("rev-list", sha, f"^{adopted[-1]}")


def github_api(repo):
    def call(path):
        out = subprocess.run(["gh", "api", "--paginate", "--slurp", f"repos/{repo}/{path}"],
                             capture_output=True, text=True, encoding="utf-8", check=True).stdout
        pages = json.loads(out)
        return [item for page in pages for item in page] if isinstance(pages[0], list) else pages[0]
    return call


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--repo", required=True)
    p.add_argument("--sha", required=True)
    a = p.parse_args(argv)
    try:
        api = github_api(a.repo)
        commits = commits_under_policy(a.sha)
        bad = [f"{sha[:12]}: {problem}" for sha in commits
               if (problem := problem_with(sha, api, os.environ.get("FACTORY_BOT_LOGIN", "")))]
    except (subprocess.CalledProcessError, ValueError, KeyError, TypeError) as e:
        print(f"::error::merge-record check could not run: {e}")
        return 1
    for line in bad:
        print(f"::error::{line}")
    if bad:
        return 1
    print(f"merge-record check ok ({len(commits)} commits)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
