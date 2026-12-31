import glob
import os
import unittest

from interpreter import QuillRuntimeError
from tests.engine import Interpreter
from quill_parser import ParseError, parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(src):
    """Run a Quill program; return (printed lines, value of last expression)."""
    lines = []
    result = Interpreter(output=lines.append).run(parse(src))
    return lines, result


def ev(src):
    return run(src)[1]


def out(src):
    return run(src)[0]


class ArithmeticTests(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(ev("100 + 25 * 3 - 4"), 171)
        self.assertEqual(ev("(1 + 2) * 3"), 9)
        self.assertEqual(ev("10 - 3 - 2"), 5)
        self.assertEqual(ev("-2 * 3"), -6)
        self.assertEqual(ev("7 % 3"), 1)

    def test_division(self):
        self.assertEqual(ev("6 / 2"), 3)
        self.assertIs(type(ev("6 / 2")), int)
        self.assertEqual(ev("7 / 2"), 3.5)
        self.assertEqual(ev("1.5 * 2"), 3.0)

    def test_strings_and_lists(self):
        self.assertEqual(ev('"ab" + "cd"'), "abcd")
        self.assertEqual(ev("[1] + [2, 3]"), [1, 2, 3])


class LogicTests(unittest.TestCase):
    def test_comparison(self):
        self.assertIs(ev("1 < 2"), True)
        self.assertIs(ev('"apple" < "banana"'), True)
        self.assertIs(ev("2 >= 2"), True)

    def test_equality_is_type_strict(self):
        self.assertIs(ev("1 == 1.0"), True)
        self.assertIs(ev("true == 1"), False)      # unlike Python
        self.assertIs(ev('1 == "1"'), False)
        self.assertIs(ev("nil == false"), False)
        self.assertIs(ev("[1, [2]] == [1, [2]]"), True)
        self.assertIs(ev("[1] != [2]"), True)

    def test_truthiness(self):
        # Only false and nil are falsy.
        for src, expected in [("0", True), ('""', True), ("[]", True),
                              ("nil", False), ("false", False)]:
            with self.subTest(src=src):
                self.assertIs(ev(f"not not {src}"), expected)

    def test_short_circuit_returns_values(self):
        boom = "fn boom() { return 1 / 0 }\n"       # would crash if called
        self.assertEqual(ev('nil or "default"'), "default")
        self.assertEqual(ev('"set" or "default"'), "set")
        self.assertIsNone(ev(boom + "nil and boom()"))
        self.assertIs(ev(boom + "true or boom()"), True)


class VariableAndScopeTests(unittest.TestCase):
    def test_let_and_assign(self):
        self.assertEqual(ev("let x = 1\nx = x + 41\nx"), 42)
        self.assertEqual(ev("let a = 0\nlet b = 0\na = b = 7\na + b"), 14)

    def test_block_scope_shadows(self):
        self.assertEqual(out("let x = 1\n{ let x = 2\n print(x) }\nprint(x)"), ["2", "1"])

    def test_assignment_reaches_outer_scope(self):
        self.assertEqual(ev("let x = 1\n{ x = 2 }\nx"), 2)


class ControlFlowTests(unittest.TestCase):
    def test_if_else_chain(self):
        src = 'fn f(n) { if n < 0 { return "neg" } else if n == 0 { return "zero" } else { return "pos" } }\n'
        self.assertEqual(out(src + "print(f(-1), f(0), f(5))"), ["neg zero pos"])

    def test_while(self):
        self.assertEqual(ev("let i = 0\nlet s = 0\nwhile i < 5 { s = s + i\n i = i + 1 }\ns"), 10)


class FunctionTests(unittest.TestCase):
    def test_recursion(self):
        src = "fn fib(n) { if n < 2 { return n }\n return fib(n - 1) + fib(n - 2) }\nfib(20)"
        self.assertEqual(ev(src), 6765)

    def test_implicit_nil_return(self):
        self.assertIsNone(ev("fn f() { 1 }\nf()"))
        self.assertIsNone(ev("fn f() { return }\nf()"))

    def test_return_from_inside_loop(self):
        src = "fn first_over(xs, n) { let i = 0\n while true { if xs[i] > n { return xs[i] }\n i = i + 1 } }\n"
        self.assertEqual(ev(src + "first_over([1, 5, 9], 3)"), 5)

    def test_closures_keep_private_state(self):
        src = """
fn make_counter() {
    let count = 0
    fn inc() {
        count = count + 1
        return count
    }
    return inc
}
let a = make_counter()
let b = make_counter()
a()
a()
print(a(), b())
"""
        self.assertEqual(out(src), ["3 1"])

    def test_lexical_not_dynamic_scope(self):
        # `show` sees the global x where it was defined, not the caller's local x.
        src = 'let x = "global"\nfn show() { return x }\nfn caller() { let x = "local"\n return show() }\ncaller()'
        self.assertEqual(ev(src), "global")

    def test_functions_are_values(self):
        src = "fn twice(f, x) { return f(f(x)) }\nfn inc(n) { return n + 1 }\ntwice(inc, 5)"
        self.assertEqual(ev(src), 7)

    def test_deep_recursion(self):
        # Was capped at ~2,450 calls before Q-02 (programs run on a big-stack thread now).
        src = "fn depth(n) { if n == 0 { return 0 }\n return 1 + depth(n - 1) }\ndepth(20000)"
        self.assertEqual(ev(src), 20000)

    def test_deep_mutual_recursion(self):
        src = """
fn is_even(n) { if n == 0 { return true }  return is_odd(n - 1) }
fn is_odd(n) { if n == 0 { return false } return is_even(n - 1) }
is_even(15001)"""
        self.assertIs(ev(src), False)


class LambdaTests(unittest.TestCase):
    def test_passed_as_argument(self):
        src = """
fn map(xs, f) { let out = []
 for x in xs { push(out, f(x)) }
 return out }
print(map([1, 2, 3], fn(x) { return x * 10 }))"""
        self.assertEqual(out(src), ["[10, 20, 30]"])

    def test_closure_counter(self):
        src = """
fn counter() { let n = 0
 return fn() { n = n + 1
 return n } }
let a = counter()
let b = counter()
a()
print(a(), b())"""
        self.assertEqual(out(src), ["2 1"])

    def test_immediately_called(self):
        self.assertEqual(ev("fn(a, b) { return a * b }(6, 7)"), 42)
        self.assertEqual(out('fn() { print("now") }()'), ["now"])

    def test_names_and_printing(self):
        self.assertEqual(out("let sq = fn(x) { return x }\nprint(sq, fn() {}, type(sq))"),
                         ["<fn sq> <fn> function"])

    def test_local_recursion_through_let(self):
        src = "fn f() { let fact = fn(n) { if n < 2 { return 1 } return n * fact(n - 1) }\n return fact(10) }\nf()"
        self.assertEqual(ev(src), 3628800)

    def test_stored_in_collections(self):
        src = 'let ops = {"add": fn(a, b) { return a + b }}\nlet fs = [fn() { return 1 }]\nprint(ops["add"](2, 3), fs[0]())'
        self.assertEqual(out(src), ["5 1"])

    def test_implicit_nil(self):
        self.assertIsNone(ev("fn() { }()"))

    def test_arity_errors(self):
        for src, msg in [("fn(x) { }(1, 2)", "anonymous fn takes 1 argument but got 2"),
                         ("let sq = fn(x) { }\nsq()", "sq() takes 1 argument but got 0")]:
            with self.subTest(src=src), self.assertRaises(QuillRuntimeError) as ctx:
                run(src)
            self.assertIn(msg, ctx.exception.message)

    def test_called_during_own_initializer(self):
        with self.assertRaises(QuillRuntimeError):
            run("fn f() { let g = fn() { return g }()\n }\nf()")


class TryCatchTests(unittest.TestCase):
    def test_catches_runtime_errors_as_message(self):
        self.assertEqual(out('try { num("abc") } catch err { print(err) }'),
                         ['Can\'t convert "abc" to a number'])
        self.assertEqual(out("try { let x = [1][3] } catch e { print(type(e)) }"), ["string"])

    def test_no_error_skips_handler(self):
        self.assertEqual(out('try { print("ok") } catch e { print("no") }\nprint("after")'),
                         ["ok", "after"])

    def test_throw_any_value(self):
        self.assertEqual(out('try { throw "bad" } catch e { print(e) }'), ["bad"])
        self.assertEqual(out('try { throw {"code": 404} } catch e { print(e["code"]) }'), ["404"])
        self.assertEqual(out("try { throw nil } catch e { print(e) }"), ["nil"])

    def test_bare_catch(self):
        self.assertEqual(out('try { 1 / 0 } catch { print("caught") }'), ["caught"])

    def test_uncaught_throw_is_a_runtime_error(self):
        with self.assertRaises(QuillRuntimeError) as ctx:
            run('let x = 1\nthrow "boom " + str(x)')
        self.assertEqual((ctx.exception.message, ctx.exception.line, ctx.exception.col),
                         ("boom 1", 2, 1))

    def test_error_propagates_from_called_functions(self):
        src = """
fn check(age) { if age < 0 { throw "negative age" }
 return age }
fn load() { return check(-1) }
try { load() } catch e { print("caught:", e) }"""
        self.assertEqual(out(src), ["caught: negative age"])

    def test_rethrow_and_nesting(self):
        src = 'try { try { throw "a" } catch e { throw e + "b" } } catch e { print(e) }'
        self.assertEqual(out(src), ["ab"])

    def test_error_in_handler_propagates(self):
        with self.assertRaises(QuillRuntimeError) as ctx:
            run("try { 1 / 0 } catch e { [][0] }")
        self.assertIn("out of range", ctx.exception.message)

    def test_return_break_continue_pass_through(self):
        self.assertEqual(ev("fn f() { try { return 1 } catch e { return 2 } }\nf()"), 1)
        self.assertEqual(ev("fn f() { try { throw 0 } catch e { return 2 } }\nf()"), 2)
        src = """
for i in range(5) {
    try { if i == 1 { continue }
          if i == 3 { break }
          print(i) } catch e { print("never") }
}"""
        self.assertEqual(out(src), ["0", "2"])

    def test_catch_variable_is_scoped_and_shadows(self):
        self.assertEqual(out('let e = "outer"\ntry { throw "x" } catch e { print(e) }\nprint(e)'),
                         ["x", "outer"])

    def test_closures_capture_each_caught_value(self):
        src = "let fs = []\nfor i in range(2) { try { throw i * 10 } catch e { push(fs, fn() { return e }) } }\nprint(fs[0](), fs[1]())"
        self.assertEqual(out(src), ["0 10"])

    def test_errors_from_callbacks(self):
        self.assertEqual(out("try { map([0], fn(x) { return 1 / x }) } catch e { print(e) }"),
                         ["Division by zero"])

    def test_state_before_error_is_kept(self):
        self.assertEqual(out("let xs = []\ntry { push(xs, 1)\n 1 / 0\n push(xs, 2) } catch { }\nprint(xs)"),
                         ["[1]"])

    def test_stack_overflow_is_catchable_with_room_for_the_handler(self):
        # Without the unwind rule, recursing inside this handler aborted CPython
        # ("Fatal Python error: Cannot recover from stack overflow").
        src = """
fn depth(n) { if n == 0 { return 0 } return 1 + depth(n - 1) }
fn f(n) { try { return f(n + 1) } catch e { return depth(60) } }
f(0)"""
        self.assertEqual(ev(src), 60)

    def test_stack_overflow_caught_at_top_level(self):
        self.assertEqual(out("fn f() { return f() }\ntry { f() } catch e { print(e) }"),
                         ["Stack overflow: too much recursion"])


class ListTests(unittest.TestCase):
    def test_indexing(self):
        self.assertEqual(ev("let xs = [10, 20, 30]\nxs[0] + xs[-1]"), 40)
        self.assertEqual(ev('"hello"[1]'), "e")

    def test_index_assign_mutates(self):
        self.assertEqual(ev("let xs = [1, 2]\nxs[1] = 99\nxs"), [1, 99])

    def test_lists_are_shared_references(self):
        self.assertEqual(ev("let a = [1]\nlet b = a\npush(b, 2)\na"), [1, 2])


class BuiltinTests(unittest.TestCase):
    def test_print_formats_values(self):
        self.assertEqual(out('print(1, "a", true, nil, [1, "b", nil])'),
                         ['1 a true nil [1, "b", nil]'])
        self.assertEqual(out("print()"), [""])

    def test_conversions(self):
        self.assertEqual(ev("str(42) + \"!\""), "42!")
        self.assertEqual(ev('num("42") + num("0.5")'), 42.5)
        self.assertEqual(ev('type(1) + type("") + type(nil) + type(len)'), "numberstringnilfunction")

    def test_list_builtins(self):
        self.assertEqual(ev("let xs = []\npush(xs, 1)\npush(xs, 2)\npop(xs) + len(xs)"), 3)

    def test_input_is_injectable(self):
        interp = Interpreter(output=lambda s: None, input_fn=lambda prompt: "Ada")
        self.assertEqual(interp.run(parse('"hi " + input("name? ")')), "hi Ada")


class RuntimeErrorTests(unittest.TestCase):
    def test_errors(self):
        cases = [
            ('"a" + 1', "Can't add string and number. Use str() to convert"),
            ("nil + 1", "Can't add nil and number"),
            ("1 - true", "Operator '-' needs two numbers, got number and bool"),
            ("-\"x\"", "Can't negate a string"),
            ('1 < "2"', "Can't compare number and string"),
            ("1 / 0", "Division by zero"),
            ("5 % 0", "Division by zero"),
            ("let x = 5\nx()", "Can only call functions, not a number"),
            ("fn f(a) {}\nf(1, 2)", "f() takes 1 argument but got 2"),
            ("[1, 2][5]", "Index 5 out of range for list of length 2"),
            ("[1][1.5]", "Index must be a whole number"),
            ("[1][true]", "Index must be a whole number, got bool"),
            ("5[0]", "Can't index into a number"),
            ('let s = "hi"\ns[0] = "H"', "Strings can't be changed in place"),
            ("pop([])", "pop() from an empty list"),
            ('num("abc")', "Can't convert \"abc\" to a number"),
            ("len(5)", "len() needs a string, list, or map"),
            ("fn f() { return f() }\nf()", "Stack overflow"),
        ]
        for src, msg in cases:
            with self.subTest(src=src), self.assertRaises(QuillRuntimeError) as ctx:
                run(src)
            self.assertIn(msg, str(ctx.exception))

    def test_error_location(self):
        with self.assertRaises(QuillRuntimeError) as ctx:
            run('let x = 1\nprint("x" + x)')
        self.assertEqual((ctx.exception.line, ctx.exception.col), (2, 11))

    def test_return_outside_function_is_syntax_error(self):
        with self.assertRaises(ParseError) as ctx:
            parse("return 5")
        self.assertIn("outside a function", str(ctx.exception))

    def test_scope_restored_after_error(self):
        interp = Interpreter(output=lambda s: None)
        with self.assertRaises(QuillRuntimeError):
            interp.run(parse("fn f() { let inner = 1\n return 1 / 0 }\nf()"))
        self.assertIs(interp.env, interp.globals)   # REPL stays usable


class ExampleProgramTests(unittest.TestCase):
    def test_examples_run_cleanly(self):
        files = sorted(glob.glob(os.path.join(ROOT, "examples", "*.quill")))
        self.assertTrue(files)
        for path in files:
            with self.subTest(example=os.path.basename(path)):
                with open(path) as f:
                    run(f.read())

    def test_fizzbuzz_output(self):
        with open(os.path.join(ROOT, "examples", "fizzbuzz.quill")) as f:
            lines, _ = run(f.read())
        self.assertEqual(lines[:5], ["1", "2", "Fizz", "4", "Buzz"])
        self.assertEqual(lines[14], "FizzBuzz")

    def test_errors_example_output(self):
        with open(os.path.join(ROOT, "examples", "errors.quill")) as f:
            lines, _ = run(f.read())
        self.assertEqual(lines, [
            '  can\'t parse abc -> Can\'t convert "abc" to a number', "parsed: [42, 3.5, 7]",
            "balance now 70", "declined: short by 400", 'rejected: {"code": "invalid", "amount": -5}',
            '{"name": "quill", "version": "1"}', "config failed, using defaults"])

    def test_higher_order_output(self):
        with open(os.path.join(ROOT, "examples", "higher_order.quill")) as f:
            lines, _ = run(f.read())
        self.assertEqual(lines, ["evens:   [2, 4, 6, 8, 10]", "squared: [4, 16, 36, 64, 100]",
                                 "sum:     220", "20", "[1, 120, 3628800]", "<fn fact>",
                                 "quick brown jumps over lazy the fox the dog"])


if __name__ == "__main__":
    unittest.main()


class ForLoopTests(unittest.TestCase):
    def test_for_over_list_string_map(self):
        self.assertEqual(out("for x in [1, 2, 3] { print(x * 10) }"), ["10", "20", "30"])
        self.assertEqual(out('for c in "hi" { print(c) }'), ["h", "i"])
        self.assertEqual(out('for k in {"a": 1, "b": 2} { print(k) }'), ["a", "b"])

    def test_range(self):
        self.assertEqual(ev("range(4)"), [0, 1, 2, 3])
        self.assertEqual(ev("range(2, 5)"), [2, 3, 4])
        self.assertEqual(ev("range(10, 0, -3)"), [10, 7, 4, 1])
        self.assertEqual(ev("let s = 0\nfor i in range(101) { s = s + i }\ns"), 5050)

    def test_loop_var_is_scoped_to_loop(self):
        self.assertEqual(ev('let x = "outer"\nfor x in [1, 2] { }\nx'), "outer")

    def test_mutating_list_during_loop_is_safe(self):
        self.assertEqual(ev("let xs = [1, 2]\nfor x in xs { push(xs, x) }\nxs"), [1, 2, 1, 2])

    def test_each_iteration_gets_fresh_variable(self):
        # Closures made in a loop capture that iteration's value, not the last one.
        src = """
let fns = []
for i in [1, 2, 3] {
    fn get() { return i }
    push(fns, get)
}
print(fns[0](), fns[1](), fns[2]())
"""
        self.assertEqual(out(src), ["1 2 3"])


class BreakContinueTests(unittest.TestCase):
    def test_break(self):
        self.assertEqual(out("for x in range(10) { if x == 3 { break }\n print(x) }"),
                         ["0", "1", "2"])
        self.assertEqual(ev("let i = 0\nwhile true { i = i + 1\n if i == 5 { break } }\ni"), 5)

    def test_continue(self):
        self.assertEqual(out("for x in range(6) { if x % 2 == 0 { continue }\n print(x) }"),
                         ["1", "3", "5"])
        src = "let i = 0\nlet s = 0\nwhile i < 5 { i = i + 1\n if i == 3 { continue }\n s = s + i }\ns"
        self.assertEqual(ev(src), 12)

    def test_break_only_exits_innermost_loop(self):
        src = """
for i in range(3) {
    for j in range(3) {
        if j == 1 { break }
        print(str(i) + str(j))
    }
}
"""
        self.assertEqual(out(src), ["00", "10", "20"])

    def test_return_from_inside_for(self):
        src = "fn find(xs, t) { for i in range(len(xs)) { if xs[i] == t { return i } }\n return -1 }\n"
        self.assertEqual(out(src + 'print(find(["a", "b"], "b"), find([], 1))'), ["1 -1"])


class MapTests(unittest.TestCase):
    def test_literal_and_index(self):
        self.assertEqual(ev('let m = {"a": 1, "b": 2}\nm["a"] + m["b"]'), 3)
        self.assertEqual(ev("{1: \"one\"}[1]"), "one")
        self.assertEqual(ev("{}"), None)  # `{}` as a statement is an empty block
        self.assertEqual(ev("let m = {}\nm"), {})

    def test_map_statement_in_repl_style(self):
        self.assertEqual(ev('{"a": 1}'), {"a": 1})
        self.assertEqual(ev('{1 + 1: "two"}'), {2: "two"})      # complex key
        self.assertEqual(ev('{"a": 1}["a"]'), 1)
        self.assertEqual(ev("let x = 1\n{ x = 2 }\nx"), 2)       # still a block

    def test_assign_and_update(self):
        self.assertEqual(ev('let m = {}\nm["x"] = 1\nm["x"] = m["x"] + 1\nm'), {"x": 2})

    def test_builtins(self):
        src = 'let m = {"a": 1, "b": 2}\n'
        self.assertEqual(ev(src + "keys(m)"), ["a", "b"])
        self.assertEqual(ev(src + "values(m)"), [1, 2])
        self.assertEqual(ev(src + "len(m)"), 2)
        self.assertIs(ev(src + 'has(m, "a")'), True)
        self.assertIs(ev(src + 'has(m, "z")'), False)
        self.assertEqual(ev(src + 'remove(m, "a")\nm'), {"b": 2})

    def test_equality_and_printing(self):
        self.assertIs(ev('{"a": [1]} == {"a": [1]}'), True)
        self.assertIs(ev('{"a": 1} == {"a": 2}'), False)
        self.assertEqual(out('print({"a": 1, 2: "b", "c": [nil]})'), ['{"a": 1, 2: "b", "c": [nil]}'])
        self.assertEqual(ev("type({})"), "map")

    def test_word_count(self):
        src = """
let counts = {}
for w in ["a", "b", "a", "c", "a"] {
    if has(counts, w) { counts[w] = counts[w] + 1 } else { counts[w] = 1 }
}
counts
"""
        self.assertEqual(ev(src), {"a": 3, "b": 1, "c": 1})

    def test_errors(self):
        cases = [
            ('{"a": 1}["b"]', 'Key "b" not found in map'),
            ("{[1]: 2}[[2]]", "Key [2] not found in map"),
            ("{true: 2}[1]", "Key 1 not found in map"),
            ("let a = [1]\npush(a, a)\n{a: 1}", "A list that contains itself can't be a map key"),
            ("let m = {}\nm[\"me\"] = m\nremove({}, m)", "A map that contains itself can't be a map key"),
            ('remove({}, "x")', 'Key "x" not found'),
            ("keys([1])", "keys() needs a map, got list"),
            ("for x in 5 { }", "Can't loop over a number"),
            ("range(1, 2, 0)", "step can't be zero"),
            ("range(1.5)", "range() needs whole numbers"),
        ]
        for src, msg in cases:
            with self.subTest(src=src), self.assertRaises(QuillRuntimeError) as ctx:
                run(src)
            self.assertIn(msg, str(ctx.exception))


class MapKeyTests(unittest.TestCase):
    """Q-12: any value can be a key; keys match exactly when == says so."""

    def test_list_keys_by_value(self):
        self.assertEqual(out('let g = {}\ng[[2, 1]] = "wall"\nprint(g[[2, 1]], has(g, [2, 1]), has(g, [1, 2]))'),
                         ["wall true false"])

    def test_bool_and_nil_keys_dont_collide_with_numbers(self):
        self.assertEqual(out('let m = {true: "t", 1: "one", false: "f", 0: "zero", nil: "n"}\n'
                             'print(len(m), m[true], m[1], m[false], m[0], m[nil])'),
                         ['5 t one f zero n'])

    def test_int_and_float_are_one_key_like_equals(self):
        self.assertEqual(out('let m = {1: "a"}\nm[1.0] = "b"\nprint(m, len(m))'), ['{1: "b"} 1'])

    def test_nested_bools_stay_distinct(self):
        self.assertEqual(out("print(has({[true]: 1}, [1]), has({[1]: 1}, [true]), {[true]: 1}[[true]])"),
                         ["false false 1"])

    def test_key_is_a_snapshot(self):
        # Mutating the original list afterwards doesn't change the stored key.
        src = 'let p = [1, 2]\nlet m = {p: "x"}\npush(p, 3)\nprint(has(m, [1, 2]), has(m, p), m)'
        self.assertEqual(out(src), ['true false {[1, 2]: "x"}'])

    def test_keys_handed_out_are_copies(self):
        src = ('let m = {[1]: "x"}\nfor k in m { push(k, 2) }\nlet ks = keys(m)\npush(ks[0], 3)\n'
               'print(m, has(m, [1]))')
        self.assertEqual(out(src), ['{[1]: "x"} true'])

    def test_map_keys_ignore_order(self):
        self.assertEqual(out('let m = {{"x": 1, "y": 2}: "pt"}\nprint(m[{"y": 2, "x": 1}], keys(m))'),
                         ['pt [{"x": 1, "y": 2}]'])

    def test_function_keys_by_identity(self):
        src = ("fn f() { return 1 }\nfn g() { return 1 }\nlet m = {f: 1}\n"
               "print(has(m, f), has(m, g), has(m, fn() { return 1 }))")
        self.assertEqual(out(src), ["true false false"])

    def test_remove_and_maps_equal_with_rich_keys(self):
        src = ('let m = {[1, 2]: "a", true: "b"}\nprint(remove(m, [1, 2]), m)\n'
               'print({[1]: 1, nil: 2} == {nil: 2, [1]: 1}, {[1]: 1} == {[true]: 1})')
        self.assertEqual(out(src), ['a {true: "b"}', "true false"])

    def test_has_with_a_cyclic_value_is_false(self):
        self.assertEqual(out("let a = [1]\npush(a, a)\nprint(has({[1]: 1}, a))"), ["false"])


class CyclicValueTests(unittest.TestCase):
    """A list or map can contain itself (push(a, a)); nothing may crash."""

    def test_print_shows_dots_like_python(self):
        self.assertEqual(out('let a = [1]\npush(a, a)\nprint(a)\nlet m = {"k": 1}\nm["me"] = m\nprint(m)'),
                         ['[1, [...]]', '{"k": 1, "me": {...}}'])

    def test_shared_but_not_cyclic_prints_fully(self):
        self.assertEqual(out("let x = [1]\nprint([x, x])"), ["[[1], [1]]"])

    def test_equality_terminates(self):
        src = ("let a = [1]\npush(a, a)\nlet b = [1]\npush(b, b)\nlet c = [2]\npush(c, c)\n"
               "print(a == a, a == b, a == c, contains([a], b))")
        self.assertEqual(out(src), ["true true false true"])


class SplitTests(unittest.TestCase):
    def test_whitespace_split(self):
        self.assertEqual(ev('split("the quick  brown")'), ["the", "quick", "brown"])
        self.assertEqual(ev('split("  padded\\tand\\nmixed  ")'), ["padded", "and", "mixed"])
        self.assertEqual(ev('split("")'), [])
        self.assertEqual(ev('split("   ")'), [])

    def test_separator_split(self):
        self.assertEqual(ev('split("a,b,c", ",")'), ["a", "b", "c"])
        self.assertEqual(ev('split("a,,b", ",")'), ["a", "", "b"])       # keeps empties
        self.assertEqual(ev('split("one::two", "::")'), ["one", "two"])  # multi-char sep
        self.assertEqual(ev('split("none", ",")'), ["none"])
        self.assertEqual(ev('split("", ",")'), [""])

    def test_empty_separator_gives_characters(self):
        self.assertEqual(ev('split("abc", "")'), ["a", "b", "c"])

    def test_split_in_a_program(self):
        src = 'let total = 0\nfor n in split("3 4 5") { total = total + num(n) }\ntotal'
        self.assertEqual(ev(src), 12)

    def test_errors(self):
        cases = [
            ("split()", "split() takes 1 or 2 arguments but got 0"),
            ('split("a", ",", ",")', "split() takes 1 or 2 arguments but got 3"),
            ("split(5)", "split() needs a string, got number"),
            ('split("a b", 1)', "split() separator must be a string, got number"),
        ]
        for src, msg in cases:
            with self.subTest(src=src), self.assertRaises(QuillRuntimeError) as ctx:
                run(src)
            self.assertIn(msg, str(ctx.exception))
