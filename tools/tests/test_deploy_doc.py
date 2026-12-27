import pathlib, re, unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOC = (ROOT / "docs" / "deploy-vercel.md").read_text(encoding="utf-8")


class DeployDocTest(unittest.TestCase):
    def test_smoke_test_curls_fail_on_http_errors(self):
        commands = [line for line in DOC.splitlines() if line.startswith("curl ")]
        self.assertEqual(3, len(commands))
        for command in commands:
            self.assertRegex(command, r"^curl (-\S*f\S*|--fail)\s")

    def test_stated_limits_match_the_application(self):
        properties = (ROOT / "app/src/main/resources/application.properties").read_text(encoding="utf-8")
        cap = re.search(r"^meter\.limits\.max-readings=(\d+)$", properties, re.M).group(1)
        self.assertNotIn("record counts are not bounded", DOC)
        self.assertIn(f"{cap} readings", DOC)
        self.assertIn("number of meters is not capped", DOC.lower())


if __name__ == "__main__":
    unittest.main()
