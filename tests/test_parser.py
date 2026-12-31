import unittest

import nodes as N
from quill_parser import ParseError, parse
from nodes import _op


def sexpr(node):
    """Compact Lisp-style rendering so tests are readable: (+ 1 (* 2 3))."""
    if isinstance(node, N.Literal):
        v = node.value
        return "nil" if v is None else str(v).lower() if isinstance(v, bool) else repr(v) if isinstance(v, str) else str(v)
    if isinstance(node, N.Variable):
        return node.name.value
    if isinstance(node, N.Assign):
        return f"(= {node.name.value} {sexpr(node.value)})"
    if isinstance(node, N.Unary):
        return f"({_op(node.op)} {sexpr(node.operand)})"
    if isinstance(node, (N.Binary, N.Logical)):
        return f"({_op(node.op)} {sexpr(node.left)} {sexpr(node.right)})"
    if isinstance(node, N.Call):
        return "(call " + " ".join([sexpr(node.callee)] + [sexpr(a) for a in node.args]) + ")"
    if isinstance(node, N.ListLiteral):
        return "[" + " ".join(sexpr(i) for i in node.items) + "]"
    if isinstance(node, N.Index):
        return f"(index {sexpr(node.target)} {sexpr(node.index)})"
    if isinstance(node, N.IndexAssign):
        return f"(index= {sexpr(node.target)} {sexpr(node.index)} {sexpr(node.value)})"
    if isinstance(node, N.ExprStmt):
        return sexpr(node.expr)
    if isinstance(node, N.Let):
        return f"(let {node.name.value} {sexpr(node.value)})"
    if isinstance(node, N.Block):
        return "{" + " ".join(sexpr(s) for s in node.statements) + "}"
    if isinstance(node, N.If):
        out = f"(if {sexpr(node.condition)} {sexpr(node.then_branch)}"
        return out + (f" {sexpr(node.else_branch)})" if node.else_branch else ")")
    if isinstance(node, N.While):
        return f"(while {sexpr(node.condition)} {sexpr(node.body)})"
    if isinstance(node, N.FnDef):
        params = " ".join(p.value for p in node.params)
        return f"(fn {node.name.value} ({params}) {sexpr(node.body)})"
    if isinstance(node, N.Lambda):
        params = " ".join(p.value for p in node.params)
        name = f" {node.name}" if node.name else ""
        return f"(lambda{name} ({params}) {sexpr(node.body)})"
    if isinstance(node, N.For):
        return f"(for {node.var.value} {sexpr(node.iterable)} {sexpr(node.body)})"
    if isinstance(node, N.Break):
        return "(break)"
    if isinstance(node, N.Continue):
        return "(continue)"
    if isinstance(node, N.MapLiteral):
        return "(map" + "".join(f" ({sexpr(k)} {sexpr(v)})" for k, v in node.pairs) + ")"
    if isinstance(node, N.Try):
        name = f" {node.name.value}" if node.name else ""
        return f"(try {sexpr(node.body)} catch{name} {sexpr(node.handler)})"
    if isinstance(node, N.Throw):
        return f"(throw {sexpr(node.value)})"
    if isinstance(node, N.Return):
        return "(return)" if node.value is None else f"(return {sexpr(node.value)})"
    raise TypeError(node)


def p(src):
    return " ".join(sexpr(s) for s in parse(src))


class PrecedenceTests(unittest.TestCase):
    def test_cases(self):
        cases = {
            "100 + 25 * 3": "(+ 100 (* 25 3))",
            "(100 + 25) * 3": "(* (+ 100 25) 3)",
            "10 - 3 - 2": "(- (- 10 3) 2)",          # left-associative
            "a = b = 1": "(= a (= b 1))",            # right-associative
            "-2 * 3": "(* (- 2) 3)",
            "--x": "(- (- x))",
            "1 + 2 < 3 * 4": "(< (+ 1 2) (* 3 4))",
            "a == b != c": "(!= (== a b) c)",
            "not a == b": "(not (== a b))",          # `not` is looser than ==
            "a or b and c": "(or a (and b c))",
            "not a and b": "(and (not a) b)",
            "7 % 3 / 2": "(/ (% 7 3) 2)",
        }
        for src, expected in cases.items():
            with self.subTest(src=src):
                self.assertEqual(p(src), expected)


class ExpressionTests(unittest.TestCase):
    def test_literals(self):
        self.assertEqual(p('true false nil "hi" 1.5'), "true false nil 'hi' 1.5")

    def test_calls_and_indexing(self):
        self.assertEqual(p("f()"), "(call f)")
        self.assertEqual(p("f(1, 2 + 3)"), "(call f 1 (+ 2 3))")
        self.assertEqual(p("f(1)(2)"), "(call (call f 1) 2)")
        self.assertEqual(p("xs[0][1]"), "(index (index xs 0) 1)")
        self.assertEqual(p("f(x)[0]"), "(index (call f x) 0)")

    def test_lists(self):
        self.assertEqual(p("[]"), "[]")
        self.assertEqual(p("[1, 2, 3,]"), "[1 2 3]")   # trailing comma ok
        self.assertEqual(p("[[1], 2]"), "[[1] 2]")

    def test_index_assignment(self):
        self.assertEqual(p("xs[0] = 5"), "(index= xs 0 5)")

    def test_newline_breaks_call(self):
        # Without semicolons, `(` on a new line starts a new statement.
        self.assertEqual(p("a\n(b)"), "a b")
        self.assertEqual(p("a\n[1]"), "a [1]")


class StatementTests(unittest.TestCase):
    def test_let(self):
        self.assertEqual(p("let x = 1 + 2"), "(let x (+ 1 2))")

    def test_multiple_statements_without_semicolons(self):
        self.assertEqual(p("let x = 1\nlet y = x\nprint(y)"),
                         "(let x 1) (let y x) (call print y)")

    def test_if_else_chain(self):
        self.assertEqual(
            p("if a { 1 } else if b { 2 } else { 3 }"),
            "(if a {1} (if b {2} {3}))",
        )

    def test_while(self):
        self.assertEqual(p("while i < 3 { i = i + 1 }"),
                         "(while (< i 3) {(= i (+ i 1))})")

    def test_fn_and_return(self):
        self.assertEqual(p("fn add(a, b) { return a + b }"),
                         "(fn add (a b) {(return (+ a b))})")
        self.assertEqual(p("fn f() { return }"), "(fn f () {(return)})")
        self.assertEqual(p("fn f() {\n return\n x\n}"), "(fn f () {(return) x})")


class NewSyntaxTests(unittest.TestCase):
    def test_for(self):
        self.assertEqual(p("for x in xs { print(x) }"), "(for x xs {(call print x)})")
        self.assertEqual(p("for i in range(3) { }"), "(for i (call range 3) {})")

    def test_break_continue(self):
        self.assertEqual(p("while true { break }"), "(while true {(break)})")
        self.assertEqual(p("for x in xs { if x { continue } }"),
                         "(for x xs {(if x {(continue)})})")

    def test_maps(self):
        self.assertEqual(p('let m = {"a": 1, "b": 2,}'), "(let m (map ('a' 1) ('b' 2)))")
        self.assertEqual(p("let m = {}"), "(let m (map))")
        self.assertEqual(p('f({"k": [1]})'), "(call f (map ('k' [1])))")

    def test_brace_at_statement_start(self):
        self.assertEqual(p('{"a": 1}'), "(map ('a' 1))")      # map
        self.assertEqual(p("{[1]: 2}"), "(map ([1] 2))")       # map, complex key
        self.assertEqual(p("{ x }"), "{x}")                    # block
        self.assertEqual(p("{}"), "{}")                        # empty block

    def test_map_in_condition(self):
        self.assertEqual(p("if m == {} { }"), "(if (== m (map)) {})")


class LambdaTests(unittest.TestCase):
    def test_lambda_as_argument(self):
        self.assertEqual(p("map(xs, fn(x) { return x * 2 })"),
                         "(call map xs (lambda (x) {(return (* x 2))}))")

    def test_let_infers_name(self):
        self.assertEqual(p("let sq = fn(x) { return x * x }"),
                         "(let sq (lambda sq (x) {(return (* x x))}))")
        # Only a lambda directly assigned by `let` gets a name.
        self.assertEqual(p("let fs = [fn() { }]"), "(let fs [(lambda () {})])")

    def test_statement_start(self):
        # `fn name(` is a definition; `fn(` starts an expression.
        self.assertEqual(p("fn f() { }"), "(fn f () {})")
        self.assertEqual(p("fn() { }()"), "(call (lambda () {}))")
        self.assertEqual(p("fn(a, b) { return a }(1, 2)"),
                         "(call (lambda (a b) {(return a)}) 1 2)")

    def test_returning_a_lambda(self):
        self.assertEqual(p("fn f() { return fn() { return 1 } }"),
                         "(fn f () {(return (lambda () {(return 1)}))})")

    def test_lambda_in_map_literal(self):
        self.assertEqual(p('let m = {"id": fn(x) { return x }}'),
                         "(let m (map ('id' (lambda (x) {(return x)}))))")


class TryCatchParseTests(unittest.TestCase):
    def test_try_catch(self):
        self.assertEqual(p("try { f() } catch err { print(err) }"),
                         "(try {(call f)} catch err {(call print err)})")

    def test_bare_catch_and_newline_before_catch(self):
        self.assertEqual(p("try { f() }\ncatch { }"), "(try {(call f)} catch {})")

    def test_throw(self):
        self.assertEqual(p('throw "bad " + x'), "(throw (+ 'bad ' x))")
        self.assertEqual(p('throw {"code": 1}'), "(throw (map ('code' 1)))")

    def test_try_in_function_with_return(self):
        self.assertEqual(p("fn f() { try { return 1 } catch e { return 2 } }"),
                         "(fn f () {(try {(return 1)} catch e {(return 2)})})")


# Programs with exactly ONE mistake, and the error each must report.
ERROR_CASES = [
    ("let = 5", "Expected a variable name after 'let'"),
    ("let x 5", "Expected '=' after 'let x'"),
    ("1 +", "Expected an expression, but found end of file"),
    ("(1 + 2", "Expected ')' to close '('"),
    ("5 = x", "Can't assign to this"),
    ("f(1, 2", "Expected ')' after arguments"),
    ("fn f(a, a) {}", "Duplicate parameter 'a'"),
    ("if x\nprint(1)", "Expected '{' to start a block"),
    ("while x {\n  y\n", "close the block opened at line 1"),
    ("break", "Can't use 'break' outside a loop"),
    ("if x { continue }", "Can't use 'continue' outside a loop"),
    ("while x { fn f() { break } }", "Can't use 'break' outside a loop"),
    ("for 1 in xs { }", "Expected a loop variable name after 'for'"),
    ("for x xs { }", "Expected 'in' after 'for x'"),
    ('let m = {"a" 1}', "Expected ':' after map key"),
    ('let m = {"a": 1', "Expected '}' to close the map"),
    # On the main thread's small default limit; a clean error, not a traceback.
    ("(" * 1000 + "1" + ")" * 1000, "Too much nesting"),
    ("fn 1", "Expected a function name or '(' after 'fn'"),
    ("try { }", "Expected 'catch' after the 'try' block"),
    ("try { } catch 5 { }", "Expected an error variable name or '{' after 'catch', but found 5"),
    ("try { } catch e", "Expected '{' to start a block"),
    ("try x", "Expected '{' to start a block"),
    ("throw", "Expected an expression"),
    ("catch e { }", "Expected an expression, but found 'catch'"),
    ("while true { try { } catch e { fn f() { break } } }", "Can't use 'break' outside a loop"),
    ("let f = fn(a, a) { }", "Duplicate parameter 'a'"),
    ("let f = fn(x) { return x ", "close the block"),
    # A lambda body is its own context, just like a named function's.
    ("while true { let f = fn() { break } }", "Can't use 'break' outside a loop"),
]


class ErrorTests(unittest.TestCase):
    def test_errors(self):
        cases = ERROR_CASES
        for src, msg in cases:
            with self.subTest(src=src), self.assertRaises(ParseError) as ctx:
                parse(src)
            self.assertIn(msg, str(ctx.exception))

    def test_error_location(self):
        with self.assertRaises(ParseError) as ctx:
            parse("let x = 1\nlet y = )")
        self.assertIn("[line 2, col 9]", str(ctx.exception))


def all_errors(src):
    """Every syntax error parsing `src` reports (empty list if it parses)."""
    try:
        parse(src)
    except ParseError as e:
        return getattr(e, "errors", [e])
    return []


class RecoveryTests(unittest.TestCase):
    """Panic-mode recovery: report every syntax error, but no bogus ones."""

    def test_one_mistake_gives_exactly_one_error(self):
        # The cascade check: recovery must not invent follow-on errors.
        for src, msg in ERROR_CASES:
            with self.subTest(src=src):
                errors = all_errors(src)
                self.assertEqual(len(errors), 1, [e.message for e in errors])

    def test_reports_every_error(self):
        src = """let x =
fn add(a, b {
    return a + b
}
let y = 5
if y > 3 print("big") {
    print("inside")
}
let z = (1 + 2
print(z)
while true {
    let = 4
    print("loop")
}"""
        errors = all_errors(src)
        self.assertEqual([(e.line, e.col) for e in errors],
                         [(2, 1), (2, 13), (6, 10), (10, 1), (12, 9)])
        self.assertIn("found the function definition 'fn add'", errors[0].message)

    def test_shapes_that_could_cascade(self):
        cases = {
            # A map spanning lines: its `}` closes the map, not a block.
            'let m = {\n  "a" 1,\n  "b": 2\n}\nlet = 2': [2, 5],
            # An error inside a lambda body; parsing continues after it.
            "let xs = map([1], fn(x) {\n  return x +\n})\nprint(xs)\nlet = 1": [3, 5],
            # A broken `if` is skipped with its whole block.
            'if y print("big") {\n  let = 1\n}\nlet = 2': [1, 4],
            "let a = 1\n}\nlet = 3": [2, 3],                    # stray `}`
            "let = 1 let = 2": [1, 1],                             # same line
            "fn outer() {\n  fn inner() { let = 1 }\n  return 1 +\n}\nlet z": [2, 4, 5],
            ") ) ) let a = 1": [1],                                # garbage skipped once
            "fn f() {\n  if true {\n    while true {\n": [3],     # nested unclosed: one report, after the last `{`
            "print(1, 2\nlet x = 3\nlet y =": [2, 3],             # missing `)` then keyword
        }
        for src, lines in cases.items():
            with self.subTest(src=src):
                self.assertEqual([e.line for e in all_errors(src)], lines)

    def test_speculative_parse_does_not_leak_errors(self):
        # `{` at statement start is parsed speculatively (map or block?).
        # Errors found while guessing must not be reported twice.
        self.assertEqual(len(all_errors("{ fn() { let = 1 }() }")), 1)

    def test_valid_programs_still_parse(self):
        self.assertEqual(all_errors('let x = {"a": 1}\nif x { print(x) }\nfn f() { return fn(y) { return y } }'), [])

    def test_error_limit(self):
        self.assertEqual(len(all_errors("let = 1\n" * 50)), 20)

    def test_multiple_errors_exception(self):
        from quill_parser import ParseErrors
        src = "let = 1\nlet = 2"
        with self.assertRaises(ParseErrors) as ctx:
            parse(src)
        e = ctx.exception
        self.assertIsInstance(e, ParseError)               # old `except ParseError` still works
        self.assertEqual((e.line, e.message), (1, e.errors[0].message))
        text = e.pretty(src)
        self.assertIn("line 1, col 5", text)
        self.assertIn("line 2, col 5", text)
        self.assertTrue(text.endswith("Found 2 syntax errors."))

    def test_single_error_is_a_plain_parse_error(self):
        with self.assertRaises(ParseError) as ctx:
            parse("let = 1")
        self.assertIs(type(ctx.exception), ParseError)


class ErrorDisplayTests(unittest.TestCase):
    """What `pretty()` prints under the source line."""

    def pretty(self, src):
        with self.assertRaises(ParseError) as ctx:
            parse(src)
        return ctx.exception.pretty(src).splitlines()

    def test_caret_under_the_error(self):
        self.assertEqual(self.pretty("let x = (1 + )")[1:],
                         ["  1 | let x = (1 + )",
                          "    |              ^"])

    def test_caret_lines_up_on_tab_indented_lines(self):
        # Tabs are copied into the caret line, so the terminal expands both
        # lines the same way (the lexer counts a tab as one column).
        lines = self.pretty("fn f() {\n\t\tlet = 1\n}")
        self.assertEqual(lines[1:], ["  2 | \t\tlet = 1",
                                     "    | \t\t    ^"])

    def test_end_of_file_error_shows_the_unfinished_line(self):
        # Used to say "line 3, col 1" and show nothing (the line after the
        # trailing newline doesn't exist).
        lines = self.pretty("print(1)\nlet x = (1 +\n\n")
        self.assertEqual(lines, ["Syntax error at line 2, col 13: Expected an expression, but found end of file",
                                 "  2 | let x = (1 +",
                                 "    |             ^"])


if __name__ == "__main__":
    unittest.main()
