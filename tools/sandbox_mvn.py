#!/usr/bin/python3 -I
"""Run Maven on model-written code in a container with no network, no host environment and no host files
except ./app, ./README.md (the project's tests read it) and the dependency cache that tools/sandbox_fetch.py
filled, all mounted read-only and copied.

Usage, from the repository root: sandbox-mvn [mvn arguments]

Agent jobs hold model credentials, so model-written code must never run on the runner itself. Nothing the
caller passes reaches docker: every argument goes to the mvn inside the container. There is no option to
open the network. Memory, writable storage and run time are capped. Standard library only: the workflow installs this one file as /usr/local/bin/sandbox-mvn.
"""
import pathlib, re, signal, subprocess, sys, uuid

IMAGE = "maven:3.9-eclipse-temurin-21@sha256:99e61abcff91a9b1333463bd8451fb18495d6eba9250ac66a338b518f8278320"
CACHE_VOLUME = "factory-m2"
CACHE_PATH = "/m2"
TIMEOUT_S = 570
KILL_AFTER_S = 10
HOST_DEADLINE_S = 590
CLEANUP_TIMEOUT_S = 30
TIMED_OUT = 124
MEMORY = "6g"
SCRATCH = "/tmp:rw,exec,nosuid,nodev,size=3g,mode=1777"
LIMITS = ("--memory", MEMORY, "--memory-swap", MEMORY, "--read-only", "--tmpfs", SCRATCH)
UNPRIVILEGED_USER = "65534:65534"
CACHE_COPY = "/tmp/m2"
ROOT_FILES = ("README.md",)
COPY_THEN_RUN = ('set -e; export HOME=/tmp; mkdir /tmp/work; cp -r /src/app /tmp/work/app; rm -rf /tmp/work/app/target; '
                 'for f in /src/*; do [ ! -f "$f" ] || cp "$f" /tmp/work/; done; '
                 f'cp -r {CACHE_PATH} {CACHE_COPY}; '
                 f'cd /tmp/work; exec timeout --kill-after={KILL_AFTER_S} {TIMEOUT_S} "$@"')


ALREADY_GONE = re.compile(r"(Error response from daemon: |Error: )No such container: \S+\s*")


class SandboxError(Exception):
    pass


def docker_run(app_dir, program, *, network, user, cache_mode, limits=()):
    app = pathlib.Path(app_dir)
    if app.is_symlink() or not app.is_dir():
        raise SandboxError(f"not a plain directory: {app}")
    return ["docker", "run", "--rm", "--name", f"factory-mvn-{uuid.uuid4().hex}", "--network", network, "--user", user, *limits,
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "4096",
            "--mount", f"type=bind,source={app.resolve()},target=/src/app,readonly",
            *root_file_mounts(app.resolve().parent),
            "--mount", f"type=volume,source={CACHE_VOLUME},target={CACHE_PATH}{cache_mode}",
            "--entrypoint", "sh", IMAGE, "-c", COPY_THEN_RUN, "sh", *program]


def root_file_mounts(root):
    for name in ROOT_FILES:
        file = root / name
        if file.is_file() and not file.is_symlink():
            yield "--mount"
            yield f"type=bind,source={file},target=/src/{name},readonly"


def isolated(app_dir, program):
    return docker_run(app_dir, program, network="none", user=UNPRIVILEGED_USER, cache_mode=",readonly",
                      limits=LIMITS)


def offline_maven(app_dir, mvn_args):
    return isolated(app_dir, ["mvn", f"-Dmaven.repo.local={CACHE_COPY}", "-o", *mvn_args])


def removal_outcome(name):
    try:
        done = subprocess.run(["docker", "rm", "--force", name], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=CLEANUP_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired):
        return "failed"
    if ALREADY_GONE.fullmatch(done.stderr):
        return "absent"
    return "removed" if done.returncode == 0 else "failed"


def remove_or_report(command):
    previous = signal.signal(signal.SIGTERM, signal.SIG_IGN)
    try:
        outcome = removal_outcome(command[command.index("--name") + 1])
    finally:
        signal.signal(signal.SIGTERM, previous)
    if outcome == "failed":
        print("sandbox-mvn: the container could not be removed", file=sys.stderr)
    elif outcome == "absent":
        print("sandbox-mvn: no container to remove; one that docker may still be starting would stay",
              file=sys.stderr)


def stop_on_signal(signum, frame):
    sys.exit(TIMED_OUT)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        command = offline_maven(pathlib.Path.cwd() / "app", args)
    except SandboxError as e:
        print(f"sandbox-mvn: {e}", file=sys.stderr)
        return 2
    return run_with_deadline(command)


def run_with_deadline(command):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, timeout=HOST_DEADLINE_S).returncode
    except subprocess.TimeoutExpired:
        print(f"sandbox-mvn: stopped after {HOST_DEADLINE_S}s", file=sys.stderr)
        remove_or_report(command)
        return TIMED_OUT
    except BaseException:
        remove_or_report(command)
        raise


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop_on_signal)
    sys.exit(main())
