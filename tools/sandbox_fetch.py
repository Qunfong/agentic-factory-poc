"""Fill the Maven cache that sandbox-mvn reads offline, by building ./app once with network access.

Usage, from a checkout of trusted code only (the workflow's own commit): python3 tools/sandbox_fetch.py

It runs in the same image, with no host environment, but with network and a writable cache, so never
point it at code an agent wrote. It is not installed with sandbox-mvn: an agent cannot reach it.
"""
import pathlib, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import sandbox_mvn  # noqa: E402

FETCH_ARGS = ("-B", "-q", "-f", "app/pom.xml", "verify")


def fetch_command(app_dir):
    return sandbox_mvn.docker_run(app_dir, ["mvn", f"-Dmaven.repo.local={sandbox_mvn.CACHE_PATH}", *FETCH_ARGS],
                                  network="bridge", user="0:0", cache_mode="")


def main():
    return subprocess.run(fetch_command(pathlib.Path.cwd() / "app"), stdin=subprocess.DEVNULL).returncode


if __name__ == "__main__":
    sys.exit(main())
