"""
Differential tests: run the same programs through BOTH engines (the tree-walker
and the closure compiler) and require identical results -- same printed output,
or the same error message at the same line and column.

The tree-walker is simple and trusted; the compiler is fast and specialized.
Comparing them catches any fast path that quietly behaves differently.
"""

import glob
import os
import unittest

from compiler import CompiledInterpreter
from errors import QuillError
from interpreter import Interpreter as TreeWalkInterpreter
from quill_parser import parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def outcome(engine_cls, source):
    """Everything observable about running `source`: printed lines + any error."""
    lines = []
    try:
        result = engine_cls(output=lines.append).run(parse(source))
        return ("ok", lines, repr(result))
    except QuillError as e:
        return ("error", lines, type(e).__name__, e.message, e.line, e.col)


# Small programs aimed at the compiler's specialized paths and edge cases.
EDGE_CASES = {
    "const_right_ops": "let x = 5\nprint(x + 1, x - 1, x < 6, x <= 5, x > 4, x >= 6, x == 5, x == 5.0)",
    "const_right_on_floats": "let x = 2.5\nprint(x + 1, x < 3, x == 2.5)",
    "const_right_type_errors": 'let s = "a"\nprint(s + 1)',
    "const_right_compare_error": 'let s = "a"\nprint(s < 1)',
    "const_right_eq_other_types": 'print("1" == 1, nil == 0, true == 1, [1] == 1)',
    # Same checks with variables on BOTH sides, so the general (non-constant)
    # fast paths are exercised too.
    "general_ops_numbers": "let a = 7\nlet b = 2\nlet f = 2.0\nprint(a + b, a - b, a * b, a / b, a % b, a < b, a <= b, a > b, a >= b, a == b, a != b, b == f)",
    # Boundaries: comparison bugs (< vs <=) only show when both sides are equal.
    "general_compare_boundaries": "let a = 2\nlet b = 2\nlet c = 3\nprint(a < b, a <= b, a > b, a >= b, a < c, c > a, a >= c, c <= a)",
    "const_compare_boundaries": "let x = 5\nprint(x < 5, x <= 5, x > 5, x >= 5, x < 6, x > 4, x == 5, x == 4)",
    "string_compare_boundaries": 'let a = "b"\nlet b = "b"\nprint(a < b, a <= b, a > b, a >= b)',
    "general_eq_mixed_types": 'let t = true\nlet one = 1\nlet n = nil\nlet z = 0\nlet s = "1"\nprint(t == one, n == z, s == one, one != t, [1] == [1], {"a": 1} == {"a": 1})',
    "general_bool_arith_error": "let t = true\nlet one = 1\nprint(one + t)",
    "general_mul_error": 'let s = "ab"\nlet n = 3\nprint(s * n)',
    "general_compare_error": 'let s = "a"\nlet n = 1\nprint(n < s)',
    "string_concat_and_compare": 'let a = "ab"\nlet b = "cd"\nprint(a + b, a < b, a >= b)',
    "list_concat": "print([1] + [2])",
    "bool_arith_error": "print(true + 1)",
    "bool_arith_error_const": "let t = true\nprint(t - 1)",
    "negate_error": 'let s = "x"\nprint(-s)',
    "division": "print(6 / 2, 7 / 2, 7 % 3, -7 % 3)",
    "division_by_zero": "let z = 0\nprint(1 / z)",
    "mod_by_zero": "print(5 % 0)",
    "nested_returns": "fn f(n) { while true { for i in range(10) { if i == n { return i * 10 } } } }\nprint(f(3))",
    "break_continue_nested": """
for i in range(4) {
    if i == 1 { continue }
    let j = 0
    while true {
        j = j + 1
        if j > i { break }
    }
    print(i, j)
}""",
    "return_from_block_in_function": "fn f() { { { return 7 } } }\nprint(f())",
    "bare_return": "fn f() { return }\nprint(f())",
    "implicit_nil": "fn f() { let x = 1 }\nprint(f())",
    "deep_scope_access": """
fn a() {
    let x = "a"
    fn b() {
        let y = "b"
        fn c() {
            let z = "c"
            fn d() { return x + y + z }
            return d()
        }
        return c()
    }
    return b()
}
print(a())""",
    "assign_through_depths": """
let g = 0
fn outer() {
    let o = 0
    fn inner() {
        g = g + 1
        o = o + 10
        return o
    }
    inner()
    return inner()
}
print(outer(), g)""",
    "scope_elision_block_with_assignment": "let x = 1\nif true { x = x + 1 }\nprint(x)",
    "block_with_let_gets_scope": 'let x = "out"\nif true { let x = "in"\n print(x) }\nprint(x)',
    "closure_per_iteration": "let fs = []\nfor i in range(3) { fn g() { return i }\n push(fs, g) }\nprint(fs[0](), fs[1](), fs[2]())",
    "used_before_defined_runtime": "fn outer() {\n fn early() { return later }\n early()\n let later = 1\n}\nouter()",
    "index_fast_and_slow_paths": 'let xs = [1, 2, 3]\nprint(xs[0], xs[-1], "abc"[1], {"k": 9}["k"])',
    "index_out_of_range": "let xs = [1]\nprint(xs[5])",
    "index_assign_paths": 'let xs = [0, 0]\nxs[-1] = 5\nlet m = {}\nm["a"] = 1\nprint(xs, m)',
    "string_index_assign_error": 'let s = "hi"\ns[0] = "H"',
    "call_non_function": "let x = 5\nx()",
    "arity_error": "fn f(a, b) { }\nf(1)",
    "builtin_arity_error": "len(1, 2)",
    "stack_overflow": "fn f() { return f() }\nf()",
    "logical_values": 'print(nil or "d", 0 and "x", false or nil, not nil, not 0)',
    "map_key_errors": "let m = {[1]: 2}",
    "for_over_map_and_string": 'for k in {"a": 1, "b": 2} { print(k) }\nfor c in "hey" { print(c) }',
    "for_loop_error": "for x in 5 { }",
    "lambda_basics": 'let sq = fn(x) { return x * x }\nprint(sq(4), sq, fn() {}, fn(a, b) { return a - b }(9, 4))',
    "lambda_closure_counter": "fn c() { let n = 0\n return fn() { n = n + 1\n return n } }\nlet a = c()\na()\nprint(a(), c()())",
    "lambda_local_recursion": "fn f() { let fib = fn(n) { if n < 2 { return n } return fib(n - 1) + fib(n - 2) }\n return fib(15) }\nprint(f())",
    "lambda_in_loop_captures_iteration": "let fs = []\nfor i in range(3) { push(fs, fn() { return i * 10 }) }\nprint(fs[0](), fs[1](), fs[2]())",
    "lambda_returns_from_nested_loop": "let f = fn(xs) { for x in xs { while true { return x } } }\nprint(f([7, 8]))",
    "lambda_arity_error_anonymous": "fn(x) { }(1, 2)",
    "lambda_arity_error_named": "let g = fn(a, b) { }\ng(1)",
    "lambda_called_during_initializer": "fn f() { let g = fn() { return g }()\n }\nf()",
    "lambda_scope_elision_body": "let x = 1\nlet f = fn() { if true { x = x + 1 }\n return x }\nprint(f(), f())",
    # Built-ins that call back into Quill code: the one engine-specific part of stdlib.
    "stdlib_callbacks": 'print(map([1, 2, 3], fn(x) { return x * x }), filter(range(6), fn(n) { return n % 2 == 0 }), reduce([1, 2, 3], fn(a, x) { return a + x }, 10))',
    "stdlib_callback_closure_and_builtin": 'fn scale(xs, k) { return map(xs, fn(x) { return x * k }) }\nprint(scale([1, 2], 3), map([1, 2], str), sort(["ccc", "a", "bb"], len))',
    "stdlib_callback_return_from_loop": "print(filter([1, 5, 9], fn(x) { for y in [1] { while true { return x > 4 } } }))",
    "stdlib_callback_mutates_global": "let calls = 0\nlet r = map([1, 2, 3], fn(x) { calls = calls + 1\n return calls })\nprint(r, calls)",
    "stdlib_callback_recursion": "let fact = fn(n) { if n < 2 { return 1 } return n * fact(n - 1) }\nprint(map([3, 5], fact))",
    "stdlib_callback_error_location": "map([1, 0], fn(x) {\n return 1 / x })",
    "stdlib_callback_arity_error": "map([1], fn(a, b) { })",
    "stdlib_callback_not_function": "filter([1], 5)",
    "stdlib_sort_key_error": 'sort([1, 2], fn(x) { return nil })',
    "stdlib_non_callback": 'print(join(["a", "b"], "-"), slice("hello", 1, 3), round(2.5), sqrt(16), min(3, 1), contains([1], true))',
    "try_catch_message": 'try { num("x") } catch e { print(e) }\ntry { [1][9] } catch e { print(e) }\ntry { 1 / 0 } catch { print("bare") }',
    "try_throw_values": 'try { throw {"code": 1} } catch e { print(e) }\ntry { throw nil } catch e { print(e) }\ntry { throw [1, 2] } catch e { print(len(e)) }',
    "try_signals_pass_through": "fn f(xs) { for x in xs { try { if x == 0 { continue }\n if x > 2 { return x }\n if x == 2 { break } } catch e { } }\n return -1 }\nprint(f([0, 3]), f([1, 2, 9]))",
    "try_return_value_from_handler": "fn f() { try { throw 1 } catch e { return e + 1 } }\nprint(f())",
    "try_nested_rethrow": 'try { try { throw "a" } catch e { throw e + "b" } } catch e { print(e) }',
    "try_handler_scope_and_closures": "let e = 0\nlet fs = []\nfor i in range(3) { try { throw i } catch e { push(fs, fn() { return e }) } }\nprint(fs[0](), fs[2](), e)",
    "try_handler_with_let": 'try { throw "x" } catch err { let msg = "got " + err\n print(msg) }',
    "try_block_with_let_scope": "let x = 1\ntry { let x = 2\n print(x)\n throw x } catch e { print(x, e) }",
    "try_error_in_handler": "try { 1 / 0 } catch e {\n [][0] }",
    "try_uncaught_throw": 'fn f() { throw "deep" }\nf()',
    "try_partial_effects_kept": "let xs = []\ntry { push(xs, 1)\n 1 / 0 } catch { }\nprint(xs)",
    "try_stack_overflow_message": "fn f() { return f() }\ntry { f() } catch e { print(e) }",
    "repl_echo_value": "1 + 2",
    "repl_no_echo_for_assign": "let x = 1\nx = 2",
    # Q-12: rich map keys and cyclic values, through every map code path.
    "map_keys_rich": 'let g = {}\ng[[0, 1]] = "a"\ng[true] = "t"\ng[1] = "one"\ng[nil] = "n"\nprint(g, g[[0, 1]], g[true], g[1], len(g))',
    "map_keys_literal_and_order": 'let m = {[2]: 1, {"x": 1, "y": 2}: 2, false: 3}\nprint(m[{"y": 2, "x": 1}], keys(m), values(m))',
    "map_keys_snapshot_and_loop": 'let p = [1]\nlet m = {p: 1}\npush(p, 2)\nfor k in m { push(k, 9)\nprint(k) }\nprint(m, has(m, [1]), has(m, p))',
    "map_keys_missing_list_key": 'let m = {[1, 2]: 1}\nprint(m[[2, 1]])',
    "map_keys_cyclic_error": 'let a = [1]\npush(a, a)\nlet m = {}\nm[a] = 1',
    "cyclic_print_and_equal": 'let a = [1]\npush(a, a)\nlet b = [1]\npush(b, b)\nprint(a, a == b, a != a, [a] == [b])',

}


class DifferentialTests(unittest.TestCase):
    def assert_same(self, source):
        tree = outcome(TreeWalkInterpreter, source)
        compiled = outcome(CompiledInterpreter, source)
        self.assertEqual(compiled, tree)

    def test_examples(self):
        paths = sorted(glob.glob(os.path.join(ROOT, "examples", "*.quill")))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(example=os.path.basename(path)), open(path) as f:
                self.assert_same(f.read())

    def test_benchmarks(self):
        paths = sorted(glob.glob(os.path.join(ROOT, "benchmarks", "*.quill")))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(benchmark=os.path.basename(path)), open(path) as f:
                self.assert_same(f.read())

    def test_edge_cases(self):
        for name, source in EDGE_CASES.items():
            with self.subTest(case=name):
                self.assert_same(source)


if __name__ == "__main__":
    unittest.main()
