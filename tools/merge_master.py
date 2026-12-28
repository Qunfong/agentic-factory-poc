"""Merge origin/master into a PR branch in a temporary worktree, verify, commit and print the push command.

Usage: python tools/merge_master.py PR

Only README.md table rows changed on both sides are combined, word by word; every other conflict is yours.
This runs the PR branch's tests on this machine, so read an agent's PR before you run it.
"""
import argparse, json, pathlib, re, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = "origin/master"
README = "README.md"
TOKEN = re.compile(r"\n|[^\S\n]+|\w+|[^\w\s]")
SAFE_BRANCH = re.compile(r"[\w][\w./-]*")


def git(where, *args, check=True):
    done = subprocess.run(["git", "-C", str(where), *args], capture_output=True, encoding="utf-8")
    if check and done.returncode:
        raise SystemExit(f"git {' '.join(args)} failed: {done.stderr.strip()[:300]}")
    return done


def merge_words(base, ours, theirs):
    with tempfile.TemporaryDirectory() as tmp:
        paths = [pathlib.Path(tmp, name) for name in ("ours", "base", "theirs")]
        for path, text in zip(paths, (ours, base, theirs)):
            path.write_text("".join(json.dumps(token) + "\n" for token in TOKEN.findall(text)), encoding="utf-8")
        done = subprocess.run(["git", "merge-file", "-p", *map(str, paths)], capture_output=True, encoding="utf-8")
    return None if done.returncode else "".join(json.loads(line) for line in done.stdout.splitlines())


def row_key(line):
    return line.split("|")[1].strip() if line.startswith("|") and line.count("|") > 2 else None


def merge_rows(base, ours, theirs):
    if not base or not len(base) == len(ours) == len(theirs):
        return None
    merged = []
    for rows in zip(base, ours, theirs):
        keys = {row_key(row) for row in rows}
        row = merge_words(*rows) if len(keys) == 1 and None not in keys else None
        if row is None:
            return None
        merged.append(row)
    return merged


def resolve(text):
    out, sides, side, found, fenced = [], None, None, False, False
    for line in text.splitlines(keepends=True):
        if sides is None and line.startswith("<<<<<<< "):
            if fenced:
                return None
            sides, side, found = {"ours": [], "base": [], "theirs": []}, "ours", True
        elif sides is None:
            fenced ^= line.lstrip().startswith(("```", "~~~"))
            out.append(line)
        elif line.startswith("||||||| "):
            side = "base"
        elif line.rstrip("\n") == "=======":
            side = "theirs"
        elif line.startswith(">>>>>>> "):
            merged = merge_rows(sides["base"], sides["ours"], sides["theirs"])
            if merged is None:
                return None
            out += merged
            sides = None
        else:
            sides[side].append(line)
    return "".join(out) if found and sides is None else None


def paths(where, *args):
    return set(git(where, "diff", "--name-only", "--no-renames", "-z", *args).stdout.split("\0")) - {""}


def own_file(worktree, path):
    return not path.is_symlink() and path.is_file() and path.resolve().parent == worktree.resolve()


def resolve_readme(worktree, base=BASE):
    path = worktree / README
    merged = resolve(path.read_bytes().decode("utf-8")) if own_file(worktree, path) else None
    if merged is not None:
        path.write_bytes(merged.encode("utf-8"))
        git(worktree, "add", README)
        print(f"{README} after combining table rows, compared with {BASE}:")
        print(git(worktree, "diff", "--cached", "--word-diff=plain", "-U0", base, "--", README).stdout)


def verify_commands(changed):
    commands = [[sys.executable, "tools/run_tests.py"]]
    if any(path == README or path.startswith("app/") for path in changed):
        commands.append([shutil.which("mvn") or "mvn", "-B", "-f", "app/pom.xml", "verify"])
    return commands


def verify(worktree, changed):
    return all(subprocess.run(command, cwd=worktree).returncode == 0 for command in verify_commands(changed))


def run(repo, branch, check=verify):
    if not SAFE_BRANCH.fullmatch(branch):
        raise SystemExit(f"unsafe branch name: {branch!r}")
    git(repo, "fetch", "-q", "origin", "master", branch)
    base, tip = (git(repo, "rev-parse", ref).stdout.strip() for ref in (BASE, f"origin/{branch}"))
    if git(repo, "merge-base", "--is-ancestor", base, tip, check=False).returncode == 0:
        print(f"{branch} already contains {BASE}")
        return 0
    worktree = pathlib.Path(tempfile.mkdtemp(prefix="merge-master-")).resolve()
    git(repo, "worktree", "add", "-q", "--detach", str(worktree), tip)
    print(f"worktree: {worktree}", flush=True)
    merge = git(worktree, "-c", "merge.conflictStyle=diff3", "-c", "rerere.enabled=false", "merge", "--no-commit",
                "--no-ff", "-m", f"Merge {BASE} into {branch}", base, check=False)
    unmerged = paths(worktree, "--diff-filter=U")
    if merge.returncode not in (0, 1) or (merge.returncode and not unmerged):
        raise SystemExit(f"git merge failed: {merge.stderr.strip()[:300]}")
    if README in unmerged:
        resolve_readme(worktree, base)
        unmerged = paths(worktree, "--diff-filter=U")
    if unmerged:
        print(f"left to you: {', '.join(sorted(unmerged))}")
        return 1
    tree = git(worktree, "write-tree").stdout.strip()
    if not check(worktree, paths(worktree, "--cached", tip) | paths(worktree, "--cached", base)):
        print("verify failed: merge is staged in the worktree, not committed")
        return 1
    git(worktree, "commit", "-q", "--no-edit")
    if git(worktree, "rev-parse", "HEAD^{tree}").stdout.strip() != tree:
        print("the commit differs from what was verified: do not push it")
        return 1
    print("merged, verified and committed. Push it yourself:")
    print(f"git -C '{worktree}' push origin HEAD:{branch}")
    print(f"then: git worktree remove --force '{worktree}'")
    return 0


def pr_branch(number):
    done = subprocess.run(["gh", "pr", "view", str(number), "--json", "state,headRefName,isCrossRepository"],
                          cwd=ROOT, capture_output=True, encoding="utf-8")
    if done.returncode:
        raise SystemExit(f"gh pr view failed: {done.stderr.strip()[:300]}")
    pr = json.loads(done.stdout)
    if pr["state"] != "OPEN" or pr["isCrossRepository"]:
        raise SystemExit("PR must be open and from this repository")
    return pr["headRefName"]


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("pr", type=int)
    return run(ROOT, pr_branch(p.parse_args(argv).pr))


if __name__ == "__main__":
    sys.exit(main())
