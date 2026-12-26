"""F71: decides whether a red build-test can be fixed by a builder round at all.

The job log is untrusted input. Only repo paths that exist in the tree and a closed set of
failure kinds ever leave this tool.

Usage: tools/classify_failures.py --log FILE --base-sha SHA --head-sha SHA --paths LIST
       --other-jobs-green true|false --run-id N --out DIR
"""
import argparse, dataclasses, os, pathlib, re, subprocess, sys

MAX_LOG_BYTES = 20 * 1024 * 1024
COMPILE_ERROR = "compile error"
CONTEXT_LOAD_FAILURE = "context load failure"
ASSERTION_FAILURE = "assertion failure"
CONTEXT_MARKERS = ("Failed to load ApplicationContext", "ApplicationContext failure threshold")
SOURCE_PATH_RE = re.compile(r"app/src/(main|test)/java/[A-Za-z0-9_/]+\.java")
NOISE_RE = re.compile(r"\x1b\[[0-9;]*m|^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ")
COMPILE_LINE_RE = re.compile(r"^\[ERROR\] (\S.*?\.java):\[\d+,\d+\]")
TEST_HEADER_RE = re.compile(r"^\[ERROR\] (?!Tests run:)(.+?) -- Time elapsed: .*<<< (FAILURE|ERROR)!$")
TOTALS_RE = re.compile(r"^\[ERROR\] Tests run: \d+, Failures: (\d+), Errors: (\d+), Skipped: \d+(, Flakes: \d+)?$")
GOAL_RE = re.compile(r"^\[ERROR\] Failed to execute goal [\w.-]+:([\w-]+):")
CLASS_RE = re.compile(r"^((?:[a-z_]\w*\.)*[A-Z]\w*)")


@dataclasses.dataclass(frozen=True, order=True)
class Failure:
    path: str
    kind: str


@dataclasses.dataclass(frozen=True)
class Decision:
    action: str
    failures: tuple
    reason: str


class Unparsed(Exception):
    pass


def source_path(path):
    if not SOURCE_PATH_RE.fullmatch(path):
        raise Unparsed(path)
    return path


def compile_failure(line, prefixes):
    match = COMPILE_LINE_RE.match(line)
    if not match:
        return None
    for prefix in prefixes:
        if match.group(1).startswith(prefix):
            return Failure(source_path(match.group(1)[len(prefix):]), COMPILE_ERROR)
    raise Unparsed(line)


def trace_after(lines, index):
    for line in lines[index + 1:]:
        if line.startswith("["):
            return
        yield line


def test_failure(lines, index, match):
    name, marker = match.groups()
    cls = CLASS_RE.match(name)
    if not cls:
        raise Unparsed(name)
    path = source_path(f"app/src/test/java/{cls.group(1).replace('.', '/')}.java")
    if any(m in line for line in trace_after(lines, index) for m in CONTEXT_MARKERS):
        return Failure(path, CONTEXT_LOAD_FAILURE)
    if marker == "ERROR":
        raise Unparsed(name)
    return Failure(path, ASSERTION_FAILURE)


def attribute(lines, prefixes):
    compiled, tested, goals, reported = [], [], set(), 0
    for index, line in enumerate(lines):
        header = TEST_HEADER_RE.match(line)
        totals = TOTALS_RE.match(line)
        goal = GOAL_RE.match(line)
        if header:
            tested.append(test_failure(lines, index, header))
        elif totals:
            reported += int(totals.group(1)) + int(totals.group(2))
        elif goal:
            goals.add(goal.group(1))
        elif failure := compile_failure(line, prefixes):
            compiled.append(failure)
    if goals - {"maven-compiler-plugin", "maven-surefire-plugin"}:
        raise Unparsed("unknown goal")
    if "maven-compiler-plugin" in goals and not compiled:
        raise Unparsed("compiler failed without a located error")
    if ("maven-surefire-plugin" in goals and not tested) or reported != len(tested):
        raise Unparsed("test totals do not match the parsed failures")
    return sorted(set(compiled + tested))


def parse_log(log, repo_root_prefixes):
    if len(log.encode("utf-8", errors="replace")) > MAX_LOG_BYTES:
        return None
    lines = [NOISE_RE.sub("", line).rstrip() for line in log.splitlines()]
    try:
        return attribute(lines, repo_root_prefixes)
    except Unparsed:
        return None


def classify(failures, base_tree, head_tree, declared_paths, other_jobs_green):
    def dispatch(reason):
        return Decision("dispatch", (), reason)

    if not other_jobs_green:
        return dispatch("other-job-failed")
    if failures is None or any(f.path not in head_tree for f in failures):
        return dispatch("unparsed")
    if not failures:
        return dispatch("no-test-failure")
    if any(f.path.startswith("app/src/main/") or f.path not in base_tree or f.path in declared_paths
           for f in failures):
        return dispatch("owned-or-main")
    return Decision("escalate", tuple(sorted(set(failures))), "undeclared-pre-existing-only")


def escalation_comment(decision, verify_run_id, repository):
    bullets = "\n".join(f"- `{f.path}`: {f.kind}" for f in decision.failures)
    return (f"<!-- factory:fix-round-classifier run={verify_run_id} -->\n"
            "No builder round was started: only tests that existed before this work item fail, "
            "and the builder may not edit them.\n\n"
            f"{bullets}\n\n"
            "To proceed, declare the test in the `Paths:` line of a follow-up work item, or fix it by hand.\n"
            f"Verify run: https://github.com/{repository}/actions/runs/{verify_run_id}\n")


def tree(repo_root, sha):
    out = subprocess.run(["git", "ls-tree", "-r", "--name-only", sha], cwd=repo_root, check=True,
                         capture_output=True, text=True, encoding="utf-8").stdout
    return set(out.splitlines())


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def main(argv=None):
    p = Parser()
    p.add_argument("--log", required=True)
    p.add_argument("--base-sha", required=True)
    p.add_argument("--head-sha", required=True)
    p.add_argument("--paths", default="")
    p.add_argument("--other-jobs-green", required=True, choices=("true", "false"))
    p.add_argument("--run-id", required=True, type=int)
    p.add_argument("--out", required=True)
    p.add_argument("--repo-root", default=".")
    p.add_argument("--checkout-prefix", default=os.environ.get("GITHUB_WORKSPACE", "") + "/")
    a = p.parse_args(argv)

    try:
        base_tree, head_tree = tree(a.repo_root, a.base_sha), tree(a.repo_root, a.head_sha)
    except subprocess.CalledProcessError as e:
        print(f"classify_failures: git failed: {e.stderr.strip()[:500]}", file=sys.stderr)
        return 1
    log = pathlib.Path(a.log).read_text(encoding="utf-8", errors="replace")
    declared = [x.strip() for x in a.paths.split(",") if x.strip()]
    decision = classify(parse_log(log, (a.checkout_prefix,)), base_tree, head_tree, declared,
                        a.other_jobs_green == "true")

    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "decision").write_text(decision.action, encoding="utf-8")
    comment = escalation_comment(decision, a.run_id, os.environ.get("GITHUB_REPOSITORY", "")) \
        if decision.action == "escalate" else ""
    (out / "comment.md").write_text(comment, encoding="utf-8")
    print(f"classify_failures: {decision.action} ({decision.reason}), {len(decision.failures)} failure(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
