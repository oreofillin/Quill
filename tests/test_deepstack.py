"""Tests for deepstack.run_deep: Quill runs on a big-stack thread (Q-02)."""

import sys
import threading
import unittest

from deepstack import MAX_FRAMES, run_deep
from errors import QuillError
from interpreter import QuillRuntimeError
from parser import parse
from quill import run_source
from tests.engine import Interpreter


class RunDeepTests(unittest.TestCase):
    def test_returns_value(self):
        self.assertEqual(run_deep(lambda a, b: a + b, 2, 3), 5)

    def test_runs_on_another_thread(self):
        self.assertIsNot(run_deep(threading.current_thread), threading.current_thread())

    def test_exception_propagates_unchanged(self):
        err = QuillError("boom", 3, 4)
        def fail():
            raise err
        with self.assertRaises(QuillError) as ctx:
            run_deep(fail)
        self.assertIs(ctx.exception, err)

    def test_raises_recursion_limit_only_while_running(self):
        before = sys.getrecursionlimit()
        inside = run_deep(sys.getrecursionlimit)
        self.assertEqual(inside, MAX_FRAMES)
        self.assertEqual(sys.getrecursionlimit(), before)   # restored after

    def test_nested_call_stays_on_same_thread(self):
        outer = run_deep(lambda: (threading.current_thread(),
                                  run_deep(threading.current_thread)))
        self.assertIs(outer[0], outer[1])


class DeepProgramTests(unittest.TestCase):
    def test_runaway_recursion_is_a_clean_error(self):
        with self.assertRaises(QuillRuntimeError) as ctx:
            Interpreter(output=lambda s: None).run(
                parse("fn f(n) { return f(n + 1) }\nf(0)"))
        self.assertIn("Stack overflow", ctx.exception.message)
        self.assertEqual(ctx.exception.line, 1)

    def test_deeply_nested_source_parses_via_cli_pipeline(self):
        # 2,000 nested parens crashed the parser with a Python traceback before Q-02.
        lines = []
        run_source("print(" + "(" * 2000 + "1" + ")" * 2000 + ")",
                   Interpreter(output=lines.append))
        self.assertEqual(lines, ["1"])

    def test_deeply_nested_lists(self):
        lines = []
        run_source("let x = " + "[" * 1500 + "]" * 1500 + "\nprint(len(x))",
                   Interpreter(output=lines.append))
        self.assertEqual(lines, ["1"])


if __name__ == "__main__":
    unittest.main()
