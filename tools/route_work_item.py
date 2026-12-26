"""Decide whether a work item is manual: print "true" when any declared path reaches tools/, else "false".

The factory's roles cannot test tools/ code, and the guards and their tests live there, so no agent builds it.
Usage: python tools/route_work_item.py < issue-body
"""
import fnmatch, sys

MANUAL_ROOT = "tools"
PATHS_PREFIX = "Paths:"


def declared_paths(body):
    return [path for line in body.splitlines() if line.startswith(PATHS_PREFIX)
            for path in (item.strip().strip("`") for item in line[len(PATHS_PREFIX):].split(","))
            if path]


def reaches_manual_root(path):
    first = path.removeprefix("./").split("/")[0].casefold()
    return fnmatch.fnmatchcase(MANUAL_ROOT, first)


def is_manual(body):
    return any(map(reaches_manual_root, declared_paths(body)))


def main():
    body = sys.stdin.buffer.read().decode("utf-8")
    print("true" if is_manual(body) else "false")


if __name__ == "__main__":
    main()
