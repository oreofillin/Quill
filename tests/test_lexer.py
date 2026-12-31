import unittest

from lexer import LexError, TokenType as T, tokenize


def types(src):
    return [t.type for t in tokenize(src)]


class LexerTests(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(
            types("100 +25 * 3 - 4"),
            [T.NUMBER, T.PLUS, T.NUMBER, T.STAR, T.NUMBER, T.MINUS, T.NUMBER, T.EOF],
        )

    def test_int_vs_float(self):
        toks = tokenize("5 5.25")
        self.assertEqual(toks[0].value, 5)
        self.assertIsInstance(toks[0].value, int)
        self.assertEqual(toks[1].value, 5.25)

    def test_two_char_operators(self):
        self.assertEqual(
            types("== != <= >= < > ="),
            [T.EQUAL_EQUAL, T.BANG_EQUAL, T.LESS_EQUAL, T.GREATER_EQUAL,
             T.LESS, T.GREATER, T.EQUAL, T.EOF],
        )

    def test_keywords_vs_identifiers(self):
        toks = tokenize("let letter fn fns")
        self.assertEqual([t.type for t in toks[:4]], [T.LET, T.IDENT, T.FN, T.IDENT])
        self.assertEqual(toks[1].value, "letter")

    def test_error_handling_keywords(self):
        self.assertEqual(types("try catch throw trying"),
                         [T.TRY, T.CATCH, T.THROW, T.IDENT, T.EOF])

    def test_string_escapes(self):
        self.assertEqual(tokenize(r'"a\n\"b\""')[0].value, 'a\n"b"')

    def test_comments_are_skipped(self):
        self.assertEqual(types("1 # ignore me\n2"), [T.NUMBER, T.NUMBER, T.EOF])

    def test_line_and_column(self):
        toks = tokenize("let x = 1\n  y")
        self.assertEqual((toks[4].line, toks[4].col), (2, 3))

    def test_errors(self):
        for src, msg in [
            ("a @ b", "Unexpected character '@'"),
            ('"open', "Unterminated string"),
            ("!x", "Did you mean 'not'"),
        ]:
            with self.subTest(src=src), self.assertRaises(LexError) as ctx:
                tokenize(src)
            self.assertIn(msg, str(ctx.exception))

    def test_reports_every_bad_character(self):
        with self.assertRaises(LexError) as ctx:
            tokenize('let a = 1 @ 2\nlet b = "x\\q" $ 3\nlet c = !d')
        self.assertEqual([(e.line, e.col) for e in ctx.exception.errors],
                         [(1, 11), (2, 11), (2, 15), (3, 9)])

    def test_unterminated_string_stops_scanning(self):
        # Everything after an unclosed quote is garbled, so stop there.
        with self.assertRaises(LexError) as ctx:
            tokenize('a @ b\nlet s = "open @ $')
        self.assertEqual([e.message for e in ctx.exception.errors],
                         ["Unexpected character '@'", "Unterminated string"])

    def test_single_error_is_a_plain_lex_error(self):
        with self.assertRaises(LexError) as ctx:
            tokenize("a @ b")
        self.assertIs(type(ctx.exception), LexError)


    def test_eof_sits_right_after_the_last_token(self):
        # Not after trailing newlines or comments, so "found end of file"
        # errors point at the line where the missing piece belongs.
        for src, pos in [("", (1, 1)), ("let x = (1 +\n\n", (1, 13)),
                         ("a\n  # trailing comment\n", (1, 2)),
                         ('x = "two\nlines"\n', (2, 7))]:
            with self.subTest(src=src):
                eof = tokenize(src)[-1]
                self.assertIs(eof.type, T.EOF)
                self.assertEqual((eof.line, eof.col), pos)


if __name__ == "__main__":
    unittest.main()
