"""F72: rejects tester output that has no test method or does not test-compile.

Standalone on purpose: the publish gate takes this one file from the workflow's own commit (ADR-0006).

Usage: tools/check_tester_output.py --base SHA [--test-compile] [--repo-root DIR]
"""
import argparse, dataclasses, pathlib, re, subprocess, sys

STUB_MARKER = "// factory-test-stub"
TEST_COMPILE_ARGS = ("-B", "-q", "-f", "app/pom.xml", "test-compile")
TEST_ROOT = "app/src/test/"
TEST_FILE_SUFFIX = "Test.java"
NO_TEST_METHOD = "no-test-method"
TEST_COMPILE_FAILED = "test-compile-failed"
LITERAL_OR_COMMENT_RE = re.compile(
    r'"""(?:\\.|[^\\])*?"""|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*.*?\*/', re.DOTALL)
TEST_ANNOTATION_RE = re.compile(
    r"@(?:org\.junit\.jupiter\.api\.Test|org\.junit\.jupiter\.params\.ParameterizedTest|Test|ParameterizedTest)"
    r"(?![\w.])")


@dataclasses.dataclass(frozen=True)
class Finding:
    path: str
    kind: str
    detail: str
    output: str = ""


def strip_literals_and_comments(source):
    return LITERAL_OR_COMMENT_RE.sub(" ", source)


def has_test_method(source):
    return TEST_ANNOTATION_RE.search(strip_literals_and_comments(source)) is not None


def is_stub(source):
    return source.split("\n", 1)[0].strip() == STUB_MARKER


def is_test_file(path):
    return path.startswith(TEST_ROOT) and path.endswith(TEST_FILE_SUFFIX)


def is_methodless(file, exempt_stubs):
    if file.is_symlink():
        return True
    source = file.read_text(encoding="utf-8", errors="replace")
    return not (exempt_stubs and is_stub(source)) and not has_test_method(source)


def methodless_test_files(repo_root, paths, exempt_stubs):
    return [Finding(path, NO_TEST_METHOD, "no test method")
            for path in sorted(paths)
            if is_test_file(path) and is_methodless(repo_root / path, exempt_stubs)]


def added_test_files(repo_root, base_sha):
    diff = subprocess.run(["git", "diff", "--cached", "--name-status", "--no-renames", "-z", base_sha, "--"],
                          cwd=repo_root, check=True, capture_output=True, text=True, encoding="utf-8").stdout
    fields = diff.split("\0")[:-1]
    return [path for status, path in zip(fields[::2], fields[1::2]) if status == "A" and is_test_file(path)]


def printable(path):
    return "".join(c if c.isprintable() else "?" for c in path)


def reject(message):
    print(f"::error::tester gate rejected: {message}")
    return 1


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--base", required=True)
    p.add_argument("--repo-root", default=".")
    p.add_argument("--test-compile", action="store_true")
    a = p.parse_args(argv)
    repo_root = pathlib.Path(a.repo_root)

    try:
        added = added_test_files(repo_root, a.base)
    except subprocess.CalledProcessError as e:
        print(f"check_tester_output: git diff failed: {e.stderr.strip()[:500]}", file=sys.stderr)
        return 2
    findings = methodless_test_files(repo_root, added, exempt_stubs=True)
    for finding in findings:
        reject(f"{printable(finding.path)}: {finding.detail}")
    if findings:
        return 1
    if a.test_compile:
        sys.stdout.flush()
        code = subprocess.run(["mvn", *TEST_COMPILE_ARGS], cwd=repo_root).returncode
        if code:
            return reject(f"test-compile failed (exit {code})")
    print(f"tester gate passed: {len(added)} new test file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
