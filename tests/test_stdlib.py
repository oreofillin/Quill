"""Tests for the standard library (stdlib.py), on whichever engine
QUILL_ENGINE selects. Callbacks into Quill are also compared across engines
in test_engines.py."""

import unittest

from interpreter import QuillRuntimeError
from quill_parser import parse
from tests.engine import Interpreter


def ev(src):
    """Value of a single Quill expression."""
    return Interpreter(output=lambda s: None).run(parse(src))


def out(src):
    lines = []
    Interpreter(output=lines.append).run(parse(src))
    return lines


class StdlibTestCase(unittest.TestCase):
    def check(self, cases):
        for src, expected in cases:
            with self.subTest(src=src):
                result = ev(src)
                self.assertEqual(result, expected)
                self.assertIs(type(result), type(expected))   # 3 vs 3.0, 1 vs true

    def check_errors(self, cases):
        for src, msg in cases:
            with self.subTest(src=src), self.assertRaises(QuillRuntimeError) as ctx:
                ev(src)
            self.assertIn(msg, ctx.exception.message)


class StringTests(StdlibTestCase):
    def test_case_and_trim(self):
        self.check([('upper("Quill 1")', "QUILL 1"), ('lower("QuIll")', "quill"),
                    ('trim("  a b \\n")', "a b"), ('trim("")', "")])

    def test_replace(self):
        self.check([('replace("a-b-c", "-", "+")', "a+b+c"), ('replace("aaa", "a", "")', ""),
                    ('replace("abc", "x", "y")', "abc")])

    def test_starts_ends(self):
        self.check([('starts_with("quill", "qu")', True), ('starts_with("quill", "")', True),
                    ('ends_with("quill", "ill")', True), ('ends_with("quill", "q")', False)])

    def test_join(self):
        self.check([('join(["a", "b", "c"], ", ")', "a, b, c"), ('join(["a", "b"])', "ab"),
                    ("join([])", ""), ('join(split("x y z"), "-")', "x-y-z"),
                    ('join(map([1, 2], str), "+")', "1+2")])

    def test_errors(self):
        self.check_errors([
            ("upper(5)", "upper() needs a string, got number"),
            ('join([1, 2], ",")', "item 0 is a number. Use map(xs, str) to convert"),
            ('join("ab")', "join() needs a list as its 1st argument, got string"),
            ('join(["a"], 1)', "join() needs a string as its 2nd argument, got number"),
            ("join()", "join() takes 1 or 2 arguments but got 0"),
            ('replace("a", "", "b")', "can't search for an empty string"),
            ('replace("a", "a", 1)', "replace() needs a string as its 3rd argument"),
        ])


class SearchAndSequenceTests(StdlibTestCase):
    def test_contains_and_index_of(self):
        self.check([('contains("hello", "ell")', True), ('contains("hello", "")', True),
                    ("contains([1, 2, 3], 3)", True), ("contains([[1]], [1])", True),
                    # Quill equality: true is not 1, so this is false.
                    ("contains([1], true)", False),
                    ("index_of([5, 6, 7], 7)", 2), ('index_of("banana", "an")', 1),
                    ("index_of([1], 2)", -1), ('index_of("abc", "z")', -1)])

    def test_slice(self):
        self.check([('slice("hello", 1, 3)', "el"), ('slice("hello", 2)', "llo"),
                    ("slice([1, 2, 3, 4], -2)", [3, 4]), ('slice("hi", 0, 99)', "hi"),
                    ("slice([1, 2, 3], 2, 1)", [])])

    def test_slice_returns_a_copy(self):
        self.assertEqual(out("let a = [1, 2]\nlet b = slice(a, 0)\npush(b, 3)\nprint(a, b)"),
                         ["[1, 2] [1, 2, 3]"])

    def test_reverse(self):
        self.check([('reverse("abc")', "cba"), ("reverse([1, 2, 3])", [3, 2, 1]), ("reverse([])", [])])
        self.assertEqual(out("let a = [1, 2]\nlet b = reverse(a)\nprint(a, b)"), ["[1, 2] [2, 1]"])

    def test_errors(self):
        self.check_errors([
            ('contains({"a": 1}, "a")', "contains() needs a string or list as its 1st argument, got map"),
            ('contains("abc", 1)', "can only search a string for a string, got number"),
            ('slice("abc", 1.5)', "slice() needs a whole number as its 2nd argument, got number"),
            ('slice("abc", true)', "needs a whole number"),
            ("slice([1])", "slice() takes 2 or 3 arguments but got 1"),
            ("reverse(5)", "reverse() needs a string or list, got number"),
        ])


class HigherOrderTests(StdlibTestCase):
    def test_map_filter_reduce(self):
        self.check([("map([1, 2, 3], fn(x) { return x * x })", [1, 4, 9]),
                    ("map([], fn(x) { return x })", []),
                    ("map([1, 2], str)", ["1", "2"]),          # a built-in as the function
                    ("filter(range(10), fn(n) { return n % 3 == 0 })", [0, 3, 6, 9]),
                    # Quill truthiness: 0 and "" are truthy; only false/nil drop items.
                    ('filter([0, "", nil, false, 1], fn(x) { return x })', [0, "", 1]),
                    ("reduce([1, 2, 3, 4], fn(a, x) { return a * x }, 1)", 24),
                    ("reduce([], fn(a, x) { return a + x }, 7)", 7)])

    def test_callbacks_are_closures(self):
        self.assertEqual(out("""
fn scale_all(xs, k) { return map(xs, fn(x) { return x * k }) }
print(scale_all([1, 2], 5))"""), ["[5, 10]"])

    def test_return_inside_callback_loop(self):
        self.check([("filter([1, 5, 9], fn(x) { for y in [1] { while true { return x > 4 } } })", [5, 9])])

    def test_callback_mutating_list_is_safe(self):
        # map works on a snapshot, like `for`, so pushing inside doesn't loop forever.
        self.assertEqual(out("let xs = [1, 2]\nprint(map(xs, fn(x) { push(xs, x)\n return x }), xs)"),
                         ["[1, 2] [1, 2, 1, 2]"])

    def test_sort(self):
        self.check([("sort([3, 1, 2.5])", [1, 2.5, 3]), ('sort(["b", "a", "B"])', ["B", "a", "b"]),
                    ("sort([])", []),
                    ('sort(["pear", "fig", "apple"], len)', ["fig", "pear", "apple"]),
                    # Stable: equal keys keep their original order.
                    ('sort(["bb", "a", "cc", "d"], len)', ["a", "d", "bb", "cc"]),
                    ("sort([1, 2, 3], fn(x) { return -x })", [3, 2, 1])])
        self.assertEqual(out("let xs = [2, 1]\nlet ys = sort(xs)\nprint(xs, ys)"), ["[2, 1] [1, 2]"])

    def test_errors(self):
        self.check_errors([
            ("map([1], 5)", "map() needs a function as its 2nd argument, got number"),
            ("map(5, str)", "map() needs a list as its 1st argument, got number"),
            ("map([1], fn(a, b) { })", "anonymous fn takes 2 arguments but got 1"),
            ("reduce([1], fn(x) { }, 0)", "anonymous fn takes 1 argument but got 2"),
            ("map([1, 0], fn(x) { return 1 / x })", "Division by zero"),
            ('sort([1, "a"])', "sort() can't compare number and string"),
            ("sort([[1]])", "sort() can only order numbers or strings, got list"),
            ("sort([1, 2], fn(x) { return nil })", "sort() can only order numbers or strings, got nil"),
            ("sort([1], 2, 3)", "sort() takes 1 or 2 arguments but got 3"),
        ])

    def test_error_inside_callback_points_into_callback(self):
        with self.assertRaises(QuillRuntimeError) as ctx:
            ev("map([0],\n fn(x) { return 1 / x })")
        self.assertEqual(ctx.exception.line, 2)


class NumberTests(StdlibTestCase):
    def test_sum_min_max_abs(self):
        self.check([("sum([1, 2, 3])", 6), ("sum([1, 2.5])", 3.5), ("sum([])", 0),
                    ("min([3, 1, 2])", 1), ("max(4, 9, 2)", 9), ('min(["b", "a"])', "a"),
                    ("max([1, 1.5])", 1.5), ("abs(-3)", 3), ("abs(2.5)", 2.5)])

    def test_rounding(self):
        self.check([("round(2.5)", 3), ("round(-2.5)", -3), ("round(2.4)", 2), ("round(7)", 7),
                    ("round(2.675, 2)", 2.68), ("round(3.14159, 3)", 3.142), ("round(2.04, 1)", 2),
                    ("floor(-1.5)", -2), ("floor(3)", 3), ("ceil(1.2)", 2), ("ceil(-1.2)", -1)])

    def test_sqrt(self):
        self.check([("sqrt(16)", 4), ("sqrt(0)", 0), ("sqrt(2.25)", 1.5)])
        self.assertAlmostEqual(ev("sqrt(2)"), 2 ** 0.5)

    def test_errors(self):
        self.check_errors([
            ("min([])", "min() of an empty list"),
            ("max()", "max() needs a list or at least 2 values"),
            ("min(5)", "min() needs a list (or 2+ values), got number"),
            ('max(1, "a")', "max() can't compare number and string"),
            ('sum([1, "2"])', "item 1 is a string"),
            ("abs(true)", "abs() needs a number, got bool"),
            ("round(1, -1)", "round() digits can't be negative, got -1"),
            ("round(1, 0.5)", "round() needs a whole number as its 2nd argument"),
            ("sqrt(-4)", "sqrt() of a negative number"),
            ('floor("1")', "floor() needs a number, got string"),
        ])


if __name__ == "__main__":
    unittest.main()
