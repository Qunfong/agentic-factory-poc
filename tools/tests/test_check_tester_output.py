import contextlib, io, pathlib, subprocess, sys, tempfile, unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import check_tester_output as cto  # noqa: E402

PKG = "app/src/test/java/com/example"


class HasTestMethodTest(unittest.TestCase):
    def test_test_annotations_count(self):
        for source in ("@Test void a() {}", "@ParameterizedTest void a() {}",
                       "@org.junit.jupiter.api.Test void a() {}",
                       "@org.junit.jupiter.params.ParameterizedTest void a() {}",
                       "class A { @Nested class B { @Test void a() {} } }",
                       'String url = "/meters/*"; @Test void a() {}',
                       'String url = "http://x"; @Test void a() {}'):
            self.assertTrue(cto.has_test_method(source), source)

    def test_commented_out_or_other_annotations_do_not_count(self):
        for source in ("// @Test\nvoid a() {}", "/* @Test void a() {} */", "@TestFactory void a() {}",
                       "@TestMethodOrder(X.class) class A {}", "class A {}"):
            self.assertFalse(cto.has_test_method(source), source)


class IsStubTest(unittest.TestCase):
    def test_an_annotation_inside_a_string_does_not_count(self):
        for source in ('class A { String s = "@Test void a() {}"; }', 'class A { String s = """\n@Test\n"""; }'):
            self.assertFalse(cto.has_test_method(source), source)
        self.assertTrue(cto.has_test_method('class A { String s = "//"; @Test void a() {} }'))

    def test_only_the_first_line_counts(self):
        self.assertTrue(cto.is_stub("// factory-test-stub\nclass A {}"))
        self.assertFalse(cto.is_stub("class A {}\n// factory-test-stub"))
        self.assertFalse(cto.is_stub(""))


class MethodlessTestFilesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def write(self, path, content):
        full = self.root / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8")
        return path

    def test_reports_only_methodless_test_classes(self):
        paths = [self.write(f"{PKG}/EmptyTest.java", "class EmptyTest {}"),
                 self.write(f"{PKG}/GoodTest.java", "@Test void a() {}"),
                 self.write(f"{PKG}/Helper.java", "class Helper {}")]
        findings = cto.methodless_test_files(self.root, paths, exempt_stubs=True)
        self.assertEqual([(f.path, f.kind) for f in findings], [(f"{PKG}/EmptyTest.java", "no-test-method")])

    def test_stub_is_exempt_only_on_request(self):
        paths = [self.write(f"{PKG}/StubTest.java", "// factory-test-stub\nclass StubTest {}")]
        self.assertEqual(cto.methodless_test_files(self.root, paths, exempt_stubs=True), [])
        self.assertEqual(len(cto.methodless_test_files(self.root, paths, exempt_stubs=False)), 1)


class GateCliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.git("init", "-q")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q",
                 "--allow-empty", "-m", "base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def stage(self, path, content):
        full = self.root / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8")
        self.git("add", path)

    def gate(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cto.main(["--base", self.base, "--repo-root", str(self.root)])
        return code, out.getvalue()

    def test_an_added_methodless_test_file_is_rejected_without_quoting_it(self):
        self.stage(f"{PKG}/EmptyTest.java", "class EmptyTest { int secretContent; }")
        code, out = self.gate()
        self.assertEqual(code, 1)
        self.assertIn(f"::error::tester gate rejected: {PKG}/EmptyTest.java: no test method", out)
        self.assertNotIn("secretContent", out)

    def test_a_good_patch_passes(self):
        self.stage(f"{PKG}/GoodTest.java", "class GoodTest { @Test void a() {} }")
        self.assertEqual(self.gate()[0], 0)

    def test_an_unknown_base_is_a_usage_error(self):
        self.base = "0" * 40
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.gate()[0], 2)


if __name__ == "__main__":
    unittest.main()
