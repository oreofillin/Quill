"""Tests for deepstack.run_deep: Quill runs on a big-stack thread (Q-02)."""

import sys
import threading
import unittest

from deepstack import CHEAP_FRAMES, MAX_FRAMES, STACK_SIZES, frame_limit, run_deep
from errors import QuillError
from interpreter import QuillRuntimeError
from quill_parser import parse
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
        self.assertEqual(inside, frame_limit(STACK_SIZES[0]))
        self.assertEqual(sys.getrecursionlimit(), before)   # restored after

    def test_nested_call_stays_on_same_thread(self):
        outer = run_deep(lambda: (threading.current_thread(),
                                  run_deep(threading.current_thread)))
        self.assertIs(outer[0], outer[1])


class FrameLimitTests(unittest.TestCase):
    """The recursion cap depends on how expensive Python frames are (P-11)."""

    GB = 1024 << 20

    def test_old_python_is_capped_for_memory(self):
        self.assertEqual(frame_limit(self.GB, cheap_frames=False), MAX_FRAMES)

    def test_new_python_uses_the_whole_stack_budget(self):
        self.assertEqual(frame_limit(self.GB, cheap_frames=True), self.GB // 2560)

    def test_never_more_than_the_stack_can_hold(self):
        # Small fallback stacks: the stack budget wins on every version.
        for cheap in (False, True):
            self.assertEqual(frame_limit(64 << 20, cheap_frames=cheap), (64 << 20) // 2560)

    def test_version_switch(self):
        self.assertEqual(CHEAP_FRAMES, sys.version_info >= (3, 11))


DEPTH_SRC = "fn d(n) {{ if n == 0 {{ return 0 }}\n return 1 + d(n - 1) }}\nprint(d({}))"


class DeepProgramTests(unittest.TestCase):
    def deep(self, n):
        lines = []
        run_source(DEPTH_SRC.format(n), Interpreter(output=lines.append))
        return lines

    def test_recursion_depth_for_this_python(self):
        # ~50,000 calls on 3.9/3.10; ~104,000 on 3.11+.
        n = 95_000 if CHEAP_FRAMES else 45_000
        self.assertEqual(self.deep(n), [str(n)])

    def test_past_the_limit_is_a_clean_error(self):
        n = 110_000 if CHEAP_FRAMES else 55_000
        with self.assertRaises(QuillRuntimeError) as ctx:
            self.deep(n)
        self.assertIn("Stack overflow", ctx.exception.message)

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
