"""Run tools/tests with one process per test file, several at a time.

Usage: python tools/run_tests.py [--dir tools/tests] [--jobs N] [-v]

Fails when a file fails, cannot be loaded or runs no test, when there is no test file, when a test
file sits in a subdirectory, which this runner would not run, and when there is a linked directory.
Each test process reports its count in a file of its own, so what a test prints is never counted.
"""
import argparse, concurrent.futures, os, pathlib, subprocess, sys, tempfile, time

TESTS = pathlib.Path(__file__).resolve().parent / "tests"
CHILD = """
import pathlib, sys, unittest
report, arguments = sys.argv[1], sys.argv[2:]
del sys.argv[1:]
result = unittest.main(module=None, argv=["unittest", "discover", *arguments], exit=False).result
pathlib.Path(report).write_text(str(result.testsRun))
sys.exit(not result.wasSuccessful())
"""
WARNING = "::warning::"


def run_file(directory, name, verbose):
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        report = pathlib.Path(tmp, "count")
        command = [sys.executable, "-c", CHILD, str(report), "-s", str(directory), "-p", name]
        done = subprocess.run(command + (["-v"] if verbose else []), stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", errors="replace")
        count = int(report.read_text()) if report.is_file() else 0
    return name, count, done.returncode == 0 and count > 0, time.monotonic() - started, done.stdout + done.stderr


def is_link(path):
    return os.path.islink(path) or getattr(os.path, "isjunction", lambda _: False)(path)


def linked_directories(directory):
    found = []
    for parent, children, _ in os.walk(directory):
        links = [child for child in children if is_link(os.path.join(parent, child))]
        found += [os.path.relpath(os.path.join(parent, child), directory) for child in links]
        children[:] = [child for child in children if child not in links]
    return sorted(found)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dir", default=str(TESTS))
    p.add_argument("--jobs", type=int, default=min(8, 2 * (os.cpu_count() or 2)))
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    directory = pathlib.Path(a.dir)
    if not directory.is_dir():
        print(f"FAILED: no such test directory: {directory}")
        return 1
    linked = linked_directories(directory)
    names = sorted(path.name for path in directory.glob("test*.py"))
    nested = sorted(str(path.relative_to(directory)) for path in directory.rglob("test*.py") if path.parent != directory)
    total, failed, started = 0, [], time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        for future in concurrent.futures.as_completed(pool.submit(run_file, a.dir, n, a.verbose) for n in names):
            name, count, ok, seconds, output = future.result()
            total += count
            print(f"{'ok  ' if ok else 'FAIL'} {seconds:6.1f}s {count:4d} tests  {name}", flush=True)
            if a.verbose or not ok:
                print(output, flush=True)
            else:
                for line in output.splitlines():
                    if line.startswith(WARNING):
                        print(line, flush=True)
            if not ok:
                failed.append(name)
    print(f"{total} tests in {len(names)} files, {time.monotonic() - started:.0f}s")
    if nested:
        print(f"test files in subdirectories are not run: {', '.join(nested)}")
    if linked:
        print(f"linked directories are not allowed: {', '.join(linked)}")
    if failed or nested or linked or not names:
        print(f"FAILED: {', '.join(sorted(failed)) or ('test layout' if names else 'no test files')}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
