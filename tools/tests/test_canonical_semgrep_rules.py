import json, pathlib, subprocess, sys, tempfile, unittest

TOOL = pathlib.Path(__file__).resolve().parents[1] / "canonical_semgrep_rules.py"

YAML_FORM = """rules:
- id: a.b
  message: A long message
    folded over two lines ‒ with non-ASCII
  severity: ERROR
  languages:
  - java
  pattern: |
    foo($X);
"""

JSON_FORM = json.dumps({"rules": [{"pattern": "foo($X);\n", "languages": ["java"], "severity": "ERROR",
                                   "message": "A long message folded over two lines ‒ with non-ASCII", "id": "a.b"}]})


SCALARS_YAML = """rules:
- id: a
  strings: [yes, no, on, off, Yes, OFF, y, 010, 1:30, 1_000, 2026-01-01, =, "true", "1e-07"]
  booleans: [true, false, True, FALSE]
  numbers: [0, -12, 1.5, 1e-07, 1.0e-07, 2E+3]
  nulls: [null, Null, ~]
  empty:
"""

SCALARS_JSON = """{"rules": [{"id": "a",
  "strings": ["yes", "no", "on", "off", "Yes", "OFF", "y", "010", "1:30", "1_000", "2026-01-01", "=", "true", "1e-07"],
  "booleans": [true, false, true, false],
  "numbers": [0, -12, 1.5, 1e-07, 1e-07, 2E+3],
  "nulls": [null, null, null],
  "empty": null}]}"""


class CanonicalRulesTest(unittest.TestCase):
    def run_tool(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = pathlib.Path(tmp, "raw"), pathlib.Path(tmp, "java.yml")
            source.write_bytes(text.encode("utf-8"))
            done = subprocess.run([sys.executable, str(TOOL), str(source), str(target)], capture_output=True,
                                  encoding="utf-8", errors="replace")
            return done, target.read_bytes() if target.exists() else None

    def canonical(self, text):
        done, out = self.run_tool(text)
        self.assertEqual(done.returncode, 0, done.stderr)
        return out

    def test_yaml_and_json_serialisations_give_identical_bytes(self):
        self.assertEqual(self.canonical(YAML_FORM), self.canonical(JSON_FORM))

    def test_scalars_mean_the_same_in_both_serialisations(self):
        self.assertEqual(self.canonical(SCALARS_YAML), self.canonical(SCALARS_JSON))

    def test_json_is_read_as_json(self):
        text = '{"rules":[{"id":"a","message":"tab\\there \\ud83d\\ude00"}]}'
        self.assertEqual(json.loads(self.canonical(text)), json.loads(text))

    def test_registry_metadata_outside_the_rules_is_dropped(self):
        with_metadata = json.dumps({"missed": 181, **json.loads(JSON_FORM)})
        self.assertEqual(self.canonical(with_metadata), self.canonical(YAML_FORM))

    def test_output_holds_the_same_rules(self):
        self.assertEqual(json.loads(self.canonical(YAML_FORM)), json.loads(JSON_FORM))

    def test_a_changed_rule_changes_the_bytes(self):
        for old, new in (("foo($X);", "bar($X);"), ("ERROR", "INFO"), ('"java"', '"kotlin"')):
            with self.subTest(old=old):
                self.assertNotEqual(self.canonical(JSON_FORM), self.canonical(JSON_FORM.replace(old, new)))

    def test_rule_order_changes_the_bytes(self):
        one, two = {"id": "a"}, {"id": "b"}
        self.assertNotEqual(self.canonical(json.dumps({"rules": [one, two]})),
                            self.canonical(json.dumps({"rules": [two, one]})))

    def test_anything_but_a_ruleset_fails_and_writes_nothing(self):
        for text in ("", "<html>503</html>", '{"error": "not found"}', "rules: []", "rules: nope",
                     "rules: [", "rules:\n- id: a\n  n: .nan\n", '{"rules":[{"id":"a","n":NaN}]}',
                     "!!python/object/apply:os.system ['exit 0']"):
            with self.subTest(text=text):
                done, out = self.run_tool(text)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn("::error::semgrep ruleset unreadable", done.stdout)
                self.assertIsNone(out)


if __name__ == "__main__":
    unittest.main()
