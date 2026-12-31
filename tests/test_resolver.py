import unittest

from interpreter import QuillRuntimeError
from tests.engine import Interpreter
from quill_parser import parse
from resolver import ResolveError


def run(src, repl=False):
    lines = []
    Interpreter(output=lines.append, repl=repl).run(parse(src))
    return lines


class StaticErrorTests(unittest.TestCase):
    """Mistakes the resolver catches *before* any code runs."""

    def assert_static_error(self, src, msg):
        printed = []
        with self.assertRaises(ResolveError) as ctx:
            Interpreter(output=printed.append).run(parse(src))
        self.assertIn(msg, str(ctx.exception))
        self.assertEqual(printed, [], "nothing should run when a name is wrong")

    def test_undefined_variable(self):
        self.assert_static_error('print("start")\nprint(nope)', "Undefined variable 'nope'")

    def test_error_inside_function_that_never_runs(self):
        # A runtime-only checker would never notice this.
        self.assert_static_error("fn rarely_called() { return totl }\nprint(1)",
                                 "Undefined variable 'totl'")

    def test_did_you_mean(self):
        self.assert_static_error("let total = 0\nprint(totl)", "Did you mean 'total'?")
        self.assert_static_error("pritn(1)", "Did you mean 'print'?")
        self.assert_static_error("fn f(count) { return cout }", "Did you mean 'count'?")

    def test_assign_to_undeclared(self):
        self.assert_static_error("y = 1", "Use 'let y = ...' to create it")

    def test_use_before_declaration(self):
        self.assert_static_error("print(x)\nlet x = 1", "'x' is used before it's declared")
        self.assert_static_error("fn f() { print(x)\n let x = 1 }",
                                 "'x' is used before it's declared in this scope")
        self.assert_static_error("{ g()\n fn g() { } }", "'g' is used before it's declared")

    def test_own_initializer(self):
        self.assert_static_error("let x = x", "Can't read 'x' in its own initializer")
        self.assert_static_error("fn f() { let y = y + 1 }",
                                 "Can't read 'y' in its own initializer")
        # Even when an outer `y` exists, the inner `let y = y` is almost always a bug.
        self.assert_static_error("let y = 1\n{ let y = y + 1 }",
                                 "Can't read 'y' in its own initializer")

    def test_lambdas(self):
        self.assert_static_error("let f = fn(x) { return y }", "Undefined variable 'y'")
        self.assert_static_error("let f = fn(x) { return x }\nprint(x)", "Undefined variable 'x'")
        self.assert_static_error("let f = fn(n) { let n = 1 }", "'n' is already declared")
        # Using the name directly (not inside a function body) is still an error.
        self.assert_static_error("fn g() { let f = [f] }", "Can't read 'f' in its own initializer")

    def test_try_catch_scopes(self):
        # The error variable only exists inside the catch block.
        self.assert_static_error("try { } catch err { }\nprint(err)", "Undefined variable 'err'")
        self.assert_static_error("try { let x = 1 } catch e { }\nprint(x)", "Undefined variable 'x'")
        self.assert_static_error("try { } catch e { let e = 2 }", "'e' is already declared")
        self.assert_static_error("throw nope", "Undefined variable 'nope'")

    def test_reports_every_name_error_in_source_order(self):
        src = """let total = 0
fn average(xs) {
    for x in xs { totl = totl + x }
    return totl / len(xs)
}
print(avrage([1, 2]))
fn f() { let a = 1
 let a = 2 }
print(later)
let later = 1"""
        with self.assertRaises(ResolveError) as ctx:
            run(src)
        errors = ctx.exception.errors
        self.assertEqual([(e.line, e.col) for e in errors], [(3, 19), (6, 7), (8, 6), (9, 7)])
        # A misspelled name used three times is reported once, at its first use.
        self.assertEqual(sum("'totl'" in e.message for e in errors), 1)
        self.assertTrue(ctx.exception.pretty(src).endswith("Found 4 name errors."))

    def test_nothing_runs_when_any_name_is_wrong(self):
        printed = []
        with self.assertRaises(ResolveError):
            Interpreter(output=printed.append).run(parse('print("side effect")\nprint(a)\nprint(b)'))
        self.assertEqual(printed, [])

    def test_duplicate_local_declaration(self):
        self.assert_static_error("fn f() { let a = 1\n let a = 2 }",
                                 "'a' is already declared in this scope")
        self.assert_static_error("fn f(a) { let a = 2 }", "'a' is already declared")

    def test_error_location(self):
        with self.assertRaises(ResolveError) as ctx:
            run("let a = 1\nlet b = a + c")
        self.assertEqual((ctx.exception.line, ctx.exception.col), (2, 13))


class ValidProgramTests(unittest.TestCase):
    """Things that look suspicious but are correct and must be allowed."""

    def test_forward_reference_between_global_functions(self):
        src = "fn a() { return b() }\nfn b() { return 42 }\nprint(a())"
        self.assertEqual(run(src), ["42"])

    def test_mutual_recursion_in_local_scope(self):
        src = """
fn outer() {
    fn is_even(n) { if n == 0 { return true }
        return is_odd(n - 1) }
    fn is_odd(n) { if n == 0 { return false }
        return is_even(n - 1) }
    return is_even(10)
}
print(outer())
"""
        self.assertEqual(run(src), ["true"])

    def test_recursion(self):
        self.assertEqual(run("fn f(n) { if n == 0 { return 0 }\n return f(n - 1) }\nprint(f(3))"), ["0"])

    def test_global_relet_is_allowed(self):
        # Handy in the REPL: `let x = x + 1` at top level refers to the old x.
        self.assertEqual(run("let x = 1\nlet x = x + 1\nprint(x)"), ["2"])

    def test_shadowing_in_nested_block(self):
        self.assertEqual(run("let x = 1\n{ let x = 2\n print(x) }\nprint(x)"), ["2", "1"])

    def test_lambda_can_refer_to_its_own_let_name(self):
        # The body only runs later, after the name exists (local and global).
        run("let fact = fn(n) { if n < 2 { return 1 } return n * fact(n - 1) }")
        run("fn f() { let fact = fn(n) { if n < 2 { return 1 } return n * fact(n - 1) }\n return fact(5) }")


class LexicalScopeTests(unittest.TestCase):
    def test_closure_binding_is_fixed(self):
        # Classic bug in name-lookup interpreters: the second call would print
        # "block" because `a` gets declared in the enclosing block later.
        # With resolved depths, `a` inside show() means the *block's* `a`
        # everywhere -- so the first call reports it isn't defined yet,
        # instead of silently reading a different variable.
        src = """
let a = "global"
{
    fn show() { return a }
    let a = "block"
    print(show())
}
"""
        self.assertEqual(run(src), ["block"])

    def test_closure_called_too_early_is_a_runtime_error(self):
        src = """
fn outer() {
    fn early() { return later }
    early()
    let later = 1
}
outer()
"""
        with self.assertRaises(QuillRuntimeError) as ctx:
            run(src)
        self.assertIn("used before it was defined: 'later'", str(ctx.exception))

    def test_function_sees_definition_site_not_call_site(self):
        src = 'let x = "global"\nfn show() { return x }\nfn caller() { let x = "local"\n return show() }\nprint(caller())'
        self.assertEqual(run(src), ["global"])


class ReplModeTests(unittest.TestCase):
    def test_globals_persist_across_inputs(self):
        lines = []
        interp = Interpreter(output=lines.append, repl=True)
        interp.run(parse("let n = 5"))
        interp.run(parse("print(n * 2)"))
        self.assertEqual(lines, ["10"])

    def test_repl_allows_function_referencing_future_global(self):
        lines = []
        interp = Interpreter(output=lines.append, repl=True)
        interp.run(parse("fn a() { return b() }"))
        interp.run(parse("fn b() { return 7 }"))
        interp.run(parse("print(a())"))
        self.assertEqual(lines, ["7"])

    def test_repl_still_rejects_undefined_in_top_level_code(self):
        interp = Interpreter(output=lambda s: None, repl=True)
        with self.assertRaises(ResolveError):
            interp.run(parse("print(missing)"))

    def test_file_mode_is_strict_about_future_globals(self):
        interp = Interpreter(output=lambda s: None)
        with self.assertRaises(ResolveError):
            interp.run(parse("fn a() { return b() }"))


if __name__ == "__main__":
    unittest.main()
