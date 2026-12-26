"""Release check: every agent commit since the last release carries a Factory-Run trailer.

An agent commit is one authored or committed by the factory bot, or one marked Assisted-by.
"""
import argparse, re, subprocess, sys

FACTORY_BOT = re.compile(r"(^|\+)[\w-]*factory-bot[\w-]*(\[bot\])?@users\.noreply\.github\.com$")


def is_agent_commit(author, committer, body):
    return "Assisted-by:" in body or any(FACTORY_BOT.search(email) for email in (author, committer))


def commits(rng):
    log = subprocess.run(["git", "log", "--format=%H%x00%ae%x00%ce%x00%B%x01", rng],
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return [entry.strip("\n").split("\x00", 3) for entry in log.split("\x01") if entry.strip()]


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--since", required=True)
    a = p.parse_args(argv)
    first_push = set(a.since) <= {"0"}
    if first_push:
        print("no previous commit: checking every commit in the fetched history")
    try:
        found = commits("HEAD" if first_push else f"{a.since}..HEAD")
    except subprocess.CalledProcessError as e:
        print(f"::error::cannot read history since {a.since} (outside the fetched depth?): {e.stderr.strip()[:300]}")
        return 1
    bad = [sha[:12] for sha, author, committer, body in found
           if is_agent_commit(author, committer, body) and "Factory-Run:" not in body]
    if bad:
        print("Agent commits without a run record:", ", ".join(bad))
        return 1
    print("run-record check ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
