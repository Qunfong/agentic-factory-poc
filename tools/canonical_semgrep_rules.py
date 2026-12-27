"""Rewrite a fetched Semgrep ruleset into one byte form, so a digest pins its rules, not their serialisation.

Usage: python tools/canonical_semgrep_rules.py <fetched> <canonical>

semgrep.dev answers the same URL with YAML or JSON, depending on which client filled its CDN cache first.
Pin and scan the output file, never the fetched one.
"""
import argparse, json, pathlib, sys

import yaml


def canonical(data):
    document = yaml.safe_load(data)
    if not isinstance(document, dict) or not isinstance(document.get("rules"), list) or not document["rules"]:
        raise ValueError("no non-empty `rules` list")
    text = json.dumps({"rules": document["rules"]}, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return (text + "\n").encode("utf-8")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("fetched")
    p.add_argument("canonical")
    a = p.parse_args(argv)
    try:
        out = canonical(pathlib.Path(a.fetched).read_bytes())
    except (OSError, ValueError, TypeError, yaml.YAMLError) as error:
        print(f"::error::semgrep ruleset unreadable: {' '.join(str(error).split())}")
        return 1
    pathlib.Path(a.canonical).write_bytes(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
