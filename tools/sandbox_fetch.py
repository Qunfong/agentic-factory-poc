"""Fill the Maven cache that sandbox-mvn reads offline, with network access.

Usage, from a checkout of trusted code only (the workflow's own commit): python3 tools/sandbox_fetch.py

It runs in the sandbox image, with no host environment, but with network and a writable cache. It replaces
app/src with one empty class and one empty test before building, so it needs app/pom.xml only: a failing or
non-compiling project cannot stop the agents that have to fix it, and no project source runs with network.
The pom's plugins do run, so it must still be a trusted one. Not installed with sandbox-mvn.
"""
import pathlib, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import sandbox_mvn  # noqa: E402

FETCH_ARGS = ("-B", "-q", "-f", "app/pom.xml", "clean", "verify")
MAIN_FILE = "app/src/main/java/prime/Prime.java"
MAIN_SOURCE = "package prime; public class Prime { public static void main(String[] args) { } }"
TEST_FILE = "app/src/test/java/prime/PrimeTest.java"
TEST_SOURCE = "package prime; class PrimeTest { @org.junit.jupiter.api.Test void primes() { } }"
REPLACE_SOURCES = (f'set -e; rm -rf app/src; mkdir -p "$(dirname {MAIN_FILE})" "$(dirname {TEST_FILE})"; '
                   f'echo "$1" > {MAIN_FILE}; echo "$2" > {TEST_FILE}; shift 2; exec "$@"')


def fetch_command(app_dir):
    maven = ["mvn", f"-Dmaven.repo.local={sandbox_mvn.CACHE_PATH}", *FETCH_ARGS]
    return sandbox_mvn.docker_run(app_dir, ["sh", "-c", REPLACE_SOURCES, "sh", MAIN_SOURCE, TEST_SOURCE, *maven],
                                  network="bridge", user="0:0", cache_mode="")


def main():
    return subprocess.run(fetch_command(pathlib.Path.cwd() / "app"), stdin=subprocess.DEVNULL).returncode


if __name__ == "__main__":
    sys.exit(main())
