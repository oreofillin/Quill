"""End-to-end tests of the `quill.py` command: what a user actually sees."""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def quill(*args, stdin=None):
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "quill.py"), *args],
                          input=stdin, capture_output=True, text=True, timeout=60)
    return proc.returncode, proc.stdout, proc.stderr


def run_cli(source, *flags):
    data = source if isinstance(source, bytes) else source.encode("utf-8")
    with tempfile.NamedTemporaryFile("wb", suffix=".quill", delete=False) as f:
        f.write(data)
    try:
        return quill(*flags, f.name)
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


    def test_help(self):
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                code, out, err = quill(flag)
                self.assertEqual((code, err), (0, ""))
                self.assertIn("Usage:", out)
                self.assertIn("--tree", out)

    def test_bad_arguments(self):
        code, out, err = quill("--bogus")
        self.assertEqual((code, out), (64, ""))
        self.assertIn("Usage:", err)

    def test_missing_file(self):
        code, _, err = quill("no_such_file.quill")
        self.assertEqual(code, 66)
        self.assertIn("can't open 'no_such_file.quill'", err)

    def test_file_that_is_not_utf8(self):
        code, out, err = run_cli(b'print(1)\nprint("caf\xe9")\n')
        self.assertEqual((code, out), (65, ""))
        self.assertIn("isn't UTF-8 text (byte 0xe9 on line 2)", err)
        self.assertNotIn("Traceback", err)

    def test_crlf_line_endings(self):
        self.assertEqual(run_cli('let x = 1\r\nprint(x)\r\n'), (0, "1\n", ""))

    def test_piped_repl(self):
        # No terminal, so no line editing/history file; input still works.
        code, out, _ = quill(stdin="let a = 6\na * 7\n")
        self.assertEqual(code, 0)
        self.assertIn("42", out)


if __name__ == "__main__":
    unittest.main()
