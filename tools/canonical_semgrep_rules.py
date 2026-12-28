"""Rewrite a fetched Semgrep ruleset into one byte form, so a digest pins its rules, not their serialisation.

Usage: python tools/canonical_semgrep_rules.py <fetched> <canonical>

semgrep.dev answers the same URL with YAML or JSON, depending on which client filled its CDN cache first.
Pin and scan the output file, never the fetched one.
"""
import argparse, json, pathlib, re, sys

import yaml


class JsonScalarLoader(yaml.SafeLoader):
    yaml_implicit_resolvers = {}


for tag, pattern in (("null", r"~|null|Null|NULL|"),
                     ("bool", r"true|True|TRUE|false|False|FALSE"),
                     ("int", r"-?(?:0|[1-9][0-9]*)"),
                     ("float", r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+(?:[eE][-+]?[0-9]+)?|[eE][-+]?[0-9]+)"
                               r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN)")):
    JsonScalarLoader.add_implicit_resolver(f"tag:yaml.org,2002:{tag}", re.compile(rf"^(?:{pattern})$"), None)


MERGE_TAG = "tag:yaml.org,2002:merge"


def refuse_duplicates(keys):
    seen = set()
    for key in keys:
        if key in seen:
            raise ValueError(f"duplicate key {key!r}")
        seen.add(key)


def unique_mapping(pairs):
    refuse_duplicates(key for key, _ in pairs)
    return dict(pairs)


def construct_unique_mapping(loader, node):
    if any(key.tag == MERGE_TAG or (key.value == "<<" and not key.style) for key, _ in node.value):
        raise ValueError("merge key `<<` is not supported")
    refuse_duplicates([(key.tag, key.value) for key, _ in node.value if isinstance(key, yaml.ScalarNode)])
    yield from loader.construct_yaml_map(node)


JsonScalarLoader.add_constructor("tag:yaml.org,2002:map", construct_unique_mapping)


def parse(data):
    try:
        return json.loads(data, object_pairs_hook=unique_mapping)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return yaml.load(data, Loader=JsonScalarLoader)


def canonical(data):
    document = parse(data)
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
    try:
        pathlib.Path(a.canonical).write_bytes(out)
    except OSError as error:
        print(f"::error::semgrep ruleset not written: {' '.join(str(error).split())}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
