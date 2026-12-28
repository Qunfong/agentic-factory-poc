"""Every external action a workflow uses is pinned to a full commit SHA."""
import pathlib, re, unittest

WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"
USES = re.compile(r"""^[^#\n]*?\buses["']?:\s*["']?([^\s"',}#]+)""", re.M)
PINNED = re.compile(r"[^@]+@[0-9a-f]{40}")


def unpinned(text):
    return [ref for ref in USES.findall(text) if not ref.startswith("./") and not PINNED.fullmatch(ref)]


class ActionPinTest(unittest.TestCase):
    def test_external_actions_are_pinned_to_a_commit(self):
        paths = sorted(WORKFLOWS.glob("*.y*ml"))
        self.assertTrue(paths)
        found = {p.name: unpinned(p.read_text(encoding="utf-8")) for p in paths}
        self.assertEqual({name: refs for name, refs in found.items() if refs}, {})

    def test_a_tag_a_branch_and_a_short_sha_are_reported(self):
        text = ("- uses: actions/checkout@v7\n"
                "  uses: 'owner/action@main'\n"
                "- {uses: owner/action@3d3c42e}\n")
        self.assertEqual(unpinned(text), ["actions/checkout@v7", "owner/action@main", "owner/action@3d3c42e"])

    def test_a_quoted_uses_key_is_read(self):
        text = '- "uses": actions/checkout@v7\n- {\'uses\': owner/action@main}\n'
        self.assertEqual(unpinned(text), ["actions/checkout@v7", "owner/action@main"])

    def test_a_full_sha_and_a_local_workflow_pass(self):
        text = f"- uses: owner/action@{'a' * 40}\n  uses: ./.github/workflows/publish.yml\n"
        self.assertEqual(unpinned(text), [])


if __name__ == "__main__":
    unittest.main()
