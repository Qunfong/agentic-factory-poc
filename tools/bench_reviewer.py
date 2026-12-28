"""Time reviewer configurations on real PR diffs, with the same prompt 50-review sends.

  python tools/bench_reviewer.py --repo OWNER/REPO --pr 92 --pr 94
      --config <deployment> --config <other-deployment>:low

  python tools/bench_reviewer.py --diff-file tools/reviewer_eval/seeded.diff
      --expected tools/reviewer_eval/expected.json --config <deployment> --runs 3

The second form measures quality: the diff holds planted defects, and each line reports how many a
call caught (same file, within LINE_TOLERANCE lines) and how many findings matched none of them.

A configuration is <Azure deployment>[:<reasoning_effort>]. The endpoint comes from the environment or
the repository variable AZURE_AI_V1_ENDPOINT, the key from AZURE_OPENAI_API_KEY or a hidden prompt. One call per configuration, PR and run, never
retried, so the seconds are what a single attempt costs. Run it from the repository root.
"""
import argparse, json, pathlib, subprocess, sys, time, urllib.error, urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from responses_api import base_url, settings  # noqa: E402
from review import (MAX_DIFF, REASONING_EFFORTS, InfraFailure, parse_json_object,  # noqa: E402
                    review_user, well_formed)


LINE_TOLERANCE = 3


def locate(diff, expected):
    added, path, line = [], None, 0
    for text in diff.splitlines():
        if text.startswith("+++ "):
            path = text[4:].removeprefix("b/")
        elif text.startswith("@@"):
            line = int(text.split("+", 1)[1].split(",")[0].split(" ")[0])
        elif text.startswith(("+", " ")):
            if text.startswith("+"):
                added.append((path, line, text[1:]))
            line += 1
    found = []
    for defect in expected:
        lines = [n for p, n, text in added if p == defect["file"] and defect["marker"] in text]
        if len(lines) != 1:
            raise ValueError(f"defect {defect['id']}: marker matches {len(lines)} lines, expected exactly one")
        found.append({"id": defect["id"], "file": defect["file"], "line": lines[0]})
    return found


def _points_at(finding, defect):
    named, real = finding["file"].removeprefix("./").removeprefix("a/").removeprefix("b/"), defect["file"]
    return ((named == real or real.endswith("/" + named))
            and finding["line_start"] - LINE_TOLERANCE <= defect["line"] <= finding["line_end"] + LINE_TOLERANCE)


def score(findings, defects):
    caught = [d["id"] for d in defects if any(_points_at(f, d) for f in findings)]
    extra = sum(not any(_points_at(f, d) for d in defects) for f in findings)
    return caught, extra


def quality_line(row, defects):
    if row["result"] != "ok":
        return ""
    caught, extra = score(row["findings"], defects)
    missed = [d["id"] for d in defects if d["id"] not in caught]
    return f"      caught {len(caught)}/{len(defects)}, extra {extra}, missed: {', '.join(missed) or 'none'}"


def parse_config(text):
    model, _, effort = text.partition(":")
    if not model or (effort and effort not in REASONING_EFFORTS):
        raise ValueError(f"--config {text!r}: expected <deployment>[:{'|'.join(REASONING_EFFORTS)}]")
    return model, effort or None


def sender(endpoint, key):
    if not endpoint.startswith("https://"):
        raise ValueError("AZURE_AI_V1_ENDPOINT must be an https URL; the key is never sent in clear")
    url = base_url(endpoint) + "/chat/completions"

    def send(body, timeout):
        request = urllib.request.Request(url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)

    return send


def diff_of(repo, pr):
    return subprocess.run(["gh", "pr", "diff", str(pr), "-R", repo], capture_output=True, encoding="utf-8",
                          errors="replace", check=True).stdout[:MAX_DIFF]


def run_once(config, system, user, send, timeout):
    model, effort = config
    body = {"model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if effort:
        body["reasoning_effort"] = effort
    row = {"config": f"{model}:{effort or 'default'}", "result": "ok", "tokens_in": 0, "tokens_out": 0,
           "reasoning_tokens": None, "findings": []}
    started = time.monotonic()
    try:
        _read_answer(row, model, send(body, timeout))
    except urllib.error.HTTPError as e:
        row["result"] = f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}"
    except (OSError, InfraFailure, KeyError, IndexError, TypeError, ValueError) as e:
        row["result"] = "timeout" if _timed_out(e) else f"unusable: {e}"
    row["seconds"] = round(time.monotonic() - started, 1)
    return row


def _timed_out(error):
    return isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError)


def _read_answer(row, model, answer):
    usage = answer.get("usage") or {}
    row["tokens_in"] = usage.get("prompt_tokens") or 0
    row["tokens_out"] = usage.get("completion_tokens") or 0
    row["reasoning_tokens"] = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    parsed = parse_json_object(answer["choices"][0]["message"]["content"])
    if not isinstance(parsed, dict):
        raise InfraFailure(f"{model} returned no JSON object")
    row["findings"] = well_formed(parsed, model)


def table_line(source, row):
    reasoning = "-" if row["reasoning_tokens"] is None else row["reasoning_tokens"]
    return (f"{source:<14} {row['config']:<32} {row['seconds']:>7}s  in {row['tokens_in']:>6}  out {row['tokens_out']:>5}"
            f"  reasoning {reasoning:>6}  findings {len(row['findings']):>2}  {row['result']}")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--repo")
    p.add_argument("--pr", type=int, action="append", default=[])
    p.add_argument("--diff-file", action="append", default=[])
    p.add_argument("--expected", help="JSON list of planted defects; scores every call against it")
    p.add_argument("--config", action="append", required=True)
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--timeout", type=int, default=600)
    p.add_argument("--out", default="bench-review.json")
    a = p.parse_args(argv)
    if not (a.pr or a.diff_file) or (a.pr and not a.repo):
        p.error("give --diff-file, or --pr together with --repo")
    if a.expected and (a.pr or not a.diff_file):
        p.error("--expected scores planted defects: give it with --diff-file and without --pr")
    configs = [parse_config(c) for c in a.config]
    endpoint, key = settings()
    send = sender(endpoint, key)
    system = pathlib.Path("factory/prompts/review.md").read_text(encoding="utf-8")
    rows = []
    expected = json.loads(pathlib.Path(a.expected).read_text(encoding="utf-8")) if a.expected else None
    diffs = [(f"#{n}", lambda n=n: diff_of(a.repo, n)) for n in a.pr]
    diffs += [(pathlib.Path(path).name, lambda path=path: pathlib.Path(path).read_text(encoding="utf-8"))
              for path in a.diff_file]
    for name, read in diffs:
        diff = read()
        if expected is not None and len(diff) > MAX_DIFF:
            sys.exit(f"{name} is longer than the {MAX_DIFF} characters the model gets; not scored")
        defects = locate(diff, expected) if expected is not None else None
        user = review_user("", diff[:MAX_DIFF])
        for config in configs:
            for _ in range(a.runs):
                row = dict(run_once(config, system, user, send, a.timeout), source=name)
                rows.append(row)
                print(table_line(name, row), flush=True)
                if defects is not None and (quality := quality_line(row, defects)):
                    print(quality, flush=True)
                pathlib.Path(a.out).write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"findings per call are in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
