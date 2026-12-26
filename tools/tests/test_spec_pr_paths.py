import pathlib, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import acceptance_scope  # noqa: E402


class SpecPrPathsTest(unittest.TestCase):
    def test_only_the_features_spec_and_proposed_adrs_are_inside(self):
        changed = ["docs/specs/F9/spec.md", "docs/adr/proposed-x.md", "docs/specs/F8/spec.md",
                   "app/src/main/A.java", "docs/adr/accepted.md"]
        self.assertEqual(acceptance_scope.outside_spec_paths("F9", changed),
                         ["app/src/main/A.java", "docs/adr/accepted.md", "docs/specs/F8/spec.md"])

    def test_verify_passes_the_changed_files_to_the_scope_tool(self):
        verify = (ROOT / ".github/workflows/40-verify.yml").read_text(encoding="utf-8")
        self.assertIn('--changed "$RUNNER_TEMP/changed.txt"', verify)


if __name__ == "__main__":
    unittest.main()
