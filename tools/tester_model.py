"""Print the model factory/models.yaml gives the tester role.

Usage: python3 tools/tester_model.py
Standard library only, so it runs on a bare runner.
"""
import pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from load_skills import parse_block, top_level_block  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]


def tester_model(root=ROOT):
    text = (root / "factory/models.yaml").read_text(encoding="utf-8")

    def section(key):
        return parse_block(top_level_block(text, key))[key]

    return section("families")[section("roles")["tester"]]["model"]


def main(root=ROOT):
    try:
        print(tester_model(root))
    except KeyError as e:
        sys.exit(f"::error::factory/models.yaml has no {e} for the tester role")


if __name__ == "__main__":
    main()
