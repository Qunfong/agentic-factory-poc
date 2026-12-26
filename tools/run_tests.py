"""Run tools/tests with one process per test file, several at a time.

Usage: python tools/run_tests.py [--dir tools/tests] [--jobs N] [-v]

Fails when a file fails, cannot be loaded or runs no test, when there is no test file, and when a test
file sits in a subdirectory, which this runner would not run.
"""
import argparse, concurrent.futures, os, pathlib, re, subprocess, sys, time

TESTS = pathlib.Path(__file__).resolve().parent / "tests"
RAN = re.compile(r"^Ran (\d+) tests? in", re.M)


def run_file(directory, name, verbose):
    command = [sys.executable, "-m", "unittest", "discover", "-s", str(directory), "-p", name]
    started = time.monotonic()
    done = subprocess.run(command + (["-v"] if verbose else []), stdin=subprocess.DEVNULL, capture_output=True,
                          encoding="utf-8", errors="replace")
    ran = RAN.findall(done.stderr)
    count = int(ran[-1]) if ran else 0
    return name, count, done.returncode == 0 and count > 0, time.monotonic() - started, done.stdout + done.stderr


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dir", default=str(TESTS))
    p.add_argument("--jobs", type=int, default=min(8, 2 * (os.cpu_count() or 2)))
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    directory = pathlib.Path(a.dir)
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
            if not ok:
                failed.append(name)
    print(f"{total} tests in {len(names)} files, {time.monotonic() - started:.0f}s")
    if nested:
        print(f"test files in subdirectories are not run: {', '.join(nested)}")
    if failed or nested or not names:
        print(f"FAILED: {', '.join(sorted(failed)) or 'no test files'}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
