"""
Quill parser: turns a list of Tokens into an AST (see nodes.py).

It's a hand-written *recursive descent* parser: one method per grammar rule,
and each precedence level calls the next-tighter level for its operands.
The call stack itself encodes precedence -- no tables required.

Grammar, loosest to tightest binding:

    program     → statement* EOF
    statement   → letStmt | fnDef | ifStmt | whileStmt | forStmt
                | "break" | "continue" | returnStmt | block | exprStmt
    letStmt     → "let" IDENT "=" expression
    fnDef       → "fn" IDENT "(" params? ")" block
    ifStmt      → "if" expression block ( "else" ( ifStmt | block ) )?
    whileStmt   → "while" expression block
    forStmt     → "for" IDENT "in" expression block
    returnStmt  → "return" expression?
    block       → "{" statement* "}"

    expression  → assignment
    assignment  → ( IDENT | postfix "[" expression "]" ) "=" assignment | or
    or          → and ( "or" and )*
    and         → not ( "and" not )*
    not         → "not" not | equality
    equality    → comparison ( ( "==" | "!=" ) comparison )*
    comparison  → term ( ( "<" | "<=" | ">" | ">=" ) term )*
    term        → factor ( ( "+" | "-" ) factor )*
    factor      → unary ( ( "*" | "/" | "%" ) unary )*
    unary       → "-" unary | postfix
    postfix     → primary ( "(" args? ")" | "[" expression "]" )*
    primary     → NUMBER | STRING | "true" | "false" | "nil" | IDENT
                | "(" expression ")" | "[" args? "]" | "{" pairs? "}"

Quill has no semicolons. To keep that unambiguous, a call "(" or index "["
must start on the same line as the thing being called/indexed.
"""

from errors import MAX_ERRORS, ErrorListMixin, QuillError, group
from lexer import TokenType as T, tokenize
import nodes as N


class ParseError(QuillError):
    kind = "Syntax error"

    def __init__(self, message, token):
        super().__init__(message, token.line, token.col)
        self.token = token


class ParseErrors(ErrorListMixin, ParseError):
    """Several syntax errors from one parse (see errors.group). Still a
    ParseError, so existing `except ParseError` code keeps working."""

    def __init__(self, errors):
        super().__init__(errors[0].message, errors[0].token)
        self.init_list(errors)


class _TooManyErrors(Exception):
    """Internal: stop parsing once MAX_ERRORS have been recorded."""


# Where a new statement can start: after an error, the parser skips ahead to
# one of these (or to the first token on a new line) and carries on.
STATEMENT_STARTS = {T.LET, T.FN, T.IF, T.WHILE, T.FOR, T.RETURN, T.BREAK,
                    T.CONTINUE, T.TRY, T.THROW}


# Human-friendly names for tokens in error messages.
_TOKEN_TEXT = {
    T.LPAREN: "'('", T.RPAREN: "')'", T.LBRACE: "'{'", T.RBRACE: "'}'",
    T.LBRACKET: "'['", T.RBRACKET: "']'", T.COMMA: "','", T.EQUAL: "'='", T.COLON: "':'",
    T.IDENT: "a name", T.NUMBER: "a number", T.STRING: "a string",
    T.EOF: "end of file",
}


def describe(token):
    if token.type in (T.IDENT, T.NUMBER, T.STRING):
        return repr(token.value)
    if token.type in _TOKEN_TEXT:
        return _TOKEN_TEXT[token.type]
    return f"'{token.type.name.lower()}'" if token.type.name.isalpha() else token.type.name


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        self.fn_depth = 0     # how many `fn` bodies we're inside (for `return` checks)
        self.loop_depth = 0   # how many loops we're inside (for `break`/`continue`)
        self.errors = []      # every syntax error found (panic-mode recovery)

    # ------------------------------------------------------------ helpers
    # Same peek/advance pattern as the lexer, but over tokens, not chars.

    def peek(self):
        return self.tokens[self.pos]

    def previous(self):
        return self.tokens[self.pos - 1]

    def at_end(self):
        return self.peek().type == T.EOF

    def advance(self):
        tok = self.tokens[self.pos]
        if not self.at_end():
            self.pos += 1
        return tok

    def check(self, *types):
        return self.peek().type in types

    def check_next(self, type_):
        """Look one token past peek() (used to tell `fn name(` from `fn(`)."""
        nxt = self.tokens[min(self.pos + 1, len(self.tokens) - 1)]
        return nxt.type == type_

    def match(self, *types):
        """If the next token is one of `types`, consume it and return True."""
        if self.check(*types):
            self.advance()
            return True
        return False

    def expect(self, type_, message):
        """Consume a token we *require*, or raise a helpful error."""
        if self.check(type_):
            return self.advance()
        raise ParseError(f"{message}, but found {describe(self.peek())}", self.peek())

    def same_line(self):
        """Is the next token on the same line as the one we just consumed?"""
        return self.peek().line == self.previous().line

    # ---------------------------------------------------------- statements

    def parse(self):
        """Parse the whole program, reporting ALL syntax errors at once.

        Panic-mode recovery: when a statement fails, record the error, skip
        to a likely statement start, and keep going. If anything failed,
        raise at the end (one ParseError, or ParseErrors for several), so a
        broken program never runs."""
        statements = []
        try:
            while not self.at_end():
                stmt = self.statement_or_recover()
                if stmt is not None:
                    statements.append(stmt)
        except _TooManyErrors:
            pass
        except RecursionError:
            # Each nesting level ( [ { is several recursive calls; absurdly
            # deep nesting would otherwise crash with a Python traceback.
            self.errors.append(ParseError(
                "Too much nesting: expression or block is nested too deeply", self.peek()))
        if self.errors:
            raise group(self.errors, ParseErrors)
        return statements

    # ------------------------------------------------------ error recovery

    def statement_or_recover(self):
        """One statement, or None if it had a syntax error (recorded)."""
        start = self.pos
        try:
            return self.statement()
        except ParseError as error:
            self.record(error)
            self.synchronize(start)
            if self.pos == start and not self.at_end():
                self.advance()      # always make progress, or we'd loop forever
            return None

    def record(self, error):
        # Recovery can rediscover the same problem from an outer level (e.g.
        # three nested unclosed blocks all fail at end of file). One report
        # per position is enough.
        if self.errors and (self.errors[-1].line, self.errors[-1].col) == (error.line, error.col):
            return
        self.errors.append(error)
        if len(self.errors) >= MAX_ERRORS:
            raise _TooManyErrors()

    def synchronize(self, start):
        """Skip tokens up to a likely statement start, without cascading.

        Stops before: a statement keyword, the first token on a new line
        (Quill code is line-oriented, with no semicolons), or a `}` that
        closes the block we're in. A `{` met while skipping is skipped
        *with its whole block*, so a broken `if x y { ... }` doesn't leave a
        stray body and `}` behind to cause bogus follow-on errors.

        Braces the failed statement already opened count too: in
        `let m = {"a" 1}` the error is at `1`, after the map's `{`, so the
        `}` that follows closes the map, not the enclosing block."""
        depth = 0
        for tok in self.tokens[start:self.pos]:
            if tok.type == T.LBRACE:
                depth += 1
            elif tok.type == T.RBRACE:
                depth -= 1
        depth = max(depth, 0)
        while not self.at_end():
            tok = self.peek()
            if depth == 0:
                if tok.type == T.RBRACE:
                    return              # leave it for the enclosing block
                if tok.type in STATEMENT_STARTS or tok.line > self.previous().line:
                    return
            if tok.type == T.LBRACE:
                depth += 1
            elif tok.type == T.RBRACE:
                depth -= 1
            self.advance()

    def statement(self):
        if self.match(T.LET):
            return self.let_statement()
        # `fn name(...)` is a definition; `fn(...)` is an anonymous function
        # expression (handled in primary), e.g. an immediately-called one.
        if self.check(T.FN) and self.check_next(T.IDENT):
            self.advance()
            return self.fn_definition()
        if self.match(T.IF):
            return self.if_statement()
        if self.match(T.WHILE):
            return self.while_statement()
        if self.match(T.FOR):
            return self.for_statement()
        if self.match(T.BREAK, T.CONTINUE):
            return self.loop_control()
        if self.match(T.RETURN):
            return self.return_statement()
        if self.match(T.TRY):
            return self.try_statement()
        if self.match(T.THROW):
            return N.Throw(self.previous(), self.expression())
        if self.check(T.LBRACE) and not self.looks_like_map():
            return self.block()
        return N.ExprStmt(self.expression())

    def looks_like_map(self):
        """At the start of a statement, `{` is a block -- unless it's a map
        literal like `{"a": 1}`. Speculatively parse one expression after the
        `{` and see if a `:` follows, then rewind. (A block can never contain
        `expr :`, so this is unambiguous.)"""
        saved, saved_errors = self.pos, len(self.errors)
        try:
            self.advance()  # "{"
            if self.check(T.RBRACE):
                return False    # `{}` as a statement is an empty block
            self.expression()
            return self.check(T.COLON)
        except ParseError:
            return False
        finally:
            self.pos = saved
            # Errors found while *guessing* aren't real; the actual parse
            # will find (and report) them again.
            del self.errors[saved_errors:]

    def let_statement(self):
        name = self.expect(T.IDENT, "Expected a variable name after 'let'")
        self.expect(T.EQUAL, f"Expected '=' after 'let {name.value}'")
        value = self.expression()
        if isinstance(value, N.Lambda) and value.name is None:
            # Name inference (like JavaScript): `let square = fn(x) {...}`
            # gives the function the name `square` for errors and printing.
            value.name = name.value
        return N.Let(name, value)

    def fn_definition(self):
        name = self.expect(T.IDENT, "Expected a function name after 'fn'")
        self.expect(T.LPAREN, f"Expected '(' after 'fn {name.value}'")
        params, body = self.function_rest()
        return N.FnDef(name, params, body)

    def lambda_expression(self, keyword):
        """fn(params) { body } as an expression -- `fn` already consumed."""
        self.expect(T.LPAREN, "Expected a function name or '(' after 'fn'")
        params, body = self.function_rest()
        return N.Lambda(keyword, params, body)

    def function_rest(self):
        """Parameters and body, shared by named and anonymous functions
        (the '(' is already consumed)."""
        params = []
        if not self.check(T.RPAREN):
            while True:
                param = self.expect(T.IDENT, "Expected a parameter name")
                if any(p.value == param.value for p in params):
                    raise ParseError(f"Duplicate parameter '{param.value}'", param)
                params.append(param)
                if not self.match(T.COMMA):
                    break
        self.expect(T.RPAREN, "Expected ')' after parameters")
        # A function body is a fresh context: a `break` inside it can't
        # escape to a loop *around* the function definition.
        outer_loop_depth = self.loop_depth
        self.fn_depth += 1
        self.loop_depth = 0
        try:
            body = self.block()
        finally:
            self.fn_depth -= 1
            self.loop_depth = outer_loop_depth
        return params, body

    def if_statement(self):
        condition = self.expression()
        then_branch = self.block()
        else_branch = None
        if self.match(T.ELSE):
            if self.match(T.IF):
                else_branch = self.if_statement()   # `else if` is just a nested If
            else:
                else_branch = self.block()
        return N.If(condition, then_branch, else_branch)

    def while_statement(self):
        condition = self.expression()
        return N.While(condition, self.loop_body())

    def for_statement(self):
        var = self.expect(T.IDENT, "Expected a loop variable name after 'for'")
        in_token = self.expect(T.IN, f"Expected 'in' after 'for {var.value}'")
        iterable = self.expression()
        return N.For(var, in_token, iterable, self.loop_body())

    def loop_body(self):
        self.loop_depth += 1
        try:
            return self.block()
        finally:
            self.loop_depth -= 1

    def loop_control(self):
        keyword = self.previous()
        if self.loop_depth == 0:
            word = keyword.type.name.lower()
            raise ParseError(f"Can't use '{word}' outside a loop", keyword)
        if keyword.type == T.BREAK:
            return N.Break(keyword)
        return N.Continue(keyword)

    def return_statement(self):
        keyword = self.previous()
        if self.fn_depth == 0:
            raise ParseError("Can't use 'return' outside a function", keyword)
        # `return` alone (followed by `}` or a new line) returns nil.
        if self.check(T.RBRACE, T.EOF) or not self.same_line():
            return N.Return(keyword, None)
        return N.Return(keyword, self.expression())

    def try_statement(self):
        """try { ... } catch err { ... }   (the name after catch is optional)"""
        body = self.block()
        self.expect(T.CATCH, "Expected 'catch' after the 'try' block")
        name = self.previous() if self.match(T.IDENT) else None
        if name is None and not self.check(T.LBRACE):
            # e.g. `catch 5 {`: say what's allowed instead of "expected '{'".
            raise ParseError(
                f"Expected an error variable name or '{{' after 'catch', "
                f"but found {describe(self.peek())}", self.peek())
        return N.Try(body, name, self.block())

    def block(self):
        opener = self.expect(T.LBRACE, "Expected '{' to start a block")
        statements = []
        while not self.check(T.RBRACE):
            if self.at_end():
                raise ParseError(
                    f"Expected '}}' to close the block opened at line {opener.line}",
                    self.peek(),
                )
            # Recover inside blocks too, so one typo in a function doesn't
            # hide errors in the rest of it.
            stmt = self.statement_or_recover()
            if stmt is not None:
                statements.append(stmt)
        self.advance()  # the "}"
        return N.Block(statements)

    # --------------------------------------------------------- expressions

    def expression(self):
        return self.assignment()

    def assignment(self):
        # Parse the left side as a normal expression first. Only when we then
        # see "=" do we check that the left side is something assignable.
        expr = self.logic_or()

        if self.match(T.EQUAL):
            equals = self.previous()
            value = self.assignment()           # recursive: a = b = 1 is right-assoc
            if isinstance(expr, N.Variable):
                return N.Assign(expr.name, value)
            if isinstance(expr, N.Index):
                return N.IndexAssign(expr.target, expr.bracket, expr.index, value)
            raise ParseError("Can't assign to this; expected a variable or list element", equals)

        return expr

    def logic_or(self):
        expr = self.logic_and()
        while self.match(T.OR):
            op = self.previous()
            expr = N.Logical(expr, op, self.logic_and())
        return expr

    def logic_and(self):
        expr = self.logic_not()
        while self.match(T.AND):
            op = self.previous()
            expr = N.Logical(expr, op, self.logic_not())
        return expr

    def logic_not(self):
        if self.match(T.NOT):
            op = self.previous()
            return N.Unary(op, self.logic_not())
        return self.equality()

    def binary_level(self, next_level, *operators):
        """Shared shape of every left-associative binary precedence level:

            level → next_level ( OPERATOR next_level )*
        """
        expr = next_level()
        while self.match(*operators):
            op = self.previous()
            expr = N.Binary(expr, op, next_level())
        return expr

    def equality(self):
        return self.binary_level(self.comparison, T.EQUAL_EQUAL, T.BANG_EQUAL)

    def comparison(self):
        return self.binary_level(self.term, T.LESS, T.LESS_EQUAL, T.GREATER, T.GREATER_EQUAL)

    def term(self):
        return self.binary_level(self.factor, T.PLUS, T.MINUS)

    def factor(self):
        return self.binary_level(self.unary, T.STAR, T.SLASH, T.PERCENT)

    def unary(self):
        if self.match(T.MINUS):
            op = self.previous()
            return N.Unary(op, self.unary())
        return self.postfix()

    def postfix(self):
        expr = self.primary()
        while True:
            if self.check(T.LPAREN) and self.same_line():
                paren = self.advance()
                args = self.arguments(T.RPAREN, "Expected ')' after arguments")
                expr = N.Call(expr, paren, args)
            elif self.check(T.LBRACKET) and self.same_line():
                bracket = self.advance()
                index = self.expression()
                self.expect(T.RBRACKET, "Expected ']' after index")
                expr = N.Index(expr, bracket, index)
            else:
                return expr

    def arguments(self, closer, message):
        """Comma-separated expressions up to `closer`. Allows a trailing comma."""
        args = []
        while not self.check(closer):
            args.append(self.expression())
            if not self.match(T.COMMA):
                break
        self.expect(closer, message)
        return args

    def primary(self):
        tok = self.peek()

        if self.match(T.NUMBER, T.STRING):
            return N.Literal(tok.value)
        if self.match(T.TRUE):
            return N.Literal(True)
        if self.match(T.FALSE):
            return N.Literal(False)
        if self.match(T.NIL):
            return N.Literal(None)
        if self.match(T.IDENT):
            return N.Variable(tok)
        if self.match(T.LPAREN):
            expr = self.expression()
            self.expect(T.RPAREN, "Expected ')' to close '('")
            return expr     # parentheses only affect grouping; no node needed
        if self.match(T.LBRACKET):
            items = self.arguments(T.RBRACKET, "Expected ']' to close the list")
            return N.ListLiteral(tok, items)
        if self.match(T.LBRACE):
            return self.map_literal(tok)
        if self.check(T.FN) and self.check_next(T.IDENT):
            # A named definition where a value belongs, typically from a
            # missing value on the line above:  let x =  <newline>  fn add(...)
            raise ParseError(
                f"Expected an expression, but found the function definition "
                f"'fn {self.tokens[self.pos + 1].value}'", tok)
        if self.match(T.FN):
            return self.lambda_expression(tok)

        raise ParseError(f"Expected an expression, but found {describe(tok)}", tok)

    def map_literal(self, brace):
        """{ key: value, ... }  -- keys are any expression. Trailing comma ok."""
        pairs = []
        while not self.check(T.RBRACE):
            key = self.expression()
            self.expect(T.COLON, "Expected ':' after map key")
            pairs.append((key, self.expression()))
            if not self.match(T.COMMA):
                break
        self.expect(T.RBRACE, "Expected '}' to close the map")
        return N.MapLiteral(brace, pairs)


def parse(source):
    return Parser(tokenize(source)).parse()


if __name__ == "__main__":
    import sys

    examples = [
        "100 + 25 * 3",
        "10 - 3 - 2",
        "not x == 5 and y < 3 or done",
        '''
fn fib(n) {
    if n < 2 {
        return n
    }
    return fib(n - 1) + fib(n - 2)
}
''',
    ]
    if len(sys.argv) > 1:
        examples = [" ".join(sys.argv[1:])]

    for src in examples:
        print("source:", src.strip().replace("\n", "\n        "))
        for stmt in parse(src):
            print(N.tree(stmt))
        print()
