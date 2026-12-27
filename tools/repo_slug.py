"""The OWNER/NAME a command-line tool works on: GITHUB_REPOSITORY, else the checkout's origin remote."""
import os, pathlib, re, subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
GITHUB_URL = re.compile(r"(?:(?:https?|ssh|git)://(?:[^/@]*@)?(?:ssh\.)?github\.com(?::\d+)?/|(?:[^/@:]+@)?github\.com:)"
                        r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?")


def from_url(url):
    match = GITHUB_URL.fullmatch(url.strip())
    return f"{match.group(1)}/{match.group(2)}" if match else ""


def origin_url(root):
    done = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, encoding="utf-8")
    return done.stdout if done.returncode == 0 else ""


def default_repo(root=ROOT):
    return os.environ.get("GITHUB_REPOSITORY", "").strip() or from_url(origin_url(root))
