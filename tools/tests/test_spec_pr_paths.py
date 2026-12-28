import json, pathlib, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import acceptance_scope  # noqa: E402


class SpecPrPathsTest(unittest.TestCase):
    def test_only_the_features_spec_and_proposed_adrs_are_inside(self):
        changed = ["docs/specs/F9/spec.md", "docs/adr/proposed-x.md", "docs/specs/F8/spec.md",
                   "app/src/main/A.java", "docs/adr/accepted.md"]
        self.assertEqual(acceptance_scope.outside_spec_paths("F9", changed),
                         ["app/src/main/A.java", "docs/adr/accepted.md", "docs/specs/F8/spec.md"])

    def read(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "changed.txt"
            path.write_bytes(text.encode("utf-8"))
            return acceptance_scope.changed_paths(path)

    def test_a_path_holding_a_line_break_stays_one_path(self):
        paths = ["docs/specs/F9/a\ndocs/specs/F9/b", "app/x\u2028y"]
        text = "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in paths)
        self.assertEqual(self.read(text), paths)

    def test_a_changed_list_that_is_not_json_strings_is_refused(self):
        for text in ("app/src/main/A.java\n", "7\n"):
            with self.subTest(text), self.assertRaises((ValueError, acceptance_scope.ScopeError)):
                self.read(text)

    def test_verify_lists_the_changed_files_as_json_strings(self):
        verify = (ROOT / ".github/workflows/40-verify.yml").read_text(encoding="utf-8")
        self.assertIn("(.previous_filename // empty) | @json'", verify)

    def test_verify_passes_the_changed_files_to_the_scope_tool(self):
        verify = (ROOT / ".github/workflows/40-verify.yml").read_text(encoding="utf-8")
        self.assertIn('--changed "$RUNNER_TEMP/changed.txt"', verify)


if __name__ == "__main__":
    unittest.main()
