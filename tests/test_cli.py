"""End-to-end tests of the `quill.py` command: what a user actually sees."""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_cli(source, *flags):
    with tempfile.NamedTemporaryFile("w", suffix=".quill", delete=False) as f:
        f.write(source)
    try:
        proc = subprocess.run([sys.executable, os.path.join(ROOT, "quill.py"), *flags, f.name],
                              capture_output=True, text=True, timeout=60)
        return proc.returncode, proc.stdout, proc.stderr
    finally:
        os.unlink(f.name)


class CliTests(unittest.TestCase):
    def test_success(self):
        self.assertEqual(run_cli('print("hi")'), (0, "hi\n", ""))

    def test_all_syntax_errors_reported_at_once(self):
        code, out, err = run_cli("let = 1\nprint(2)\nlet y = (\nlet = 3")
        self.assertEqual(code, 65)
        self.assertEqual(out, "")                    # nothing ran
        self.assertEqual(err.count("Syntax error at"), 3)
        self.assertIn("Found 3 syntax errors.", err)

    def test_all_name_errors_reported_at_once(self):
        code, out, err = run_cli("print(aa)\nprint(bb)")
        self.assertEqual(code, 65)
        self.assertEqual(err.count("Name error at"), 2)
        self.assertIn("Found 2 name errors.", err)

    def test_single_error_has_no_summary_line(self):
        code, _, err = run_cli("let = 1")
        self.assertEqual(code, 65)
        self.assertNotIn("Found", err)

    def test_runtime_error_exit_code(self):
        for flags in ((), ("--tree",)):
            with self.subTest(flags=flags):
                code, out, err = run_cli('print("before")\nprint(1 / 0)', *flags)
                self.assertEqual((code, out), (70, "before\n"))
                self.assertIn("Division by zero", err)


if __name__ == "__main__":
    unittest.main()
