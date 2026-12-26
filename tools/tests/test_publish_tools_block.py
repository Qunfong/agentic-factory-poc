import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import publish  # noqa: E402
import route_work_item  # noqa: E402

TOOLS_PATHS = ("tools/publish.py", "tools/tests/test_publish.py", "tools/**", "./tools/a.py", "`tools/a.py`",
               "Tools/a.py", "TOOLS/**", "./Tools/a.py", "tools", "**", "**/*.py", "*/a.py", "t*/a.py")


class BuilderToolsBlockTest(unittest.TestCase):
    def test_builder_may_not_declare_a_path_that_reaches_tools(self):
        for path in TOOLS_PATHS:
            with self.subTest(path=path):
                with self.assertRaises(publish.Rejected):
                    publish.builder_allowed_paths(["app/src/main/**", path])

    def test_guard_rejects_everything_the_route_gate_calls_manual(self):
        for path in TOOLS_PATHS:
            with self.subTest(path=path):
                self.assertTrue(route_work_item.is_manual(f"Paths: {path}"))

    def test_paths_outside_tools_stay_allowed(self):
        paths = ["app/src/main/**", "app/pom.xml", "docs/tools/a.md", "*.md", "toolsmith/a.py"]
        self.assertEqual(paths, publish.builder_allowed_paths(paths))


if __name__ == "__main__":
    unittest.main()
