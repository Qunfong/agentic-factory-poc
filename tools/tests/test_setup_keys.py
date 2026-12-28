import json, pathlib, shutil, subprocess, tempfile, unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "collab" / "setup-keys.ps1"
SHELL = shutil.which("pwsh") or shutil.which("powershell")

PRELUDE = """
class FakeEnv {
  static [hashtable] $Store = @{}
  static [string] GetEnvironmentVariable([string]$name, [string]$scope) { return [FakeEnv]::Store[$name] }
  static [void] SetEnvironmentVariable([string]$name, [string]$value, [string]$scope) { [FakeEnv]::Store[$name] = $value }
}
$answers = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'answers.json') | ConvertFrom-Json
function Read-Host($Prompt, [switch]$AsSecureString) {
  $name = ($Prompt -split ' ')[0]
  $value = [string]$answers.$name
  if (-not $AsSecureString) { return $value }
  $secure = New-Object Security.SecureString
  $value.ToCharArray() | ForEach-Object { $secure.AppendChar($_) }
  $secure
}
"""


@unittest.skipUnless(SHELL, "PowerShell is not installed")
class SetupKeysTest(unittest.TestCase):
    def run_with(self, **answers):
        source = SCRIPT.read_text(encoding="utf-8").replace("[Environment]::", "[FakeEnv]::")
        self.assertNotIn("[Environment]", source)
        head, _, body = source.partition("param([switch]$GitHub)")
        with tempfile.TemporaryDirectory() as directory:
            folder = pathlib.Path(directory)
            (folder / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
            (folder / "run.ps1").write_text(head + "param([switch]$GitHub)\n" + PRELUDE + body, encoding="utf-8")
            return subprocess.run([SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(folder / "run.ps1")],
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)

    def test_all_required_values_set_ends_with_done(self):
        done = self.run_with(AZURE_OPENAI_API_KEY="dummy-key", AZURE_OPENAI_ENDPOINT="https://example.invalid")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("Done.", done.stdout)
        self.assertNotIn("dummy-key", done.stdout + done.stderr)

    def test_an_empty_required_value_fails_and_is_named(self):
        for missing in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT"):
            with self.subTest(missing):
                answers = {"AZURE_OPENAI_API_KEY": "dummy-key", "AZURE_OPENAI_ENDPOINT": "https://example.invalid"}
                del answers[missing]
                done = self.run_with(**answers)
                output = done.stdout + done.stderr
                self.assertEqual(1, done.returncode, output)
                self.assertNotIn("Done.", done.stdout)
                self.assertIn(f"missing required: {missing}", output)


if __name__ == "__main__":
    unittest.main()
