#!/usr/bin/python3 -I
"""Run Maven on model-written code in a container with no network, no host environment and no host files
except ./app and the dependency cache that tools/sandbox_fetch.py filled, both mounted read-only and copied.

Usage, from the repository root: sandbox-mvn [mvn arguments]

Agent jobs hold model credentials, so model-written code must never run on the runner itself. Nothing the
caller passes reaches docker: every argument goes to the mvn inside the container. There is no option to
open the network. Standard library only: the workflow installs this one file as /usr/local/bin/sandbox-mvn.
"""
import pathlib, subprocess, sys

IMAGE = "maven:3.9-eclipse-temurin-21@sha256:99e61abcff91a9b1333463bd8451fb18495d6eba9250ac66a338b518f8278320"
CACHE_VOLUME = "factory-m2"
CACHE_PATH = "/m2"
TIMEOUT_S = 590
UNPRIVILEGED_USER = "65534:65534"
CACHE_COPY = "/tmp/m2"
COPY_THEN_RUN = ('set -e; export HOME=/tmp; mkdir /tmp/work; cp -r /src/app /tmp/work/app; rm -rf /tmp/work/app/target; '
                 f'cp -r {CACHE_PATH} {CACHE_COPY}; '
                 f'cd /tmp/work; exec timeout {TIMEOUT_S} "$@"')


class SandboxError(Exception):
    pass


def docker_run(app_dir, program, *, network, user, cache_mode):
    app = pathlib.Path(app_dir)
    if app.is_symlink() or not app.is_dir():
        raise SandboxError(f"not a plain directory: {app}")
    return ["docker", "run", "--rm", "--network", network, "--user", user,
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "4096",
            "--mount", f"type=bind,source={app.resolve()},target=/src/app,readonly",
            "--mount", f"type=volume,source={CACHE_VOLUME},target={CACHE_PATH}{cache_mode}",
            "--entrypoint", "sh", IMAGE, "-c", COPY_THEN_RUN, "sh", *program]


def isolated(app_dir, program):
    return docker_run(app_dir, program, network="none", user=UNPRIVILEGED_USER, cache_mode=",readonly")


def offline_maven(app_dir, mvn_args):
    return isolated(app_dir, ["mvn", f"-Dmaven.repo.local={CACHE_COPY}", "-o", *mvn_args])


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        command = offline_maven(pathlib.Path.cwd() / "app", args)
    except SandboxError as e:
        print(f"sandbox-mvn: {e}", file=sys.stderr)
        return 2
    return subprocess.run(command, stdin=subprocess.DEVNULL).returncode


if __name__ == "__main__":
    sys.exit(main())
