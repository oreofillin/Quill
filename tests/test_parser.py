import unittest

import nodes as N
from parser import ParseError, parse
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


class ErrorTests(unittest.TestCase):
    def test_errors(self):
        cases = [
            ("let = 5", "Expected a variable name after 'let'"),
            ("let x 5", "Expected '=' after 'let x'"),
            ("1 +", "Expected an expression, but found end of file"),
            ("(1 + 2", "Expected ')' to close '('"),
            ("5 = x", "Can't assign to this"),
            ("f(1, 2", "Expected ')' after arguments"),
            ("fn f(a, a) {}", "Duplicate parameter 'a'"),
            ("if x\nprint(1)", "Expected '{' to start a block"),
            ("while x {\n  y\n", "close the block opened at line 1"),
        ]
        for src, msg in cases:
            with self.subTest(src=src), self.assertRaises(ParseError) as ctx:
                parse(src)
            self.assertIn(msg, str(ctx.exception))

    def test_error_location(self):
        with self.assertRaises(ParseError) as ctx:
            parse("let x = 1\nlet y = )")
        self.assertIn("[line 2, col 9]", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
