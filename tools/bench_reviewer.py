"""Time reviewer configurations on real PR diffs, with the same prompt 50-review sends.

  python tools/bench_reviewer.py --repo OWNER/REPO --pr 92 --pr 94
      --config grok-4.7 --config grok-4.7:medium --config grok-4.7:low --config <other-deployment>

A configuration is <Azure deployment>[:<reasoning_effort>]. It calls AZURE_AI_V1_ENDPOINT with
AZURE_OPENAI_API_KEY and asks for the key when unset. One call per configuration, PR and run, never
retried, so the seconds are what a single attempt costs. Run it from the repository root.
"""
import argparse, getpass, json, os, pathlib, subprocess, sys, time, urllib.error, urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from review import (MAX_DIFF, REASONING_EFFORTS, InfraFailure, parse_json_object,  # noqa: E402
                    review_user, well_formed)

DEFAULT_CONFIGS = ("grok-4.7", "grok-4.7:medium", "grok-4.7:low")


def parse_config(text):
    model, _, effort = text.partition(":")
    if not model or (effort and effort not in REASONING_EFFORTS):
        raise ValueError(f"--config {text!r}: expected <deployment>[:{'|'.join(REASONING_EFFORTS)}]")
    return model, effort or None


def sender(endpoint, key):
    if not endpoint.startswith("https://"):
        raise ValueError("AZURE_AI_V1_ENDPOINT must be an https URL; the key is never sent in clear")
    url = endpoint.rstrip("/") + "/chat/completions"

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
    except TimeoutError:
        row["result"] = "timeout"
    except (urllib.error.URLError, InfraFailure, KeyError, IndexError, TypeError, ValueError) as e:
        row["result"] = f"unusable: {e}"
    row["seconds"] = round(time.monotonic() - started, 1)
    return row


def _read_answer(row, model, answer):
    usage = answer.get("usage") or {}
    row["tokens_in"] = usage.get("prompt_tokens") or 0
    row["tokens_out"] = usage.get("completion_tokens") or 0
    row["reasoning_tokens"] = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    parsed = parse_json_object(answer["choices"][0]["message"]["content"])
    if not isinstance(parsed, dict):
        raise InfraFailure(f"{model} returned no JSON object")
    row["findings"] = well_formed(parsed, model)


def table_line(pr, row):
    reasoning = "-" if row["reasoning_tokens"] is None else row["reasoning_tokens"]
    return (f"#{pr:<4} {row['config']:<32} {row['seconds']:>7}s  in {row['tokens_in']:>6}  out {row['tokens_out']:>5}"
            f"  reasoning {reasoning:>6}  findings {len(row['findings']):>2}  {row['result']}")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--repo", required=True)
    p.add_argument("--pr", type=int, action="append", required=True)
    p.add_argument("--config", action="append")
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--timeout", type=int, default=600)
    p.add_argument("--out", default="bench-review.json")
    a = p.parse_args(argv)
    configs = [parse_config(c) for c in a.config or DEFAULT_CONFIGS]
    endpoint = os.environ.get("AZURE_AI_V1_ENDPOINT") or input("AZURE_AI_V1_ENDPOINT: ").strip()
    key = os.environ.get("AZURE_OPENAI_API_KEY") or getpass.getpass("AZURE_OPENAI_API_KEY (hidden): ").strip()
    send = sender(endpoint, key)
    system = pathlib.Path("factory/prompts/review.md").read_text(encoding="utf-8")
    rows = []
    for pr in a.pr:
        user = review_user("", diff_of(a.repo, pr))
        for config in configs:
            for _ in range(a.runs):
                row = dict(run_once(config, system, user, send, a.timeout), pr=pr)
                rows.append(row)
                print(table_line(pr, row), flush=True)
                pathlib.Path(a.out).write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"findings per call are in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
